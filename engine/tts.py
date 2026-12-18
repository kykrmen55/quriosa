"""Narration with word timings for every segment + Short of an episode.

    python engine/tts.py [EP]

Voice: Kokoro-82M (Apache 2.0, commercial use OK), runs locally/in the cloud, free.
Writes episodes/<EP>/tts/<id>.mp3 and tts/timing.json {id: {dur, words:[{w,s,e}], hash}}.
Cached per text+voice+speed, so re-running only re-voices what changed.
"""
import hashlib, os, subprocess, sys

import numpy as np

from common import ep_dir, load_script, jload, jsave

VOICE = os.environ.get("KOKORO_VOICE", "af_heart")
SPEED = float(os.environ.get("KOKORO_SPEED", "0.86"))
_P = {}


def dur(p):
    return float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                          "-of", "csv=p=0", str(p)]).decode().strip())


def _drop_curated_transformers():
    """spaCy loads every installed entry point; spacy-curated-transformers imports a torch build whose
    torch.jit.script is broken on the runner -> Kokoro's English G2P crashes. We don't need it: remove it."""
    import importlib.metadata as md
    bad = []
    for p in ("spacy-curated-transformers", "curated-transformers"):
        try:
            md.distribution(p)
            bad.append(p)
        except md.PackageNotFoundError:
            pass
    if bad:
        subprocess.run([sys.executable, "-m", "pip", "uninstall", "-y", "-q", *bad], check=False)
        print("removed", bad, flush=True)


def kokoro(text, out_mp3, voice=VOICE, speed=SPEED):
    import soundfile as sf
    if "kokoro" not in sys.modules:
        _drop_curated_transformers()
    from kokoro import KPipeline
    lang = voice[0]
    if lang not in _P:
        _P[lang] = KPipeline(lang_code=lang, repo_id="hexgrad/Kokoro-82M")
    parts, words, off = [], [], 0.0
    for r in _P[lang](text, voice=voice, speed=speed, split_pattern=r"\n+"):
        a = r.audio.numpy()
        for tk in (r.tokens or []):
            if tk.start_ts is None or not any(c.isalnum() for c in tk.text):
                if words:
                    words[-1]["w"] += tk.text
                continue
            words.append({"w": tk.text, "s": off + tk.start_ts, "e": off + (tk.end_ts or tk.start_ts + 0.2)})
        parts.append(a)
        off += len(a) / 24000
    wav = out_mp3.with_suffix(".wav")
    sf.write(wav, np.concatenate(parts), 24000)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(wav), "-ar", "44100", "-b:a", "192k",
                    str(out_mp3)], check=True)
    wav.unlink()
    return words


def main():
    ep = ep_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    sc = load_script(ep)
    out = ep / "tts"
    out.mkdir(exist_ok=True)
    tf = out / "timing.json"
    meta = jload(tf, {})
    for item in sc["segments"] + sc["shorts"]:
        h = hashlib.md5(f"kokoro:{VOICE}:{SPEED}:{item['text']}".encode()).hexdigest()
        mp3 = out / f"{item['id']}.mp3"
        if meta.get(item["id"], {}).get("hash") == h and mp3.exists():
            continue
        words = kokoro(item["text"], mp3)
        meta[item["id"]] = {"dur": dur(mp3), "words": words, "hash": h}
        jsave(tf, meta)
        print(item["id"], round(meta[item["id"]]["dur"], 1), "s", len(words), "words", flush=True)
    total = sum(meta[s["id"]]["dur"] for s in sc["segments"])
    print(f"narration total {total:.0f} s ({total / 60:.1f} min)")


if __name__ == "__main__":
    main()
