"""Download public-domain / CC0 images from Wikimedia Commons for every segment of an episode.

    python engine/fetch_images.py [EP] [seg ids...]

Only Public domain / CC0 files are accepted (monetization-safe, no attribution needed).
Writes episodes/<EP>/img/<seg>/NN.jpg and episodes/<EP>/credits_images.json.
Already-fetched segments are skipped unless their ids are passed explicitly.
"""
import os
BUDGET_END = __import__("time").time() + int(os.environ.get("FETCH_BUDGET", "2700"))  # seconds for the whole run
import json, re, sys, time, urllib.error, urllib.parse, urllib.request

from common import EPISODES, ep_dir, load_script, jload, jsave

UA = {"User-Agent": "QuriosaDocBuilder/1.0 (educational video research; Wikimedia API etiquette)"}
OK_LIC = re.compile(r"(public domain|^pd|cc0|cc-zero)", re.I)
SKIP_TITLE = re.compile(r"(logo|svg|stamp|coat of arms|flag of|seal of|signature|icon|banner|poster|chart|graph"
                        r"|screenshot|scan of|page \d|\.pdf)", re.I)
PER_QUERY = 6
MAX_PER_SEG = 22


_LAST = [0.0]


def api(params):
    """Polite Wikimedia API client: >=6 s between calls (shared cloud IPs get 429s), honours Retry-After."""
    url = "https://commons.wikimedia.org/w/api.php?" + urllib.parse.urlencode(params)
    for i in range(8):
        if time.time() > BUDGET_END:      # out of time: the renderer fills gaps from neighbouring segments + footage
            return {}
        time.sleep(max(0.0, 6.0 - (time.time() - _LAST[0])))
        _LAST[0] = time.time()
        try:
            return json.load(urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30))
        except urllib.error.HTTPError as e:
            ra = e.headers.get("Retry-After", "")
            time.sleep(min(90, int(ra) + 3) if ra.isdigit() else 15 * (i + 1))   # never wait hours on a Retry-After
        except Exception:
            time.sleep(3 + i * 5)
    return {}


def search(q):
    r = api(dict(action="query", format="json", generator="search", gsrsearch=f"{q} filetype:bitmap",
                 gsrnamespace=6, gsrlimit=30, prop="imageinfo",
                 iiprop="url|size|mime|extmetadata", iiurlwidth=1920))
    pages = sorted((r.get("query", {}).get("pages", {}) or {}).values(), key=lambda p: p.get("index", 99))
    out = []
    for p in pages:
        ii = (p.get("imageinfo") or [{}])[0]
        md = ii.get("extmetadata", {})
        lic = md.get("LicenseShortName", {}).get("value", "")
        if not OK_LIC.search(lic):
            continue
        if ii.get("mime") not in ("image/jpeg", "image/png"):
            continue
        if ii.get("width", 0) < 1100 or ii.get("height", 0) < 650:
            continue
        ar = ii["width"] / ii["height"]
        if ar < 0.9 or ar > 2.6:
            continue
        if SKIP_TITLE.search(p["title"]):
            continue
        out.append(dict(title=p["title"], url=ii.get("thumburl") or ii["url"], page=ii.get("descriptionurl"),
                        license=lic, artist=re.sub("<[^>]+>", "", md.get("Artist", {}).get("value", ""))[:120]))
    return out


def download(url):
    for k in range(5):
        try:
            return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60).read()
        except Exception as e:
            if "429" in str(e):
                time.sleep(15 * (k + 1))
            else:
                print("  fail", url[-60:], e)
                return None
    return None


def main():
    only = sys.argv[1:]
    ep = ep_dir(only.pop(0)) if only and (EPISODES / only[0]).is_dir() else ep_dir()
    sc = load_script(ep)
    cf = ep / "credits_images.json"
    credits = jload(cf, {})
    for seg in sc["segments"]:
        sid = seg["id"]
        if only and sid not in only:
            continue
        if not only and len(credits.get(sid, [])) >= 4:
            continue
        if time.time() > BUDGET_END:
            print(sid, "skipped – image time budget used up (neighbouring images will be reused)", flush=True)
            continue
        d = ep / "img" / sid
        d.mkdir(parents=True, exist_ok=True)
        seen, got = set(), []
        for q in seg["queries"]:
            n = 0
            for it in search(q):
                if it["title"] in seen or len(got) >= MAX_PER_SEG or n >= PER_QUERY:
                    continue
                seen.add(it["title"])
                data = download(it["url"])
                if not data:
                    continue
                fn = d / f"{len(got):02d}.jpg"
                fn.write_bytes(data)
                it["file"] = fn.relative_to(ep).as_posix()
                it["query"] = q
                got.append(it)
                n += 1
                time.sleep(1.5)
        credits[sid] = got
        jsave(cf, credits)  # save after every segment so a crash loses little
        print(sid, len(got), "images", flush=True)


if __name__ == "__main__":
    main()
