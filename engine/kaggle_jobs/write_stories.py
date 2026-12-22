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
    "Maya had read the text three times before she understood it. 'I am not coming back,' it said. "
    "No explanation, no warning - just five words from the man she had been married to for six years. She "
    "sat at the kitchen table for a long time before she noticed the second message underneath it, sent "
    "two minutes later from a number she did not recognize. 'Check the storage unit before you do "
    "anything else,' it read. 'You deserve to know.' Her hands were shaking as she grabbed her keys."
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


def parse_json(text, opener="{", closer="}"):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M)
    start, end = text.find(opener), text.rfind(closer)
    if start < 0 or end < 0:
        raise ValueError("no JSON found")
    return json.loads(text[start:end + 1])


def expand_thin(sc):
    """A 7B model often writes ~60-word paragraphs. Instead of discarding the whole story (which left the
    queue empty three days running), rewrite each short paragraph longer, keeping the plot and facts."""
    segs = sc.get("segments", [])
    for i, s in enumerate(segs):
        t = str(s.get("text", ""))
        if len(t.split()) >= 72:
            continue
        for _ in range(3):
            try:
                out = ask("You are a fiction editor. Output ONLY the rewritten paragraph as plain text, no commentary, "
                          "no quotes around it, no JSON. Use single quotes for dialogue.",
                          f"Rewrite this paragraph of a dramatic story to 80-100 words. Keep exactly the same events "
                          f"and the same twist, but add vivid detail, what the people feel, and at least one line of "
                          f"spoken dialogue in single quotes. Do not add new plot.\n\nParagraph ({len(t.split())} "
                          f"words): {t}", max_new=400).strip()
                out = re.sub(r"^```\w*|```$", "", out, flags=re.M).strip().strip('"')
                if 72 <= len(out.split()) <= 140:
                    s["text"] = out
                    break
            except Exception as e:
                print(f"  expand segment {i} failed: {e!r}", flush=True)
    return sc


def extract_json(text):
    sc = expand_thin(parse_json(text))
    segs = sc.get("segments", [])
    words = sum(len(s.get("text", "").split()) for s in segs)
    if len(segs) < 4 or words < 350:
        raise ValueError(f"episode too thin: {len(segs)} segments, {words} words narration (need >=4 segs, >=350 words)")
    return sc


SHORTS_SYSTEM = ("You write narration for YouTube Shorts on a story channel. Plain text only, no JSON, no "
                 "markdown, no labels other than the two asked for.")
SHORT_EX = ("TITLE: He Waved Every Morning For 11 Years\n"
            "STORY: Her neighbor waved at her every single morning for eleven years. She never learned his name, and "
            "he never once crossed the street to talk. The day he moved away, he left a small envelope on her porch. "
            "Inside was an old photo of a baby girl asleep in his arms. On the back, in her mother's handwriting: "
            "'Thank you for watching over her.'")
ANGLES = ["the same premise told from a different character's point of view",
          "a smaller, everyday version of the same kind of secret",
          "what happened right before the story started"]


def write_short(story, angle):
    """A 7B model ignores word counts but follows sentence counts, so ask for exactly 5 sentences as plain text."""
    user = (f"Story premise:\n{story}\n\nWrite ONE new YouTube Short narration inspired by it: {angle}. Rules: exactly "
            f"5 sentences, each 8-14 words. Sentence 1 is a hook, sentences 2-4 build tension with concrete details, "
            f"sentence 5 is a surprising twist. New names are fine. Reply in exactly this format:\n{SHORT_EX}")
    for attempt in range(5):
        raw = ask(SHORTS_SYSTEM, user, max_new=400).replace("*", "")
        t = re.search(r"TITLE:\s*(.+)", raw)
        m = re.search(r"STORY:\s*(.+)", raw, flags=re.S)
        text = re.sub(r"\s+", " ", m.group(1)).strip().replace('"', "'") if m else ""
        words = len(text.split())
        ex = set(SHORT_EX.lower().split())
        copied = words and sum(w in ex for w in text.lower().split()) / words > 0.6   # just echoed the example
        if t and 30 <= words <= 75 and not copied:
            return {"title": t.group(1).strip().strip('"*')[:80], "text": text}
        print(f"  short attempt {attempt + 1}: {words} words{' (copied example)' if copied else ''}", flush=True)
    return None


def write_shorts(sc):
    story = " ".join(s.get("text", "") for s in sc.get("segments", []))[:2000]
    ids = [s["id"] for s in sc.get("segments", [])]
    good = [x for x in (write_short(story, a) for a in ANGLES) if x]
    if len(good) < 2:
        raise ValueError("could not get 2+ Shorts of 30+ words")
    for k, x in enumerate(good, 1):
        x["id"] = f"sh{k}"
        x["source_segs"] = ids[(k - 1) * 2:(k - 1) * 2 + 2] or ids[:2]
    return good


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
            f"Inside JSON strings write all dialogue with single quotes ('like this'), never double quotes - "
            f"double quotes break the JSON. Leave \"shorts\" as an empty list; they are written separately. "
            f"Already-used titles/topics, do not repeat: {used}. Pick a different theme, situation and "
            f"twist from the recent ones.")
    for attempt in range(5):
        raw = ""
        try:
            raw = ask(SYSTEM, user)
            sc = extract_json(raw)
            for _ in range(2):              # a good episode is kept; only its Shorts are retried
                try:
                    sc["shorts"] = write_shorts(sc)
                    break
                except ValueError as e:
                    print(f"  {e} - retrying Shorts only", flush=True)
            else:
                raise ValueError("Shorts failed twice for a good episode")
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
