from __future__ import annotations

import hashlib
import io
import secrets
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor
from typing import Any

from email_validator import EmailNotValidError, validate_email
from fastapi import UploadFile
from openpyxl import Workbook, load_workbook
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.audit import record_audit
from app.core.exceptions import bad_input, conflict, not_found
from app.core.security import (
    generate_student_credential,
    hash_secret,
    validate_safe_person_field,
)
from app.db.base import utcnow
from app.db.models import Admin, ImportBatch, ImportRow, Ticket, User
from app.modules.events.service import ensure_event_config, format_iso_shanghai
from app.modules.mail.service import create_credential_mail_job

MAX_EXCEL_BYTES = 5 * 1024 * 1024
MAX_IMPORT_ROWS = 5000
_SYS_RANDOM = secrets.SystemRandom()


def build_import_template_bytes() -> bytes:
    wb = Workbook()
    ws = wb.active
    assert ws is not None
    ws.title = "抢票名单导入模板"
    headers = ["姓名", "学号", "邮箱"]
    ws.append(headers)

    sample_rows = [
        ["张三", "20230001", "student1@example.com"],
        ["李四", "00230002", "student2@example.com"],
    ]
    for r_idx, row_vals in enumerate(sample_rows, start=2):
        for c_idx, val in enumerate(row_vals, start=1):
            cell = ws.cell(row=r_idx, column=c_idx, value=val)
            cell.number_format = "@"

    ws.column_dimensions["A"].width = 18
    ws.column_dimensions["B"].width = 22
    ws.column_dimensions["C"].width = 32
    # 预设前 2000 行学号列为文本格式，引导管理员录入保留前导零
    for r_idx in range(2, 500):
        ws.cell(row=r_idx, column=2).number_format = "@"

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _extract_cell_text(cell: Any, *, is_student_id: bool = False) -> tuple[str, str | None]:
    val = cell.value
    if val is None:
        return "", None
    if cell.data_type == "f" or (isinstance(val, str) and val.lstrip().startswith("=")):
        return str(val), "禁止包含 Excel 公式"

    num_fmt = (cell.number_format or "").upper()
    if is_student_id:
        if "E+" in num_fmt or "E-" in num_fmt:
            return str(val), "学号单元格使用了科学计数法，请改为文本格式重新填写"
        if isinstance(val, float):
            text_repr = repr(val).lower()
            if "e" in text_repr or not val.is_integer():
                return str(val), "学号不能为小数或科学计数法数值，请使用文本格式保存"
            return str(int(val)), None
        if isinstance(val, int):
            if isinstance(val, bool):
                return str(val), "学号格式无效"
            return str(val), None
        text = str(val).strip()
        if "e+" in text.lower() or "e-" in text.lower():
            # 如文本直接写成了 2.023E+07
            return text, "学号疑似科学计数法文本，请核对并填写完整学号"
        return text, None

    if isinstance(val, float) and val.is_integer():
        return str(int(val)), None
    return str(val).strip(), None


async def upload_and_validate_excel(
    db: Session,
    *,
    admin: Admin,
    file: UploadFile,
) -> dict[str, Any]:
    filename = (file.filename or "import.xlsx").strip()
    if not filename.lower().endswith(".xlsx"):
        raise bad_input("仅支持上传标准 .xlsx 格式文件，禁止上传宏文件或其他格式")

    raw_bytes = await file.read(MAX_EXCEL_BYTES + 1)
    if len(raw_bytes) == 0:
        raise bad_input("上传的 Excel 文件为空")
    if len(raw_bytes) > MAX_EXCEL_BYTES:
        raise bad_input("Excel 文件体积不能超过 5MB")

    checksum = hashlib.sha256(raw_bytes).hexdigest()

    try:
        with zipfile.ZipFile(io.BytesIO(raw_bytes)) as zf:
            if any("vbaproject.bin" in name.lower() for name in zf.namelist()):
                raise bad_input("安全策略禁止上传包含宏（VBA）的表格文件")
        wb = load_workbook(io.BytesIO(raw_bytes), data_only=False)
    except zipfile.BadZipFile as exc:
        raise bad_input("无法解析该 Excel 文件，请确认文件未损坏且为有效 .xlsx 格式") from exc
    except Exception as exc:
        if hasattr(exc, "status_code"):
            raise
        raise bad_input("无法解析该 Excel 文件，请确认文件未损坏且为有效 .xlsx 格式") from exc

    ws = wb.active
    if ws is None or ws.max_row < 2:
        raise bad_input("表格缺少标题行或数据行，请下载标准模板填写后上传")

    header_values = [
        str(ws.cell(row=1, column=col).value or "").strip() for col in range(1, 4)
    ]
    if header_values != ["姓名", "学号", "邮箱"]:
        raise bad_input("表头第一行前3列必须严格为：姓名、学号、邮箱")

    if ws.max_row - 1 > MAX_IMPORT_ROWS:
        raise bad_input(f"单次导入行数不能超过 {MAX_IMPORT_ROWS} 行")

    event = ensure_event_config(db)
    issued_count = int(
        db.execute(
            select(func.count()).select_from(Ticket).where(Ticket.event_id == event.id)
        ).scalar_one()
        or 0
    )
    available_capacity = max(0, (event.ticket_max - event.ticket_min + 1) - issued_count)

    # 查询历史已发放初始票的学号，以及系统中已有用户的(学号 -> 姓名)
    initial_sids = set(
        db.execute(
            select(User.student_id)
            .join(Ticket, Ticket.initial_owner_id == User.id)
            .where(Ticket.event_id == event.id)
        )
        .scalars()
        .all()
    )
    existing_users_map = dict(
        db.execute(select(User.student_id, User.name)).all()
    )

    seen_in_file: dict[str, int] = {}
    parsed_rows: list[ImportRow] = []
    valid_count = 0
    error_count = 0

    for row_num in range(2, ws.max_row + 1):
        c_name = ws.cell(row=row_num, column=1)
        c_sid = ws.cell(row=row_num, column=2)
        c_email = ws.cell(row=row_num, column=3)

        raw_name, err_name = _extract_cell_text(c_name, is_student_id=False)
        raw_sid, err_sid = _extract_cell_text(c_sid, is_student_id=True)
        raw_email, err_email = _extract_cell_text(c_email, is_student_id=False)

        # 完全空白的尾部行直接跳过
        if not raw_name and not raw_sid and not raw_email and not (err_name or err_sid or err_email):
            continue

        row_errors: list[str] = []
        if err_name:
            row_errors.append(f"姓名列：{err_name}")
        else:
            try:
                raw_name = validate_safe_person_field(raw_name, "姓名", max_len=64)
            except ValueError as exc:
                row_errors.append(str(exc))

        if err_sid:
            row_errors.append(f"学号列：{err_sid}")
        else:
            try:
                raw_sid = validate_safe_person_field(raw_sid, "学号", max_len=32)
            except ValueError as exc:
                row_errors.append(str(exc))

        if err_email:
            row_errors.append(f"邮箱列：{err_email}")
        elif not raw_email:
            row_errors.append("邮箱不能为空")
        else:
            try:
                validated_email = validate_email(raw_email, check_deliverability=False)
                raw_email = validated_email.normalized
            except EmailNotValidError:
                row_errors.append("邮箱格式不合法")

        if raw_sid and not err_sid:
            if raw_sid in seen_in_file:
                row_errors.append(f"文件内学号与第 {seen_in_file[raw_sid]} 行重复")
            else:
                seen_in_file[raw_sid] = row_num

            if raw_sid in initial_sids:
                row_errors.append("该学号已发放过初始电子票，不能重复导入发票")
            elif raw_sid in existing_users_map and existing_users_map[raw_sid] != raw_name:
                row_errors.append(
                    f"该学号在系统中已存在账号且登记姓名不一致（系统记录为 {existing_users_map[raw_sid]}）"
                )

        is_valid = len(row_errors) == 0
        if is_valid:
            valid_count += 1
        else:
            error_count += 1

        parsed_rows.append(
            ImportRow(
                row_number=row_num,
                name=raw_name[:128],
                student_id=raw_sid[:64],
                email=raw_email[:254],
                is_valid=is_valid,
                validation_error="；".join(row_errors) if row_errors else None,
            )
        )

    total_rows = len(parsed_rows)
    summary_errors: list[str] = []
    if total_rows == 0:
        summary_errors.append("表格中未检测到有效数据行")
    if valid_count > available_capacity:
        summary_errors.append(
            f"有效导入名单共 {valid_count} 人，超出当前剩余可用票号容量（剩余 {available_capacity} 张）"
        )

    can_commit = total_rows > 0 and error_count == 0 and len(summary_errors) == 0
    batch = ImportBatch(
        filename=filename[:255],
        checksum=checksum,
        state="VALIDATED" if can_commit else "VALIDATION_FAILED",
        row_count=total_rows,
        valid_count=valid_count,
        error_count=error_count,
        error_summary={
            "global_errors": summary_errors,
            "available_capacity_at_upload": available_capacity,
        },
        rows=parsed_rows,
    )
    db.add(batch)
    db.flush()

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="IMPORT_UPLOADED",
        entity_type="import_batch",
        entity_id=str(batch.id),
        metadata={
            "filename": batch.filename,
            "row_count": total_rows,
            "valid_count": valid_count,
            "error_count": error_count,
            "state": batch.state,
        },
    )
    db.commit()
    return get_import_batch_detail(db, batch.id)


def get_import_batch_detail(
    db: Session,
    batch_id: uuid.UUID,
    *,
    only_errors: bool = False,
    page: int = 1,
    page_size: int = 100,
) -> dict[str, Any]:
    batch = db.get(ImportBatch, batch_id)
    if batch is None:
        raise not_found("未找到该导入批次记录")

    row_stmt = select(ImportRow).where(ImportRow.batch_id == batch.id)
    cnt_stmt = select(func.count()).select_from(ImportRow).where(ImportRow.batch_id == batch.id)
    if only_errors:
        row_stmt = row_stmt.where(ImportRow.is_valid.is_(False))
        cnt_stmt = cnt_stmt.where(ImportRow.is_valid.is_(False))

    filtered_total = int(db.execute(cnt_stmt).scalar_one() or 0)
    rows = list(
        db.execute(
            row_stmt.order_by(ImportRow.row_number.asc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        .scalars()
        .all()
    )

    return {
        "id": str(batch.id),
        "filename": batch.filename,
        "checksum": batch.checksum,
        "state": batch.state,
        "can_commit": batch.state == "VALIDATED" and batch.error_count == 0 and batch.valid_count > 0,
        "row_count": batch.row_count,
        "valid_count": batch.valid_count,
        "error_count": batch.error_count,
        "error_summary": batch.error_summary,
        "committed_at": format_iso_shanghai(batch.committed_at),
        "created_at": format_iso_shanghai(batch.created_at),
        "rows_total": filtered_total,
        "rows": [
            {
                "row_number": r.row_number,
                "name": r.name,
                "student_id": r.student_id,
                "email": r.email,
                "is_valid": r.is_valid,
                "validation_error": r.validation_error,
            }
            for r in rows
        ],
    }


def list_import_batches(db: Session, *, limit: int = 20) -> list[dict[str, Any]]:
    batches = list(
        db.execute(select(ImportBatch).order_by(ImportBatch.created_at.desc()).limit(limit))
        .scalars()
        .all()
    )
    return [
        {
            "id": str(b.id),
            "filename": b.filename,
            "state": b.state,
            "row_count": b.row_count,
            "valid_count": b.valid_count,
            "error_count": b.error_count,
            "committed_at": format_iso_shanghai(b.committed_at),
            "created_at": format_iso_shanghai(b.created_at),
        }
        for b in batches
    ]


def _prepare_cred_pair(_idx: int) -> tuple[str, str]:
    plain = generate_student_credential()
    return plain, hash_secret(plain)


def commit_import_batch(
    db: Session,
    *,
    admin: Admin,
    batch_id: uuid.UUID,
) -> dict[str, Any]:
    batch_preview = db.get(ImportBatch, batch_id)
    if batch_preview is None:
        raise not_found("导入批次不存在")
    if batch_preview.state == "COMMITTED":
        return {
            "batch_id": str(batch_preview.id),
            "state": "COMMITTED",
            "issued_count": batch_preview.valid_count,
            "already_committed": True,
            "committed_at": format_iso_shanghai(batch_preview.committed_at),
        }
    if batch_preview.state != "VALIDATED" or batch_preview.error_count > 0 or batch_preview.valid_count == 0:
        raise conflict("该导入批次存在校验错误或无有效名单，无法执行确认发票", code="IMPORT_NOT_VALIDATED")

    # 在加行级锁前先并行生成随机凭证与 Argon2id 哈希，大幅缩短数据库锁持有时间
    row_total = batch_preview.valid_count
    with ThreadPoolExecutor(max_workers=min(8, max(1, row_total))) as pool:
        precomputed_creds = list(pool.map(_prepare_cred_pair, range(row_total)))

    # 严格按约定锁定顺序：先锁 event_config，再锁 import_batch
    event = ensure_event_config(db, for_update=True)
    batch = db.execute(
        select(ImportBatch)
        .where(ImportBatch.id == batch_id)
        .with_for_update()
        .execution_options(populate_existing=True)
    ).scalar_one()

    if batch.state == "COMMITTED":
        return {
            "batch_id": str(batch.id),
            "state": "COMMITTED",
            "issued_count": batch.valid_count,
            "already_committed": True,
            "committed_at": format_iso_shanghai(batch.committed_at),
        }

    rows = list(
        db.execute(
            select(ImportRow)
            .where(ImportRow.batch_id == batch.id, ImportRow.is_valid.is_(True))
            .order_by(ImportRow.row_number.asc())
        )
        .scalars()
        .all()
    )
    if len(rows) != batch.valid_count or batch.error_count > 0:
        raise conflict("批次校验状态不一致，请重新上传校验", code="IMPORT_STATE_MISMATCH")

    # 再次在事务内校验无重复初始发票及剩余可用票池
    requested_sids = [r.student_id for r in rows]
    already_issued_sids = set(
        db.execute(
            select(User.student_id)
            .join(Ticket, Ticket.initial_owner_id == User.id)
            .where(Ticket.event_id == event.id, User.student_id.in_(requested_sids))
        )
        .scalars()
        .all()
    )
    if already_issued_sids:
        sample_dup = sorted(already_issued_sids)[:5]
        raise conflict(
            f"部分学号已发放过初始票（如 {', '.join(sample_dup)}），本次批次未执行发票",
            code="DUPLICATE_INITIAL_ISSUANCE",
        )

    used_ticket_nos = set(
        db.execute(select(Ticket.ticket_no).where(Ticket.event_id == event.id)).scalars().all()
    )
    candidate_pool = [
        f"{num:0{event.ticket_width}d}"
        for num in range(event.ticket_min, event.ticket_max + 1)
        if f"{num:0{event.ticket_width}d}" not in used_ticket_nos
    ]
    if len(candidate_pool) < len(rows):
        raise conflict(
            f"剩余可用票号不足（需要 {len(rows)} 张，当前剩余 {len(candidate_pool)} 张）",
            code="INSUFFICIENT_TICKET_CAPACITY",
        )

    assigned_numbers = _SYS_RANDOM.sample(candidate_pool, len(rows))

    existing_users = {
        u.student_id: u
        for u in db.execute(select(User).where(User.student_id.in_(requested_sids))).scalars().all()
    }

    created_users_count = 0
    draft_mails_count = 0
    for idx, row in enumerate(rows):
        ticket_no = assigned_numbers[idx]
        user = existing_users.get(row.student_id)
        if user is None:
            plain_cred, cred_hash = precomputed_creds[idx]
            user = User(
                name=row.name,
                student_id=row.student_id,
                email=row.email,
                credential_hash=cred_hash,
                credential_version=1,
                status="ACTIVE",
            )
            db.add(user)
            db.flush()
            create_credential_mail_job(
                db,
                user=user,
                event=event,
                plain_credential=plain_cred,
                kind="INITIAL_CREDENTIAL",
                immediate_queue=False,
            )
            created_users_count += 1
            draft_mails_count += 1
        else:
            if user.name != row.name:
                raise conflict(
                    f"学号 {row.student_id} 与已有账号姓名冲突，事务已回滚",
                    code="USER_NAME_MISMATCH",
                )

        ticket = Ticket(
            event_id=event.id,
            ticket_no=ticket_no,
            initial_owner_id=user.id,
            owner_id=user.id,
            status="ACTIVE",
            revision=1,
            import_batch_id=batch.id,
        )
        db.add(ticket)

    batch.state = "COMMITTED"
    batch.committed_at = utcnow()

    record_audit(
        db,
        actor_type="ADMIN",
        actor_id=str(admin.id),
        action="IMPORT_BATCH_COMMITTED",
        entity_type="import_batch",
        entity_id=str(batch.id),
        metadata={
            "issued_tickets": len(rows),
            "created_users": created_users_count,
            "draft_mail_jobs": draft_mails_count,
        },
    )
    db.commit()
    return {
        "batch_id": str(batch.id),
        "state": "COMMITTED",
        "issued_count": len(rows),
        "created_users_count": created_users_count,
        "draft_mail_jobs_count": draft_mails_count,
        "already_committed": False,
        "committed_at": format_iso_shanghai(batch.committed_at),
    }
