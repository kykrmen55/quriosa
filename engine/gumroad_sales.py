"""Telegram message for every new Gumroad sale. Needs env GUMROAD_TOKEN (Gumroad → Settings → Advanced →
Applications → access token) and TELEGRAM_BOT_TOKEN. Seen sale ids live in state/gumroad_seen.json."""
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEEN = ROOT / "state" / "gumroad_seen.json"
sys.path.insert(0, str(Path(__file__).resolve().parent))
from notify import send  # noqa: E402


def main():
    tok = os.environ.get("GUMROAD_TOKEN")
    if not tok:
        print("GUMROAD_TOKEN not set – skipping"); return
    url = "https://api.gumroad.com/v2/sales?" + urllib.parse.urlencode({"access_token": tok})
    with urllib.request.urlopen(url, timeout=30) as r:
        data = json.load(r)
    sales = data.get("sales", [])
    first_run = not SEEN.exists()
    seen = set(json.loads(SEEN.read_text())) if SEEN.exists() else set()
    new = [s for s in sales if s["id"] not in seen]
    if not first_run:
        for s in reversed(new):
            price = s.get("formatted_display_price") or f"${s.get('price', 0) / 100:.2f}"
            send(f"💰 PRODEJ na Gumroadu!\n{s.get('product_name', '')}\nCena: {price}\n"
                 f"Země: {s.get('country', '?')}\n🎉 Gratuluju!")
    SEEN.parent.mkdir(exist_ok=True)
    SEEN.write_text(json.dumps(sorted(seen | {s["id"] for s in sales})))
    print(f"sales: {len(sales)}, new: {len(new)}{' (first run, not announced)' if first_run else ''}")


if __name__ == "__main__":
    main()
