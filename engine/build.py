"""Render an episode's long video (1920x1080) or a Short (1080x1920) from episodes/<EP>/script.json.

    python engine/build.py main [EP]              -> episodes/<EP>/out/main.mp4 (+ main.srt)
    python engine/build.py short sh1 [EP]         -> episodes/<EP>/out/short_sh1.mp4
    env: PREVIEW_S=40 (render only first N s, adds _preview), WORKERS (default = CPU count)

script.json (see RUNBOOK.md for the full schema) drives everything: segments with narration,
Commons image queries, sfx cues, dramatic pauses, title cards, music changes, optional HUD counter.
"""
import math, os, re, subprocess, sys, wave
from multiprocessing import Pool
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from common import ASSETS, CONFIG, ep_dir, load_script, jload

FPS = 30
SR = 48000
YEL = (255, 210, 58)
FONTS = {"Bold": "Barlow-Bold.ttf", "SemiBold": "Barlow-SemiBold.ttf", "Bold Condensed": "BarlowCondensed-Bold.ttf"}
_fc = {}
SFX_GAIN = dict(drone=.10, ping=.22, splash=.25, whoosh=.13, bubbles=.15, shimmer=.10, boom=.28, whale=.18,
                creak=.16, vent=.12, heartbeat=.18, bloop=.7, rumble=.25, click=.3, riser=.15)
DEFAULT_MUSIC = "Lightless_Dawn.mp3"
# the writer picks music/sfx from the full documentary-style catalog (dark ambient, drones, mystery stingers)
# meant for quriosa/buzzwise; a kids cartoon needs a cheerful, fixed rotation instead of trusting that choice.
KIDS_MUSIC = ["Carefree.mp3", "Merry_Go.mp3", "Heartwarming.mp3", "Dreamer.mp3", "Clean_Soul.mp3",
              "Fluffing_a_Duck.mp3", "Pixel_Peeker_Polka__faster.mp3"]
END_SCREEN = 20.0          # seconds of end screen after the narration (YouTube end screens use the last 5-20 s)
_THUMBS = {}


def end_screen(img, ctx, t):
    """Last END_SCREEN seconds: dark backdrop, 'WATCH NEXT' with two recommended videos + subscribe prompt.
    script.json "next_videos": [{"thumb": "../001-ocean/thumbnail.png", "title": "..."}, ...] (max 2)."""
    W, H, total = ctx["W"], ctx["H"], ctx["total"]
    t0 = total - END_SCREEN
    if t < t0:
        return
    al = min(1.0, (t - t0) / 0.8)
    ov = Image.new("RGBA", (W, H), (6, 10, 24, int(205 * al)))
    od = ImageDraw.Draw(ov)
    nxt = [v for v in EP.sc.get("next_videos", []) if v.get("thumb")][:2]
    text_center(od, "WATCH NEXT" if nxt else "SUBSCRIBE FOR MORE", font(64), W / 2, H * 0.12, (255, 255, 255, int(255 * al)), 5)
    cw, ch = 720, 405
    xs = [W / 2 - cw - 40, W / 2 + 40] if len(nxt) == 2 else [W / 2 - cw / 2]
    for x, v in zip(xs, nxt):
        p = efile(v["thumb"])
        if p not in _THUMBS:
            try:
                _THUMBS[p] = Image.open(p).convert("RGB").resize((cw, ch), Image.LANCZOS)
            except Exception:
                _THUMBS[p] = None
        th = _THUMBS[p]
        y = int(H * 0.25)
        od.rounded_rectangle((x - 6, y - 6, x + cw + 6, y + ch + 6), 14, outline=YEL + (int(255 * al),), width=6)
        if th is not None:
            th2 = th.convert("RGBA")
            th2.putalpha(int(255 * al))
            ov.paste(th2, (int(x), y))
        if v.get("title"):
            words, line, lines, f = v["title"].split(), "", [], font(34, "SemiBold")
            for w in words:
                if od.textlength(line + " " + w, font=f) > cw and line:
                    lines.append(line); line = w
                else:
                    line = (line + " " + w).strip()
            lines.append(line)
            for i, ln in enumerate(lines[:2]):
                text_center(od, ln, f, x + cw / 2, y + ch + 22 + i * 42, (235, 235, 235, int(255 * al)), 3)
    text_center(od, "NEW VIDEO EVERY DAY  •  SUBSCRIBE", font(40, "SemiBold"), W / 2, H * 0.86, YEL + (int(255 * al),), 4)
    img.paste(Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB"))


# Visual styles – each episode gets one (script.json "style", else picked from the episode id), so videos on the
# channel don't all look like one template. Each: accent colour, caption look, font, case, position, cut pace.
STYLES = {
    "classic": dict(acc=(255, 210, 58), cap="word", var="Bold", upper=True, y=(0.80, 0.60), pace=(2.6, 1.7), maxw=(3, 2)),
    "box":     dict(acc=(255, 70, 90), cap="box", var="Bold Condensed", upper=True, y=(0.78, 0.62), pace=(2.3, 1.5), maxw=(3, 2)),
    "clean":   dict(acc=(90, 200, 255), cap="under", var="SemiBold", upper=False, y=(0.84, 0.66), pace=(3.0, 1.9), maxw=(4, 3)),
    "punch":   dict(acc=(255, 150, 40), cap="pop", var="Bold Condensed", upper=True, y=(0.80, 0.55), pace=(2.0, 1.4), maxw=(2, 1)),
    "violet":  dict(acc=(185, 140, 255), cap="word", var="Bold", upper=False, y=(0.82, 0.64), pace=(2.5, 1.6), maxw=(3, 2)),
}


def style():
    name = (EP.sc or {}).get("style")
    if name not in STYLES:
        key = (EP.sc or {}).get("id", "") or str(EP.dir)
        name = sorted(STYLES)[sum(map(ord, key)) % len(STYLES)]
    return STYLES[name]


def font(size, var="Bold"):
    k = (size, var)
    if k not in _fc:
        _fc[k] = ImageFont.truetype(str(ASSETS / "fonts" / FONTS.get(var, FONTS["Bold"])), size)
    return _fc[k]


# ---------------------------------------------------------------- episode context (loaded per process)
class EP:
    dir = None
    sc = None
    tim = None
    cred = None       # filtered (bad images removed)
    cred_all = None   # unfiltered, index-stable (used by Short "picks")
    vids = {}         # seg id -> [clip paths] (filtered by "bad_v")


def load_ep(arg=None):
    EP.dir = ep_dir(arg)
    EP.sc = load_script(EP.dir)
    EP.tim = jload(EP.dir / "tts" / "timing.json", {})
    EP.cred_all = jload(EP.dir / "credits_images.json", {})
    badv = {s["id"]: set(s.get("bad_v", [])) for s in EP.sc["segments"]}
    EP.vids = {k: [EP.dir / it["file"] for i, it in enumerate(v) if i not in badv.get(k, set())
                   and (EP.dir / it["file"]).exists()]
               for k, v in jload(EP.dir / "credits_videos.json", {}).items()}
    EP.cred = {}
    bad = {s["id"]: set(s.get("bad", [])) for s in EP.sc["segments"]}
    for k, v in EP.cred_all.items():
        EP.cred[k] = [it for i, it in enumerate(v) if i not in bad.get(k, set())]
    (EP.dir / "out").mkdir(exist_ok=True)
    (EP.dir / "tmp").mkdir(exist_ok=True)


def efile(rel):
    return EP.dir / rel


# ---------------------------------------------------------------- timeline
def norm(w):
    return re.sub(r"[^a-z0-9']", "", w.lower())


def build_timeline(segs, lead_first=1.2, lead=0.25, gap=0.5, outro=8.0):
    tl, t = [], 0.0
    for i, s in enumerate(segs):
        tm = EP.tim[s["id"]]
        words = tm["words"]
        toks = s["text"].split()
        cuts = []
        for pw, sec in s.get("pauses", []):
            for w in words:
                if norm(w["w"]) == norm(pw):
                    cuts.append((w["e"] + 0.05, float(sec)))
                    break
        n0 = t + (lead_first if i == 0 else lead)
        chunks, src, shift = [], 0.0, 0.0
        for c, sec in sorted(cuts):
            chunks.append((src, c, n0 + src + shift))
            shift += sec
            src = c
        chunks.append((src, tm["dur"], n0 + src + shift))

        def g(x, chunks=chunks):
            for a, b_, d in chunks:
                if x <= b_ + 1e-6:
                    return d + (x - a)
            return chunks[-1][2] + (x - chunks[-1][0])
        gw = []
        for wi, w in enumerate(words):
            tok = toks[wi] if len(words) == len(toks) else w["w"]
            gw.append(dict(w=w["w"], tok=tok, s=g(w["s"]), e=g(w["e"])))
        nend = g(tm["dur"])
        end = nend + gap
        tl.append(dict(seg=s, start=t, nstart=n0, nend=nend, end=end, chunks=chunks, words=gw,
                       pauses=[(g(c), sec) for c, sec in cuts]))
        t = end
    return tl, t + outro


# ---------------------------------------------------------------- images / shots
def seg_images(sid, fallback):
    files = [efile(it["file"]) for it in EP.cred.get(sid, []) if efile(it["file"]).exists()]
    for f in fallback:
        if len(files) >= 3:
            break
        files += [efile(it["file"]) for it in EP.cred.get(f, []) if efile(it["file"]).exists()]
    if not files:      # nothing near (e.g. the image fetch ran out of time): borrow from anywhere in the episode
        allf = [efile(it["file"]) for k in sorted(EP.cred) for it in EP.cred[k] if efile(it["file"]).exists()]
        if allf:
            st = sum(map(ord, sid)) % len(allf)
            files = (allf[st:] + allf[:st])[:6]
    return files


def mix_media(vids, imgs, n):
    """n shots, real footage preferred: pattern video, video, video, photo. Each clip may be used twice (a different
    part of it the second time); when clips run out, photos fill in; when photos run out, clips repeat."""
    out, vi, ii = [], 0, 0
    for j in range(n):
        clips_left = vids and vi < 2 * len(vids)
        want_photo = imgs and (j % 4 == 3 or not clips_left)
        if vids and (not want_photo or not imgs):
            out.append(("v", vids[vi % len(vids)], vi // len(vids))); vi += 1
        else:
            out.append(("i", imgs[ii % len(imgs)] if imgs else None, ii // max(1, len(imgs)))); ii += 1
    return out


def make_shots(tl, total, shot_len=3.3):
    shots, ids, k = [], [x["seg"]["id"] for x in tl], 0
    for i, x in enumerate(tl):
        fb = [ids[j] for j in (i - 1, i + 1, i - 2, i + 2) if 0 <= j < len(ids)]
        imgs = seg_images(x["seg"]["id"], fb)
        vids = list(EP.vids.get(x["seg"]["id"], []))
        a, b_ = x["start"], (x["end"] if i < len(tl) - 1 else total)
        n = max(1, round((b_ - a) / shot_len))
        for j, (kind, f, rep) in enumerate(mix_media(vids, imgs, n)):
            shots.append(dict(a=a + (b_ - a) * j / n, b=a + (b_ - a) * (j + 1) / n, kind=kind,
                              img=f, off=rep * 3.0, mirror=(rep % 2 == 1), motion=k % 4, seg=i))
            k += 1
    return shots


_dur = {}


def clip_dur(path):
    """Clip length in seconds (cached); 0 when ffprobe cannot read it."""
    k = str(path)
    if k not in _dur:
        try:
            r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", k],
                               capture_output=True, text=True, timeout=30)
            _dur[k] = float(r.stdout.strip() or 0)
        except Exception:
            _dur[k] = 0.0
    return _dur[k]


class ClipReader:
    """Streams frames of one footage clip (cover-scaled to W x H) for the shot being rendered.
    Holds the last frame if the clip is shorter than the shot."""
    def __init__(self):
        self.key, self.p, self.last, self.fi = None, None, None, 0

    @staticmethod
    def seek(sh, want):
        ss = sh["off"] + want / FPS
        d = clip_dur(sh["img"])
        return ss % d if d > 0.5 else 0.0      # -ss beyond the end of a looped clip yields no frames at all

    def close(self):
        if self.p:
            self.p.kill(); self.p.wait()
        self.p = None

    def frame(self, sh, t, W, H, punch=False):
        key = (id(sh), W, H)
        want = int(round((t - sh["a"]) * FPS))
        if key != self.key or want < self.fi:
            self.close()
            self.key, self.fi, self.last = key, want, None
            vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H}"
            if sh["mirror"]:
                vf += ",hflip"
            self.p = subprocess.Popen(["ffmpeg", "-loglevel", "error", "-ss", f"{self.seek(sh, want):.3f}",
                                       "-stream_loop", "-1", "-i", str(sh["img"]), "-vf", vf, "-r", str(FPS),
                                       "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
        n = W * H * 3
        while self.fi <= want:
            buf = self.p.stdout.read(n) if self.p else b""
            if len(buf) < n:
                break
            self.last = buf
            self.fi += 1
        if self.last is None:
            return None       # unreadable clip: the caller shows a still picture instead of a dark frame
        im = Image.frombuffer("RGB", (W, H), self.last)
        if punch:   # quick zoom-punch on every cut (Shorts)
            p = (t - sh["a"]) / 0.25
            if p < 1:
                z = 1.10 - 0.10 * p
                cw, ch = W / z, H / z
                im = im.resize((W, H), Image.BILINEAR, box=((W - cw) / 2, (H - ch) / 2, (W + cw) / 2, (H + ch) / 2))
        return im


_icache = {}


def load_cover(path, mirror, W, H, over=1.22):
    key = (str(path), mirror, W, H)
    if key in _icache:
        return _icache[key]
    if path is None:
        im = Image.new("RGB", (int(W * over), int(H * over)), (8, 12, 22))
    else:
        try:
            im = Image.open(path).convert("RGB")
        except Exception:
            im = Image.new("RGB", (int(W * over), int(H * over)), (8, 12, 22))
        if mirror:
            im = im.transpose(Image.FLIP_LEFT_RIGHT)
        sc = max(W * over / im.width, H * over / im.height)
        im = im.resize((max(1, int(im.width * sc)), max(1, int(im.height * sc))), Image.LANCZOS)
    if len(_icache) > 6:
        _icache.pop(next(iter(_icache)))
    _icache[key] = im
    return im


_floor = {}


def dark_floor(W, H):
    k = (W, H)
    if k not in _floor:
        g = np.linspace(0, 1, H, dtype=np.float32)[:, None, None]
        top, bot = np.array([28, 36, 64], np.float32), np.array([44, 58, 96], np.float32)
        _floor[k] = np.broadcast_to((top + (bot - top) * g).astype(np.uint8), (H, W, 3))
    return _floor[k]


def shot_frame(sh, t, W, H):
    im = load_cover(sh["img"], sh["mirror"], W, H)
    p = (t - sh["a"]) / max(1e-6, sh["b"] - sh["a"])
    p = 0.5 - 0.5 * math.cos(math.pi * min(1, max(0, p)))
    m = sh["motion"]
    z = (1.0 + 0.14 * p) if m in (0, 2) else (1.14 - 0.14 * p)
    cw, ch = min(im.width / z / 1.22, im.width), min(im.height / z / 1.22, im.height)
    if cw / ch > W / H:
        cw = ch * W / H
    else:
        ch = cw * H / W
    fx = 0.2 + 0.6 * p if m == 2 else (0.8 - 0.6 * p if m == 3 else 0.5)
    x0, y0 = (im.width - cw) * fx, (im.height - ch) * 0.45
    return im.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))


# ---------------------------------------------------------------- look
def hud_at(tl, t):
    for x in tl:
        s = x["seg"]
        if t <= x["end"]:
            p = max(0, min(1, (t - x["start"]) / max(1e-6, x["end"] - x["start"])))
            p = p * p * (3 - 2 * p)
            return s["d0"] + (s["d1"] - s["d0"]) * p
    return tl[-1]["seg"]["d1"]


def vignette(W, H, strength=0.55):
    yy, xx = np.mgrid[0:H, 0:W]
    r = np.sqrt(((xx - W / 2) / (W / 2)) ** 2 + ((yy - H / 2) / (H / 2)) ** 2)
    return (1 - strength * np.clip((r - 0.55) / 0.9, 0, 1) ** 1.6)[..., None].astype(np.float32)


def grade(arr, vig, mode, k=0.0):
    a = arr.astype(np.float32)
    if mode == "depth":            # darker, bluer, less saturated the deeper we go (k 0..1)
        lum = a.mean(axis=2, keepdims=True)
        a = a * (1 - 0.35 * k) + lum * (0.35 * k)
        a *= np.array([1 - 0.25 * k, 1 - 0.05 * k, 1 + 0.12 * k], dtype=np.float32) * (1.0 - 0.38 * k)
    elif mode == "space":
        a *= np.array([0.95, 0.98, 1.06], dtype=np.float32)
    elif mode == "warm":           # history / archive feel
        lum = a.mean(axis=2, keepdims=True)
        a = a * 0.8 + lum * 0.2
        a *= np.array([1.06, 1.0, 0.9], dtype=np.float32)
    a = (a - 128) * 1.08 + 128
    a *= vig
    return np.clip(a, 0, 255).astype(np.uint8)


# ---------------------------------------------------------------- captions
def caption_chunks(tl, maxw=3):
    out = []
    for x in tl:
        cur = []
        for w in x["words"]:
            cur.append(w)
            if len(cur) >= maxw or re.search(r"[.,?!;:]$", w["tok"]):
                out.append(cur)
                cur = []
        if cur:
            out.append(cur)
    res = []
    for i, c in enumerate(out):
        nxt = out[i + 1][0]["s"] if i + 1 < len(out) else c[-1]["e"] + 0.6
        res.append(dict(words=c, a=c[0]["s"], b=min(nxt, c[-1]["e"] + 0.6)))
    return res


def draw_caption(d, cap, t, W, base, ycenter):
    if not cap:
        return
    st = style()
    age = t - cap["a"]
    pop = 0.30 if st["cap"] == "pop" else 0.18
    size = int(base * (1.0 + pop * max(0.0, 1 - age / 0.14)))
    f = font(size, st["var"])
    words = [re.sub(r"[^\w'’,.?!%$-]", "", w["tok"]) for w in cap["words"]]
    words = [w.upper() for w in words] if st["upper"] else words
    sp = int(size * 0.28)
    widths = [d.textlength(w, font=f) for w in words]
    total = sum(widths) + sp * (len(words) - 1)
    if total > W * 0.88:
        size = int(size * W * 0.88 / total)
        f = font(size, st["var"])
        widths = [d.textlength(w, font=f) for w in words]
        sp = int(size * 0.28)
        total = sum(widths) + sp * (len(words) - 1)
    x, y = (W - total) / 2, ycenter - size / 2
    for w, wd, wo in zip(words, widths, cap["words"]):
        on = wo["s"] - 0.02 <= t < wo["e"] + 0.08
        col = st["acc"] if on and st["cap"] in ("word", "pop") else (255, 255, 255)
        if on and st["cap"] == "box":
            d.rounded_rectangle((x - size * 0.12, y - size * 0.02, x + wd + size * 0.12, y + size * 1.12), size // 6,
                                fill=st["acc"])
        if on and st["cap"] == "under":
            d.rounded_rectangle((x, y + size * 1.08, x + wd, y + size * 1.2), size // 12, fill=st["acc"])
        d.text((x + size * 0.04, y + size * 0.07), w, font=f, fill=(0, 0, 0))
        d.text((x, y), w, font=f, fill=col, stroke_width=max(4, size // 11), stroke_fill=(0, 0, 0))
        x += wd + sp


def write_srt(caps, path):
    def ts(x):
        h, r = divmod(max(0, x), 3600)
        m, s = divmod(r, 60)
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"
    lines = []
    for i, c in enumerate(caps, 1):
        lines += [str(i), f"{ts(c['a'])} --> {ts(c['b'])}", " ".join(w["tok"] for w in c["words"]), ""]
    Path(path).write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------- overlays
def text_center(d, txt, f, cx, y, fill, stroke=6, spacing=0):
    w = d.textlength(txt, font=f) + spacing * (len(txt) - 1)
    x = cx - w / 2
    if spacing:
        for ch in txt:
            d.text((x, y), ch, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
            x += d.textlength(ch, font=f) + spacing
    else:
        d.text((x, y), txt, font=f, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


def fmt_hud(v, hud):
    return f"{int(round(v)):,} {hud.get('unit', '')}".strip()


def overlay_main(img, d, ctx, t, hv):
    W, H, tl, hud = ctx["W"], ctx["H"], ctx["tl"], EP.sc["hud"]
    if CONFIG.get("media") == "cartoon":
        hud = None  # a progress counter doesn't fit a kids story format
    if hud and 1.0 < t < ctx["total"] - 7.5:
        mx = float(hud.get("max", 1)) or 1
        d.text((70, 52), hud.get("label", "").upper(), font=font(26, "SemiBold"), fill=(170, 205, 230),
               stroke_width=3, stroke_fill=(0, 0, 0))
        d.text((68, 80), fmt_hud(hv, hud), font=font(64), fill=(255, 255, 255), stroke_width=5, stroke_fill=(0, 0, 0))
        gx, gy0, gy1 = 40, 58, 420
        d.line((gx, gy0, gx, gy1), fill=(200, 220, 235), width=3)
        for mk in hud.get("marks", []):
            yy = gy0 + (gy1 - gy0) * min(1, mk / mx)
            d.line((gx - 7, yy, gx + 7, yy), fill=(200, 220, 235), width=2)
        yy = gy0 + (gy1 - gy0) * max(0, min(1, hv / mx))
        d.ellipse((gx - 9, yy - 9, gx + 9, yy + 9), fill=YEL, outline=(0, 0, 0), width=2)
    for x in tl:   # chapter title card
        s = x["seg"]
        if s["label"] and not s.get("subscribe") and x["start"] <= t < x["start"] + 2.6:
            age = t - x["start"]
            al = min(1, age / 0.25, (2.6 - age) / 0.4)
            ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            od = ImageDraw.Draw(ov)
            sc = 1 + 0.04 * age
            text_center(od, s["label"].upper(), font(int(118 * sc), "Bold Condensed"), W / 2, H * 0.30,
                        (255, 255, 255, int(255 * al)), 7, spacing=int(10 * sc))
            sub = s["sub"] or ((fmt_hud(s["d0"], hud) if s["d0"] == s["d1"] else
                                f"{s['d0']:,} – {fmt_hud(s['d1'], hud)}") if hud else "")
            if sub:
                text_center(od, sub.upper(), font(48, "SemiBold"), W / 2, H * 0.30 + 150 * sc, YEL + (int(255 * al),), 4)
            img.paste(Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB"))
    for x in tl:   # subscribe button animation
        if x["seg"].get("subscribe") and x["start"] <= t < x["end"] + 1.5:
            ts = next((w["s"] for w in x["words"] if norm(w["w"]) == "subscribe"), x["nstart"] + 2)
            slide = min(1, (t - x["start"]) / 0.35)
            cx, cy = W / 2, H * 0.60 + (1 - slide) * 60
            clicked = t >= ts + 0.25
            txt = "SUBSCRIBED" if clicked else "SUBSCRIBE"
            f = font(58)
            tw = d.textlength(txt, font=f)
            d.rounded_rectangle((cx - tw / 2 - 40, cy - 48, cx + tw / 2 + 40, cy + 48), 48,
                                fill=(90, 90, 90) if clicked else (230, 33, 23), outline=(255, 255, 255), width=3)
            d.text((cx - tw / 2, cy - 34), txt, font=f, fill=(255, 255, 255))
            bx, by = cx + tw / 2 + 110, cy
            d.ellipse((bx - 44, by - 44, bx + 44, by + 44), fill=(255, 255, 255))
            d.pieslice((bx - 22, by - 28, bx + 22, by + 20), 180, 360, fill=(30, 30, 30))
            d.rectangle((bx - 22, by - 5, bx + 22, by + 14), fill=(30, 30, 30))
            d.ellipse((bx - 6, by + 14, bx + 6, by + 26), fill=(30, 30, 30))
            ca = max(0, min(1, (t - (ts - 0.7)) / 0.6))
            px, py = cx + 260 - 230 * ca, cy + 160 - 140 * ca
            pr = 6 if ts + 0.1 < t < ts + 0.35 else 0
            d.polygon([(px, py + pr), (px, py + 52 + pr), (px + 14, py + 40 + pr), (px + 26, py + 64 + pr),
                       (px + 36, py + 59 + pr), (px + 24, py + 36 + pr), (px + 40, py + 36 + pr)],
                      fill=(255, 255, 255), outline=(0, 0, 0))
    for x in tl:   # waveform visual during a dramatic pause (e.g. a mystery sound)
        if x["seg"].get("pause_visual") != "wave":
            continue
        for (pt, sec) in x["pauses"]:
            if pt <= t < pt + sec:
                age = t - pt
                amp = math.sin(math.pi * age / sec) * 160
                fr = (30 + 140 * (age / sec) ** 2) / 900
                pts = [(i, H * 0.5 + amp * math.sin(i * fr + age * 9) * math.exp(-((i - W / 2) / (W * 0.35)) ** 2))
                       for i in range(0, W + 1, 8)]
                d.line(pts, fill=(120, 230, 255), width=5)
                if x["seg"].get("pause_caption"):
                    text_center(d, x["seg"]["pause_caption"], font(30, "SemiBold"), W / 2, H * 0.68, (200, 230, 255), 3)
    end_screen(img, ctx, t)
    if EP.sc["outro_text"] and ctx["total"] - END_SCREEN - 7.0 < t < ctx["total"] - END_SCREEN:
        al = min(1, (t - (ctx["total"] - END_SCREEN - 7.0)) / 0.8)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        text_center(ImageDraw.Draw(ov), EP.sc["outro_text"].upper(), font(56), W / 2, H * 0.14,
                    (255, 255, 255, int(255 * al)), 5)
        img.paste(Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB"))
    d.text((W - 40, H - 58), CONFIG["watermark"], anchor="ra", font=font(28, "SemiBold"), fill=(215, 215, 215), stroke_width=2, stroke_fill=(0, 0, 0))


def overlay_short(img, d, ctx, t):
    W, H = ctx["W"], ctx["H"]
    if t < 3.2:
        al = min(1, t / 0.2, (3.2 - t) / 0.4)
        ov = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        od = ImageDraw.Draw(ov)
        f = font(88)
        words, lines, cur = re.sub(r"\s*#\w+", "", ctx["short"]["title"]).upper().split(), [], ""
        for w in words:
            if od.textlength(cur + " " + w, font=f) > W * 0.86 and cur:
                lines.append(cur)
                cur = w
            else:
                cur = (cur + " " + w).strip()
        lines.append(cur)
        y = H * 0.16
        for ln in lines:
            text_center(od, ln, f, W / 2, y, (255, 255, 255, int(255 * al)), 7)
            y += 104
        img.paste(Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB"))
    d.rectangle((0, H - 14, W * t / ctx["total"], H), fill=style()["acc"])
    d.text((W - 40, H - 96), CONFIG["watermark"], anchor="ra", font=font(30, "SemiBold"), fill=(215, 215, 215), stroke_width=2, stroke_fill=(0, 0, 0))


# ---------------------------------------------------------------- setup + render
def setup(mode, sid=None):
    if mode == "main":
        W, H = 1920, 1080
        tl, total = build_timeline(EP.sc["segments"], outro=END_SCREEN)
        name, short = "main", None
        shots = make_shots(tl, total, style()["pace"][0])
    else:
        W, H = 1080, 1920
        short = next(s for s in EP.sc["shorts"] if s["id"] == sid)
        tl, total = build_timeline([dict(short, d0=0, d1=0, label="", pauses=short.get("pauses", []))],
                                   lead_first=0.15, gap=0.3, outro=0.0)
        name = f"short_{sid}"
        imgs = []
        for sg, ix in short.get("picks", []):
            lst = EP.cred_all.get(sg, [])
            if ix < len(lst) and efile(lst[ix]["file"]).exists():
                imgs.append(efile(lst[ix]["file"]))
        if len(imgs) < 6:
            for s in short.get("source_segs", []):
                imgs += [efile(it["file"]) for it in EP.cred.get(s, []) if efile(it["file"]).exists()
                         and efile(it["file"]) not in imgs]
        vids = []
        for sg, ix in short.get("vpicks", []):
            lst = jload(EP.dir / "credits_videos.json", {}).get(sg, [])
            if ix < len(lst) and efile(lst[ix]["file"]).exists():
                vids.append(efile(lst[ix]["file"]))
        for s in short.get("source_segs", []):
            vids += [v for v in EP.vids.get(s, []) if v not in vids]
        if not imgs and not vids:   # source segments have no media (fetch ran out of time): borrow from anywhere
            allf = [efile(it["file"]) for k in sorted(EP.cred) for it in EP.cred[k] if efile(it["file"]).exists()]
            allv = [v for k in sorted(EP.vids) for v in EP.vids[k]]
            st = sum(map(ord, sid)) % max(1, len(allf))
            imgs = (allf[st:] + allf[:st])[:8]
            vids = allv[:4]
            if not imgs and not vids:
                raise RuntimeError(f"short {sid}: no pictures or footage at all in the episode")
        n = max(1, round(total / style()["pace"][1]))     # fast cuts keep people watching
        shots = [dict(a=total * j / n, b=total * (j + 1) / n, kind=kind, img=f, off=rep * 2.5,
                      mirror=rep % 2 == 1, motion=[2, 3, 0, 1][j % 4], seg=0)
                 for j, (kind, f, rep) in enumerate(mix_media(vids, imgs, n))]
    caps = caption_chunks(tl, maxw=style()["maxw"][0 if mode == "main" else 1])
    return dict(W=W, H=H, tl=tl, total=total, shots=shots, caps=caps, name=name, short=short)


def render_range(args):
    mode, sid, f0, f1, part, ep = args
    load_ep(ep)
    ctx = setup(mode, sid)
    W, H, tl, shots, caps = ctx["W"], ctx["H"], ctx["tl"], ctx["shots"], ctx["caps"]
    vig = vignette(W, H)
    hud = EP.sc["hud"]
    gmode = EP.sc["grade"]
    out = EP.dir / "tmp" / f"{ctx['name']}_part{part:02d}.mp4"
    pr = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
                           "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", os.environ.get("X264_PRESET", "medium"),
                           "-crf", "18", "-pix_fmt", "yuv420p", str(out)], stdin=subprocess.PIPE)
    si, ci = 0, 0
    reader = ClipReader()
    stills = [efile(it["file"]) for k in sorted(EP.cred) for it in EP.cred[k] if efile(it["file"]).exists()]
    for fi in range(f0, f1):
        t = fi / FPS
        while si < len(shots) - 1 and t >= shots[si]["b"]:
            si += 1
        while si > 0 and t < shots[si]["a"]:
            si -= 1
        if shots[si].get("kind") == "v":
            fr = reader.frame(shots[si], t, W, H, punch=(mode != "main"))
            if fr is None:
                alt = [f for f in stills if f is not None]
                if alt:
                    fr = shot_frame(dict(shots[si], kind="i", img=alt[si % len(alt)], off=0), t, W, H)
                else:
                    fr = Image.new("RGB", (W, H), (8, 12, 22))
        else:
            fr = shot_frame(shots[si], t, W, H)
        hv = hud_at(tl, t) if mode == "main" else 0
        if gmode == "depth":
            mx = float((hud or {}).get("max", 11000))
            k = min(1.0, math.log10((hv if mode == "main" else mx * 0.1) + 1) / math.log10(mx + 1))
        else:
            k = 0.0
        arr = grade(np.asarray(fr), vig, gmode, k)
        if (arr.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) < 24).mean() > 0.9:
            arr = np.maximum(arr, dark_floor(W, H))    # near-black frame (space footage / X-ray image): deep-blue glow, never a black screen
        fade = min(1.0, t / 1.0)
        if mode == "main":
            for x in tl[1:]:
                dt = abs(t - x["start"])
                if dt < 0.12:
                    fade = min(fade, 0.35 + 0.65 * dt / 0.12)
            if t > ctx["total"] - 8.0:
                fade = min(fade, max(0.35, 1 - (t - (ctx["total"] - 8.0)) / 2.5 * 0.65))
        if fade < 1:
            arr = (arr.astype(np.float32) * fade).astype(np.uint8)
        img = Image.fromarray(arr)
        d = ImageDraw.Draw(img)
        while ci < len(caps) - 1 and t >= caps[ci + 1]["a"]:
            ci += 1
        cap = caps[ci] if caps and caps[ci]["a"] <= t < caps[ci]["b"] else None
        if mode == "main":
            draw_caption(d, cap, t, W, 74, H * style()["y"][0])
            overlay_main(img, d, ctx, t, hv)
        else:
            draw_caption(d, cap, t, W, 112, H * style()["y"][1])
            overlay_short(img, d, ctx, t)
        pr.stdin.write(img.tobytes())
    reader.close()
    pr.stdin.close()
    pr.wait()
    return str(out)


# ---------------------------------------------------------------- audio
def read_audio(path):
    raw = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "f32le", "-ac", "2",
                                   "-ar", str(SR), "-"])
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()


def place(buf, clip, t, gain=1.0):
    i = int(t * SR)
    if i >= len(buf) or i + len(clip) <= 0:
        return
    if i < 0:
        clip, i = clip[-i:], 0
    m = min(len(clip), len(buf) - i)
    buf[i:i + m] += clip[:m] * gain


def music_file(name):
    p = ASSETS / "music" / name
    return p if p.exists() else ASSETS / "music" / DEFAULT_MUSIC


def mix_audio(ctx, mode):
    total = ctx["total"]
    n = int((total + 0.5) * SR)
    voice, mus, fx = (np.zeros((n, 2), np.float32) for _ in range(3))
    for x in ctx["tl"]:
        a = read_audio(EP.dir / "tts" / f"{x['seg']['id']}.mp3")
        for (s0, s1, d) in x["chunks"]:
            place(voice, a[int(s0 * SR):int(s1 * SR)], d, 1.0)
    cache = {}

    def sfx(name):
        if name not in cache:
            p = ASSETS / "sfx" / f"{name}.wav"
            cache[name] = read_audio(p) if p.exists() else np.zeros((1, 2), np.float32)
        return cache[name]

    genv = np.ones(n, np.float32)
    is_kids = CONFIG.get("media") == "cartoon"
    if mode == "main":
        cues = []
        if is_kids:
            # the writer picks from the full documentary-style catalog (dark ambient, mystery stingers);
            # a kids cartoon always gets one cheerful track instead of trusting that per-segment choice.
            import hashlib as _hl
            pick = KIDS_MUSIC[int(_hl.md5(ctx.get("name", "").encode()).hexdigest(), 16) % len(KIDS_MUSIC)]
            cues.append((0.0, pick, 0.0))
        else:
            for x in ctx["tl"]:
                m = x["seg"].get("music")
                if m:
                    fn, off = (m, 0.0) if isinstance(m, str) else (m[0], float(m[1]))
                    cues.append((x["start"], fn, off))
        if not cues or cues[0][0] > 0:
            cues.insert(0, (0.0, DEFAULT_MUSIC, 0.0))
        for k, (a0, fn, off) in enumerate(cues):
            a1 = cues[k + 1][0] if k + 1 < len(cues) else total
            m = read_audio(music_file(fn))[int(off * SR):]
            need = int((a1 - a0 + 2.5) * SR)
            while len(m) < need:
                m = np.concatenate([m, m])
            m = m[:need].copy()
            fi, fo = int(2.0 * SR), int(2.5 * SR)
            m[:fi] *= np.linspace(0, 1, fi)[:, None]
            m[-fo:] *= np.linspace(1, 0, fo)[:, None]
            place(mus, m, a0 - 0.5, 1.0)
        for i, x in enumerate(ctx["tl"]):
            s = x["seg"]
            if not is_kids:   # the writer's sfx/stinger picks (drone, riser...) are documentary-mood, not for a cartoon
                for name, when in s.get("sfx", []):
                    tt = x["end"] - 0.7 if when == "end" else (x["nend"] - 12 if when == "last12" else x["start"] + float(when))
                    if i == 0 and tt < 1.5:
                        continue  # no opening "gong" sfx on any channel - owner flagged it, cut everywhere
                    place(fx, sfx(name), tt, SFX_GAIN.get(name, .2))
            for (pt, sec) in x["pauses"]:   # dramatic beat: music drops, optional hit
                i0, i1 = int(pt * SR), int((pt + sec) * SR)
                genv[i0:i1] = float(s.get("pause_music", 0.35 if is_kids else 0.08))
                hit = None if is_kids else s.get("pause_fx", "ping")
                if hit:
                    place(fx, sfx(hit), pt + 0.2, max(0.5, SFX_GAIN.get(hit, .3)))
        oi = int((total - 8.0) * SR)
        genv[oi:] = np.linspace(1.0, 1.9, n - oi)
    else:
        sh = ctx["short"]
        if is_kids:
            import hashlib as _hl
            pick = KIDS_MUSIC[int(_hl.md5((ctx.get("name", "") + "sh").encode()).hexdigest(), 16) % len(KIDS_MUSIC)]
        else:
            pick = sh.get("music", DEFAULT_MUSIC)
        m = read_audio(music_file(pick))
        m = m[int(20 * SR):int(20 * SR) + n]
        if len(m) < n:
            m = np.concatenate([m, np.zeros((n - len(m), 2), np.float32)])
        place(mus, m, 0, 1.0)
        # no opening whoosh+ping reveal stinger on any channel - owner flagged it as an unpleasant
        # "gong" right at the start of every Short, so it's removed everywhere, not just for kids.
        if not is_kids:
            for word, name in sh.get("hits", []):
                w = next((w for w in ctx["tl"][0]["words"] if norm(w["w"]) == norm(word)), None)
                if w:
                    place(fx, sfx(name), w["s"] - 0.05, 0.55)
    env = np.abs(voice).mean(axis=1)
    k = int(0.25 * SR)
    cs = np.concatenate([[0.0], np.cumsum(env, dtype=np.float64)])
    idx = np.arange(len(env))
    env = ((cs[np.clip(idx + k // 2, 0, len(env))] - cs[np.clip(idx - k // 2, 0, len(env))]) / k).astype(np.float32)
    active = np.clip(env / 0.02, 0, 1)
    mg = (0.16 if mode == "main" else 0.14) * (1 - 0.45 * active) * genv
    mix = voice + mus * mg[:, None] + fx * (1 - 0.6 * active)[:, None]
    mix = np.tanh(mix * 1.1) / 1.1
    wav = EP.dir / "tmp" / f"{ctx['name']}.wav"
    with wave.open(str(wav), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR)
        w.writeframes((np.clip(mix, -1, 1) * 32767).astype(np.int16).tobytes())
    return wav


def main():
    a = [x for x in sys.argv[1:] if not x.startswith("--")]
    mode = a[0]
    sid = a[1] if mode == "short" else None
    epa = a[2] if mode == "short" and len(a) > 2 else (a[1] if mode == "main" and len(a) > 1 else None)
    load_ep(epa)
    ep = str(EP.dir)
    ctx = setup(mode, sid)
    nfr = int(ctx["total"] * FPS)
    preview = "PREVIEW_S" in os.environ
    if preview:
        nfr = min(nfr, int(float(os.environ["PREVIEW_S"]) * FPS))
    print(EP.dir.name, ctx["name"], "duration", round(ctx["total"], 1), "s,", len(ctx["shots"]), "shots", flush=True)
    if mode == "main":
        write_srt(ctx["caps"], EP.dir / "out" / "main.srt")
    wav = mix_audio(ctx, mode)
    workers = int(os.environ.get("WORKERS", str(os.cpu_count() or 4)))
    workers = max(1, min(workers, nfr // 90))   # tiny parts break the concat on many-core machines
    step = math.ceil(nfr / workers)
    jobs = [(mode, sid, i, min(nfr, i + step), k, ep) for k, i in enumerate(range(0, nfr, step))]
    with Pool(len(jobs)) as p:
        parts = p.map(render_range, jobs)
    lst = EP.dir / "tmp" / f"{ctx['name']}_list.txt"
    lst.write_text("".join(f"file '{Path(x).as_posix()}'\n" for x in parts))
    video = EP.dir / "tmp" / f"{ctx['name']}_video.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c", "copy",
                    str(video)], check=True)
    final = EP.dir / "out" / f"{ctx['name']}{'_preview' if preview else ''}.mp4"
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-i", str(wav), "-map", "0:v", "-map", "1:a",
                    "-c:v", "copy", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "256k",
                    "-shortest", "-movflags", "+faststart", str(final)], check=True)
    for x in parts:
        Path(x).unlink(missing_ok=True)
    print("done", final, flush=True)


if __name__ == "__main__":
    main()
