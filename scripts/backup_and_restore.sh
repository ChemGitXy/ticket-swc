#!/usr/bin/env bash
set -euo pipefail

# 校园晚会电子票务系统｜数据库一致性备份与恢复校验脚本
# 用法：
#   备份：./scripts/backup_and_restore.sh backup [输出文件路径]
#   恢复：./scripts/backup_and_restore.sh restore <备份文件路径> <目标数据库名>

ACTION="${1:-backup}"
TIMESTAMP="$(date +%Y%m%d_%H%M%S)"
DB_USER="${POSTGRES_USER:-ticket_app}"
DB_NAME="${POSTGRES_DB:-event_ticket}"

if [[ "${ACTION}" == "backup" ]]; then
  OUT_FILE="${2:-./backups/event_ticket_${TIMESTAMP}.dump}"
  mkdir -p "$(dirname "${OUT_FILE}")"
  docker compose exec -T postgres pg_dump -U "${DB_USER}" -d "${DB_NAME}" -Fc > "${OUT_FILE}"
  echo "备份完成：${OUT_FILE} ($(wc -c < "${OUT_FILE}") bytes)"
elif [[ "${ACTION}" == "restore" ]]; then
  DUMP_FILE="${2:?请指定要恢复的 .dump 备份文件路径}"
  TARGET_DB="${3:?请指定恢复目标数据库名}"
  docker compose exec -T postgres psql -U "${DB_USER}" -d postgres -c "DROP DATABASE IF EXISTS \"${TARGET_DB}\";"
  docker compose exec -T postgres psql -U "${DB_USER}" -d postgres -c "CREATE DATABASE \"${TARGET_DB}\";"
  cat "${DUMP_FILE}" | docker compose exec -T postgres pg_restore -U "${DB_USER}" -d "${TARGET_DB}" --no-owner --clean --if-exists
  echo "恢复完成：${DUMP_FILE} -> 数据库 ${TARGET_DB}"
else
  echo "未知子命令：${ACTION}（仅支持 backup 或 restore）" >&2
  exit 1
fi
