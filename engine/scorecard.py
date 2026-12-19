"""Weekly channel scorecard – the numbers STRATEGY.md's rules are applied to. Offline: reads the channel's
state/stats_latest.json (refreshed by every production run), needs no API token.

    CHANNEL=gta6 python engine/scorecard.py          -> prints the scorecard, appends it to state/scorecard.json
    python engine/scorecard.py --all                 -> every channel (quriosa, buzzwise, gta6, kids)

Verdict (thresholds are explained in STRATEGY.md section 4):
  SCALE  – Shorts median >= 600 views and <= 25 % duds: long_per_day may go to 2 (if long-form also qualifies)
  HOLD   – Shorts median 150–599: keep volume, keep improving
  FIX    – Shorts median < 150: change the topic mix (double down on the top Shorts' subjects)
  PAUSE  – FIX three Mondays in a row: long_per_day -> 0
"""
import datetime
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CHANNELS = {"quriosa": ROOT / "state", "buzzwise": ROOT / "channels/buzzwise/state",
            "gta6": ROOT / "channels/gta6/state", "kids": ROOT / "channels/kids/state"}


def secs(d):
    m = re.match(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", d or "")
    return sum(int(x or 0) * k for x, k in zip(m.groups(), (3600, 60, 1))) if m else 0


def median(xs):
    xs = sorted(xs)
    return xs[len(xs) // 2] if xs else 0


def card(name, state):
    st = json.loads((state / "stats_latest.json").read_text(encoding="utf-8")) if (state / "stats_latest.json").exists() else {}
    cfg = json.loads((state / "channel.json").read_text(encoding="utf-8")) if (state / "channel.json").exists() else {}
    today = datetime.date.fromisoformat(st.get("date") or str(datetime.date.today()))
    vids = [v for v in st.get("videos", []) if v.get("title") and v.get("privacy") == "public" and v.get("published")]
    for v in vids:
        v["_age"] = (today - datetime.date.fromisoformat(v["published"][:10])).days
        v["_short"] = secs(v.get("duration")) <= 180
    shorts = [v for v in vids if v["_short"]]
    longs = [v for v in vids if not v["_short"]]
    sw = [v for v in shorts if 3 <= v["_age"] <= 10]
    lw = [v for v in longs if 3 <= v["_age"] <= 14]
    sv = [int(v.get("total_views") or 0) for v in sw]
    lv = [int(v.get("total_views") or 0) for v in lw]
    lp = [float(v["averageViewPercentage"]) for v in lw if v.get("averageViewPercentage")]
    subs = int(st.get("channel", {}).get("subscriberCount") or 0)
    shorts_views_90 = sum(int(v.get("total_views") or 0) for v in shorts if v["_age"] <= 90)
    long_hours = sum(float(v.get("estimatedMinutesWatched") or 0) for v in longs) / 60
    top = sorted(shorts, key=lambda v: -int(v.get("total_views") or 0))[:5]
    c = dict(date=str(today), channel=name, subs=subs, long_per_day=cfg.get("long_per_day", 1),
             shorts_n=len(sw), shorts_median=median(sv),
             shorts_duds_pct=round(100 * sum(x < 50 for x in sv) / len(sv)) if sv else None,
             long_n=len(lw), long_median=median(lv), long_avg_view_pct=round(sum(lp) / len(lp), 1) if lp else None,
             subs_per_1k_shorts_views=round(1000 * subs / max(1, sum(int(v.get("total_views") or 0) for v in shorts)), 2),
             shorts_views_90d_approx=shorts_views_90, long_watch_hours_window_approx=round(long_hours, 1),
             top_shorts=[f'{v.get("total_views")}v {v["title"][:60]}' for v in top])
    # one entry per ISO week: re-running it mid-week replaces that week's entry, so the PAUSE streak counts weeks
    y, w, _ = today.isocalendar()
    c["week"] = f"{y}-W{w:02d}"
    hist = json.loads((state / "scorecard.json").read_text(encoding="utf-8")) if (state / "scorecard.json").exists() else []
    prev = [h for h in hist if h.get("week") != c["week"]]
    if c["shorts_n"] < 5:
        c["verdict"] = "TOO_EARLY"
    elif c["shorts_median"] >= 600 and (c["shorts_duds_pct"] or 0) <= 25:
        c["verdict"] = "SCALE"
    elif c["shorts_median"] >= 150:
        c["verdict"] = "HOLD"
    else:
        streak = 1
        for h in reversed(prev):
            if h.get("verdict") not in ("FIX", "PAUSE"):
                break
            streak += 1
        c["verdict"] = "PAUSE" if streak >= 3 else "FIX"
    c["long_form_ok"] = bool(c["long_n"] >= 5 and c["long_median"] >= 50 and (c["long_avg_view_pct"] or 0) >= 30)
    c["long_form_fix"] = bool(c["long_n"] >= 5 and (c["long_avg_view_pct"] or 0) < 25)
    hist = prev + [c]
    (state / "scorecard.json").write_text(json.dumps(hist[-26:], indent=1, ensure_ascii=False), encoding="utf-8")
    return c


if __name__ == "__main__":
    names = list(CHANNELS) if "--all" in sys.argv else [os.environ.get("CHANNEL", "quriosa")]
    for n in names:
        print(json.dumps(card(n, CHANNELS[n]), indent=1, ensure_ascii=False))
