"""Scene art for the kids channel (channel kids) -- replaces fetch_images/fetch_videos there.

    CHANNEL=kids python engine/fetch_cartoon.py EP

Scenes come from a pre-rendered AI art library (channels/kids/branding/library/*.png + manifest.json),
built once by engine/kaggle_jobs/gen_library.py on Kaggle GPU, not regenerated per episode. Each segment's
script.json "art_tags" (written by the kids writer) are matched against the manifest's tags; the closest
few scenes are copied in as img/<seg>/NN.png + credits_images.json, same layout fetch_images.py uses, so
build.py needs no changes.
"""
import random
import sys
from pathlib import Path

from common import ROOT, ep_dir, jload, jsave

LIBRARY = ROOT / "channels" / "kids" / "branding" / "library"
PER_SEG = 2


def score(tags, entry_tags):
    tags, entry_tags = set(tags), set(entry_tags)
    return len(tags & entry_tags)


def main():
    ep = ep_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    import json
    sc = json.loads((ep / "script.json").read_text(encoding="utf-8"))
    manifest = jload(LIBRARY / "manifest.json", [])
    if not manifest:
        sys.exit("no cartoon art library yet -- run engine/kaggle_jobs/gen_library.py first")
    imgs = jload(ep / "credits_images.json", {})
    for seg in sc["segments"]:
        sid = seg["id"]
        tags = seg.get("art_tags", [])
        ranked = sorted(manifest, key=lambda e: score(tags, e["tags"]), reverse=True)
        best = max(score(tags, e["tags"]) for e in ranked[:1]) if ranked else 0
        pool = [e for e in ranked if score(tags, e["tags"]) == best] if best else ranked
        random.seed(f"{ep.name}-{sid}")
        picks = random.sample(pool, min(PER_SEG, len(pool))) if pool else []
        have = []
        (ep / "img" / sid).mkdir(parents=True, exist_ok=True)
        for n, entry in enumerate(picks, 1):
            src = LIBRARY / entry["file"]
            dst = ep / "img" / sid / f"{n:02d}{src.suffix}"
            dst.write_bytes(src.read_bytes())
            have.append(dict(file=dst.relative_to(ep).as_posix(), source="AI-generated artwork (Tiny Explorers)",
                             license="original"))
        imgs[sid] = have
        print(f"{sid}: {len(have)} scenes (tags {tags}, best match {best})", flush=True)
    jsave(ep / "credits_images.json", imgs)


if __name__ == "__main__":
    main()
