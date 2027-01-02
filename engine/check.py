"""Automatic quality gate before upload.

    python engine/check.py EP     -> prints PASS/FAIL per item, exit code 1 on any FAIL
"""
import re, subprocess, sys

from common import CONFIG, ep_dir, load_script

# STRATEGY.md §3: long videos are >= 8:00 (mid-roll ready), the length coming from substance, not filler
MIN_SEC = CONFIG.get("min_main_sec", 480)
MIN_WORDS = CONFIG.get("min_words", 1300)


def probe(p):
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height",
                                   "-of", "default=nw=1", str(p)]).decode()
    v = dict(re.findall(r"(\w+)=([\d.]+)", out))
    return float(v.get("duration", 0)), int(v.get("width", 0)), int(v.get("height", 0))


def loudness(p):
    out = subprocess.run(["ffmpeg", "-i", str(p), "-af", "ebur128", "-f", "null", "-"], capture_output=True,
                         text=True).stderr
    m = re.findall(r"I:\s+(-?[\d.]+) LUFS", out)
    return float(m[-1]) if m else None


def black_ratio(p, dur):
    out = subprocess.run(["ffmpeg", "-i", str(p), "-vf", "blackdetect=d=1.5:pix_th=0.08", "-an", "-f", "null", "-"],
                         capture_output=True, text=True).stderr
    tot = sum(float(x) for x in re.findall(r"black_duration:([\d.]+)", out))
    return tot / max(1, dur)


def main():
    ep = ep_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    sc = load_script(ep)
    ok = True

    def res(name, cond, info=""):
        nonlocal ok
        ok &= bool(cond)
        print(("PASS " if cond else "FAIL ") + name, info)

    main_mp4 = ep / "out" / "main.mp4"
    res("main.mp4 exists", main_mp4.exists())
    if main_mp4.exists():
        d, w, h = probe(main_mp4)
        res(f"main duration >= {MIN_SEC // 60}:{MIN_SEC % 60:02d}", d >= MIN_SEC, f"{d / 60:.2f} min")
        res("main is 1920x1080", (w, h) == (1920, 1080), f"{w}x{h}")
        L = loudness(main_mp4)
        res("main loudness -16..-12 LUFS", L is not None and -16 <= L <= -12, f"{L} LUFS")
        res("main not black", black_ratio(main_mp4, d) < 0.05)
    for s in sc["shorts"]:
        p = ep / "out" / f"short_{s['id']}.mp4"
        res(f"{p.name} exists", p.exists())
        if p.exists():
            d, w, h = probe(p)
            res(f"{p.name} 15-59 s vertical", 15 <= d <= 59 and (w, h) == (1080, 1920), f"{d:.1f}s {w}x{h}")
            res(f"{p.name} not black", black_ratio(p, d) < 0.05)
    res("thumbnail.png exists", (ep / "thumbnail.png").exists())
    words = sum(len(x["text"].split()) for x in sc["segments"])
    res(f"narration >= {MIN_WORDS} words", words >= MIN_WORDS, f"{words} words")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
