from __future__ import annotations

import argparse
import logging
import signal
import sys
import time
from types import FrameType

from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.redis_client import get_redis
from app.db.base import utcnow
from app.db.session import get_session_factory
from app.modules.events.service import ensure_event_config
from app.modules.mail.sender import MailSender, build_mail_sender
from app.modules.mail.service import claim_due_mail_jobs, process_single_mail_job
from app.modules.tickets.service import settle_expired_transfers_for_event

logger = logging.getLogger("app.worker")
HEARTBEAT_KEY = "worker:mail:heartbeat"
_STOP_REQUESTED = False


def _handle_stop(_signum: int, _frame: FrameType | None) -> None:
    global _STOP_REQUESTED
    _STOP_REQUESTED = True


def update_worker_heartbeat() -> None:
    try:
        get_redis().setex(HEARTBEAT_KEY, 45, utcnow().isoformat())
    except Exception as exc:
        logger.warning("更新 Worker 心跳失败: %s", type(exc).__name__)


def check_worker_health() -> int:
    try:
        session_factory = get_session_factory()
        with session_factory() as db:
            db.execute(text("SELECT 1"))
        hb = get_redis().get(HEARTBEAT_KEY)
        if not hb:
            return 1
        return 0
    except Exception:
        return 1


def run_worker_cycle(
    *,
    sender: MailSender | None = None,
    batch_size: int = 10,
    respect_rate_limit: bool = True,
) -> int:
    """执行单轮任务消费与过期转票结清，返回本轮处理的邮件任务数量。"""
    settings = get_settings()
    session_factory = get_session_factory()
    mail_sender = sender or build_mail_sender(settings)

    with session_factory() as db:
        event = ensure_event_config(db)
        settle_expired_transfers_for_event(db, event)
        claimed_ids = claim_due_mail_jobs(db, batch_size=batch_size)

    if not claimed_ids:
        return 0

    min_interval = 60.0 / max(1, settings.mail_rate_limit) if respect_rate_limit else 0.0
    processed = 0
    for idx, job_id in enumerate(claimed_ids):
        if _STOP_REQUESTED:
            break
        start_ts = time.monotonic()
        with session_factory() as db:
            final_state = process_single_mail_job(db, job_id, sender=mail_sender)
            logger.info("邮件任务处理完成 job_id=%s state=%s", job_id, final_state)
        processed += 1
        update_worker_heartbeat()
        if min_interval > 0 and idx < len(claimed_ids) - 1 and settings.mail_provider == "smtp":
            elapsed = time.monotonic() - start_ts
            if elapsed < min_interval:
                time.sleep(min_interval - elapsed)

    return processed


def main() -> int:
    parser = argparse.ArgumentParser(description="晚会电子票务系统邮件与定时任务 Worker")
    parser.add_argument("--healthcheck", action="store_true", help="检查 Worker 心跳与依赖状态")
    parser.add_argument("--once", action="store_true", help="仅执行一轮处理后退出")
    args = parser.parse_args()

    if args.healthcheck:
        return check_worker_health()

    settings = get_settings()
    setup_logging(settings.log_level)
    signal.signal(signal.SIGINT, _handle_stop)
    signal.signal(signal.SIGTERM, _handle_stop)

    logger.info("邮件与转票定时结清 Worker 启动，provider=%s", settings.mail_provider)
    while not _STOP_REQUESTED:
        try:
            update_worker_heartbeat()
            handled = run_worker_cycle(batch_size=10, respect_rate_limit=True)
            if args.once:
                break
            if handled == 0:
                time.sleep(1.5)
        except Exception as exc:
            logger.error("Worker 主循环捕获异常: %s", type(exc).__name__)
            if args.once:
                return 1
            time.sleep(3.0)

    logger.info("Worker 已平滑退出")
    return 0


if __name__ == "__main__":
    sys.exit(main())
