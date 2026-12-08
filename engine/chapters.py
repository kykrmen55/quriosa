"""Print YouTube chapter lines from the real timeline (needs tts done).

    python engine/chapters.py EP
Uses each segment's "chapter" text if present, else its label, else skips it. First line is always 00:00.
"""
import sys

import build
from common import ep_dir


def main():
    ep = ep_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    build.load_ep(str(ep))
    tl, _ = build.build_timeline(build.EP.sc["segments"])
    out = []
    for i, x in enumerate(tl):
        s = x["seg"]
        name = s.get("chapter") or (s["label"].title() if s["label"] else "")
        if i == 0:
            name = name or s.get("chapter") or "The beginning"
        if not name or s.get("subscribe"):
            continue
        t = 0 if i == 0 else int(x["start"] + 0.5)
        out.append(f"{t // 60:02d}:{t % 60:02d} {name}")
    print("\n".join(out))


if __name__ == "__main__":
    main()
