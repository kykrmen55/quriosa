"""Daily production without an AI agent (runs on GitHub Actions, free).

    python engine/produce.py            -> produce + upload the next queued episode, then notify on Telegram
    python engine/produce.py plan       -> only rewrite PLAN.md from state/uploads.json

The weekly Claude run writes finished episodes/<NNN-slug>/script.json files with "status": "ready"
(script, facts, queries, titles, thumbnail text, "publish" block – see RUNBOOK.md). This script takes the
lowest-numbered ready episode that is not uploaded yet and does everything else:
voice -> images -> footage -> render main + up to 5 Shorts -> thumbnail -> checks -> description/schedule ->
upload -> playlists -> history -> PLAN.md -> Telegram. Every step is logged; on failure the owner gets a
Telegram message and the script exits 1 (the workflow still commits what was done).
"""
import datetime, json, os, re, subprocess, sys, time, traceback, urllib.parse
from pathlib import Path
from zoneinfo import ZoneInfo

sys.path.insert(0, os.path.dirname(__file__))
from common import ROOT, STATE, EPISODES, ASSETS, CONFIG, CHANNEL, jload, jsave

ET = ZoneInfo("America/New_York")
PRG = ZoneInfo("Europe/Prague")
# long videos per channel per day: channel.json "long_per_day" (set by the Monday scorecard, see STRATEGY.md)
PER_DAY = int(os.environ.get("LONG_PER_DAY") or CONFIG.get("long_per_day", 1))
SHORTS_PER_EP = 3                                        # each long video brings 3 Shorts
# Publishing hours (US Eastern) rotate by day so the weekly report can compare which times work best.
SLOT_SETS = [
    {"main": [11, 17], "shorts": [8, 10, 13, 15, 19, 21]},
    {"main": [12, 18], "shorts": [7, 9, 14, 16, 20, 22]},
    {"main": [10, 16], "shorts": [8, 11, 13, 17, 19, 21]},
    {"main": [13, 19], "shorts": [7, 10, 12, 15, 18, 22]},
]
SLOTS = SLOT_SETS[0]
PY = sys.executable
DAYS_CZ = ["po", "út", "st", "čt", "pá", "so", "ne"]


_TAIL = []      # last output lines of the most recent step – saved to state/errors.json when a step fails


def run(*args, timeout=5400):
    """Run an engine step, stream its output live and keep the last 80 lines for the error log."""
    print("$", " ".join(args), flush=True)
    _TAIL.clear()
    p = subprocess.Popen([PY, *args], cwd=ROOT, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                         encoding="utf-8", errors="replace")
    import threading
    killed = []
    timer = threading.Timer(timeout, lambda: (killed.append(1), p.kill()))
    timer.start()
    try:
        for line in p.stdout:
            print(line, end="", flush=True)
            _TAIL.append(line.rstrip())
            del _TAIL[:-80]
        p.wait()
    finally:
        timer.cancel()
    if p.returncode:
        raise RuntimeError(f"{args[0]} {'timed out after %d s' % timeout if killed else 'exit %d' % p.returncode}")


class UploadLimit(Exception):
    pass


def limit_active(hours=20):
    """True if YouTube refused uploads (per-channel limit / quota) in the last `hours`."""
    h = jload(STATE / "upload_limit.json", {}).get("hit")
    if not h:
        return False
    t = datetime.datetime.fromisoformat(h.replace("Z", "+00:00"))
    return datetime.datetime.now(datetime.timezone.utc) - t < datetime.timedelta(hours=hours)


def log_error(ep_name, step, err):
    """Append a failure to state/errors.json (committed by the workflow) so the automatic repair run can fix it."""
    errs = jload(STATE / "errors.json", [])
    errs.append(dict(time=datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z", channel=CHANNEL,
                     episode=ep_name, step=step, error=str(err)[:500], output_tail=_TAIL[-80:],
                     traceback=traceback.format_exc()[-3000:], fixed=False))
    jsave(STATE / "errors.json", errs[-30:])


def out(*args):
    return subprocess.run([PY, *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout


def notify(text):
    subprocess.run([PY, "engine/notify.py", text], cwd=ROOT)


# ------------------------------------------------------------------ queue
def queued():
    eps = []
    for d in sorted(EPISODES.iterdir()):
        sc = jload(d / "script.json", None)
        if sc and sc.get("status") == "ready" and "main" not in jload(d / "uploaded.json", {}):
            eps.append((0 if sc.get("news") else 1, d.name, d))
    # topical (news) episodes go out first, while they are still fresh
    return [d for _, _, d in sorted(eps)]


# ------------------------------------------------------------------ schedule
def mains_per_day():
    days = {}
    for h in jload(STATE / "uploads.json", []):
        if h["key"] == "main" and h.get("publishAt"):
            t = datetime.datetime.fromisoformat(h["publishAt"].replace("Z", "+00:00")).astimezone(ET)
            days[t.date()] = days.get(t.date(), 0) + 1
    return days


def schedule(short_ids):
    """Next free long-video slot (PER_DAY per day) and its Shorts slots, rotating hour sets by day."""
    now = datetime.datetime.now(ET)
    day = now.date() + datetime.timedelta(days=1)
    if CONFIG.get("same_day") and now.hour <= 5:      # news: publish today while the topic is hot
        day = now.date()
    used = mains_per_day()
    while used.get(day, 0) >= PER_DAY:
        day += datetime.timedelta(days=1)
    k = used.get(day, 0)
    sset = SLOT_SETS[day.toordinal() % len(SLOT_SETS)]

    def iso(hr):
        t = datetime.datetime(day.year, day.month, day.day, hr, 0, tzinfo=ET)
        return t.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    res = {"main": iso(sset["main"][k % len(sset["main"])])}
    hrs = sset["shorts"][k * SHORTS_PER_EP:(k + 1) * SHORTS_PER_EP]
    for sid, hr in zip(short_ids, hrs):
        res[sid] = iso(hr)
    return res


def prg(iso):
    t = datetime.datetime.fromisoformat(iso.replace("Z", "+00:00")).astimezone(PRG)
    return f"{DAYS_CZ[t.weekday()]} {t.day}. {t.month}. {t:%H:%M}"


# ------------------------------------------------------------------ description parts
def music_names():
    names = {}
    for line in (ASSETS / "music" / "CATALOG.md").read_text(encoding="utf-8").splitlines():
        m = re.match(r"\|\s*([\w.-]+\.mp3)\s*\|\s*([^|]+?)\s*\|", line)
        if m:
            names[m.group(1)] = m.group(2)
    return names


def credit(tracks):
    names = music_names()
    blocks = []
    for f in tracks:
        n = names.get(f, Path(f).stem.replace("_", " "))
        blocks.append(f'"{n}" Kevin MacLeod (incompetech.com)\nLicensed under Creative Commons: By Attribution 4.0 License\n'
                      "http://creativecommons.org/licenses/by/4.0/")
    return "Music:\n" + "\n".join(blocks)


def footage_line(ep):
    if CONFIG.get("media") == "gameplay":
        return ("Gameplay footage used with permission. Narration is AI-generated; facts checked against the sources "
                "above.\nFan channel – not affiliated with Rockstar Games or Take-Two Interactive.")
    if CONFIG.get("media") == "cartoon":
        return "Artwork and narration are AI-generated. A fun, original cartoon story for kids."
    srcs = sorted({it["source"] for v in jload(ep / "credits_videos.json", {}).values() for it in v})
    line = "Images: public domain (Wikimedia Commons / NASA / NOAA)."
    if srcs:
        line += " Footage: " + ", ".join(srcs) + "."
    return line + " Narration is AI-generated."


def pick_next_videos(ep, sc):
    """2 already published long videos: same category first, then most viewed."""
    stats = {v.get("video"): v for v in jload(STATE / "stats_latest.json", {}).get("videos", [])}
    hist = [h for h in jload(STATE / "history.json", []) if h["episode"] != ep.name and h.get("video_ids", {}).get("main")]
    now = datetime.datetime.now(datetime.timezone.utc)
    pub = {h["video_id"]: h.get("publishAt") for h in jload(STATE / "uploads.json", [])}

    def live(h):
        pa = pub.get(h["video_ids"]["main"])
        return not pa or datetime.datetime.fromisoformat(pa.replace("Z", "+00:00")) < now + datetime.timedelta(days=1)

    def views(h):
        return float(stats.get(h["video_ids"]["main"], {}).get("total_views") or 0)

    hist = [h for h in hist if live(h)]
    hist.sort(key=lambda h: (h.get("category") != sc.get("category"), -views(h)))
    res = []
    for h in hist[:2]:
        res.append(dict(thumb=f"../{h['episode']}/thumbnail.png", title=h["title"], video_id=h["video_ids"]["main"]))
    return res


def playlist_link(name):
    pid = jload(STATE / "playlists.json", {}).get(name)
    return f"https://www.youtube.com/playlist?list={pid}" if pid else None


def tool_links(sc, aff):
    """state/affiliate.json "tools": [{"label", "url", "categories": ["ai", "tech", ...] or ["*"]}] – max 3, filled in
    only after the owner joins the program (empty url = not active yet)."""
    cat = sc.get("category", "")
    res = [t for t in aff.get("tools", []) if t.get("url") and (cat in t.get("categories", []) or "*" in t.get("categories", []))]
    return res[:3]


def main_description(ep, sc):
    pb = sc.get("publish", {})
    parts = [pb.get("description_hook", "").strip()]
    if sc.get("next_videos"):
        parts.append("▶ Watch next:\n" + "\n".join(f"{v['title']} – https://youtu.be/{v['video_id']}"
                                                  for v in sc["next_videos"]))
    aff = jload(STATE / "affiliate.json", {})
    tools = tool_links(sc, aff)
    shop = own_product(aff)
    if shop:
        parts.append(shop)
    if tools:
        parts.append("🔧 Tools we use & recommend:\n" + "\n".join(f"{t['label']}: {t['url']}" for t in tools))
    if aff.get("amazon_us_tag") and pb.get("affiliate"):
        tag = aff["amazon_us_tag"]
        parts.append("🛒 Gear from this video:\n" + "\n".join(
            f"{a['label']}: https://www.amazon.com/s?k={urllib.parse.quote_plus(a['q'])}&tag={tag}"
            for a in pb["affiliate"][:2]))
    try:
        parts.append(out("engine/chapters.py", ep.name).strip())
    except Exception:
        pass
    pl = playlist_link(pb.get("playlist", ""))
    tag = CONFIG["tagline"].rstrip(".")
    parts.append(f"Subscribe to {CONFIG['name']} for {tag[:1].lower() + tag[1:]}."
                 + (f"\nMore like this: {pl}" if pl else ""))
    if CONFIG.get("disclaimer"):            # e.g. fiction + AI narration disclosure (STRATEGY.md §2.7)
        parts.append(CONFIG["disclaimer"])
    if sc.get("sources"):
        parts.append("Sources:\n" + "\n".join(sc["sources"]))
    tracks = []
    for s in sc["segments"]:
        if s.get("music") and s["music"] not in tracks:
            tracks.append(s["music"])
    tracks = tracks or ["Lightless_Dawn.mp3"]
    parts.append(credit(tracks))
    parts.append(footage_line(ep))
    if aff.get("amazon_us_tag") and pb.get("affiliate"):
        parts.append("As an Amazon Associate I earn from qualifying purchases.")
    if tools:
        parts.append("Some links above are affiliate links – if you sign up, the channel may earn a commission at no extra cost to you.")
    return "\n\n".join(p for p in parts if p)[:4900]


def own_product(aff):
    """The owner's own digital products (state/affiliate.json "own": [{"label", "url"}]), rotated daily so every
    product gets seen. One line under the hook – creators watching Shorts are the buyers."""
    own = [o for o in aff.get("own", []) if o.get("url")]
    if not own:
        return ""
    o = own[datetime.date.today().toordinal() % len(own)]
    return f"{o['label']} → {o['url']}"


def short_description(ep, sc, sh):
    tags = sh.get("hashtags") or CONFIG.get("short_hashtags") or ["#shorts", "#facts"]
    if "#shorts" not in tags:
        tags = ["#shorts"] + tags
    shop = own_product(jload(STATE / "affiliate.json", {}))
    return "\n".join([sh.get("desc_line", sh["title"]), f"Full video on the channel → {CONFIG['handle']}",
                      *([shop] if shop else []), *([CONFIG["short_disclaimer"]] if CONFIG.get("short_disclaimer") else []), "",
                      credit([sh.get("music", "Dark_Fog.mp3")]), footage_line(ep), "", " ".join(tags[:5])])


LANGS = ["cs", "sk", "pl", "de", "fr", "es", "pt", "it", "nl", "sv", "tr", "ru", "uk", "ar", "hi", "id", "ja", "ko",
         "vi", "th"]


def localize(sc, up):
    """script.json "loc": {"cs": {"title": "...", "hook": "...", "shorts": {"sh1": "...", ...}}, ...} ->
    per-upload YouTube localizations. Localized description = translated hook + the English rest."""
    loc = sc.get("loc") or {}
    res = {}
    for lang, L in loc.items():
        if lang not in LANGS or not isinstance(L, dict):
            continue
        if L.get("title") and "main" in up:
            rest = up["main"]["description"]
            hook = sc.get("publish", {}).get("description_hook", "").strip()
            if hook and rest.startswith(hook) and L.get("hook"):
                rest = L["hook"].strip() + rest[len(hook):]
            res.setdefault("main", {})[lang] = {"title": L["title"], "description": rest}
        for sid, t in (L.get("shorts") or {}).items():
            if sid in up and t:
                t = t if "#shorts" in t.lower() else t + " #shorts"
                res.setdefault(sid, {})[lang] = {"title": t, "description": up[sid]["description"]}
    return res


# ------------------------------------------------------------------ PLAN.md
def stats_lines():
    """Channel numbers for the daily Telegram message (from state/stats_latest.json, refreshed at start)."""
    st = jload(STATE / "stats_latest.json", {})
    ch, vids = st.get("channel", {}), st.get("videos", [])
    if not ch:
        return []
    lines = [f"📊 Kanál: odběratelé {ch.get('subscriberCount', '?')} · zhlédnutí celkem {ch.get('viewCount', '?')}"
             f" · videí {ch.get('videoCount', '?')}"]
    top = sorted([v for v in vids if v.get("title")], key=lambda v: -int(v.get("total_views") or 0))[:3]
    if top:
        lines.append("🏆 Nejlepší: " + " · ".join(
            f"{re.sub(r' #shorts', '', v['title'], flags=re.I)[:40]} ({v.get('total_views', 0)})" for v in top))
    hours = sum(float(v.get("estimatedMinutesWatched") or 0) for v in vids) / 60
    lines.append(f"⏱ Sledováno za 28 dní: {hours:.0f} h (monetizace: 500 odběratelů + 3000 h nebo 3 mil. zhlédnutí"
                 f" Shorts = členství a Super Thanks; 1000 odběratelů + 4000 h nebo 10 mil. Shorts = reklamy)")
    return lines


def write_plan():
    ups = jload(STATE / "uploads.json", [])
    now = datetime.datetime.now(datetime.timezone.utc)
    rows = []
    for h in ups:
        if not h.get("publishAt"):
            continue
        t = datetime.datetime.fromisoformat(h["publishAt"].replace("Z", "+00:00"))
        if t > now - datetime.timedelta(days=7):
            rows.append((t, h))
    rows.sort(key=lambda r: r[0])
    nxt = next((h for t, h in rows if t > now and h["key"] == "main"), None)
    lines = [f"# Plán vydávání – {CONFIG['name']}", ""]
    if nxt:
        lines.append(f"Další video vyjde: **{prg(nxt['publishAt'])}** – {nxt['title']}")
    q = len(queued())
    lines += [f"Připravených scénářů ve frontě: **{q}**", "",
              "| Datum a čas (Praha) | Typ | Název | Odkaz |", "|---|---|---|---|"]
    for t, h in rows:
        typ = "Video" if h["key"] == "main" else "Short"
        title = re.sub(r"\s*#shorts\s*$", "", h.get("title") or "", flags=re.I)
        lines.append(f"| {prg(h['publishAt'])} | {typ} | {title} | https://youtu.be/{h['video_id']} |")
    (ROOT / ("PLAN.md" if CHANNEL == "quriosa" else f"channels/{CHANNEL}/PLAN.md")).write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------ main flow
def produce(ep, _retry=True):
    sc = json.loads((ep / "script.json").read_text(encoding="utf-8"))
    shorts = sc["shorts"][:SHORTS_PER_EP]
    name = ep.name
    step = "start"
    warnings = []
    try:
        out = ep / "out"
        resume = (out / "main.mp4").exists() and (ep / "thumbnail.png").exists() and \
            all((out / f"short_{x['id']}.mp4").exists() for x in shorts)
        if resume:
            print("resume: rendered files kept from the previous run – only upload", flush=True)
        if not resume:
            step = "hlas (TTS)"
            run("engine/tts.py", name)
            if CONFIG.get("media") == "gameplay":       # GTA 6 channel: partner gameplay instead of photos
                step = "herní záběry"
                run("engine/fetch_gameplay.py", name, timeout=4000)
            elif CONFIG.get("media") == "cartoon":      # kids channel: pre-rendered AI art library
                step = "kreslené scény"
                run("engine/fetch_cartoon.py", name)
            else:
                step = "obrázky"
                run("engine/fetch_images.py", name)
                step = "videozáběry"
                run("engine/fetch_videos.py", name)
            step = "kontrola obrázků"
            try:
                if CONFIG.get("media") not in ("gameplay", "cartoon"):  # already vetted (gameplay: frame by
                    run("engine/qa_media.py", name)                     # frame; cartoon: own art library)
            except Exception as e:
                warnings.append(f"kontrola obrázků neproběhla: {e}")
            step = "doporučená videa"
            sc = json.loads((ep / "script.json").read_text(encoding="utf-8"))
            sc["next_videos"] = pick_next_videos(ep, sc)
            jsave(ep / "script.json", sc)
            step = "střih hlavního videa"
            run("engine/build.py", "main", name, timeout=14400)
            for s in shorts:
                step = f"střih {s['id']}"
                run("engine/build.py", "short", s["id"], name)
            step = "miniatura"
            run("engine/thumb.py", name)
        step = "kontrola kvality"
        chk = subprocess.run([PY, "engine/check.py", name], cwd=ROOT, capture_output=True, text=True)
        print(chk.stdout)
        fails = [l for l in chk.stdout.splitlines() if l.startswith("FAIL")]
        hard = [l for l in fails if ("exists" in l and ("main" in l or "thumbnail" in l)) or "black" in l]
        fails = [l for l in fails if not any(f"short_{x['id']}" in l for x in sc["shorts"][SHORTS_PER_EP:])]
        if hard:
            # a bad render must not stay in out/ (it is cached between runs and would be resumed forever):
            # delete the failing files so the next run renders them again with the current code
            for l in hard:
                m = re.search(r"(main|short_\w+)\.mp4", l)
                if m:
                    (ep / "out" / m.group(0)).unlink(missing_ok=True)
                if "thumbnail" in l:
                    (ep / "thumbnail.png").unlink(missing_ok=True)
            if resume and _retry:
                print("cached render failed the quality check – rendering again: " + "; ".join(hard), flush=True)
                return produce(ep, _retry=False)
            raise RuntimeError("; ".join(hard))
        warnings += fails
        step = "popis a plán"
        times = schedule([x["id"] for x in shorts])
        pb = sc.get("publish", {})
        up = {"main": dict(file="main.mp4", thumbnail="thumbnail.png", title=sc["title"][:100],
                           description=main_description(ep, sc), tags=pb.get("tags", [])[:30],
                           publishAt=times["main"], category=CONFIG.get("yt_category", "27"))}
        for s in shorts:
            t = s["title"] if "#shorts" in s["title"].lower() else s["title"] + " #shorts"
            up[s["id"]] = dict(file=f"short_{s['id']}.mp4", title=t[:100], description=short_description(ep, sc, s),
                               tags=(s.get("tags") or pb.get("tags", [])[:8]) + ["shorts"], publishAt=times[s["id"]],
                               category=CONFIG.get("yt_category", "27"))
        for key, lm in localize(sc, up).items():
            up[key]["localizations"] = lm
        jsave(ep / "upload.json", up)
        step = "nahrání na YouTube"
        run("engine/youtube.py", "upload", name, timeout=7200)
        ids = jload(ep / "uploaded.json", {})
        if "main" not in ids:
            if limit_active():
                raise UploadLimit("YouTube upload limit")
            raise RuntimeError("hlavní video se nenahrálo")
        missing = [s["id"] for s in shorts if s["id"] not in ids]
        if missing:
            warnings.append("nenahrané Shorts " + ", ".join(missing) + " (denní limit YouTube?) – zkusí se znovu")
        step = "playlisty"
        try:
            if pb.get("playlist"):
                run("engine/youtube.py", "playlist", pb["playlist"], ids["main"])
            for s in shorts:
                if s["id"] in ids:
                    run("engine/youtube.py", "playlist", f"{CONFIG['name']} Shorts", ids[s["id"]])
        except Exception as e:
            warnings.append(f"playlist: {e}")
        step = "záznam"
        sc["status"] = "uploaded"
        jsave(ep / "script.json", sc)
        hist = jload(STATE / "history.json", [])
        hist.append(dict(episode=name, date=str(datetime.date.today()), topic=sc.get("topic"),
                         category=sc.get("category"), format=sc.get("format"), title=sc["title"],
                         video_ids=ids, why=sc.get("why", "")))
        jsave(STATE / "history.json", hist)
        write_plan()
        msg = [f"✅ {CONFIG['name']} – díl {name[:3]} hotový", f"Téma: {sc.get('topic', '')}",
               f"📺 Video: {sc['title']} – vyjde {prg(times['main'])} – https://youtu.be/{ids['main']}"]
        sh = " · ".join(f"{prg(times[s['id']])[-5:]} {re.sub(r' #shorts', '', up[s['id']]['title'], flags=re.I)}"
                        for s in shorts if s["id"] in ids)
        msg.append(f"📱 Shorts: {sh}")
        msg += stats_lines()
        q = len(queued())
        msg.append(f"🗂 Ve frontě zbývá scénářů: {q}" + (" ⚠️ docházejí!" if q < 2 else ""))
        msg.append("⚠️ Problémy: " + ("; ".join(warnings)[:600] if warnings else "žádné"))
        print("\n".join(msg))          # owner wants no routine messages – evening status covers it
        return True
    except UploadLimit:
        print("YouTube upload limit reached – rendered files are kept, the next run uploads them", flush=True)
        return False
    except Exception as e:
        traceback.print_exc()
        log_error(name, step, e)
        write_plan()
        if os.environ.get("CATCHUP") == "1":     # the automatic retry failed too -> tell the owner, one sentence
            notify(f"⚠️ {CONFIG['name']}: dnešní video se nepovedlo vyrobit. Už to opravuju, nemusíš nic dělat.")
        return False


def retry_missing():
    """Upload leftovers from earlier days (e.g. daily API quota hit after the main video) if still in the future."""
    now = datetime.datetime.now(datetime.timezone.utc)
    for d in sorted(EPISODES.iterdir()):
        up, done = jload(d / "upload.json", {}), jload(d / "uploaded.json", {})
        left = [k for k, m in up.items() if k not in done and m.get("publishAt") and
                datetime.datetime.fromisoformat(m["publishAt"].replace("Z", "+00:00")) > now + datetime.timedelta(hours=2)]
        if left and (d / "out").exists():
            try:
                run("engine/youtube.py", "upload", d.name, timeout=3600)
            except Exception as e:
                print("retry upload failed", d.name, e)


def mains_uploaded_today():
    today = datetime.datetime.utcnow().date().isoformat()
    return sum(1 for h in jload(STATE / "uploads.json", []) if h["key"] == "main" and h.get("uploaded", "")[:10] == today)


def main():
    if sys.argv[1:2] == ["plan"]:
        write_plan(); return
    if CONFIG.get("channel_id") == "PENDING":
        print("channel not connected yet – nothing to do"); return
    if PER_DAY == 0:
        print("paused by the Monday scorecard (STRATEGY.md) – nothing to do"); return
    started = time.time()
    # Catch-up runs (afternoon/evening) only make up for what the morning run missed – never more than PER_DAY a day,
    # so the YouTube upload quota and the script queue are never overused.
    catchup = os.environ.get("CATCHUP") == "1"
    want = PER_DAY - mains_uploaded_today() if catchup else PER_DAY
    if want <= 0:
        print("catch-up: today's videos are already out – nothing to do"); return
    q = queued()
    if not q and catchup:
        log_error("-", "fronta scénářů", "queue empty in catch-up run")
        notify(f"⚠️ {CONFIG['name']}: došly scénáře, dnes nevyšla všechna videa. Už to opravuju, nemusíš nic dělat.")
        sys.exit(1)
    if not q:
        print("queue empty – the catch-up run retries after the writer has finished")
        write_plan()
        sys.exit(1)
    try:
        run("engine/youtube.py", "stats", "28", timeout=600)
    except Exception:
        pass
    ok, done = True, 0
    for ep in q:                      # 2 long videos (each with 3 Shorts) per run
        if done >= want:
            break
        rendered = (ep / "out" / "main.mp4").exists()
        if limit_active() and not rendered and done == 0 and any((d / "out" / "main.mp4").exists() for d in q):
            continue          # upload limit on: first upload what is already rendered, don't render new ones
        if done and time.time() - started > 160 * 60:   # leave room before the 6 h job limit; catch-up run does the rest
            print("time limit near – next episode left for the catch-up run"); break
        r = subprocess.run([PY, "engine/variety.py", ep.name], cwd=ROOT, capture_output=True, text=True,
                           encoding="utf-8")
        if r.returncode == 1:         # too similar to recent videos -> the writer rewrites it, take the next one
            sc = jload(ep / "script.json", {})
            sc["status"], sc["rewrite_reasons"] = "rewrite", r.stdout.strip().splitlines()
            jsave(ep / "script.json", sc)
            print("variety gate: rewrite", ep.name, sc["rewrite_reasons"])
            continue
        ok = produce(ep) and ok
        done += 1
    retry_missing()
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
