"""Kaggle GPU job: write the kids channel's daily stories with a free, open LLM (Qwen2.5-7B-Instruct,
Apache-2.0) -- never this Claude conversation, per the owner's "mimo Claude" requirement.

Reads the live writer rules straight from GitHub (channels/kids/WRITER.md + the script.json schema in
RUNBOOK.md) so there is one source of truth instead of a duplicated prompt. Reads inputs/history.json
(recent titles/worlds, uploaded by kaggle_run.py) to avoid repeats. Writes stories/story_NN.json (one
per story, long + short) to /kaggle/working, downloaded by kaggle_run.py's caller.
"""
import json
import os
import re
import subprocess
import sys
import urllib.request

sh = lambda cmd: subprocess.run(cmd, shell=True, check=True)
sh(f"{sys.executable} -m pip install -q transformers accelerate bitsandbytes")

import torch
from transformers import AutoModelForCausalLM, AutoTokenizer, BitsAndBytesConfig

RAW = "https://raw.githubusercontent.com/kykrmen55/quriosa/main/"
RULES = urllib.request.urlopen(RAW + "channels/kids/WRITER.md").read().decode("utf-8")
m = re.search(r"## script\.json schema\n```json\n(.*?)\n```", urllib.request.urlopen(RAW + "RUNBOOK.md")
              .read().decode("utf-8"), re.S)
SCHEMA = m.group(1) if m else ""
# The pasted schema is the general one shared with this engine's other (non-kids) channels - models
# reliably copy its exact field set and drop any field only described in prose on top of it, so splice
# this show's required art_tags directly into the segment/short templates instead of just asking for it.
SCHEMA = SCHEMA.replace('"id": "s01",', '"id": "s01", "art_tags": ["alex", "forest", "happy"],', 1)
SCHEMA = SCHEMA.replace('"id": "sh1",', '"id": "sh1", "art_tags": ["lily", "castle", "curious"],', 1)
# models mimic the length/style of the example text, not just a word-count instruction, so replace the
# generic one-word placeholder with a full example paragraph at the length this show actually needs.
_EXAMPLE_TEXT = (
    "Alex hops out of bed and spots something glowing through the window - the old treehouse at the edge "
    "of the magical forest is covered in sparkly blue light! \"Lily, come look at this!\" Alex shouts, "
    "already pulling on a red hoodie. Buddy the corgi barks and spins in excited circles by the door, his "
    "tail wagging so fast it's almost a blur. Robo beeps softly from the windowsill, scanning the strange "
    "glow with his round cyan eyes. \"Unusual light signature detected,\" Robo says. \"Probability of "
    "adventure: very high.\" The four friends look at each other and grin - there's only one thing to do."
)
SCHEMA = SCHEMA.replace('"text": "…", "queries"', f'"text": {json.dumps(_EXAMPLE_TEXT)}, "queries"', 1)

history = json.load(open("inputs/history.json")) if os.path.exists("inputs/history.json") else {"used": []}
# every story is a full episode (segments + its own shorts cut from them, per the shared schema) -
# no separate "shorts-only" concept, so the normal engine needs no special-casing for this channel.
N_EPISODES = int(os.environ.get("N_EPISODES", "2"))

MODEL = "Qwen/Qwen2.5-7B-Instruct"
tok = AutoTokenizer.from_pretrained(MODEL)
# bf16 weights alone (~14GB) leave no headroom for generation on a 16GB T4 and OOM immediately;
# 4-bit quantization gets the 7B model down to ~5GB.
quant = BitsAndBytesConfig(load_in_4bit=True, bnb_4bit_compute_dtype=torch.bfloat16,
                           bnb_4bit_quant_type="nf4", bnb_4bit_use_double_quant=True)
model = AutoModelForCausalLM.from_pretrained(MODEL, quantization_config=quant, device_map="cuda")


def ask(system, user, max_new=4500):
    msgs = [{"role": "system", "content": system}, {"role": "user", "content": user}]
    ids = tok.apply_chat_template(msgs, add_generation_prompt=True, return_tensors="pt")
    ids = ids.input_ids if hasattr(ids, "input_ids") else ids  # some transformers versions return a BatchEncoding
    ids = ids.to("cuda")
    out = model.generate(ids, max_new_tokens=max_new, temperature=0.9, top_p=0.95, do_sample=True,
                         pad_token_id=tok.eos_token_id)
    return tok.decode(out[0, ids.shape[1]:], skip_special_tokens=True)


def extract_json(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end < 0:
        raise ValueError("no JSON object found")
    sc = json.loads(text[start:end + 1])
    missing = [o["id"] for o in sc.get("segments", []) + sc.get("shorts", []) if not o.get("art_tags")]
    if missing:
        raise ValueError(f"missing art_tags on: {missing}")
    segs = sc.get("segments", [])
    words = sum(len(s.get("text", "").split()) for s in segs)
    if len(segs) < 4 or words < 350:
        raise ValueError(f"episode too thin: {len(segs)} segments, {words} words narration (need >=4 segs, >=350 words)")
    return sc


SYSTEM = (
    "You are the writer for a real children's YouTube cartoon show. Follow these rules exactly:\n\n"
    + RULES
    + "\n\nOutput ONLY one JSON object matching this schema (no commentary, no markdown fences):\n"
    + SCHEMA
    + "\n\nIMPORTANT: that schema is the general one for this engine's other channels. For THIS show you "
      "must additionally add an \"art_tags\" field (a list of 2-4 lowercase strings, as described in the "
      "rules above) to every single object in \"segments\" and every single object in \"shorts\" - do not "
      "skip this on any of them."
)

os.makedirs("stories", exist_ok=True)
n = 0
for i in range(N_EPISODES):
    # rebuilt every loop so episodes written earlier in this same run count as "already used" too -
    # otherwise a cold-start (empty history) run can pick the same world/topic for every episode at once
    used = ", ".join(history.get("used", [])[-20:]) or "(none yet)"
    user = (f"Write one full Tiny Explorers episode now (segments + its own shorts cut from them, per the "
            f"schema). This must be a full Long episode with a real setup, middle and resolution - at "
            f"least 5 segments. IMPORTANT: each segment's \"text\" must be a full paragraph of 80-120 "
            f"words - describe the scene, the action, what the characters say and feel. Do not write a "
            f"single short sentence per segment; that makes an unusably thin episode. "
            f"Already-used titles/topics/worlds, do not repeat: {used}. Pick a world and "
            f"lead character pair different from the recent ones if possible.")
    for attempt in range(3):
        raw = ""
        try:
            raw = ask(SYSTEM, user)
            sc = extract_json(raw)
            sc["category"] = "kids"
            sc["id"] = f"story-{n:02d}"
            json.dump(sc, open(f"stories/story_{n:02d}.json", "w"), ensure_ascii=False, indent=1)
            history.setdefault("used", []).append(f"{sc.get('title', sc['id'])} ({sc.get('topic', '')})")
            print("wrote", sc["id"], "-", sc.get("title"), flush=True)
            n += 1
            break
        except Exception as e:
            import traceback
            print(f"  attempt {attempt + 1} failed: {e!r}", flush=True)
            traceback.print_exc()
            print("  raw output was:", raw[:800], flush=True)
    else:
        print("  gave up on one episode", flush=True)

json.dump(history, open("stories/history.json", "w"), ensure_ascii=False, indent=1)
print(n, "stories written", flush=True)
