"""Kaggle GPU job: write the "Plot Twist Stories" channel's daily stories with a free, open LLM
(Qwen2.5-7B-Instruct, Apache-2.0) -- never this Claude conversation, per the owner's "mimo Claude"
requirement.

Reads the live writer rules straight from GitHub (channels/kids/WRITER.md + the script.json schema in
RUNBOOK.md) so there is one source of truth instead of a duplicated prompt. Reads inputs/history.json
(recent titles/topics, uploaded by kaggle_run.py) to avoid repeats. Writes stories/story_NN.json (one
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
# models mimic the length/style of the example text, not just a word-count instruction, so replace the
# generic one-word placeholder with a full example paragraph at the length/genre this show actually needs
# (a hook-driven dramatic story with real quoted dialogue, not the quriosa/buzzwise fact-quiz tone).
_EXAMPLE_TEXT = (
    "Maya had read the text three times before she understood it. \"I'm not coming back,\" it said. "
    "No explanation, no warning - just four words from the man she'd been married to for six years. She "
    "sat at the kitchen table for a long time before she noticed the second message underneath it, sent "
    "two minutes later from a number she didn't recognize. \"Check the storage unit before you do "
    "anything else,\" it read. \"You deserve to know.\" Her hands were shaking as she grabbed her keys."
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
    segs = sc.get("segments", [])
    words = sum(len(s.get("text", "").split()) for s in segs)
    if len(segs) < 4 or words < 350:
        raise ValueError(f"episode too thin: {len(segs)} segments, {words} words narration (need >=4 segs, >=350 words)")
    shorts = [s for s in sc.get("shorts", []) if len(s.get("text", "").split()) >= 25]
    if len(shorts) < 2:
        raise ValueError(f"need >=2 shorts of 25+ words each, got {[len(s.get('text', '').split()) for s in sc.get('shorts', [])]}")
    sc["shorts"] = shorts[:3]
    return sc


SYSTEM = (
    "You are the writer for a viral YouTube story-time channel (hooky dramatic stories with a twist, "
    "general audience). Follow these rules exactly:\n\n"
    + RULES
    + "\n\nOutput ONLY one JSON object matching this schema (no commentary, no markdown fences):\n"
    + SCHEMA
)

os.makedirs("stories", exist_ok=True)
n = 0
for i in range(N_EPISODES):
    # rebuilt every loop so stories written earlier in this same run count as "already used" too -
    # otherwise a cold-start (empty history) run can pick the same premise for every story at once
    used = ", ".join(history.get("used", [])[-20:]) or "(none yet)"
    user = (f"Write one full story now (segments + its own shorts cut from them, per the schema). This "
            f"must be a full story with a real hook, rising complications and a genuine twist - at least "
            f"5 segments. IMPORTANT: each segment's \"text\" must be a full paragraph of 70-110 words - "
            f"describe the scene, what people say to each other (real quoted dialogue), and what they "
            f"feel. Do not write a single short sentence per segment; that makes an unusably thin story. "
            f"Also write exactly 3 \"shorts\" (sh1, sh2, sh3): each a standalone 30-50 word mini-story with "
            f"its own hook in the first sentence and its own twist in the last one - never a one-line summary. "
            f"Already-used titles/topics, do not repeat: {used}. Pick a different theme, situation and "
            f"twist from the recent ones.")
    for attempt in range(3):
        raw = ""
        try:
            raw = ask(SYSTEM, user)
            sc = extract_json(raw)
            sc["category"] = "story"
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
