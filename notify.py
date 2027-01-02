#!/usr/bin/env python3
"""notifies 告警通知（仅用标准库，配置走环境变量）。

NOTIFIES_TOKEN 未配置时静默禁用；网络异常只记 stderr，不阻塞主流程。
"""
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_URL = "https://notifies.study3d.com"
TIMEOUT = 5
DEFAULT_SOURCE = "gallery"       # 同一服务固定不变
DEFAULT_CHANNEL = "gallery"      # App 需先订阅该通道
DEFAULT_CHANNEL_LABEL = "画廊"
ALERT_KEY = "backup_failed"      # 告警与恢复共用的固定 key


def cfg():
    url = (os.environ.get("NOTIFIES_URL") or DEFAULT_URL).strip().rstrip("/")
    token = (os.environ.get("NOTIFIES_TOKEN") or "").strip()
    return url, token


def enabled():
    return bool(cfg()[1])


def base_fields():
    return {
        "source": os.environ.get("NOTIFIES_SOURCE") or DEFAULT_SOURCE,
        "channel": os.environ.get("NOTIFIES_CHANNEL") or DEFAULT_CHANNEL,
        "channel_label": os.environ.get("NOTIFIES_CHANNEL_LABEL") or DEFAULT_CHANNEL_LABEL,
    }


def _post(path, payload):
    url, token = cfg()
    if not token:
        return False
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url + path, data=data, method="POST",
        headers={"Authorization": "Bearer " + token,
                 "Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            return 200 <= resp.status < 300
    except urllib.error.HTTPError as e:
        if e.code == 404 and path == "/api/resolved":
            return True  # 本来就没有活动告警，视为已解除
        print(f"notifies {path} HTTP {e.code}", file=sys.stderr)
    except Exception as e:
        print(f"notifies {path} 失败：{type(e).__name__}: {e}", file=sys.stderr)
    return False


def notify(title, *, severity="warn", key=None, kind=None, summary=None, brief=None,
           fields=None, body=None, click_url=None, ack_required=None):
    """key 存在即 state 模式（告警，需 /api/resolved 消除）；不传 key 即一次性 event。

    ack_required 显式声明是否需要人工确认（notifies 契约 v1.1）：
    自动闭环脚本传 False，需人工立即处置的 critical 传 True（或由服务端强制）。
    """
    payload = {**base_fields(), "severity": severity, "title": title}
    for k, v in (("key", key), ("kind", kind), ("summary", summary), ("brief", brief),
                 ("fields", fields), ("body", body), ("click_url", click_url)):
        if v:
            payload[k] = v
    if ack_required is not None:
        payload["ack_required"] = bool(ack_required)
    return _post("/api/notify", payload)


def resolve(key=ALERT_KEY):
    return _post("/api/resolved", {"source": base_fields()["source"], "key": key})


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd not in ("notify", "resolve"):
        print("用法: notify.py notify | resolve (< stdin JSON)", file=sys.stderr)
        return 2
    try:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ''
        data = json.loads(raw) if raw.strip() else {}
        if cmd == "notify":
            notify(data.pop("title", ""), **data)
        else:
            resolve(data.get("key", ALERT_KEY))
    except Exception as e:
        print(f"notifies 调用异常：{type(e).__name__}: {e}", file=sys.stderr)
    return 0  # 任何情况都不阻塞主业务


if __name__ == "__main__":
    raise SystemExit(main())
