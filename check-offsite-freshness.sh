#!/usr/bin/env bash
# 异地备份新鲜度检查：offsite.ok 的时间戳超过 26h 即告警（state key=backup_failed）。
# 防止「备份脚本静默失败 + 旧文件被当新鲜」的隐蔽断供（pyWork 教训）。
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
OK_FILE="${OK_FILE:-/var/lib/gallery-backup/offsite.ok}"
MAX_AGE_HOURS="${MAX_AGE_HOURS:-26}"

[ -f "$OK_FILE" ] || {
  echo "offsite.ok 不存在，异地备份从未成功过" >&2
  exit 1
}
AT=$(head -1 "$OK_FILE")
TS=$(date -j -f '%Y-%m-%dT%H:%M:%SZ' "$AT" +%s 2>/dev/null || date -d "$AT" +%s 2>/dev/null || echo 0)
[ "$TS" -gt 0 ] || { echo "offsite.ok 时间格式异常: $AT" >&2; exit 1; }
AGE_H=$(( ($(date +%s) - TS) / 3600 ))
if [ "$AGE_H" -gt "$MAX_AGE_HOURS" ]; then
  _notify notify <<JSON || true
{"title":"画廊异地备份静默","severity":"critical","key":"backup_failed","ack_required":true,"kind":"gallery.backup_silent","brief":"备份静默","summary":"最近一次成功备份在 ${AGE_H} 小时前（阈值 ${MAX_AGE_HOURS}h），请检查定时任务与备份日志","fields":[{"label":"静默时长","value":"${AGE_H} 小时","format":"duration"},{"label":"阈值","value":"${MAX_AGE_HOURS} 小时","format":"duration"},{"label":"最近成功","value":"${AT}","format":"time"}],"click_url":"https://gallery.njit.top"}
JSON
  echo "异地备份静默 ${AGE_H}h（阈值 ${MAX_AGE_HOURS}h）" >&2
  exit 1
fi
_notify resolve < /dev/null
echo "异地备份新鲜度 ok：${AGE_H}h 前成功"
