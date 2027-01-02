"""Turns the raw stories written by engine/kaggle_jobs/write_stories.py (on Kaggle) into numbered
episode folders the normal engine picks up, same as every other channel.

    CHANNEL=kids python engine/kids_import.py STORIES_DIR

Assigns the next free NNN id by looking at channels/kids/episodes, slugifies the title, and writes
episodes/<NNN-slug>/script.json with "status": "ready". Skips a story whose title is already used
(cheap safety net on top of write_stories.py's own history check).
"""
import json
import re
import sys
from pathlib import Path

from common import EPISODES, jload


def slugify(title):
    s = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")
    return s[:40] or "episode"


SFX_OK = {p.stem for p in (Path(__file__).resolve().parent.parent / "assets" / "sfx").glob("*.wav")}


def sanitize(sc):
    """The small writer model copies the shared schema's example fields verbatim or fills them with nonsense
    (a DISTANCE hud over a drama story, fake next_videos, an English-only 'cs' loc, template pauses on the
    literal word "word"). Drop or repair everything the engine would otherwise render as-is."""
    for k in ("hud", "grade", "next_videos", "loc", "sources", "affiliate", "rewrite_reasons"):
        sc.pop(k, None)
    bad = r"\\ufffd"                       # U+FFFD as it appears in ASCII-escaped JSON
    j = json.dumps(sc, ensure_ascii=True)
    j = re.sub(r"(?<=[A-Za-z])" + bad + r"(?=(?:s|t|re|ll|ve|d|m)\b)", "'", j)   # What's, she'll
    j = re.sub(r"(?<=[A-Za-z])" + bad + r"(?=[A-Za-z])", " - ", j)               # identity-a (a dash)
    sc = json.loads(j.replace(bad.replace("\\\\", "\\"), "'"))                    # quote marks
    pub = sc.setdefault("publish", {})
    pub.pop("affiliate", None)
    if not pub.get("playlist") or pub["playlist"] in ("Space & Universe",):
        pub["playlist"] = "Plot Twist Stories"
    (sc.get("thumbnail") or {}).pop("image", None)
    th = sc.setdefault("thumbnail", {})
    hl = str(th.get("headline", "")).strip()
    # the model often puts the story's moral here ("Trust is the foundation of ...") - a thumbnail needs a 2-5 word hook
    if not hl or len(hl.split()) > 5 or hl.endswith("."):
        words = re.sub(r"[^\w' -]", "", sc.get("title", "")).split()
        words = words[:5]
        while len(words) > 2 and words[-1].lower() in ("that", "the", "a", "an", "of", "to", "and", "who", "with", "in"):
            words.pop()                         # never end a headline on a dangling word
        th["headline"] = " ".join(words)
    th["badge"] = th.get("badge") if len(str(th.get("badge", "")).split()) <= 2 else "PLOT TWIST"
    segs = sc.get("segments", [])
    ids = [s["id"] for s in segs]
    for s in segs:
        for k in ("label", "sub", "d0", "d1", "art_tags"):
            s.pop(k, None)
        if s.get("chapter") in (None, "", "Chapter name"):
            s.pop("chapter", None)
        words = {w.strip(".,!?;:\"'").lower() for w in s.get("text", "").split()}
        s["pauses"] = [p for p in s.get("pauses", []) if str(p[0]).lower() in words and p[0] != "word"]
        s["sfx"] = [x for x in s.get("sfx", []) if x and x[0] in SFX_OK]
        if s.get("pause_fx") not in SFX_OK:
            s.pop("pause_fx", None)
    for sh in sc.get("shorts", []):
        sh.pop("art_tags", None)
        src = [x for x in sh.get("source_segs", []) if x in ids] or ids[:2]
        sh["source_segs"] = src
        sh["picks"] = [p for p in sh.get("picks", []) if p and p[0] in ids]
        words = {w.strip(".,!?;:\"'").lower() for w in sh.get("text", "").split()}
        sh["hits"] = [h for h in sh.get("hits", []) if h and str(h[0]).lower() in words and h[1] in SFX_OK]
    return sc


STORY_FORMATS = ["story", "mystery", "what-if", "countdown", "myth-vs-fact", "journey"]


def pick_format(prev):
    """The small writer model copies the example format ("journey") every time, which the variety gate then
    rejects (same format 3x in a row). Choose the first story-friendly format not used in the last 2 episodes."""
    last = prev[-2:]
    for f in STORY_FORMATS:
        if f not in last:
            return f
    return STORY_FORMATS[0]


def recent_formats():
    out = []
    for d in sorted(EPISODES.glob("[0-9][0-9][0-9]-*")):
        f = jload(d / "script.json", {}).get("format")
        if f:
            out.append(f)
    return out


def next_id():
    nums = [int(p.name[:3]) for p in EPISODES.glob("[0-9][0-9][0-9]-*") if p.name[:3].isdigit()]
    return (max(nums) + 1) if nums else 1


def main():
    src = Path(sys.argv[1])
    used_titles = set()
    for d in EPISODES.glob("*"):
        sc = jload(d / "script.json", {})
        if sc.get("title"):
            used_titles.add(sc["title"])
    n = next_id()
    for f in sorted(src.rglob("story_*.json")):
        sc = sanitize(json.loads(f.read_text(encoding="utf-8")))
        title = sc.get("title", f.stem)
        if title in used_titles:
            print(f"skip {f.name}: title already used ({title})")
            continue
        sc["id"] = f"{n:03d}-{slugify(title)}"
        if len(sc.get("segments", [])) > 2:
            fmts = recent_formats()
            sc["format"] = pick_format(fmts)
        sc["status"] = "ready"
        ep = EPISODES / sc["id"]
        ep.mkdir(parents=True, exist_ok=True)
        (ep / "script.json").write_text(json.dumps(sc, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"imported {sc['id']} ({'long' if len(sc.get('segments', [])) > 2 else 'short'})")
        used_titles.add(title)
        n += 1


if __name__ == "__main__":
    main()
