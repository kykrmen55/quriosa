"""Download free, monetization-safe video clips (b-roll) for every segment of an episode.

    python engine/fetch_videos.py [EP] [seg ids...]

Sources, best first:
  * Pixabay (only if env PIXABAY_API_KEY is set) – Pixabay Content License: free for commercial use
  * Pexels (only if env PEXELS_API_KEY is set) – Pexels licence: free for commercial use, no attribution needed
  * NASA Image and Video Library – NASA media is generally not copyrighted (items marked © are skipped)
  * Wikimedia Commons – Public domain / CC0 videos only
Each clip is cut to <= 8 s, scaled/cropped to 1920x1080, 30 fps, no audio:
  episodes/<EP>/vid/<seg>/NN.mp4 (+ NN.jpg preview frame), list in episodes/<EP>/credits_videos.json.
A contact sheet of all clips per segment goes to episodes/<EP>/qa/vid_<seg>.jpg – put indices of
off-topic clips into the segment's "bad_v" list (same idea as "bad" for images).
Queries: segment "vqueries" (short concrete English nouns, 2-3 words) or else its "queries".
"""
import os
BUDGET_END = __import__("time").time() + int(os.environ.get("FETCH_BUDGET", "1800"))  # seconds for the whole run
import json, os, re, subprocess, sys, time, urllib.error, urllib.parse, urllib.request
from pathlib import Path

from PIL import Image, ImageDraw

from common import EPISODES, ep_dir, load_script, jload, jsave

UA = {"User-Agent": "QuriosaDocBuilder/1.0 (educational video research)"}
OK_LIC = re.compile(r"(public domain|^pd|cc0|cc-zero)", re.I)
SKIP = re.compile(r"(interview|press conference|briefing|logo|animation test|countdown clock|webinar|lecture"
                  r"|panel|talk|podcast|trailer|news conference|livestream|live stream|q&a)", re.I)
PER_QUERY = 4
MAX_PER_SEG = 10
CLIP_S = 8.0
_LAST = {}


def get_json(url, headers=None, gap=1.0):
    host = urllib.parse.urlparse(url).netloc
    for i in range(6):
        if time.time() > BUDGET_END:
            return {}
        time.sleep(max(0.0, gap - (time.time() - _LAST.get(host, 0))))
        _LAST[host] = time.time()
        try:
            req = urllib.request.Request(url, headers={**UA, **(headers or {})})
            return json.load(urllib.request.urlopen(req, timeout=30))
        except urllib.error.HTTPError as e:
            if e.code in (401, 403, 404):
                return {}
            ra = e.headers.get("Retry-After", "")
            time.sleep(min(90, int(ra) + 3) if ra.isdigit() else 10 * (i + 1))   # never wait hours on a Retry-After
        except Exception:
            time.sleep(3 + i * 5)
    return {}


def pexels(q):
    key = os.environ.get("PEXELS_API_KEY")
    if not key:
        return []
    r = get_json("https://api.pexels.com/videos/search?" + urllib.parse.urlencode(
        dict(query=q, per_page=8, orientation="landscape", size="medium")), {"Authorization": key})
    out = []
    for v in r.get("videos", []):
        files = [f for f in v.get("video_files", []) if f.get("file_type") == "video/mp4" and (f.get("height") or 0) >= 720]
        if not files or v.get("duration", 0) < 4:
            continue
        f = min(files, key=lambda f: abs((f.get("height") or 0) - 1080))
        out.append(dict(title=f"pexels-{v['id']}", url=f["link"], page=v.get("url"), source="Pexels",
                        license="Pexels License", artist=(v.get("user") or {}).get("name", ""), start=0.0,
                        duration=float(v.get("duration", 0))))
    return out


def pixabay(q):
    key = os.environ.get("PIXABAY_API_KEY")
    if not key:
        return []
    r = get_json("https://pixabay.com/api/videos/?" + urllib.parse.urlencode(
        dict(key=key, q=q[:100], per_page=10, safesearch="true", video_type="film")))
    out = []
    for v in r.get("hits", []):
        vs = v.get("videos", {})
        f = next((vs[k] for k in ("large", "medium") if (vs.get(k) or {}).get("url") and vs[k].get("height", 0) >= 720), None)
        if not f or v.get("duration", 0) < 4:
            continue
        out.append(dict(title=f"pixabay-{v['id']}", url=f["url"], page=v.get("pageURL"), source="Pixabay",
                        license="Pixabay Content License", artist=v.get("user", ""), start=0.0,
                        duration=float(v.get("duration", 0))))
    return out


def nasa(q):
    r = get_json("https://images-api.nasa.gov/search?" + urllib.parse.urlencode(dict(q=q, media_type="video")))
    out = []
    for it in (r.get("collection", {}).get("items") or [])[:12]:
        d = (it.get("data") or [{}])[0]
        txt = f"{d.get('title', '')} {d.get('description', '')[:400]}"
        if SKIP.search(txt) or "©" in txt or "copyright" in txt.lower() or d.get("secondary_creator", "").lower().startswith("courtesy"):
            continue
        m = get_json(it["href"])
        files = m if isinstance(m, list) else []
        mp4 = [u for u in files if u.endswith(".mp4")]
        pick = next((u for u in mp4 if "~medium" in u), None) or next((u for u in mp4 if "~orig" in u), None)
        if not pick:
            continue
        out.append(dict(title=d.get("nasa_id", d.get("title", "")), url=pick.replace("http://", "https://"),
                        page=f"https://images.nasa.gov/details/{d.get('nasa_id', '')}", source="NASA",
                        license="Public domain (NASA)", artist=d.get("center", "NASA"), start=None, duration=None))
    return out


def commons(q):
    r = get_json("https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(dict(
        action="query", format="json", generator="search", gsrsearch=f"{q} filetype:video", gsrnamespace=6,
        gsrlimit=15, prop="imageinfo", iiprop="url|size|mime|extmetadata")), gap=6.0)
    out = []
    for p in sorted((r.get("query", {}).get("pages", {}) or {}).values(), key=lambda p: p.get("index", 99)):
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {})
        lic = md.get("LicenseShortName", {}).get("value", "")
        if not OK_LIC.search(lic) or SKIP.search(p["title"]):
            continue
        if (ii.get("height") or 0) < 480 or (ii.get("width") or 0) < (ii.get("height") or 1):
            continue
        out.append(dict(title=p["title"], url=ii["url"], page=ii.get("descriptionurl"), source="Wikimedia Commons",
                        license=lic, artist=re.sub("<[^>]+>", "", md.get("Artist", {}).get("value", ""))[:120],
                        start=None, duration=float(ii.get("duration") or 0) or None))
    return out


def probe(path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=60)
        return float(r.stdout.strip())
    except Exception:
        return 0.0


def fetch_clip(it, dest):
    raw = dest.with_suffix(".src")
    try:
        req = urllib.request.Request(it["url"], headers=UA)
        with urllib.request.urlopen(req, timeout=120) as resp, open(raw, "wb") as fh:
            n = 0
            while True:
                b = resp.read(1 << 20)
                if not b:
                    break
                n += len(b)
                if n > 400 << 20:      # skip huge originals
                    raise IOError("too big")
                fh.write(b)
        dur = probe(raw)
        if dur < 3:
            raise IOError("too short")
        # NASA/Commons clips often open with slates/titles: start a quarter in
        st = it["start"] if it.get("start") is not None else (min(dur * 0.25, max(0.0, dur - CLIP_S)) if dur > 10 else 0.0)
        ln = min(CLIP_S, dur - st)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{st:.2f}", "-i", str(raw), "-t", f"{ln:.2f}",
                        "-vf", "scale=1920:1080:force_original_aspect_ratio=increase,crop=1920:1080,fps=30,format=yuv420p",
                        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(dest)], check=True, timeout=600)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{ln / 2:.2f}", "-i", str(dest), "-frames:v", "1",
                        "-vf", "scale=640:-1", str(dest.with_suffix(".jpg"))], check=True, timeout=60)
        it["clip_s"] = round(ln, 2)
        return True
    except Exception as e:
        print("  skip", it["title"][:50], e)
        dest.unlink(missing_ok=True)
        return False
    finally:
        raw.unlink(missing_ok=True)


def sheet(ep, sid, items):
    if not items:
        return
    tw, th, cols = 480, 270, 3
    rows = (len(items) + cols - 1) // cols
    im = Image.new("RGB", (cols * tw, rows * th), (0, 0, 0))
    d = ImageDraw.Draw(im)
    for i, it in enumerate(items):
        try:
            t = Image.open(ep / it["file"].replace(".mp4", ".jpg")).convert("RGB").resize((tw, th))
            im.paste(t, ((i % cols) * tw, (i // cols) * th))
        except Exception:
            pass
        d.text(((i % cols) * tw + 8, (i // cols) * th + 6), f"{i} {it['source'][:12]}", fill=(255, 230, 0))
    (ep / "qa").mkdir(exist_ok=True)
    im.save(ep / "qa" / f"vid_{sid}.jpg", quality=80)


def main():
    only = sys.argv[1:]
    ep = ep_dir(only.pop(0)) if only and (EPISODES / only[0]).is_dir() else ep_dir()
    sc = load_script(ep)
    cf = ep / "credits_videos.json"
    credits = jload(cf, {})
    for seg in sc["segments"]:
        sid = seg["id"]
        if only and sid not in only:
            continue
        if not only and sid in credits:
            continue
        d = ep / "vid" / sid
        d.mkdir(parents=True, exist_ok=True)
        seen, got = set(), []
        for q in (seg.get("vqueries") or seg["queries"])[:4]:
            n = 0
            for src in (pixabay, pexels, nasa, commons):
                for it in src(q):
                    if it["url"] in seen or len(got) >= MAX_PER_SEG or n >= PER_QUERY:
                        continue
                    seen.add(it["url"])
                    fn = d / f"{len(got):02d}.mp4"
                    if fetch_clip(it, fn):
                        it["file"] = fn.relative_to(ep).as_posix()
                        it["query"] = q
                        got.append(it)
                        n += 1
                if n >= PER_QUERY:
                    break
        credits[sid] = got
        jsave(cf, credits)
        sheet(ep, sid, got)
        print(sid, len(got), "clips", flush=True)


if __name__ == "__main__":
    main()
