#!/bin/bash
set -euo pipefail

# ── 配置 ─────────────────────────────────────────────────
BACKUP_ROOT="${BACKUP_ROOT:-./backups}"
KEEP_DAYS="${KEEP_DAYS:-7}"
TIMESTAMP=$(date +%Y%m%d_%H%M%S)
BACKUP_DIR="${BACKUP_ROOT}/${TIMESTAMP}"
LOG_FILE="${BACKUP_ROOT}/backup.log"

mkdir -p "${BACKUP_DIR}"

log() { echo "[$(date '+%Y-%m-%d %H:%M:%S')] $*" | tee -a "${LOG_FILE}"; }

log "===== 备份开始: ${TIMESTAMP} ====="

# ── PostgreSQL 备份 ──────────────────────────────────────
log "备份数据库..."
DB_FILE="${BACKUP_DIR}/database.sql.gz"
if ! docker exec ai_chat_postgres pg_dump -U chatuser chatdb | gzip -9 > "${DB_FILE}"; then
    log "ERROR: 数据库备份失败"
    exit 1
fi
DB_SIZE=$(du -sh "${DB_FILE}" | cut -f1)
log "数据库备份完成: ${DB_FILE} (${DB_SIZE})"

# ── 校验备份完整性 ───────────────────────────────────────
log "校验备份完整性..."
if ! gunzip -t "${DB_FILE}" 2>/dev/null; then
    log "ERROR: 备份文件损坏，校验失败"
    exit 1
fi
log "完整性校验通过"

# ── 配置文件备份 ─────────────────────────────────────────
log "备份配置文件..."
cp docker-compose.yml "${BACKUP_DIR}/"
# .env 包含敏感信息，仅备份时记录文件存在性
if [ -f .env ]; then
    cp .env "${BACKUP_DIR}/.env"
    chmod 600 "${BACKUP_DIR}/.env"
    log ".env 已备份（权限限制为 600）"
fi

# ── 生成 SHA256 校验清单 ─────────────────────────────────
log "生成校验清单..."
(cd "${BACKUP_DIR}" && find . -type f | sort | xargs shasum -a 256 > checksums.sha256)
log "校验清单: ${BACKUP_DIR}/checksums.sha256"

# ── 旧备份轮转 ───────────────────────────────────────────
log "清理 ${KEEP_DAYS} 天前的备份..."
find "${BACKUP_ROOT}" -maxdepth 1 -mindepth 1 -type d -mtime "+${KEEP_DAYS}" -print -exec rm -rf {} +
log "备份轮转完成"

log "===== 备份成功完成: ${BACKUP_DIR} ====="
log "恢复命令: gunzip -c ${DB_FILE} | docker exec -i ai_chat_postgres psql -U chatuser chatdb"
