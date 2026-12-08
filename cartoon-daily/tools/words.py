"""Voice finishing + word timings for a cartoon short.

  python words.py shorts/<slug>  [--wps 3.7] [--model small]

Reads   <slug>/voice/raw.wav and <slug>/script.txt
Writes  <slug>/voice/voice.wav   (pauses tightened to <= 0.22 s, tempo set so speech runs at --wps words/s, 48 kHz, -16 LUFS)
        <slug>/words.json        [{w, s, e}] one entry per SCRIPT word (Whisper times mapped onto the script's own spelling)
        <slug>/voice/stats.json  duration, words/s, Whisper word error vs the script
Needs: ffmpeg, `pip install faster-whisper soundfile numpy` (CPU is fine: ~20 s for a 60 s short).
"""
import argparse, difflib, json, os, re, subprocess, sys
import numpy as np
import soundfile as sf

ap = argparse.ArgumentParser()
ap.add_argument("short"); ap.add_argument("--wps", type=float, default=3.7)
ap.add_argument("--model", default="small"); ap.add_argument("--model-dir", default=os.environ.get("WHISPER_DIR"))
ap.add_argument("--max-tempo", type=float, default=1.25)
ap.add_argument("--keep-pauses", action="store_true", help="directed voice: keep every pause as recorded")
ap.add_argument("--hold", default="", help="comedy beats: word[#n]:seconds,... = the pause before that script word is at least this long")
a = ap.parse_args()
D = a.short
raw, script = os.path.join(D, "voice", "raw.wav"), open(os.path.join(D, "script.txt"), encoding="utf-8").read()
words_script = script.split()

# ---- 1. tighten pauses (every silence > 0.22 s becomes 0.12-0.22 s) ----
y, sr = sf.read(raw, dtype="float32", always_2d=False)
if y.ndim > 1: y = y.mean(1)
hop = int(0.005 * sr); n = len(y) // hop
db = 20 * np.log10(np.sqrt(np.array([np.mean(y[i * hop:(i + 1) * hop] ** 2) for i in range(n)]) + 1e-12))
quiet = db < np.percentile(db, 95) - 38
out, pos, i = [], 0, 0
xf = int(0.012 * sr)
while i < n:
    if quiet[i]:
        j = i
        while j < n and quiet[j]: j += 1
        dur = (j - i) * hop / sr
        if dur > 0.22 and i > 0 and j < n and not a.keep_pauses:
            keep = min(0.22, 0.12 + 0.1 * (dur - 0.22) / 0.6)
            a0, a1 = i * hop, j * hop
            cut0 = a0 + int(keep / 2 * sr); cut1 = a1 - int(keep / 2 * sr)
            out.append(y[pos:cut0]); pos = cut1
        i = j
    else: i += 1
out.append(y[pos:])
yt = np.concatenate(out)
tmp = os.path.join(D, "voice", "_tight.wav"); sf.write(tmp, yt, sr)

# ---- 2. tempo to the target pace (pitch kept: ffmpeg atempo) ----
dur_t = len(yt) / sr
tempo = min(a.max_tempo, max(1.0, dur_t / (len(words_script) / a.wps)))
voice = os.path.join(D, "voice", "voice.wav")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", tmp, "-af", f"atempo={tempo:.4f},loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000", "-ac", "1", voice], check=True)
os.remove(tmp)

# ---- 3. word times (faster-whisper) mapped onto the script words ----
from faster_whisper import WhisperModel
m = WhisperModel(a.model, device="cpu", compute_type="int8", download_root=a.model_dir)
pcm = subprocess.run(["ffmpeg", "-v", "error", "-i", voice, "-ac", "1", "-ar", "16000", "-f", "f32le", "-"], capture_output=True).stdout
audio16 = np.frombuffer(pcm, np.float32).copy()  # decode with ffmpeg (avoids PyAV version clashes)
segs, _ = m.transcribe(audio16, language="en", word_timestamps=True, vad_filter=False)
hyp = [{"w": w.word.strip(), "s": w.start, "e": w.end} for s in segs for w in s.words]
norm = lambda s: re.sub(r"[^a-z0-9']", "", s.lower())
A, B = [norm(w) for w in words_script], [norm(h["w"]) for h in hyp]
sm = difflib.SequenceMatcher(a=A, b=B, autojunk=False)
times = [None] * len(A)
for tag, i1, i2, j1, j2 in sm.get_opcodes():
    if tag == "equal":
        for k in range(i2 - i1): times[i1 + k] = (hyp[j1 + k]["s"], hyp[j1 + k]["e"])
    elif tag == "replace" and j2 > j1:  # spread the hypothesis span over the script words
        s0, e0 = hyp[j1]["s"], hyp[j2 - 1]["e"]
        for k in range(i2 - i1): times[i1 + k] = (s0 + (e0 - s0) * k / (i2 - i1), s0 + (e0 - s0) * (k + 1) / (i2 - i1))
# fill gaps (deleted words) by interpolation
for k in range(len(times)):
    if times[k] is None:
        prv = next((times[j][1] for j in range(k - 1, -1, -1) if times[j]), 0.0)
        nxt = next((times[j][0] for j in range(k + 1, len(times)) if times[j]), prv + 0.3)
        times[k] = (prv, max(prv + 0.05, nxt))
words = [{"w": w, "s": round(t[0], 3), "e": round(t[1], 3)} for w, t in zip(words_script, times)]
# ---- 4. comedy beats: stretch the pause before chosen words (silence inserted, later times shifted) ----
if a.hold:
    yv, srv = sf.read(voice, dtype="float32")
    norm2 = lambda w: re.sub(r"[^a-z0-9']", "", w.lower())
    for item in [h for h in a.hold.split(",") if h]:
        key, sec = item.rsplit(":", 1); sec = float(sec)
        name, nth = (key.split("#") + ["1"])[:2]
        idx = [k for k, w in enumerate(words) if norm2(w["w"]) == norm2(name)][int(nth) - 1]
        prev_e = words[idx - 1]["e"] if idx else 0.0
        gap = words[idx]["s"] - prev_e
        if gap >= sec: continue
        at = prev_e + gap / 2; add = sec - gap; k0 = int(at * srv)
        yv = np.concatenate([yv[:k0], np.zeros(int(add * srv), np.float32), yv[k0:]])
        for w in words[idx:]: w["s"] = round(w["s"] + add, 3); w["e"] = round(w["e"] + add, 3)
        print(f"hold before '{words[idx]['w']}': {gap:.2f}s -> {sec:.2f}s")
    sf.write(voice, yv, srv)
json.dump(words, open(os.path.join(D, "words.json"), "w"), indent=0)
errs = sum(max(i2 - i1, j2 - j1) for tag, i1, i2, j1, j2 in sm.get_opcodes() if tag != "equal")
d = sf.info(voice).duration
st = {"duration": round(d, 2), "tempo": round(tempo, 3), "words": len(A), "wps": round(len(A) / d, 2), "wer": round(errs / len(A), 3)}
json.dump(st, open(os.path.join(D, "voice", "stats.json"), "w"), indent=1)
print(st)
