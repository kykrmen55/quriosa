"""Quriosa – YouTube upload, scheduling and analytics.

  python engine/youtube.py auth                         (local, one time) consent in browser -> secrets/token.json
  python engine/youtube.py whoami
  python engine/youtube.py upload EP                     uploads everything listed in episodes/EP/upload.json
  python engine/youtube.py stats [DAYS]                  per-video stats -> state/stats_latest.json
  python engine/youtube.py videos                        list channel uploads (id, title, status, publishAt)
  python engine/youtube.py ctr                           long videos 48 h – 14 days old: views, CTR -> state/ctr_check.json
  python engine/youtube.py refresh EP                    apply episodes/EP/refresh.json {"title", "thumbnail"} to the
                                                         live main video (once per video, logged in state/refreshed.json)
  python engine/youtube.py playlist "NAME" VIDEO_ID      add a video to a topic playlist (created public if missing)

Credentials (first match wins):
  env YT_TOKEN_JSON  – the full token.json content (used in the cloud)
  secrets/token.json – local file
Never print or commit them.
"""
import datetime, json, os, sys, time
from pathlib import Path

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from common import ROOT, STATE, EPISODES, CONFIG, CHANNEL, ep_dir, jload, jsave

SEC = ROOT / "secrets"
CHANNEL_ID = CONFIG["channel_id"]
# force-ssl is needed for replying to comments; tokens are loaded with the scopes they were granted
AUTH_SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]
SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]


def creds():
    # each channel has its own token: YT_TOKEN_JSON (Quriosa), YT_TOKEN_JSON_<CHANNEL> (others)
    raw = os.environ.get("YT_TOKEN_JSON" if CHANNEL == "quriosa" else f"YT_TOKEN_JSON_{CHANNEL.upper()}")
    tok = SEC / ("token.json" if CHANNEL == "quriosa" else f"token_{CHANNEL}.json")
    if raw:
        c = Credentials.from_authorized_user_info(json.loads(raw))
    elif tok.exists():
        c = Credentials.from_authorized_user_file(str(tok))
    else:
        c = None
    if c and not c.valid and c.refresh_token:
        try:
            c.refresh(Request())
        except Exception as e:
            sys.exit(f"TOKEN_EXPIRED: YouTube access expired or was revoked ({e}). "
                     "The owner must re-run `python engine/youtube.py auth` locally and update YT_TOKEN_JSON.")
    if (not c or not c.valid) and "auth" in sys.argv:
        from google_auth_oauthlib.flow import InstalledAppFlow
        flow = InstalledAppFlow.from_client_secrets_file(str(SEC / "client_secret.json"), SCOPES + AUTH_SCOPES)
        c = flow.run_local_server(port=8791, open_browser=True, prompt="consent",
                                  success_message=f"Hotovo – {CONFIG['name']} je propojený. Okno můžeš zavřít.")
    if not c or not c.valid:
        sys.exit("NO_TOKEN: run `python engine/youtube.py auth` locally first.")
    if not raw:
        SEC.mkdir(exist_ok=True)
        tok.write_text(c.to_json())
    return c


def yt():
    return build("youtube", "v3", credentials=creds(), cache_discovery=False)


def whoami():
    for ch in yt().channels().list(part="snippet,statistics", mine=True).execute().get("items", []):
        print(ch["snippet"]["title"], ch["id"], ch["statistics"])


def retry(fn, tries=5):
    for k in range(tries):
        try:
            return fn()
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504) and k < tries - 1:
                time.sleep(5 * (k + 1)); continue
            raise


def upload_one(y, path, m):
    pa = m.get("publishAt")
    body = {
        "snippet": {"title": m["title"][:100], "description": m["description"][:5000],
                    "tags": m.get("tags", [])[:30], "categoryId": m.get("category", "27"),
                    "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": "private" if pa else m.get("privacy", "private"),
                   "selfDeclaredMadeForKids": bool(CONFIG.get("made_for_kids", False)),
                   "containsSyntheticMedia": m.get("synthetic", True)},
    }
    if pa:
        body["status"]["publishAt"] = pa
    parts = "snippet,status"
    if m.get("localizations"):          # {"cs": {"title": "...", "description": "..."}, ...}
        body["localizations"] = {k: {"title": v["title"][:100], "description": v.get("description", "")[:5000]}
                                 for k, v in m["localizations"].items() if v.get("title")}
        parts += ",localizations"
    req = y.videos().insert(part=parts, body=body,
                            media_body=MediaFileUpload(str(path), chunksize=8 * 1024 * 1024, resumable=True))
    resp = None
    while resp is None:
        try:
            _, resp = req.next_chunk()
        except HttpError as e:
            if e.resp.status in (500, 502, 503, 504):
                time.sleep(5); continue
            raise
    return resp["id"]


def upload(ep):
    ep = ep_dir(ep)
    meta = jload(ep / "upload.json", {})
    log = ep / "uploaded.json"
    done = jload(log, {})
    y = yt()
    for key, m in meta.items():
        if key in done:
            print("skip (already uploaded)", key, done[key]); continue
        f = ep / "out" / m["file"]
        if not f.exists():
            print("MISSING", f); continue
        try:
            vid = upload_one(y, f, m)
        except HttpError as e:
            print("UPLOAD_FAILED", key, e.resp.status, str(e)[:200], flush=True)
            if "quota" in str(e).lower() or "exceeded the number of videos" in str(e).lower() \
                    or "uploadlimitexceeded" in str(e).lower():
                # daily API quota or YouTube's per-channel upload limit: stop, the next run retries
                jsave(STATE / "upload_limit.json", {"hit": datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z",
                                                     "reason": str(e)[:200]})
                break
            continue
        print("uploaded", key, f"https://youtu.be/{vid}", "publishAt", m.get("publishAt"), flush=True)
        if m.get("thumbnail") and (ep / m["thumbnail"]).exists():
            try:
                retry(lambda: y.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(ep / m["thumbnail"]))).execute())
                print("  thumbnail set")
                thumbs_ok = jload(STATE / "thumbs_set.json", [])
                jsave(STATE / "thumbs_set.json", thumbs_ok + [vid])
            except HttpError as e:
                print("  thumbnail not allowed yet:", e.resp.status)
        done[key] = vid
        jsave(log, done)
    hist = jload(STATE / "uploads.json", [])
    for key, vid in done.items():
        if not any(h["video_id"] == vid for h in hist):
            hist.append(dict(episode=ep.name, key=key, video_id=vid, title=meta.get(key, {}).get("title"),
                             publishAt=meta.get(key, {}).get("publishAt"),
                             uploaded=datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z"))
    jsave(STATE / "uploads.json", hist)


def thumbs():
    """Retry custom thumbnails for every uploaded main video that does not have one yet."""
    if CONFIG.get("paused_reason") or CONFIG.get("long_per_day", 1) == 0:
        print("channel paused (STRATEGY.md) - stored thumbnails are not uploaded:", CONFIG.get("paused_reason", ""))
        return
    y = yt()
    ok = jload(STATE / "thumbs_set.json", [])
    for h in jload(STATE / "uploads.json", []):
        if h["video_id"] in ok:
            continue
        ep = EPISODES / h["episode"]
        m = jload(ep / "upload.json", {}).get(h["key"], {})
        t = ep / (m.get("thumbnail") or "")
        if not m.get("thumbnail") or not t.exists():
            continue
        try:
            y.thumbnails().set(videoId=h["video_id"], media_body=MediaFileUpload(str(t))).execute()
            ok.append(h["video_id"]); print("thumbnail set", h["video_id"])
        except HttpError as e:
            print("thumbnail not allowed yet:", h["video_id"], e.resp.status)
            if e.resp.status == 403 and "forbidden" in str(e):
                # channel not phone-verified: every other video would fail the same way - don't burn API quota
                print("custom thumbnails need a phone-verified channel (youtube.com/verify) - stopping", flush=True)
                break
    jsave(STATE / "thumbs_set.json", ok)


def videos():
    y = yt()
    up = y.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, tok = [], None
    while True:
        r = y.playlistItems().list(part="contentDetails", playlistId=up, maxResults=50, pageToken=tok).execute()
        ids += [i["contentDetails"]["videoId"] for i in r["items"]]
        tok = r.get("nextPageToken")
        if not tok:
            break
    out = []
    for i in range(0, len(ids), 50):
        r = y.videos().list(part="snippet,status,statistics,contentDetails", id=",".join(ids[i:i + 50])).execute()
        for v in r["items"]:
            out.append(dict(id=v["id"], title=v["snippet"]["title"], published=v["snippet"].get("publishedAt"),
                            privacy=v["status"]["privacyStatus"], publishAt=v["status"].get("publishAt"),
                            upload_status=v["status"].get("uploadStatus"), duration=v["contentDetails"]["duration"],
                            views=int(v["statistics"].get("viewCount", 0)), likes=int(v["statistics"].get("likeCount", 0)),
                            comments=int(v["statistics"].get("commentCount", 0))))
    return out


def stats(days=28):
    c = creds()
    ya = build("youtubeAnalytics", "v2", credentials=c, cache_discovery=False)
    end = datetime.date.today()
    start = end - datetime.timedelta(days=int(days))
    base = dict(ids="channel==MINE", startDate=str(start), endDate=str(end), dimensions="video", sort="-views",
                maxResults=200)
    r = ya.reports().query(metrics="views,estimatedMinutesWatched,averageViewDuration,averageViewPercentage,"
                                   "subscribersGained,likes,shares", **base).execute()
    cols = [h["name"] for h in r.get("columnHeaders", [])]
    rows = {row[0]: dict(zip(cols, row)) for row in r.get("rows", [])}
    try:   # impressions + CTR (not available for every channel/API version)
        r2 = ya.reports().query(metrics="videoThumbnailImpressions,videoThumbnailImpressionsClickRate", **base).execute()
        c2 = [h["name"] for h in r2.get("columnHeaders", [])]
        for row in r2.get("rows", []):
            rows.setdefault(row[0], {}).update(dict(zip(c2, row)))
    except HttpError:
        pass
    vids = {v["id"]: v for v in videos()}
    for vid, v in vids.items():
        rows.setdefault(vid, {"video": vid}).update(title=v["title"], privacy=v["privacy"], published=v["published"],
                                                     duration=v["duration"], total_views=v["views"])
    ch = yt().channels().list(part="statistics", mine=True).execute()["items"][0]["statistics"]
    res = dict(date=str(end), days=int(days), channel=ch, videos=list(rows.values()))
    jsave(STATE / "stats_latest.json", res)
    print(json.dumps(res, indent=1)[:4000])


def _iso(t):
    return datetime.datetime.fromisoformat(t.replace("Z", "+00:00"))


def ctr():
    """Main videos that went public 48 h – 14 days ago: views, impressions CTR (if the API gives it)
    and views vs. the median of the other long videos. -> state/ctr_check.json"""
    now = datetime.datetime.now(datetime.timezone.utc)
    done = {r["video_id"] for r in jload(STATE / "refreshed.json", [])}
    mains = [h for h in jload(STATE / "uploads.json", []) if h["key"] == "main"]
    live = {v["id"]: v for v in videos()}
    c = creds()
    ya = build("youtubeAnalytics", "v2", credentials=c, cache_discovery=False)
    rows = []
    for h in mains:
        v = live.get(h["video_id"])
        if not v or v["privacy"] != "public":
            continue
        pub = _iso(h.get("publishAt") or v["published"])
        age_h = (now - pub).total_seconds() / 3600
        row = dict(episode=h["episode"], video_id=h["video_id"], title=v["title"], age_h=round(age_h),
                   views=v["views"], refreshed=h["video_id"] in done)
        try:
            r = ya.reports().query(ids="channel==MINE", startDate=str(pub.date()), endDate=str(now.date()),
                                   metrics="videoThumbnailImpressions,videoThumbnailImpressionsClickRate",
                                   filters=f"video=={h['video_id']}").execute()
            if r.get("rows"):
                row["impressions"], row["ctr"] = r["rows"][0][0], r["rows"][0][1]
        except HttpError:
            pass   # CTR not exposed by the API for this channel -> use views vs. median
        rows.append(row)
    med = sorted(r["views"] for r in rows)
    med = med[len(med) // 2] if med else 0
    for r in rows:
        r["median_views"] = med
        weak = (r.get("ctr") is not None and r.get("impressions", 0) >= 300 and r["ctr"] < 4) or                (r.get("ctr") is None and len(rows) >= 4 and r["views"] < 0.5 * med)
        r["refresh_candidate"] = bool(48 <= r["age_h"] <= 336 and not r["refreshed"] and weak)
    jsave(STATE / "ctr_check.json", rows)
    print(json.dumps(rows, indent=1))


def refresh(ep):
    ep = ep_dir(ep)
    m = jload(ep / "refresh.json", {})
    vid = jload(ep / "uploaded.json", {}).get("main")
    log = jload(STATE / "refreshed.json", [])
    if not vid or not m:
        print("nothing to refresh (need uploaded.json main + refresh.json)"); return
    if any(r["video_id"] == vid for r in log):
        print("already refreshed once", vid); return
    y = yt()
    v = y.videos().list(part="snippet", id=vid).execute()["items"][0]
    sn = v["snippet"]
    old = sn["title"]
    if m.get("title"):
        body = {"id": vid, "snippet": {k: sn[k] for k in ("title", "description", "tags", "categoryId",
                                                          "defaultLanguage", "defaultAudioLanguage") if k in sn}}
        body["snippet"]["title"] = m["title"][:100]
        retry(lambda: y.videos().update(part="snippet", body=body).execute())
        print("title:", old, "->", m["title"])
    t = ep / m.get("thumbnail", "thumbnail_b.png")
    if t.exists():
        try:
            retry(lambda: y.thumbnails().set(videoId=vid, media_body=MediaFileUpload(str(t))).execute())
            print("thumbnail set", t.name)
        except HttpError as e:
            print("thumbnail not allowed:", e.resp.status)
    log.append(dict(video_id=vid, episode=ep.name, old_title=old, new_title=m.get("title") or old,
                    date=datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z"))
    jsave(STATE / "refreshed.json", log)


def delete(vid):
    """Delete a video outright - only for a bad upload (e.g. a broken script) that never went public."""
    yt().videos().delete(id=vid).execute()
    print("deleted", vid, flush=True)
    hp = STATE / "history.json"
    if hp.exists():
        hist = json.loads(hp.read_text(encoding="utf-8"))
        keep = [x for x in hist if vid not in (x.get("video_ids") or {}).values()]
        if len(keep) != len(hist):
            hp.write_text(json.dumps(keep, ensure_ascii=False, indent=1), encoding="utf-8")


def playlist(name, vid):
    y = yt()
    pls = jload(STATE / "playlists.json", {})
    pid = pls.get(name)
    if not pid:
        tok = None
        while not pid:
            r = y.playlists().list(part="snippet", mine=True, maxResults=50, pageToken=tok).execute()
            pid = next((p["id"] for p in r["items"] if p["snippet"]["title"] == name), None)
            tok = r.get("nextPageToken")
            if not tok:
                break
    created = False
    if not pid:
        created = True
        r = retry(lambda: y.playlists().insert(part="snippet,status", body={
            "snippet": {"title": name, "description": f"{name} – by {CONFIG['name']}.",
                        "defaultLanguage": "en"},
            "status": {"privacyStatus": "public"}}).execute())
        pid = r["id"]; print("created playlist", name, pid)
    pls[name] = pid
    jsave(STATE / "playlists.json", pls)
    have, tok = set(), None
    while not created:
        try:
            r = y.playlistItems().list(part="contentDetails", playlistId=pid, maxResults=50, pageToken=tok).execute()
        except HttpError as e:
            if e.resp.status != 404:
                raise
            break                           # brand-new playlist not visible yet -> it is empty
        have |= {i["contentDetails"]["videoId"] for i in r["items"]}
        tok = r.get("nextPageToken")
        if not tok:
            break
    if vid in have:
        print("already in", name); return
    body = {"snippet": {"playlistId": pid, "resourceId": {"kind": "youtube#video", "videoId": vid}}}
    for k in range(6):   # a brand-new playlist can take a few seconds to become writable
        try:
            retry(lambda: y.playlistItems().insert(part="snippet", body=body).execute()); break
        except HttpError as e:
            if e.resp.status == 404 and k < 5:
                time.sleep(10); continue
            if e.resp.status == 409:      # already in the playlist (an earlier retry succeeded) – that's fine
                break
            raise
    print("added", vid, "to", name, f"https://www.youtube.com/playlist?list={pid}")


def brand():
    """Banner + description + keywords from <state>/channel.json "branding" and <channel>/branding/banner.png."""
    y = yt()
    b = CONFIG.get("branding", {})
    me = y.channels().list(part="brandingSettings,snippet", mine=True).execute()["items"][0]
    print("channel:", me["snippet"]["title"], me["id"])
    bs = me.get("brandingSettings", {})
    ch = bs.setdefault("channel", {})
    if b.get("description"):
        ch["description"] = b["description"]
    if b.get("keywords"):
        ch["keywords"] = b["keywords"]
    ch["defaultLanguage"] = "en"
    if b.get("country"):
        ch["country"] = b["country"]
    banner = STATE.parent / "branding" / "banner.png"
    if banner.exists():
        r = retry(lambda: y.channelBanners().insert(media_body=MediaFileUpload(str(banner), mimetype="image/png")).execute())
        bs.setdefault("image", {})["bannerExternalUrl"] = r["url"]
        print("banner uploaded")
    retry(lambda: y.channels().update(part="brandingSettings", body={"id": me["id"], "brandingSettings": bs}).execute())
    print("branding updated")


if __name__ == "__main__":
    a = sys.argv[1:]
    cmd = a[0] if a else "whoami"
    if cmd == "auth":
        creds(); whoami()
    elif cmd == "whoami":
        whoami()
    elif cmd == "upload":
        upload(a[1] if len(a) > 1 else None)
    elif cmd == "thumbs":
        thumbs()
    elif cmd == "videos":
        print(json.dumps(videos(), indent=1))
    elif cmd == "stats":
        stats(a[1] if len(a) > 1 else 28)
    elif cmd == "brand":
        brand()
    elif cmd == "ctr":
        ctr()
    elif cmd == "refresh":
        refresh(a[1])
    elif cmd == "playlist":
        playlist(a[1], a[2])
    elif cmd == "delete":
        delete(a[1])
