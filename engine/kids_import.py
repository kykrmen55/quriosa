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
        sc = json.loads(f.read_text(encoding="utf-8"))
        title = sc.get("title", f.stem)
        if title in used_titles:
            print(f"skip {f.name}: title already used ({title})")
            continue
        sc["id"] = f"{n:03d}-{slugify(title)}"
        sc["status"] = "ready"
        ep = EPISODES / sc["id"]
        ep.mkdir(parents=True, exist_ok=True)
        (ep / "script.json").write_text(json.dumps(sc, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"imported {sc['id']} ({'long' if len(sc.get('segments', [])) > 2 else 'short'})")
        used_titles.add(title)
        n += 1


if __name__ == "__main__":
    main()
