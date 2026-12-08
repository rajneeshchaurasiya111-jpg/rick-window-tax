"""Measure vertical Shorts: stats, word-timed transcript, cuts, loudness, colour, motion, contact sheets.

usage: python -I measure_shorts.py <meta_dir> <vid_dir> <out_dir> [--only id1,id2]

meta_dir: yt-dlp output with <id>.info.json and <id>.en*.vtt (auto captions give word timings)
vid_dir:  <id>.mp4 low-res copies
out_dir:  writes <id>.json, txt/<id>.txt, sheets/<id>_sheet.jpg, sheets/<id>_hook.jpg, summary.json

Measures (all labelled "measured" in the report):
  duration, views, likes, comments, like/view, comment/view
  words, words per second (over whole short and over speech span), words in first 3 s, first line, last line
  cuts (tools/cuts.py: hard cuts + short dissolves), cuts/min, median/mean/max shot length, time of first cut
  loudness: integrated LUFS, loudness range LU, true peak dBTP
  colour per sampled frame (1 fps, 90x160): brightness (HSV V 0-255), saturation (HSV S 0-255),
    colourfulness (Hasler-Suesstrunk), warmth (mean R - mean B), contrast (std of luma)
  motion: mean absolute luma difference between frames 0.25 s apart, excluding pairs that span a cut
"""
import subprocess, sys, os, re, json, glob, statistics, math
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from cuts import cuts as detect_cuts
from PIL import Image, ImageDraw, ImageFont, ImageStat

meta_dir, vid_dir, out_dir = sys.argv[1], sys.argv[2], sys.argv[3]
only = None
if "--only" in sys.argv:
    only = set(sys.argv[sys.argv.index("--only") + 1].split(","))
for d in ("txt", "sheets", "json"):
    os.makedirs(os.path.join(out_dir, d), exist_ok=True)
try:
    font = ImageFont.truetype("C:/Windows/Fonts/arialbd.ttf", 16)
except Exception:
    font = ImageFont.load_default()


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace")


def ts(h, m, s):
    return int(h) * 3600 + int(m) * 60 + float(s)


def vtt_words(path):
    """Return [(t, word)] using inline word timings when present, else cue start times."""
    words, last_cue = [], None
    txt = open(path, encoding="utf-8").read()
    has_timed = "<c>" in txt
    for block in txt.split("\n\n"):
        lines = block.strip().split("\n")
        m = None
        for i, l in enumerate(lines):
            m = re.match(r"(\d\d):(\d\d):(\d\d\.\d+) --> (\d\d):(\d\d):(\d\d\.\d+)", l)
            if m:
                body = lines[i + 1:]
                break
        if not m:
            continue
        start = ts(*m.groups()[:3])
        timed = [b for b in body if "<c>" in b or re.search(r"<\d\d:\d\d", b)]
        if timed:  # rolling auto-caption line with word timings
            line = timed[-1]
            first = re.split(r"<\d\d:\d\d:\d\d\.\d+>", line)[0]
            first = re.sub(r"<[^>]+>", "", first).strip()
            if first:
                for w in first.split():
                    words.append((start, w))
            for tm, w in re.findall(r"<(\d\d:\d\d:\d\d\.\d+)><c>\s*([^<]*)</c>", line):
                h, mi, s = tm.split(":")
                for ww in w.split():
                    words.append((ts(h, mi, s), ww))
        elif not has_timed:
            clean = " ".join(re.sub(r"<[^>]+>", "", b).strip() for b in body).strip()
            if clean and clean != last_cue and not any(re.search(r"<\d\d:", b) for b in body):
                # plain cues (manual subs) - skip duplicates of rolling captions
                if not words or start >= words[-1][0]:
                    for w in clean.split():
                        words.append((start, w))
            last_cue = clean
    # de-duplicate consecutive identical (t, w)
    out = []
    for t, w in words:
        if out and out[-1] == (t, w):
            continue
        out.append((t, w))
    return out


def colour_stats(img):
    im = img.convert("RGB")
    r, g, b = [list(c.get_flattened_data()) for c in im.split()]
    n = len(r)
    rg = [r[i] - g[i] for i in range(n)]
    yb = [0.5 * (r[i] + g[i]) - b[i] for i in range(n)]
    cf = math.sqrt(statistics.pstdev(rg) ** 2 + statistics.pstdev(yb) ** 2) + 0.3 * math.sqrt(statistics.mean(rg) ** 2 + statistics.mean(yb) ** 2)
    hsv = im.convert("HSV")
    _, s, v = ImageStat.Stat(hsv).mean
    luma = ImageStat.Stat(im.convert("L"))
    return dict(bright=v, sat=s, colourful=cf, warmth=statistics.mean(r) - statistics.mean(b), contrast=luma.stddev[0])


def sheet(paths, labels, path, cols, w, h):
    rows = (len(paths) + cols - 1) // cols
    im = Image.new("RGB", (cols * w, rows * h), "black")
    d = ImageDraw.Draw(im)
    for i, (f, lab) in enumerate(zip(paths, labels)):
        fr = Image.open(f).convert("RGB").resize((w, h))
        x, y = (i % cols) * w, (i // cols) * h
        im.paste(fr, (x, y))
        d.rectangle([x, y, x + 44, y + 19], fill="black")
        d.text((x + 3, y + 1), lab, fill="yellow", font=font)
    im.save(path, quality=82)


summary = {}
for v in sorted(glob.glob(os.path.join(vid_dir, "*.mp4"))):
    vid = os.path.basename(v)[:-4]
    if ".f" in vid or (only and vid not in only):
        continue
    info_p = os.path.join(meta_dir, vid + ".info.json")
    info = json.load(open(info_p, encoding="utf-8")) if os.path.exists(info_p) else {}
    dur = float(run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", v]).stdout.strip())
    wh = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height,r_frame_rate", "-of", "csv=p=0", v]).stdout.strip()
    # cuts
    cuts = detect_cuts(v)[0]
    cuts = [c for c in cuts if 0.2 < c < dur - 0.2]
    shots = [b - a for a, b in zip([0] + cuts, cuts + [dur])]
    # loudness
    r = run(["ffmpeg", "-hide_banner", "-i", v, "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"])
    I = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    LRA = re.findall(r"LRA:\s+([\d.]+) LU", r.stderr)
    TP = re.findall(r"Peak:\s+(-?[\d.]+) dBFS", r.stderr)
    # frames: colour at 1 fps (small), motion at 4 fps (small gray)
    tmp = os.path.join(out_dir, "frames", vid)
    os.makedirs(tmp, exist_ok=True)
    for f in glob.glob(os.path.join(tmp, "*.jpg")):
        os.remove(f)
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", v, "-vf", "fps=4,scale=90:160", "-q:v", "3", os.path.join(tmp, "m_%05d.jpg")])
    mf = sorted(glob.glob(os.path.join(tmp, "m_*.jpg")))
    cols = []
    for i, f in enumerate(mf):
        if i % 4 == 2:
            cols.append(colour_stats(Image.open(f)))
    motion = []
    prev = None
    for i, f in enumerate(mf):
        cur = list(Image.open(f).convert("L").get_flattened_data())
        t = i / 4
        if prev is not None and not any(t - 0.3 <= c <= t + 0.05 for c in cuts):
            motion.append(sum(abs(a - b) for a, b in zip(cur, prev)) / len(cur))
        prev = cur
    # sheets: 1 frame / 2 s overview, first 3 s at 4 fps hook
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", v, "-vf", "fps=1/2,scale=180:320", "-q:v", "4", os.path.join(tmp, "o_%04d.jpg")])
    of = sorted(glob.glob(os.path.join(tmp, "o_*.jpg")))
    sheet(of, [f"{i*2+1}s" for i in range(len(of))], os.path.join(out_dir, "sheets", vid + "_sheet.jpg"), cols=10, w=180, h=320)
    run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-t", "3", "-i", v, "-vf", "fps=4,scale=270:480", "-q:v", "3", os.path.join(tmp, "h_%04d.jpg")])
    hf = sorted(glob.glob(os.path.join(tmp, "h_*.jpg")))[:12]
    sheet(hf, [f"{i*0.25:.2f}" for i in range(len(hf))], os.path.join(out_dir, "sheets", vid + "_hook.jpg"), cols=6, w=270, h=480)
    # transcript
    vtts = sorted(glob.glob(os.path.join(meta_dir, vid + ".en*.vtt")), key=lambda p: ("orig" not in p, len(p)))
    words = vtt_words(vtts[0]) if vtts else []
    text = " ".join(w for _, w in words)
    span = (words[-1][0] - words[0][0]) if len(words) > 1 else None
    first3 = [w for t, w in words if t < 3.0]
    sents = [s for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    s = dict(
        id=vid, title=info.get("title"), channel=info.get("channel"), uploader_id=info.get("uploader_id"),
        subs=info.get("channel_follower_count"), upload=info.get("upload_date"),
        views=info.get("view_count"), likes=info.get("like_count"), comments=info.get("comment_count"),
        res=wh, dur=round(dur, 2),
        like_per_view=round(info["like_count"] / info["view_count"] * 100, 2) if info.get("like_count") and info.get("view_count") else None,
        comment_per_k=round(info["comment_count"] / info["view_count"] * 1000, 2) if info.get("comment_count") and info.get("view_count") else None,
        cuts=len(cuts), cuts_per_min=round(len(cuts) / (dur / 60), 1),
        median_shot=round(statistics.median(shots), 2), mean_shot=round(statistics.mean(shots), 2), max_shot=round(max(shots), 2),
        first_cut=round(cuts[0], 2) if cuts else None,
        lufs=float(I[-1]) if I else None, lra=float(LRA[-1]) if LRA else None, true_peak=float(TP[-1]) if TP else None,
        bright=round(statistics.mean(c["bright"] for c in cols), 1) if cols else None,
        sat=round(statistics.mean(c["sat"] for c in cols), 1) if cols else None,
        colourful=round(statistics.mean(c["colourful"] for c in cols), 1) if cols else None,
        warmth=round(statistics.mean(c["warmth"] for c in cols), 1) if cols else None,
        contrast=round(statistics.mean(c["contrast"] for c in cols), 1) if cols else None,
        motion=round(statistics.mean(motion), 2) if motion else None,
        motion_still_share=round(sum(1 for m in motion if m < 1.0) / len(motion), 2) if motion else None,
        words=len(words), wps=round(len(words) / dur, 2) if words else None,
        wps_speech=round(len(words) / span, 2) if span else None,
        speech_start=round(words[0][0], 2) if words else None,
        speech_end_gap=round(dur - words[-1][0], 2) if words else None,
        words_first3=len(first3), first3=" ".join(first3),
        first_line=sents[0][:200] if sents else "", last_words=" ".join(w for _, w in words[-14:]),
        cut_times=[round(c, 2) for c in cuts], transcript=text,
        tags=info.get("tags"), description=(info.get("description") or "")[:500],
    )
    summary[vid] = s
    json.dump(s, open(os.path.join(out_dir, "json", vid + ".json"), "w"), indent=1)
    with open(os.path.join(out_dir, "txt", vid + ".txt"), "w", encoding="utf-8") as o:
        o.write(f"TITLE: {s['title']}\nID: {vid}\nCHANNEL: {s['channel']} ({s['uploader_id']}) subs {s['subs']}\nUPLOAD: {s['upload']}\nDURATION: {s['dur']}s\n")
        o.write(f"VIEWS: {s['views']} LIKES: {s['likes']} COMMENTS: {s['comments']}\nWORDS: {s['words']} WPS: {s['wps']}\n")
        o.write("DESCRIPTION: " + s["description"] + "\n\nTRANSCRIPT (word-timed, grouped by 3 s):\n")
        buf, bt = [], 0
        for t, w in words:
            if t >= bt + 3 and buf:
                o.write(f"[{bt:5.1f}] {' '.join(buf)}\n"); buf = []; bt = int(t // 3) * 3
            buf.append(w)
        if buf:
            o.write(f"[{bt:5.1f}] {' '.join(buf)}\n")
        o.write("\nTOP COMMENTS:\n")
        for c in sorted(info.get("comments") or [], key=lambda c: -(c.get("like_count") or 0))[:20]:
            o.write(f"- ({c.get('like_count')} likes{' AUTHOR' if c.get('author_is_uploader') else ''}) {c.get('text', '').replace(chr(10), ' ')[:300]}\n")
    print(vid, s["views"], s["dur"], "cuts/min", s["cuts_per_min"], "wps", s["wps"], "lufs", s["lufs"], "| ", (s["title"] or "")[:50], flush=True)
    for f in mf:
        os.remove(f)

prev = {}
sp = os.path.join(out_dir, "summary.json")
if os.path.exists(sp):
    prev = json.load(open(sp, encoding="utf-8"))
prev.update(summary)
json.dump(prev, open(sp, "w"), indent=1)
