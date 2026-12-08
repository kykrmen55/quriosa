"""Contact sheets for visual QA.

    python engine/contact.py EP            -> episodes/EP/qa/<seg>.jpg (numbered thumbnails per segment)
    python engine/contact.py EP --video    -> episodes/EP/qa/frames_main.jpg + frames_<short>.jpg
"""
import subprocess, sys

from PIL import Image, ImageDraw, ImageFont

from common import ASSETS, ep_dir, jload, load_script


def sheet(files, out, cols=5, tw=320, th=200):
    rows = (len(files) + cols - 1) // cols or 1
    im = Image.new("RGB", (cols * tw, rows * th), (20, 20, 20))
    d = ImageDraw.Draw(im)
    f = ImageFont.truetype(str(ASSETS / "fonts" / "Barlow-Bold.ttf"), 34)
    for i, (label, p) in enumerate(files):
        try:
            t = Image.open(p).convert("RGB")
            t.thumbnail((tw - 6, th - 6))
            im.paste(t, ((i % cols) * tw + 3, (i // cols) * th + 3))
        except Exception:
            pass
        d.text(((i % cols) * tw + 8, (i // cols) * th + 4), str(label), font=f, fill=(255, 230, 0),
               stroke_width=3, stroke_fill=(0, 0, 0))
    im.save(out, quality=80)


def main():
    ep = ep_dir(sys.argv[1] if len(sys.argv) > 1 else None)
    qa = ep / "qa"
    qa.mkdir(exist_ok=True)
    if "--video" in sys.argv:
        for vid in sorted((ep / "out").glob("*.mp4")):
            dur = float(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                                                 "-of", "csv=p=0", str(vid)]).decode())
            frames = []
            for k in range(6):
                t = dur * (k + 0.5) / 6
                fp = qa / f"_{vid.stem}_{k}.jpg"
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", str(t), "-i", str(vid), "-frames:v", "1",
                                "-vf", "scale=480:-1", str(fp)], check=True)
                frames.append((f"{int(t // 60)}:{int(t % 60):02d}", fp))
            sheet(frames, qa / f"frames_{vid.stem}.jpg", cols=3, tw=480, th=280 if "main" in vid.stem else 860)
            for _, fp in frames:
                fp.unlink()
            print("frames", qa / f"frames_{vid.stem}.jpg")
        return
    cred = jload(ep / "credits_images.json", {})
    for seg in load_script(ep)["segments"]:
        items = cred.get(seg["id"], [])
        files = [(i, ep / it["file"]) for i, it in enumerate(items)]
        if files:
            sheet(files, qa / f"{seg['id']}.jpg")
        print(seg["id"], len(files), "images", "bad:", seg.get("bad", []))


if __name__ == "__main__":
    main()
