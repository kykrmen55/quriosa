"""Synthesize original sound effects (no licensing issues) as 48 kHz stereo WAV."""
import numpy as np, wave
from pathlib import Path

SR = 48000
OUT = Path(__file__).resolve().parent.parent / "assets" / "sfx"
OUT.mkdir(parents=True, exist_ok=True)
rng = np.random.default_rng(7)


def t(sec):
    return np.arange(int(sec * SR)) / SR


def env(n, a=0.01, r=0.5):
    e = np.ones(n)
    na, nr = int(a * SR), int(r * SR)
    if na: e[:na] = np.linspace(0, 1, na)
    if nr: e[-nr:] *= np.linspace(1, 0, nr) ** 2
    return e


def lowpass(x, cutoff):
    # one-pole lowpass, cutoff can be array
    a = np.exp(-2 * np.pi * np.asarray(cutoff) / SR) * np.ones_like(x)
    y = np.zeros_like(x); s = 0.0
    for i in range(len(x)):
        s = (1 - a[i]) * x[i] + a[i] * s
        y[i] = s
    return y


def reverb(x, decay=2.5, wet=0.35):
    ir_t = t(decay)
    ir = rng.standard_normal(len(ir_t)) * np.exp(-ir_t * 5 / decay)
    ir[0] = 0
    y = np.convolve(x, ir)[: len(x) + len(ir) - 1]
    y = y / (np.abs(y).max() + 1e-9) * np.abs(x).max()
    out = np.zeros(len(y)); out[: len(x)] += x * (1 - wet)
    return out + y * wet


def save(name, x, stereo_spread=0.0):
    x = np.nan_to_num(x); x = x / (np.abs(x).max() + 1e-9) * 0.9
    L = x; R = np.roll(x, int(stereo_spread * SR)) if stereo_spread else x
    data = (np.stack([L, R], 1) * 32767).astype(np.int16)
    with wave.open(str(OUT / f"{name}.wav"), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(SR); w.writeframes(data.tobytes())
    print(name, round(len(x) / SR, 1), "s")


# sonar ping
tt = t(0.9)
ping = np.sin(2 * np.pi * 1180 * tt) * np.exp(-tt * 6) + 0.3 * np.sin(2 * np.pi * 2360 * tt) * np.exp(-tt * 9)
save("ping", reverb(np.concatenate([ping, np.zeros(SR)]), 3.0, 0.5), 0.012)

# deep drone (10 s, loopable feel)
tt = t(12)
dr = sum(np.sin(2 * np.pi * f * tt + p) * a for f, p, a in [(41, 0, 1), (41.7, 1, .8), (61.5, 2, .4), (82, .5, .25)])
dr *= 0.7 + 0.3 * np.sin(2 * np.pi * 0.11 * tt)
dr += lowpass(rng.standard_normal(len(tt)), 180) * 0.6
save("drone", dr * env(len(tt), 2.5, 3), 0.02)

# whoosh (filtered noise sweep)
tt = t(1.6)
n = rng.standard_normal(len(tt))
cut = 200 + 3800 * np.sin(np.pi * tt / tt[-1]) ** 2
save("whoosh", lowpass(n, cut) * np.abs(np.sin(np.pi * tt / tt[-1])) ** 1.5, 0.008)

# splash: noise burst + bubbly tail
tt = t(2.5)
sp = lowpass(rng.standard_normal(len(tt)), 2500) * np.exp(-tt * 3)
for _ in range(40):
    s0 = rng.uniform(0.1, 2.2); f0 = rng.uniform(300, 1100); bt = t(0.08)
    b = np.sin(2 * np.pi * (f0 + 4000 * bt) * bt) * np.exp(-bt * 40) * 0.25
    i = int(s0 * SR); sp[i:i + len(b)] += b[: len(sp) - i]
save("splash", sp, 0.01)

# bubbles
tt = t(4)
bu = np.zeros(len(tt))
for _ in range(70):
    s0 = rng.uniform(0, 3.8); f0 = rng.uniform(400, 1400); bt = t(0.06)
    b = np.sin(2 * np.pi * (f0 + 6000 * bt) * bt) * np.exp(-bt * 50)
    i = int(s0 * SR); bu[i:i + len(b)] += b[: len(bu) - i] * rng.uniform(.3, 1)
save("bubbles", bu + lowpass(rng.standard_normal(len(tt)), 300) * .15, 0.01)

# shimmer (glow chime)
tt = t(2.5)
sh = sum(np.sin(2 * np.pi * f * tt) * np.exp(-tt * d) for f, d in [(1567, 2.5), (2093, 3), (2637, 3.5), (3136, 4)])
save("shimmer", reverb(sh * env(len(tt), 0.05, 1.0), 2.5, 0.5), 0.015)

# boom / impact
tt = t(3)
f = 55 * np.exp(-tt * 1.2) + 28
bo = np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-tt * 1.4) + lowpass(rng.standard_normal(len(tt)), 400) * np.exp(-tt * 6) * .8
save("boom", bo, 0.0)

# whale song (gliding tonal moans)
tt = t(7)
fq = 180 + 120 * np.sin(2 * np.pi * 0.18 * tt) + 60 * np.sin(2 * np.pi * 0.05 * tt)
wh = np.sin(2 * np.pi * np.cumsum(fq) / SR) + 0.4 * np.sin(2 * np.pi * np.cumsum(fq * 2.01) / SR)
wh *= (0.5 + 0.5 * np.sin(2 * np.pi * 0.3 * tt)) ** 2
save("whale", reverb(wh * env(len(tt), 0.8, 2.0), 4.0, 0.6), 0.03)

# hull creak (metal groan)
tt = t(3.5)
fq = 70 + 25 * np.sin(2 * np.pi * 0.7 * tt) + rng.standard_normal(len(tt)).cumsum() * 0.02
saw = 2 * ((np.cumsum(fq) / SR) % 1) - 1
cr = lowpass(saw, 900) * (0.4 + 0.6 * np.abs(np.sin(2 * np.pi * 1.3 * tt))) * env(len(tt), 0.3, 1.2)
save("creak", reverb(cr, 2.0, 0.4), 0.01)

# hydrothermal vent hiss
tt = t(6)
ve = lowpass(rng.standard_normal(len(tt)), 1200) * 0.6 + lowpass(rng.standard_normal(len(tt)), 90) * 1.2
save("vent", ve * env(len(tt), 1.0, 1.5), 0.02)

# heartbeat (12 s)
tt = t(12)
hb = np.zeros(len(tt))
for beat in np.arange(0.2, 12, 1.05):
    for off, amp in [(0, 1), (0.28, 0.6)]:
        bt = t(0.18); k = np.sin(2 * np.pi * 52 * bt) * np.exp(-bt * 22) * amp
        i = int((beat + off) * SR)
        if i < len(hb): m = min(len(k), len(hb) - i); hb[i:i + m] += k[:m]
save("heartbeat", hb, 0.0)

# "bloop" style: ultra-low rising tone, sped-up character (sound design)
tt = t(6)
fq = 30 + 140 * (tt / tt[-1]) ** 2
bl = np.sin(2 * np.pi * np.cumsum(fq) / SR) * env(len(tt), 0.5, 1.5)
bl += lowpass(rng.standard_normal(len(tt)), 120) * 0.5 * env(len(tt), 1, 2)
save("bloop", reverb(bl, 3.5, 0.5), 0.0)

# ice rumble
tt = t(5)
ru = lowpass(rng.standard_normal(len(tt)), 140) * (0.5 + 0.5 * (rng.random(len(tt)) > 0.9997).cumsum() % 2)
for c in rng.uniform(0.3, 4.2, 6):
    bt = t(0.4); k = lowpass(rng.standard_normal(len(bt)), 2500) * np.exp(-bt * 12)
    i = int(c * SR); ru[i:i + len(k)] += k[: len(ru) - i] * 1.4
save("rumble", ru * env(len(tt), 0.3, 1.5), 0.02)

# click (subscribe)
tt = t(0.25)
cl = np.sin(2 * np.pi * 2200 * tt) * np.exp(-tt * 80) + np.sin(2 * np.pi * 1320 * tt) * np.exp(-tt * 30) * .5
save("click", cl, 0.0)

# riser (tension build, 3 s)
tt = t(3)
fq = 200 + 900 * (tt / tt[-1]) ** 2
ri = lowpass(rng.standard_normal(len(tt)), fq * 3) * (tt / tt[-1]) ** 2 + np.sin(2 * np.pi * np.cumsum(fq) / SR) * 0.3 * (tt / tt[-1]) ** 3
save("riser", ri, 0.01)
