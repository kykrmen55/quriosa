"""Send a short Czech message to the owner on Telegram.

python engine/notify.py "text"        (or pipe text on stdin)
python engine/notify.py --file PLAN.md

Needs env TELEGRAM_BOT_TOKEN. The chat id comes from env TELEGRAM_CHAT_ID, else from
state/telegram.json, else it is discovered from the newest message the owner sent to the bot
(getUpdates) and saved to state/telegram.json. Never prints the token. Exit 0 even on failure
(a notification must never break the production run), but prints NOTIFY_FAILED.
"""
import json, os, sys, urllib.parse, urllib.request

sys.path.insert(0, os.path.dirname(__file__))
from common import STATE, jload, jsave

API = "https://api.telegram.org/bot{}/{}"


def call(token, method, **params):
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(API.format(token, method), data=data, timeout=30) as r:
        return json.loads(r.read().decode())


def chat_id(token):
    cid = os.environ.get("TELEGRAM_CHAT_ID") or jload(STATE / "telegram.json", {}).get("chat_id")
    if cid:
        return cid
    res = call(token, "getUpdates").get("result", [])
    for u in reversed(res):
        m = u.get("message") or u.get("edited_message") or {}
        if m.get("chat", {}).get("type") == "private":
            cid = m["chat"]["id"]
            jsave(STATE / "telegram.json", {"chat_id": cid})
            return cid
    return None


def send(text):
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        print("NOTIFY_FAILED: TELEGRAM_BOT_TOKEN not set"); return False
    try:
        cid = chat_id(token)
        if not cid:
            print("NOTIFY_FAILED: no chat id – the owner must send any message to the bot first"); return False
        for i in range(0, len(text), 3900):
            call(token, "sendMessage", chat_id=cid, text=text[i:i + 3900], disable_web_page_preview="true")
        print("notified"); return True
    except Exception as e:
        print("NOTIFY_FAILED:", type(e).__name__, str(e).replace(token, "***")[:200]); return False


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["--file"]:
        text = open(a[1], encoding="utf-8").read()
    elif a:
        text = " ".join(a)
    else:
        text = sys.stdin.read()
    send(text.strip() or "(prázdná zpráva)")
