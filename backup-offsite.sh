#!/usr/bin/env bash
# gallery.njit.top 异地备份：SQLite 一致性快照 → 推到 backups.oahubs.com（项目 gallery）→ 读键拉回比 sha256。
# 告警走 notifies（state key=backup_failed，成功调 /api/resolved 消除）；未配 NOTIFIES_TOKEN 时静默禁用。
set -euo pipefail

ENV_FILE="${ENV_FILE:-/etc/gallery-backup/notifies.env}"
if [ -f "$ENV_FILE" ]; then
  set -a; . "$ENV_FILE"; set +a
fi
ROOT="${ROOT:-/www/wwwroot/gallery_njit_top}"
NOTIFY_PY="$ROOT/notify.py"
_notify() {
  [ -f "$NOTIFY_PY" ] || return 0
  python3 "$NOTIFY_PY" "$@" || true
}
on_exit() {
  local code=$?
  if [ "$code" -ne 0 ]; then
    _notify notify <<JSON || true
{"title":"画廊异地备份失败","severity":"warn","key":"backup_failed","ack_required":false,"kind":"gallery.backup_failed","brief":"备份失败","summary":"备份脚本异常退出（exit=${code}），请检查定时任务与备份日志","fields":[{"label":"主机","value":"156.254.6.7","format":"code"},{"label":"时间","value":"$(date '+%Y-%m-%d %H:%M:%S')","format":"time"}]}
JSON
  fi
}
trap on_exit EXIT

# ── 配置 ─────────────────────────────────────────────
DB="$ROOT/instance/gallery.db"
LOCAL_DIR="${LOCAL_DIR:-/var/backups/gallery}"
KEYDIR="${KEYDIR:-/etc/gallery-backup/keys}"
HUB="${HUB:-https://backup.oahubs.com}"   # 数据面域名，勿改成控制面 backups.oahubs.com
PROJECT=gallery
OK_FILE="${OK_FILE:-/var/lib/gallery-backup/offsite.ok}"
KEEP="${KEEP:-14}"

[ -f "$DB" ] || { echo "数据库不存在: $DB" >&2; exit 1; }
[ -f "$KEYDIR/bkp-gallery-write" ] || { echo "缺少写键" >&2; exit 1; }
[ -f "$KEYDIR/bkp-gallery-read" ] || { echo "缺少读键" >&2; exit 1; }
mkdir -p "$LOCAL_DIR" "$(dirname "$OK_FILE")"

# ── 1. 本地一致性快照（SQLite online backup，避免直接 cp 热库）─────────────
STAMP=$(date +%Y%m%d-%H%M%S)
SNAP="$LOCAL_DIR/gallery_${STAMP}.db"
"$ROOT/venv/bin/python" - "$DB" "$SNAP" <<'PY'
import sqlite3, sys
src = sqlite3.connect('file:' + sys.argv[1] + '?mode=ro', uri=True)
dst = sqlite3.connect(sys.argv[2])
src.backup(dst)
ok = dst.execute('PRAGMA integrity_check').fetchone()[0]
dst.close(); src.close()
if ok != 'ok':
    raise SystemExit('integrity_check 失败: ' + str(ok))
PY
chmod 600 "$SNAP"

# 保留最近 KEEP 份（只清本地快照；接收端只追加，清理由备份机按保留天数做）
ls -1t "$LOCAL_DIR"/gallery_*.db 2>/dev/null | tail -n +$((KEEP + 1)) | while read -r old; do
  rm -f "$old"
done

# ── 2. 推送 + 读键拉回校验（bkp-agent 内含 sha256 比对）────────────────────
export BKP_KEYDIR="$KEYDIR"
export FAMILY=inet   # 强制 IPv4：backup.oahubs.com 同时有 AAAA，156 无 IPv6 出口
# 跨境 22 端口可能瞬时重置/黑洞：单次 90s 超时，最多重试 3 次，退避 15s
for attempt in 1 2 3; do
  if timeout -k 5 90 /usr/local/bin/bkp-agent push --project "$PROJECT" --hub "$HUB" "$SNAP"; then
    break
  fi
  [ "$attempt" -lt 3 ] || exit 1
  echo "推送第 ${attempt} 次失败，15s 后重试…" >&2
  sleep 15
done

# ── 3. 新鲜度标记 + 恢复告警 / 一次性成功通知 ────────────────────────────
SHA=$(sha256sum "$SNAP" | cut -d' ' -f1)
printf '%s\n%s  %s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)" "$SHA" "$(basename "$SNAP")" > "$OK_FILE.tmp"
mv -f "$OK_FILE.tmp" "$OK_FILE"
echo "offsite ok: $(basename "$SNAP")"

_notify resolve < /dev/null
_notify notify <<JSON
{"title":"画廊异地备份成功","severity":"info","ack_required":false,"kind":"gallery.backup_ok","brief":"备份成功","summary":"已推送并校验通过：$(basename "$SNAP")","fields":[{"label":"快照","value":"$(basename "$SNAP")","format":"code"},{"label":"校验","value":"sha256 一致","format":"text"},{"label":"时间","value":"$(date '+%Y-%m-%d %H:%M:%S')","format":"time"}],"click_url":"https://gallery.njit.top"}
JSON
