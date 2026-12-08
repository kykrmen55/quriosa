"""Quriosa – YouTube upload, scheduling and analytics.

  python engine/youtube.py auth                         (local, one time) consent in browser -> secrets/token.json
  python engine/youtube.py whoami
  python engine/youtube.py upload EP                     uploads everything listed in episodes/EP/upload.json
  python engine/youtube.py stats [DAYS]                  per-video stats -> state/stats_latest.json
  python engine/youtube.py videos                        list channel uploads (id, title, status, publishAt)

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

from common import ROOT, STATE, EPISODES, ep_dir, jload, jsave

SEC = ROOT / "secrets"
CHANNEL_ID = "UC1Oen_Rlkf2AE0YHSH_YDYg"
# force-ssl is needed for replying to comments; tokens are loaded with the scopes they were granted
AUTH_SCOPES = ["https://www.googleapis.com/auth/youtube.force-ssl"]
SCOPES = ["https://www.googleapis.com/auth/youtube.upload",
          "https://www.googleapis.com/auth/youtube",
          "https://www.googleapis.com/auth/yt-analytics.readonly"]


def creds():
    raw = os.environ.get("YT_TOKEN_JSON")
    tok = SEC / "token.json"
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
                                  success_message="Hotovo – Quriosa je propojená. Okno můžeš zavřít.")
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
                   "selfDeclaredMadeForKids": False, "containsSyntheticMedia": True},
    }
    if pa:
        body["status"]["publishAt"] = pa
    req = y.videos().insert(part="snippet,status", body=body,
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
        vid = upload_one(y, f, m)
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
