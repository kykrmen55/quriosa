"""Shared paths + episode loading for the Quriosa engine.

Every episode lives in episodes/<id>/ and is fully described by episodes/<id>/script.json.
Generated files (tts/, img/, out/, tmp/) are created inside that folder and are git-ignored.
"""
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ENGINE = ROOT / "engine"
ASSETS = ROOT / "assets"
EPISODES = ROOT / "episodes"
STATE = ROOT / "state"


def ep_dir(arg=None):
    """Episode folder from argument, $EP or the newest episode."""
    name = arg or os.environ.get("EP")
    if name:
        p = Path(name)
        return p if p.is_absolute() else (EPISODES / name)
    eps = sorted(d for d in EPISODES.iterdir() if (d / "script.json").exists())
    if not eps:
        sys.exit("no episode found")
    return eps[-1]


def load_script(ep):
    s = json.loads((ep / "script.json").read_text(encoding="utf-8"))
    # defaults so a minimal script.json works
    s.setdefault("hud", None)              # e.g. {"label": "DEPTH", "unit": "m", "max": 10935}
    s.setdefault("grade", "neutral")       # neutral | depth | space | warm
    s.setdefault("outro_text", "")
    s.setdefault("shorts", [])
    for seg in s["segments"]:
        seg.setdefault("label", "")
        seg.setdefault("sub", "")
        seg.setdefault("d0", 0)
        seg.setdefault("d1", seg.get("d0", 0))
        seg.setdefault("sfx", [])
        seg.setdefault("pauses", [])
        seg.setdefault("queries", [])
        seg.setdefault("bad", [])
    return s


def jload(p, default):
    p = Path(p)
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


def jsave(p, obj):
    Path(p).write_text(json.dumps(obj, indent=1, ensure_ascii=False), encoding="utf-8")
