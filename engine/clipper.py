"""GTA 6 Moments – turn partner streamers' Kick VODs into Shorts.

  CHANNEL=gta6 python engine/clipper.py scan        # find highlight moments in new GTA 6 VODs
  CHANNEL=gta6 python engine/clipper.py make 4      # render + upload the 4 best unused moments as Shorts

Only VODs in the "Grand Theft Auto VI" category are used. Sources (Kick channel slugs) are listed in
state/channel.json "sources" – add a streamer there only after they agreed (permission is kept by the owner).
Highlights = moments where the stream suddenly gets much louder than its own surroundings (shouting,
laughing, crashes, explosions). Every clip is cropped to 9:16 from the centre of the gameplay (the
streamer's webcam sits in a corner) and then checked by a face detector – clips showing a real face are dropped.
Speech is translated to English captions with Whisper.
"""
import datetime
import json
import os
import random
import re
import subprocess
import sys
import time
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from common import ROOT, STATE, EPISODES, CONFIG, jload, jsave  # noqa: E402

PY = sys.executable
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
WORK = ROOT / "tmp_clips"
FONTS = ROOT / "assets" / "fonts"
GAME = "Grand Theft Auto VI"
MAX_VODS = int(os.environ.get("MAX_VODS", "2"))
SR = 4000                       # analysis sample rate
BLOCK = 0.5                     # seconds per loudness block
BANNED = re.compile(r"(cbd|promo|\bcode\b|giveaway|gagne|concours|sorteio|cupom|çekiliş|donat|sub ?goal|casino|"
                    r"\bbet\b|betting|stake\.|crypto|onlyfans|\bpix\b|nigg|fag)", re.I)
SEXUAL = re.compile(r"(\bsex|sexy|strip ?club|stripper|strip ?tease|lap ?dance|naked|nude|nudity|boob|tits|\bporn|"
                    r"prostitut|hooker|escort|horny|\bpute|salope|seins|\bseks|çıplak|fahişe|pelad|\bputa|gostosa|"
                    r"\bnu(e|es)?\b)", re.I)
NUDE = {"FEMALE_BREAST_EXPOSED", "FEMALE_GENITALIA_EXPOSED", "MALE_GENITALIA_EXPOSED", "BUTTOCKS_EXPOSED",
        "ANUS_EXPOSED"}
HALLU = re.compile(r"(thank(s| you) for watching|subscribe to|like and subscribe|subtitles by|amara\.org)", re.I)


# ------------------------------------------------------------------ helpers
def sh(cmd, timeout=3600, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, encoding="utf-8", errors="replace", **kw)
    if r.returncode:
        raise RuntimeError(f"{cmd[0]} {cmd[1] if len(cmd) > 1 else ''} failed: {(r.stderr or r.stdout)[-600:]}")
    return r.stdout


def kick(path):
    out = sh(["curl", "-s", "--max-time", "40", "-A", UA, "-H", "Accept: application/json", "https://kick.com" + path])
    return json.loads(out)


def ytdlp(*args, timeout=3600):
    return sh([PY, "-m", "yt_dlp", "--no-progress", "--retries", "5", "-N", "8", *args], timeout=timeout)


def log_error(step, err):
    errs = jload(STATE / "errors.json", [])
    errs.append(dict(time=datetime.datetime.utcnow().isoformat(timespec="seconds") + "Z", channel=CONFIG["name"],
                     episode="clipper", step=step, error=str(err)[:500], fixed=False))
    jsave(STATE / "errors.json", errs[-30:])


# ------------------------------------------------------------------ 1) scan VODs for highlights
def loudness(url, key):
    """Loudness (dB) per BLOCK seconds of the whole VOD, streamed from the 160p rendition."""
    WORK.mkdir(exist_ok=True)
    low = WORK / f"{key}_160.mp4"
    if not low.exists():
        ytdlp("-f", "160p/worst", "-N", "16", "-o", str(low), url, timeout=4 * 3600)
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(low), "-vn", "-ac", "1", "-ar", str(SR),
                          "-f", "s16le", "-"], stdout=subprocess.PIPE)
    n = int(SR * BLOCK) * 2
    out = []
    while True:
        b = p.stdout.read(n * 240)            # 2 minutes at a time
        if not b:
            break
        a = np.frombuffer(b[: len(b) // n * n], dtype=np.int16).astype(np.float32).reshape(-1, n // 2)
        out.append(10 * np.log10((a ** 2).mean(axis=1) + 1.0))
    p.wait()
    db = np.concatenate(out) if out else np.zeros(0)
    # on-screen action: how much the centre of the picture (gameplay, not the webcam corner) changes
    q = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(low), "-an", "-vf",
                          f"fps={1 / BLOCK},crop=iw*0.6:ih*0.8:iw*0.3:ih*0.2,scale=32:18,format=gray",
                          "-f", "rawvideo", "-"], stdout=subprocess.PIPE)
    fr = np.frombuffer(q.stdout.read(), dtype=np.uint8).astype(np.float32)
    q.wait()
    low.unlink(missing_ok=True)
    fr = fr[: len(fr) // 576 * 576].reshape(-1, 576)
    mot = np.zeros(len(db))
    if len(fr) > 1:
        d = np.abs(np.diff(fr, axis=0)).mean(axis=1)
        n2 = min(len(d), len(db) - 1)
        mot[1:n2 + 1] = d[:n2]
        mot[fr[:len(db)].mean(axis=1) < 35] = 0     # dark / menu frames are not action
    return db, mot


def highlights(data, hours):
    """Times (s) of the moments that are loudest compared with their own 5-minute surroundings."""
    db, mot = data
    if len(db) < 1200:
        return []
    k = int(3 / BLOCK)
    short = np.convolve(db, np.ones(k) / k, mode="same")
    step = int(10 / BLOCK)
    coarse = np.array([np.median(db[i:i + step]) for i in range(0, len(db), step)])
    base = np.array([np.median(coarse[max(0, i - 15): i + 15]) for i in range(len(coarse))])
    base = np.repeat(base, step)[: len(db)]
    gm = float(np.median(db))
    base = np.maximum(base, gm - 2)            # silence (paused stream) must not make a normal sound look loud
    score = short - base
    k2 = int(6 / BLOCK)
    act = np.convolve(mot, np.ones(k2) / k2, mode="same")
    med, iqr = np.median(act), np.subtract(*np.percentile(act, [75, 25])) + 1e-3
    score = score + 4 * np.clip((act - med) / iqr, -1, 3)   # loud AND lots happening on screen
    score[short < gm + 4] = -99                # a highlight is loud in absolute terms too
    score[act < med * 0.5] = -99               # nothing moving -> talking, menus, pause
    score[: int(300 / BLOCK)] = -99            # skip stream intro / outro
    score[-int(180 / BLOCK):] = -99
    want = max(4, min(30, int(hours * 3)))
    picked = []
    for i in np.argsort(score)[::-1]:
        if score[i] < 5 or len(picked) >= want:
            break
        if all(abs(i - j) * BLOCK > 90 for j, _ in picked):
            picked.append((i, float(score[i])))
    return [(round(i * BLOCK, 1), round(s, 2)) for i, s in picked]


def broll_points(data, hours):
    """Many 'something is happening' times for narrated videos: most on-screen action, 40 s apart."""
    db, mot = data
    if len(db) < 600:
        return []
    k2 = int(6 / BLOCK)
    act = np.convolve(mot, np.ones(k2) / k2, mode="same")
    act[: int(180 / BLOCK)] = 0
    act[-int(120 / BLOCK):] = 0
    want = int(hours * 25)
    thr = np.percentile(act, 60)
    picked = []
    for i in np.argsort(act)[::-1]:
        if act[i] < thr or len(picked) >= want:
            break
        if all(abs(i - j) * BLOCK > 40 for j in picked):
            picked.append(i)
    return [(round(i * BLOCK, 1), round(float(act[i]), 2)) for i in picked]


def scan():
    moments = jload(STATE / "moments.json", [])
    done = set(jload(STATE / "vods_done.json", []))
    todo = []
    for src in CONFIG.get("sources", []):
        try:
            vids = kick(f"/api/v2/channels/{src}/videos")
        except Exception as e:
            print("kick list failed", src, e); continue
        for v in vids:
            cat = " ".join(c.get("name", "") for c in v.get("categories") or [])
            uuid = (v.get("video") or {}).get("uuid")
            if not uuid or v.get("is_live") or GAME not in cat or uuid in done or v.get("duration", 0) < 20 * 60000:
                continue
            todo.append((v["start_time"], src, uuid, v["duration"] / 3.6e6))
        try:                                   # clips made by viewers = moments the audience already loved
            starts = {str(v["id"]): (v["start_time"], (v.get("video") or {}).get("uuid")) for v in vids}
            have = {m["id"] for m in moments}
            for c in kick(f"/api/v2/channels/{src}/clips?sort=view&time=month").get("clips", []):
                cat = (c.get("category") or {}).get("name", "")
                st = starts.get(str(c.get("livestream_id")))
                if GAME not in cat or not st or not st[1]:
                    continue
                t0 = datetime.datetime.fromisoformat(st[0].replace(" ", "T") + "+00:00")
                t = (datetime.datetime.fromisoformat(c["created_at"].replace("Z", "+00:00")) - t0).total_seconds() - 8
                mid = f"clip-{c['id'][-10:]}"
                if t > 30 and mid not in have:
                    moments.append(dict(id=mid, src=src, vod=st[1], url=f"https://kick.com/{src}/videos/{st[1]}",
                                        start=st[0], t=round(t, 1), score=20 + min(10, c.get("views", 0) / 5),
                                        status="new", title_hint=c.get("title", "")))
        except Exception as e:
            print("kick clips failed", src, e)
    jsave(STATE / "moments.json", moments)
    todo.sort(reverse=True)
    for start, src, uuid, hours in todo[:MAX_VODS]:
        url = f"https://kick.com/{src}/videos/{uuid}"
        print(f"scan {src} {start} {hours:.1f} h", flush=True)
        try:
            data = loudness(url, uuid)
            hl = highlights(data, hours)
            br = jload(STATE / "broll.json", [])
            br += [dict(id=f"{uuid[:8]}-b{int(t)}", src=src, url=url, start=start, t=t, score=sc)
                   for t, sc in broll_points(data, hours)]
            jsave(STATE / "broll.json", br[-3000:])
        except Exception as e:
            print("  scan failed:", e)
            if "NOT_FOUND" in str(e) or "HTTP Error 404" in str(e):
                done.add(uuid)                 # VOD deleted/expired on Kick: never retry it
                jsave(STATE / "vods_done.json", sorted(done))
                continue
            log_error(f"scan {src}", e); continue
        for t, s in hl:
            moments.append(dict(id=f"{uuid[:8]}-{int(t)}", src=src, vod=uuid, url=url, start=start,
                                t=t, score=s, status="new"))
        done.add(uuid)
        print(f"  {len(hl)} moments", flush=True)
        jsave(STATE / "moments.json", moments)
        jsave(STATE / "vods_done.json", sorted(done))


# ------------------------------------------------------------------ 2) render Shorts
_model = None


def transcribe(path):
    global _model
    from faster_whisper import WhisperModel
    if _model is None:
        _model = WhisperModel(os.environ.get("WHISPER_MODEL", "small"), device="cpu", compute_type="int8")
    pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "16000", "-f", "s16le", "-"],
                         capture_output=True, timeout=300).stdout       # decode with ffmpeg (no PyAV dependency)
    audio = np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0
    segs, _ = _model.transcribe(audio, task="translate", vad_filter=True, word_timestamps=True, beam_size=3)
    out = []
    for s in segs:
        if HALLU.search(s.text) or s.no_speech_prob > 0.6 or s.avg_logprob < -0.55 or s.compression_ratio > 2.2:
            continue                      # unsure translation -> no caption rather than a wrong one
        out.append(dict(start=s.start, end=s.end, text=s.text.strip(),
                        words=[(w.start, w.end, w.word.strip()) for w in (s.words or []) if w.word.strip()]))
    return out


_nude = None


def faces(path, crop):
    """(frames with a real-looking frontal face, frames with nudity / sexual content) – 1 sampled frame per second."""
    global _nude
    import cv2
    from nudenet import NudeDetector
    if _nude is None:
        _nude = NudeDetector()
    det = cv2.CascadeClassifier(cv2.data.haarcascades + "haarcascade_frontalface_default.xml")
    tmp = WORK / "_frame.jpg"
    nude = samples = 0
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    hits = i = 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if i % int(fps) == 0:
            x0, x1 = crop(fr.shape[1], fr.shape[0])
            g = cv2.cvtColor(fr[:, x0:x1], cv2.COLOR_BGR2GRAY)
            f = det.detectMultiScale(g, scaleFactor=1.1, minNeighbors=8, minSize=(70, 70))
            hits += len(f) > 0
            cv2.imwrite(str(tmp), fr[:, x0:x1])
            found = {d["class"] for d in _nude.detect(str(tmp)) if d["score"] > 0.45}
            samples += 1
            nude += bool(found & NUDE)
        i += 1
    cap.release()
    # game characters trigger the detector now and then; a real person (full-screen webcam, IRL part)
    # is visible in most frames -> count faces only when they are there most of the time
    return (hits if hits >= max(2, 0.5 * samples) else 0), nude


def boring(path, crop):
    """Reason string if the clip is a dark or static screen (pause / menu / loading), else None."""
    import cv2
    cap = cv2.VideoCapture(str(path))
    fps = cap.get(cv2.CAP_PROP_FPS) or 30
    prev, bright, motion, i = None, [], [], 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if i % max(1, int(fps / 2)) == 0:
            x0, x1 = crop(fr.shape[1], fr.shape[0])
            g = cv2.resize(cv2.cvtColor(fr[:, x0:x1], cv2.COLOR_BGR2GRAY), (160, 160)).astype("float32")
            bright.append(g.mean())
            if prev is not None:
                motion.append(abs(g - prev).mean())
            prev = g
        i += 1
    cap.release()
    if not bright:
        return "no frames"
    if np.median(bright) < 45:
        return f"too dark ({np.median(bright):.0f})"
    if np.median(motion or [0]) < 3.5:
        return f"static screen ({np.median(motion or [0]):.1f})"
    return None


def crop_x(w, h):
    cw = int(h * 9 / 16) // 2 * 2
    x0 = (w - cw) // 2
    return x0, x0 + cw


def ass_time(t):
    t = max(0, t)
    return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"


def esc(s):
    return s.replace("\\", "").replace("{", "(").replace("}", ")")


def ass(segs, hook, src, dur, path):
    words = [w for s in segs for w in s["words"]]
    lines = []
    i = 0
    while i < len(words):
        grp = words[i:i + 3]
        start, end = grp[0][0], grp[-1][1]
        end = min(max(end, start + 0.4), start + 2.5)
        if i + 3 < len(words):
            end = min(end, words[i + 3][0])
        lines.append(f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Cap,,0,0,0,,{esc(' '.join(w[2] for w in grp)).upper()}")
        i += 3
    head = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1080
PlayResY: 1920
WrapStyle: 0

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Barlow Condensed,92,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,1,0,1,7,2,2,60,60,560,1
Style: Hook,Barlow Condensed,76,&H00000000,&H00000000,&H0000D7FF,&H0000D7FF,1,0,0,0,100,100,0,0,3,18,0,8,70,70,230,1
Style: Credit,Barlow,38,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,3,0,2,40,40,150,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 1,0:00:00.00,{ass_time(dur)},Hook,,0,0,0,,{esc(hook).upper()}
Dialogue: 1,0:00:00.00,{ass_time(dur)},Credit,,0,0,0,,GTA 6 MOMENTS  ·  clip: kick.com/{src}
"""
    path.write_text(head + "\n".join(lines) + "\n", encoding="utf-8")


FALLBACK = ["GTA 6 moment of the day", "Just another day in GTA 6", "GTA 6 gameplay moment",
            "Live GTA 6 reaction", "GTA 6 never gets boring", "Today in Leonida (GTA 6)",
            "GTA 6 chaos, live", "When GTA 6 gets loud", "This is GTA 6 right now", "GTA 6 stream highlight",
            "Leonida does not disappoint", "Pure GTA 6 madness", "GTA 6, unfiltered", "Another wild GTA 6 run",
            "GTA 6 is something else", "The loudest GTA 6 moment today", "GTA 6 live: this happened",
            "Vice City vibes (GTA 6)", "GTA 6 streamer moment", "One more GTA 6 moment"]
_USED = set()


def pick_title(segs, peak):
    cands = []
    for s in segs:
        t = re.sub(r"\s+", " ", s["text"]).strip(" .,-")
        n = len(t.split())
        if 2 <= n <= 9 and len(t) <= 52 and not BANNED.search(t):
            near = abs((s["start"] + s["end"]) / 2 - peak)
            cands.append((("!" in t or "?" in t) * 5 - near / 4 - abs(n - 5) / 2, t))
    if cands:
        q = max(cands)[1]
        q = q[0].upper() + q[1:]
        return q, f'"{q}" – GTA 6'
    if not _USED:
        _USED.update(h.get("title", "").replace(" #shorts", "") for h in jload(STATE / "history.json", [])[-40:])
    left = [f for f in FALLBACK if f not in _USED] or FALLBACK
    h = random.choice(left)
    _USED.add(h)
    return h, h


def render(m, ep):
    WORK.mkdir(exist_ok=True)
    t0, t1 = max(0, m["t"] - 22), m["t"] + 10
    raw = WORK / f"{m['id']}.mp4"
    if not raw.exists():
        ytdlp("-f", "1080p/720p/best", "--download-sections", f"*{t0:.0f}-{t1:.0f}", "-o", str(raw), m["url"],
              timeout=900)
    if SEXUAL.search(m.get("title_hint", "")):
        return None, "sexual topic (clip title)"
    hits, nude = faces(raw, crop_x)
    if hits >= 2:
        return None, f"face visible in {hits} frames"
    if nude:
        return None, f"nudity / sexual content in {nude} frames"
    dull = boring(raw, crop_x)
    if dull:
        return None, dull
    segs = transcribe(raw)
    text = " ".join(s["text"] for s in segs)
    if BANNED.search(text):
        return None, "banned topic: " + BANNED.search(text).group(0)
    if SEXUAL.search(text):
        return None, "sexual topic: " + SEXUAL.search(text).group(0)
    hook, title = pick_title(segs, m["t"] - t0)
    dur = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(raw)]))
    sub = WORK / f"{m['id']}.ass"
    ass(segs, hook, m["src"], dur, sub)
    out = ep / "out" / f"short_{m['id']}.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    subp = sub.as_posix().replace(":", "\\:")
    vf = (f"crop=trunc(ih*9/16/2)*2:ih:(iw-trunc(ih*9/16/2)*2)/2:0,scale=1080:1920:flags=lanczos,"
          f"subtitles='{subp}':fontsdir='{FONTS.as_posix().replace(':', chr(92) + ':')}'")
    sh(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-vf", vf, "-af", "loudnorm=I=-14:TP=-1.5:LRA=11",
        "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-pix_fmt", "yuv420p", "-r", "30",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)], timeout=900)
    raw.unlink(missing_ok=True)
    return dict(file=out.name, title=title, text=text), None


def slots(n):
    """Publish times: one Short every 3 h, continuing after the last scheduled one."""
    st = jload(STATE / "schedule.json", {})
    now = datetime.datetime.now(datetime.timezone.utc)
    last = datetime.datetime.fromisoformat(st["last"]) if st.get("last") else now
    t = max(last + datetime.timedelta(hours=3), now + datetime.timedelta(minutes=45))
    out = []
    for _ in range(n):
        out.append(t.replace(second=0, microsecond=0))
        t += datetime.timedelta(hours=3)
    return out


def description(m, title):
    src = m["src"]
    return (f"{title}\n\nGTA 6 gameplay moment from {src}'s live stream – watch them live: https://kick.com/{src}\n"
            f"Clip used with the streamer's permission. English captions are machine-translated.\n\n"
            f"New GTA 6 moments every day – subscribe so you don't miss the next one.\n\n"
            f"#GTA6 #GTAVI #GTA6Gameplay #GTA6Funny #Shorts\n\n"
            f"Fan channel – not affiliated with Rockstar Games or Take-Two Interactive.")


def make(n):
    moments = jload(STATE / "moments.json", [])
    now = datetime.datetime.now(datetime.timezone.utc)

    def rank(m):
        age = (now - datetime.datetime.fromisoformat(m["start"].replace(" ", "T") + "+00:00")).days
        return m["score"] - age * 0.5

    pool = sorted((m for m in moments if m["status"] == "new"), key=rank, reverse=True)
    if not pool:
        print("no unused moments – nothing to clip"); return 0
    ep = EPISODES / now.strftime("%Y%m%d-%H%M")
    meta, used = {}, []
    times = slots(n)
    for m in pool:
        if len(meta) >= n:
            break
        print("clip", m["id"], m["src"], m["t"], "score", m["score"], flush=True)
        try:
            r, why = render(m, ep)
        except Exception as e:
            print("  render failed:", e); m["status"] = "failed"; m["why"] = str(e)[:200]; continue
        if not r:
            print("  rejected:", why); m["status"] = "rejected"; m["why"] = why; continue
        key = f"s{len(meta) + 1}"
        t = r["title"] if len(r["title"]) <= 88 else r["title"][:85] + "…"
        meta[key] = dict(file=r["file"], title=t + " #shorts", description=description(m, t), category="20",
                         synthetic=False, tags=["GTA 6", "GTA VI", "GTA 6 gameplay", "GTA 6 funny moments",
                                                "GTA 6 clips", m["src"], "shorts"],
                         publishAt=times[len(meta)].isoformat().replace("+00:00", "Z"))
        used.append((key, m))
        print("  ok:", t, flush=True)
    jsave(STATE / "moments.json", moments)
    if not meta:
        return 0
    jsave(ep / "upload.json", meta)
    subprocess.run([PY, "engine/youtube.py", "upload", str(ep)], cwd=ROOT, timeout=7200)
    ids = jload(ep / "uploaded.json", {})
    for key, m in used:
        if key in ids:
            m["status"], m["video"] = "uploaded", ids[key]
        else:
            m["status"] = "new"                 # upload limit / quota – try again next run
    jsave(STATE / "moments.json", moments)
    up = [meta[k]["publishAt"] for k in meta if k in ids]
    if up:
        jsave(STATE / "schedule.json", {"last": max(up).replace("Z", "+00:00")})
        hist = jload(STATE / "history.json", [])
        hist += [dict(date=str(datetime.date.today()), id=ids[k], title=meta[k]["title"], src=m["src"],
                      publishAt=meta[k]["publishAt"]) for k, m in used if k in ids]
        jsave(STATE / "history.json", hist)
        try:
            for k in ids:
                subprocess.run([PY, "engine/youtube.py", "playlist", "Best GTA 6 Moments", ids[k]], cwd=ROOT, timeout=120)
        except Exception as e:
            print("playlist:", e)
    print(f"uploaded {len(up)} of {len(meta)} Shorts")
    return len(up)


# ------------------------------------------------------------------ 3) daily long video: ranked best-of
def crop_wide(w, h):
    return int(w * 0.21), w            # right part of the frame – the webcam sits top-left


def segment(m, rank, ep):
    """One 16:9 ranked segment (webcam region cut away) or (None, reason)."""
    WORK.mkdir(exist_ok=True)
    t0, t1 = max(0, m["t"] - 24), m["t"] + 12
    raw = WORK / f"w_{m['id']}.mp4"
    if not raw.exists():
        ytdlp("-f", "1080p/720p/best", "--download-sections", f"*{t0:.0f}-{t1:.0f}", "-o", str(raw), m["url"],
              timeout=900)
    if SEXUAL.search(m.get("title_hint", "")):
        return None, "sexual topic"
    hits, nude = faces(raw, crop_wide)
    if hits >= 2 or nude:
        return None, f"faces {hits} / nudity {nude}"
    dull = boring(raw, crop_wide)
    if dull:
        return None, dull
    segs = transcribe(raw)
    text = " ".join(x["text"] for x in segs)
    if BANNED.search(text) or SEXUAL.search(text):
        return None, "banned / sexual topic"
    dur = float(sh(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(raw)]))
    words = [w for x in segs for w in x["words"]]
    lines, i = [], 0
    while i < len(words):
        grp = words[i:i + 5]
        st, en = grp[0][0], min(grp[-1][1] + 0.3, grp[0][0] + 3)
        lines.append(f"Dialogue: 0,{ass_time(st)},{ass_time(en)},Cap,,0,0,0,,{esc(' '.join(w[2] for w in grp))}")
        i += 5
    sub = WORK / f"w_{m['id']}.ass"
    sub.write_text(f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1920
PlayResY: 1080

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Cap,Barlow,56,&H00FFFFFF,&H00FFFFFF,&H00000000,&H80000000,1,0,0,0,100,100,0,0,1,5,1,2,120,120,70,1
Style: Rank,Barlow Condensed,150,&H00FFFFFF,&H00FFFFFF,&H00000000,&H0000D7FF,1,0,0,0,100,100,0,0,3,14,0,7,50,50,40,1
Style: Credit,Barlow,34,&H00FFFFFF,&H00FFFFFF,&H00000000,&H64000000,1,0,0,0,100,100,0,0,1,3,0,9,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 1,0:00:00.00,{ass_time(dur)},Credit,,0,0,0,,clip: kick.com/{m['src']}
""" + "\n".join(lines) + "\n", encoding="utf-8")
    out = WORK / f"seg_{m['id']}.mp4"
    subp = sub.as_posix().replace(":", "\\:")
    vf = (f"crop=trunc(iw*0.79/2)*2:trunc(iw*0.79*9/16/2)*2:iw-trunc(iw*0.79/2)*2:ih-trunc(iw*0.79*9/16/2)*2,"
          f"scale=1920:1080:flags=lanczos,setsar=1,fps=30,"
          f"subtitles='{subp}':fontsdir='{FONTS.as_posix().replace(':', chr(92) + ':')}'")
    sh(["ffmpeg", "-y", "-v", "error", "-i", str(raw), "-vf", vf, "-af", "loudnorm=I=-15:TP=-1.5:LRA=11,aresample=48000",
        "-ac", "2", "-c:v", "libx264", "-preset", "medium", "-crf", "21", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", str(out)], timeout=900)
    raw.unlink(missing_ok=True)
    return dict(file=out, dur=dur, hook=pick_title(segs, m["t"] - t0)[0], src=m["src"]), None


def card(text, sub, path, secs=3.0):
    from PIL import Image, ImageDraw, ImageFont
    w, h = 1920, 1080
    y = np.linspace(0, 1, h)[:, None, None]
    a, b = np.array([25, 10, 60]), np.array([215, 40, 150])
    im = Image.fromarray(np.broadcast_to(a + (b - a) * y, (h, w, 3)).astype("uint8"))
    d = ImageDraw.Draw(im)
    d.text((w // 2, h // 2 - 40), text, font=ImageFont.truetype(str(FONTS / "BarlowCondensed-Bold.ttf"), 170),
           fill="white", anchor="mm", stroke_width=6, stroke_fill=(20, 0, 40))
    d.text((w // 2, h // 2 + 110), sub, font=ImageFont.truetype(str(FONTS / "Barlow-Bold.ttf"), 64),
           fill=(255, 220, 90), anchor="mm")
    png = path.with_suffix(".png")
    im.save(png)
    sh(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-t", str(secs), "-i", str(png), "-f", "lavfi", "-t", str(secs),
        "-i", "anullsrc=r=48000:cl=stereo", "-vf", "fps=30,format=yuv420p", "-c:v", "libx264", "-crf", "21",
        "-c:a", "aac", "-b:a", "160k", "-shortest", str(path)])
    return png


def thumbnail(seg_file, big, small, path):
    """Most colourful, sharpest frame of the #1 moment + big text."""
    import cv2
    from PIL import Image, ImageDraw, ImageFont, ImageEnhance
    cap = cv2.VideoCapture(str(seg_file))
    best, bs, i = None, -1, 0
    while True:
        ok, fr = cap.read()
        if not ok:
            break
        if i % 10 == 0 and i > 60:
            g = cv2.cvtColor(fr, cv2.COLOR_BGR2GRAY)
            sc = cv2.Laplacian(g, cv2.CV_64F).var() ** 0.5 + cv2.cvtColor(fr, cv2.COLOR_BGR2HSV)[..., 1].mean()
            if sc > bs:
                best, bs = fr, sc
        i += 1
    cap.release()
    im = Image.fromarray(cv2.cvtColor(best, cv2.COLOR_BGR2RGB)).resize((1280, 720))
    im = ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.25)).enhance(1.35)
    d = ImageDraw.Draw(im, "RGBA")
    d.rectangle([0, 470, 1280, 720], fill=(0, 0, 0, 120))
    d.text((40, 590), big, font=ImageFont.truetype(str(FONTS / "BarlowCondensed-Bold.ttf"), 150), fill="white",
           anchor="lm", stroke_width=8, stroke_fill="black")
    d.rounded_rectangle([40, 40, 40 + 24 * len(small) + 40, 120], 14, fill=(255, 215, 0, 255))
    d.text((60, 80), small, font=ImageFont.truetype(str(FONTS / "BarlowCondensed-Bold.ttf"), 62), fill="black", anchor="lm")
    im.save(path)


LONG_TITLES = ["Best GTA 6 Moments of the Day #{n}", "GTA 6 Funniest Streamer Moments #{n}",
               "Top {k} GTA 6 Moments Today (#{n})", "GTA 6 Moments You Missed Today #{n}",
               "Craziest GTA 6 Moments – Day {n}", "GTA 6 Highlights: Top {k} Moments #{n}"]


def compile_long(target=16):
    moments = jload(STATE / "moments.json", [])
    now = datetime.datetime.now(datetime.timezone.utc)
    fresh = [m for m in moments if not m.get("long") and m["status"] != "rejected" and
             (now - datetime.datetime.fromisoformat(m["start"].replace(" ", "T") + "+00:00")).days <= 6]
    fresh.sort(key=lambda m: m["score"], reverse=True)
    if len(fresh) < 8:
        print(f"only {len(fresh)} fresh moments – no long video today"); return 0
    n = len(jload(STATE / "long_history.json", [])) + 1
    ep = EPISODES / f"long-{n:03d}"
    (ep / "out").mkdir(parents=True, exist_ok=True)
    picked = []
    for m in fresh:
        if len(picked) >= target:
            break
        print("segment", m["id"], m["score"], flush=True)
        try:
            r, why = segment(m, 0, ep)
        except Exception as e:
            print("  failed:", e); m["long"] = "failed"; continue
        m["long"] = str(now.date())
        if not r:
            print("  rejected:", why); m["long"] = "rejected"; continue
        picked.append((m, r))
    jsave(STATE / "moments.json", moments)
    if len(picked) < 8:
        print("too few usable moments for a long video"); return 0
    # renumber: weakest first, best last (#1 at the end keeps people watching)
    k = len(picked)
    order = list(reversed(picked))
    files, chapters, t = [], [], 3.0
    intro = WORK / "intro.mp4"
    card(f"TOP {k} GTA 6 MOMENTS", "streamer clips of the day", intro)
    files.append(intro)
    for idx, (m, r) in enumerate(order):
        rank = k - idx
        rc = WORK / f"rank_{rank:02d}.mp4"
        card(f"#{rank}", r["hook"][:42], rc, 1.5)
        files += [rc, r["file"]]
        chapters.append(f"{int(t // 60)}:{int(t % 60):02d} #{rank} {r['hook'][:60]} (kick.com/{m['src']})")
        t += 1.5 + r["dur"]
    outro = WORK / "outro.mp4"
    card("SUBSCRIBE", "new GTA 6 moments every day", outro, 4)
    files.append(outro)
    lst = WORK / "concat.txt"
    lst.write_text("".join(f"file '{f.as_posix()}'\n" for f in files), encoding="utf-8")
    sh(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "libx264", "-preset",
        "medium", "-crf", "21", "-pix_fmt", "yuv420p", "-r", "30", "-c:a", "aac", "-b:a", "160k", "-ar", "48000",
        "-movflags", "+faststart", str(ep / "out" / "main.mp4")], timeout=3600)
    title = random.choice(LONG_TITLES).format(n=n, k=k)
    thumbnail(picked[0][1]["file"], f"TOP {k}", "GTA 6 MOMENTS", ep / "thumbnail.png")
    srcs = sorted({m["src"] for m, _ in picked})
    desc = (f"The best GTA 6 moments from today's live streams, ranked from #{k} to #1.\n\n"
            + "0:00 Intro\n" + "\n".join(chapters) + "\n\n"
            + "Streamers (clips used with permission – go follow them):\n"
            + "\n".join(f"• https://kick.com/{s}" for s in srcs)
            + "\n\nEnglish captions are machine-translated.\nNew GTA 6 Shorts every day and a new ranking every day "
              "– subscribe so you don't miss it.\n\n#GTA6 #GTAVI #GTA6Gameplay #GTA6FunnyMoments\n\n"
              "Fan channel – not affiliated with Rockstar Games or Take-Two Interactive.")
    pa = (now + datetime.timedelta(hours=1)).replace(minute=0, second=0, microsecond=0)
    jsave(ep / "upload.json", {"main": dict(file="main.mp4", thumbnail="thumbnail.png", title=title, description=desc,
                                            category="20", synthetic=False, publishAt=pa.isoformat().replace("+00:00", "Z"),
                                            tags=["GTA 6", "GTA VI", "GTA 6 funny moments", "GTA 6 gameplay",
                                                  "GTA 6 highlights", "GTA 6 best moments", "GTA 6 streamers"] + srcs)})
    subprocess.run([PY, "engine/youtube.py", "upload", str(ep)], cwd=ROOT, timeout=7200)
    ids = jload(ep / "uploaded.json", {})
    for f in list(WORK.glob("seg_*.mp4")) + list(WORK.glob("rank_*.*")):
        f.unlink()
    if "main" in ids:
        jsave(STATE / "long_history.json", jload(STATE / "long_history.json", []) +
              [dict(date=str(now.date()), id=ids["main"], title=title, publishAt=pa.isoformat())])
        h = jload(STATE / "history.json", [])
        jsave(STATE / "history.json", h + [dict(date=str(now.date()), id=ids["main"], title=title, long=True,
                                                publishAt=pa.isoformat().replace("+00:00", "Z"))])
        try:
            subprocess.run([PY, "engine/youtube.py", "playlist", "GTA 6 Best Moments – Daily Top", ids["main"]],
                           cwd=ROOT, timeout=120)
        except Exception as e:
            print("playlist:", e)
        print("long video uploaded", ids["main"])
        return 1
    print("long video not uploaded (limit?) – will retry next run")
    for m, _ in picked:
        m["long"] = None
    jsave(STATE / "moments.json", moments)
    return 0


if __name__ == "__main__":
    a = sys.argv[1:]
    cmd = a[0] if a else "scan"
    try:
        if cmd == "scan":
            scan()
        elif cmd == "long":
            compile_long(int(a[1]) if len(a) > 1 else 16)
        elif cmd == "make":
            make(int(a[1]) if len(a) > 1 else 4)
        elif cmd == "test":                       # render one moment locally without uploading
            ms = jload(STATE / "moments.json", [])
            m = next(x for x in ms if x["status"] == "new")
            print(render(m, EPISODES / "test"))
    except Exception as e:
        log_error(cmd, e)
        raise
