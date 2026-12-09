"""Automatic picture QA (no human, no paid AI): CLIP checks that every image / footage clip shows what the
segment talks about. Off-topic ones go into the segment's "bad" / "bad_v" list, so the renderer skips them.

    python engine/qa_media.py [EP]

For each picture CLIP compares the segment's own search queries with generic "junk" descriptions
(text page, map, logo, chart, people at a meeting, blurry photo, museum label...). A picture is rejected when a
junk description wins or the match with the topic is weak. Footage is checked on its preview frame.
Model: openai/clip-vit-base-patch32 (MIT licence, ~600 MB, cached by the workflow).
"""
import sys

import torch
from PIL import Image
from transformers import CLIPModel, CLIPProcessor

from common import ep_dir, load_script, jload, jsave

MODEL = "openai/clip-vit-base-patch32"
JUNK = ["a page of printed text", "a museum label or sign with text", "a map", "a chart or diagram",
        "a logo or icon", "people sitting at a meeting or conference", "a person giving a presentation",
        "a blurry dark photo", "a screenshot of a computer screen", "a building exterior or office",
        "a portrait photo of a person", "a postage stamp or coin", "a photo of a man posing",
        "a photo of a woman posing", "a group of people standing", "a satellite image of land",
        "an old political cartoon", "a specimen in a jar in a museum"]
MIN_SCORE = 0.24      # raw cosine similarity with the best topic text
MARGIN = 0.02         # the topic must beat the best junk description by this much
PEOPLE_OK = ("astronaut", "diver", "explorer", "scientist", "people", "person", "crew", "man ", "woman",
             "pilot", "worker", "soldier", "king", "queen", "pharaoh", "athlete", "human", "child", "portrait")
PEOPLE = ["a photo where people or a person are the main subject", "a photo of an animal, object, nature or place with no people"]


def emb(x):
    """transformers 4 returns a tensor, transformers 5 an output object (projected embeds in pooler_output)."""
    if not torch.is_tensor(x):
        x = x.pooler_output
    return x / x.norm(dim=-1, keepdim=True)


def main():
    ep = ep_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    sc = load_script(ep)
    model = CLIPModel.from_pretrained(MODEL).eval()
    proc = CLIPProcessor.from_pretrained(MODEL)
    creds = {"bad": jload(ep / "credits_images.json", {}), "bad_v": jload(ep / "credits_videos.json", {})}
    changed = 0
    for seg in sc["segments"]:
        topics = [f"a photo of {q}" for q in (seg.get("queries", []) + seg.get("vqueries", []))[:8]] or ["a photo"]
        # topic words that are allowed even if they look like "junk" (e.g. a segment about maps or a portrait)
        junk = [j for j in JUNK if not any(w in " ".join(topics).lower() for w in j.split()[1:3])]
        texts = topics + junk
        people_ok = any(w in (" ".join(topics) + " " + seg.get("text", "")[:0]).lower() for w in PEOPLE_OK)
        with torch.no_grad():
            t = emb(model.get_text_features(**proc(text=texts, return_tensors="pt", padding=True)))
            tp = emb(model.get_text_features(**proc(text=PEOPLE, return_tensors="pt", padding=True)))
        for key, lst in creds.items():
            items = lst.get(seg["id"], [])
            bad = set(seg.get(key, []))
            for i, it in enumerate(items):
                f = ep / it["file"]
                if key == "bad_v":
                    f = f.with_suffix(".jpg")
                if not f.exists():
                    continue
                try:
                    im = Image.open(f).convert("RGB")
                except Exception:
                    bad.add(i); continue
                with torch.no_grad():
                    v = emb(model.get_image_features(**proc(images=im, return_tensors="pt")))
                sims = (v @ t.T)[0]
                best_topic = float(sims[:len(topics)].max())
                best_junk = float(sims[len(topics):].max()) if junk else -1
                ok = best_topic >= MIN_SCORE and best_topic - best_junk >= MARGIN
                if ok and not people_ok:
                    pp = float(((v @ tp.T)[0] * 100).softmax(-1)[0])
                    if pp > 0.6:
                        ok = False
                it["clip_score"] = round(best_topic, 3)
                if not ok:
                    bad.add(i)
                print(seg["id"], key, i, "OK " if ok else "BAD", round(best_topic, 3), round(best_junk, 3), it.get("title", "")[:50])
            # never leave a segment empty: keep the 2 best if everything failed
            if items and len(bad) >= len(items):
                ranked = sorted(range(len(items)), key=lambda i: -items[i].get("clip_score", 0))
                bad -= set(ranked[:2])
            if sorted(bad) != sorted(seg.get(key, [])):
                seg[key] = sorted(bad); changed += 1
    jsave(ep / "credits_images.json", creds["bad"])
    jsave(ep / "credits_videos.json", creds["bad_v"]) if creds["bad_v"] else None
    raw = jload(ep / "script.json", {})
    for s_raw, s in zip(raw["segments"], sc["segments"]):
        for k in ("bad", "bad_v"):
            if k in s:
                s_raw[k] = s[k]
    jsave(ep / "script.json", raw)
    print("segments updated:", changed)


if __name__ == "__main__":
    main()
