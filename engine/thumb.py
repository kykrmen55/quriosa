"""Thumbnail 1280x720 from script.json "thumbnail" block.

    python engine/thumb.py [EP]         -> episodes/<EP>/thumbnail.png
    python engine/thumb.py EP --alt     -> episodes/<EP>/thumbnail_b.png from the "thumbnail_b" block
                                           (new image/headline for a low-CTR refresh)

"thumbnail": {
  "image": "img/s04/02.jpg",          # strongest, clearest image (one subject, high contrast)
  "headline": "NOTHING SHOULD LIVE HERE",   # 2-5 words, never repeat the title
  "highlight": "LIVE",                 # word(s) painted yellow
  "badge": "11 KM DOWN",               # optional red tag
  "side": "left"                       # where the text goes (subject on the other side)
}
"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from common import ASSETS, CONFIG, ep_dir, load_script

W, H = 1280, 720
YEL = (255, 210, 58)


def F(size, cond=False):
    return ImageFont.truetype(str(ASSETS / "fonts" / ("BarlowCondensed-Bold.ttf" if cond else "Barlow-Bold.ttf")), size)


def cover(path):
    im = Image.open(path).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
    x, y = (im.width - W) // 2, (im.height - H) // 2
    return im.crop((x, y, x + W, y + H))


def wrap(d, words, f, maxw):
    lines, cur = [], []
    for w in words:
        if cur and d.textlength(" ".join(cur + [w]), font=f) > maxw:
            lines.append(cur); cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def main():
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    alt = "--alt" in sys.argv
    ep = ep_dir(args[0] if args else None)
    sc = load_script(ep)
    global YEL
    sys.path.insert(0, str(Path(__file__).parent))
    import build
    build.EP.sc, build.EP.dir = sc, ep
    YEL = build.style()["acc"]          # thumbnail accent follows the episode's visual style
    th = sc.get("thumbnail_b" if alt else "thumbnail") or {}
    img = th.get("image")
    if not img:
        sid = sc["segments"][min(1, len(sc["segments"]) - 1)]["id"]
        seg_pics = sorted((ep / "img" / sid).glob("*.*")) if (ep / "img" / sid).exists() else []
        img = seg_pics[0].relative_to(ep).as_posix() if seg_pics else f"img/{sid}/00.jpg"
    if not (ep / img).exists():      # e.g. that segment's images were skipped – use any picture of the episode
        pics = sorted((ep / "img").glob("*/*.*"))
        img = pics[min(len(pics) - 1, 3)].relative_to(ep).as_posix() if pics else img
    if (ep / img).exists():
        im = cover(ep / img)
    else:                            # no picture at all – plain dark gradient background, thumbnail still made
        im = Image.new("RGB", (W, H), (20, 24, 40))
        bg = ImageDraw.Draw(im)
        for yy in range(H):
            bg.line((0, yy, W, yy), fill=(20 + yy // 12, 24 + yy // 14, 40 + yy // 8))
    im = ImageEnhance.Contrast(im).enhance(1.25)
    im = ImageEnhance.Color(im).enhance(1.25)
    side = th.get("side", "left")
    # dark gradient behind the text side
    grad = Image.new("L", (W, H))
    gd = ImageDraw.Draw(grad)
    for x in range(W):
        p = x / W if side == "left" else 1 - x / W
        gd.line((x, 0, x, H), fill=int(235 * max(0, 1 - p * 1.6)))
    im = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), im, grad)
    d = ImageDraw.Draw(im)
    words = th.get("headline", sc.get("title", "")).upper().split()
    hl = set(th.get("highlight", "").upper().split())
    size = 150
    while size > 60:
        f = F(size, cond=True)
        lines = wrap(d, words, f, W * 0.56)
        if len(lines) <= 3 and len(lines) * size * 0.98 < H * 0.78:
            break
        size -= 6
    x0 = 48 if side == "left" else W - 48 - W * 0.56
    y = (H - len(lines) * size * 0.98) / 2 - 10
    for ln in lines:
        x = x0
        for w in ln:
            col = YEL if w.strip(".,!?") in hl else (255, 255, 255)
            d.text((x + 5, y + 7), w, font=f, fill=(0, 0, 0))
            d.text((x, y), w, font=f, fill=col, stroke_width=7, stroke_fill=(0, 0, 0))
            x += d.textlength(w + " ", font=f)
        y += size * 0.98
    if th.get("badge"):
        bf = F(46)
        bt = th["badge"].upper()
        bw = d.textlength(bt, font=bf)
        bx = x0
        by = y + 10 if y + 80 < H else H - 90
        d.rounded_rectangle((bx, by, bx + bw + 36, by + 66), 10, fill=(225, 30, 30))
        d.text((bx + 18, by + 6), bt, font=bf, fill=(255, 255, 255))
    d.text((W - 30, H - 46), CONFIG["watermark"], anchor="ra", font=F(26), fill=(230, 230, 230), stroke_width=2, stroke_fill=(0, 0, 0))
    out = ep / ("thumbnail_b.png" if alt else "thumbnail.png")
    im.save(out)
    print("thumbnail", out)


if __name__ == "__main__":
    main()
