"""Gameplay b-roll for narrated GTA 6 episodes (channel gta6) – replaces fetch_images/fetch_videos there.

    CHANNEL=gta6 python engine/fetch_gameplay.py EP

Clips come from the action moments `engine/clipper.py scan` stores in state/broll.json (partner streams, used
with permission). Every clip: 8 s, 16:9 crop of the gameplay area (webcam corner, minimap and stream overlays cut
away), no audio, and checked frame by frame – a visible real face, nudity, or a dark/static screen = clip dropped.
Output uses the same layout as fetch_videos (vid/<seg>/NN.mp4 + NN.jpg, credits_videos.json) plus the preview
frames as photos (img/<seg>/NN.jpg, credits_images.json), so build.py / thumb.py need no changes.
"""
import json
import os
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import clipper  # noqa: E402
from common import STATE, ep_dir, jload, jsave  # noqa: E402

PER_SEG = int(os.environ.get("GAMEPLAY_PER_SEG", "6"))
BUDGET_END = time.time() + int(os.environ.get("FETCH_BUDGET", "2700"))
CROP = "crop=trunc(iw*0.74/2)*2:trunc(iw*0.74*9/16/2)*2:trunc(iw*0.19/2)*2:trunc(ih*0.12/2)*2"  # no webcam, HUD, game subtitles


def area(w, h):
    return int(w * 0.19), int(w * 0.93)


def one(m, out):
    raw = clipper.WORK / f"b_{m['id']}.mp4"
    clipper.WORK.mkdir(exist_ok=True)
    t0 = max(0, m["t"] - 5)
    clipper.ytdlp("-f", "1080p/720p/best", "--download-sections", f"*{t0:.0f}-{t0 + 9:.0f}", "-o", str(raw),
                  m["url"], timeout=600)
    try:
        hits, nude = clipper.faces(raw, area)
        if hits >= 2 or nude:
            return f"faces {hits} / nudity {nude}"
        dull = clipper.boring(raw, area)
        if dull:
            return dull
        out.parent.mkdir(parents=True, exist_ok=True)
        clipper.sh(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-t", "8", "-an", "-vf",
                    f"{CROP},scale=1920:1080:flags=lanczos,setsar=1,fps=30", "-c:v", "libx264", "-preset", "fast",
                    "-crf", "20", "-pix_fmt", "yuv420p", str(out)], timeout=300)
        clipper.sh(["ffmpeg", "-y", "-v", "error", "-ss", "4", "-i", str(out), "-frames:v", "1", "-q:v", "3",
                    str(out.with_suffix(".jpg"))])
        return None
    finally:
        raw.unlink(missing_ok=True)


def main():
    ep = ep_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    sc = json.loads((ep / "script.json").read_text(encoding="utf-8"))
    pool = jload(STATE / "broll.json", [])
    if not pool:
        sys.exit("no gameplay b-roll yet – run `engine/clipper.py scan` first")
    # least-used, most action first, a little shuffle so episodes don't all look the same
    random.seed(ep.name)
    pool.sort(key=lambda m: (m.get("uses", 0), -m["score"] + random.random() * 3))
    vids = jload(ep / "credits_videos.json", {})
    imgs = jload(ep / "credits_images.json", {})
    k = 0
    for seg in sc["segments"]:
        sid = seg["id"]
        have = [it for it in vids.get(sid, []) if (ep / it["file"]).exists()]
        n = len(have)
        while n < PER_SEG and k < len(pool) and time.time() < BUDGET_END:
            m = pool[k]; k += 1
            if m.get("bad"):
                continue
            f = ep / "vid" / sid / f"{n + 1:02d}.mp4"
            try:
                why = one(m, f)
            except Exception as e:
                why = f"error {e}"[:120]
            if why:
                print(f"  {sid}: skip {m['id']} ({why})", flush=True)
                if not why.startswith("error"):
                    m["bad"] = why
                continue
            m["uses"] = m.get("uses", 0) + 1
            it = dict(file=f.relative_to(ep).as_posix(), source="Gameplay footage used with permission",
                      license="permission")
            have.append(it)
            imgs.setdefault(sid, []).append(dict(file=f"img/{sid}/{n + 1:02d}.jpg", source=it["source"],
                                                 license="permission"))
            (ep / "img" / sid).mkdir(parents=True, exist_ok=True)
            f.with_suffix(".jpg").replace(ep / "img" / sid / f"{n + 1:02d}.jpg")
            # build.py wants the preview next to the clip as well
            clipper.sh(["ffmpeg", "-y", "-v", "error", "-ss", "4", "-i", str(f), "-frames:v", "1", "-q:v", "3",
                        str(f.with_suffix(".jpg"))])
            n += 1
        vids[sid] = have
        print(f"{sid}: {n} gameplay clips", flush=True)
        jsave(ep / "credits_videos.json", vids)
        jsave(ep / "credits_images.json", imgs)
    jsave(STATE / "broll.json", pool)
    if k >= len(pool) - 5:
        print("WARNING: gameplay pool almost used up – scan more streams")


if __name__ == "__main__":
    main()
