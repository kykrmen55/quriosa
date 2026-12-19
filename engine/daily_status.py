"""Evening status for the owner (20:00 Prague): ONE short Czech message about both channels.

    python engine/daily_status.py          -> sends "✅ Oba kanály jsou v pořádku a běží." or a plain list of problems

A channel is OK when today's long videos went out (channel.json long_per_day uploads with today's UTC date in uploads.json, or the
publishing schedule for today is already filled) and at least one script is waiting in the queue.
"""
import datetime
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANNELS = {"quriosa": (ROOT / "state", ROOT / "episodes"),
            "buzzwise": (ROOT / "channels/buzzwise/state", ROOT / "channels/buzzwise/episodes"),
            "gta6": (ROOT / "channels/gta6/state", ROOT / "channels/gta6/episodes"),
            "kids": (ROOT / "channels/kids/state", ROOT / "channels/kids/episodes")}


def jload(p, d):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else d


def problems(name, state, eps):
    out = []
    cfg = jload(state / "channel.json", {})
    if cfg.get("channel_id") == "PENDING":
        return out
    title = cfg.get("name", name.capitalize())
    per_day = int(os.environ.get("LONG_PER_DAY") or cfg.get("long_per_day", 1))
    if per_day == 0:          # paused by the Monday scorecard (STRATEGY.md) – nothing is expected
        return out
    today = datetime.datetime.now(datetime.timezone.utc).date()
    ups = [h for h in jload(state / "uploads.json", []) if h.get("key") == "main"]
    made_today = sum(1 for h in ups if h.get("uploaded", "")[:10] == today.isoformat())
    planned_ahead = sum(1 for h in ups if h.get("publishAt", "")[:10] >= today.isoformat())
    lim = jload(state / "upload_limit.json", {}).get("hit", "")
    limit_today = lim[:10] == today.isoformat()
    if made_today < per_day and planned_ahead < per_day:
        out.append(f"{title}: YouTube dnes omezil počet nahraných videí, zbytek se nahraje automaticky."
                   if limit_today else f"{title}: dnes nevyšla všechna videa.")
    queue = 0
    if eps.exists():
        for d in eps.iterdir():
            sc = jload(d / "script.json", None)
            if sc and sc.get("status") in ("ready", "rewrite") and "main" not in jload(d / "uploaded.json", {}):
                queue += 1
    if queue == 0:
        out.append(f"{title}: došly připravené scénáře.")
    return out


def gta6_problems():
    """GTA 6 Moments (clip channel): OK when a Short was uploaded in the last 24 h or Shorts are scheduled ahead."""
    state = ROOT / "channels/gta6/state"
    if not (state / "channel.json").exists():
        return []
    now = datetime.datetime.now(datetime.timezone.utc)
    hist = jload(state / "history.json", [])
    ahead = any(h.get("publishAt", "") >= now.isoformat()[:16] for h in hist)
    recent = any(h.get("date", "") >= (now.date() - datetime.timedelta(days=1)).isoformat() for h in hist)
    if ahead or recent:
        return []
    lim = jload(state / "upload_limit.json", {}).get("hit", "")
    if lim[:10] == now.date().isoformat():
        return ["GTA 6 Moments: YouTube dnes omezil nahrávání, klipy se nahrají automaticky."]
    return ["GTA 6 Moments: dnes nevyšly žádné klipy."]


def main():
    probs = []
    for name, (state, eps) in CHANNELS.items():
        probs += problems(name, state, eps)
    msg = "✅ Všechny kanály jsou v pořádku a běží." if not probs else "⚠️ Něco není v pořádku:\n" + "\n".join(probs) + "\nUž to opravuju, nemusíš nic dělat."
    print(msg)
    if "--dry" not in sys.argv:
        subprocess.run([sys.executable, str(ROOT / "engine/notify.py"), msg], cwd=ROOT)


if __name__ == "__main__":
    main()
