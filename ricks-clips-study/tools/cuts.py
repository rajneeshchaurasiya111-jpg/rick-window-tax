"""Shot-boundary detector for animated shorts with hard cuts AND short dissolves.
ffmpeg's scene score misses his cross-dissolves, so: sample 10 fps at 18x32 RGB,
d(t) = mean abs difference between frame t and t-2 (0.2 s apart),
a cut = local max of d within +-0.6 s that is > ABS and > RATIO x median d of the surrounding 3 s.
usage: python -I cuts.py <mp4> [ABS RATIO]  -> prints cut times
Calibrated on VS1Z_Q-Klt8: 28 detected vs 31 counted by eye at 2 fps (22 matched within 0.45 s).
"""
import subprocess, sys, statistics
def cuts(path, ABS=14.0, RATIO=1.8, fps=10, lag=2):
    W, H = 18, 32
    raw = subprocess.run(["ffmpeg","-hide_banner","-loglevel","error","-i",path,"-vf",f"fps={fps},scale={W}:{H}","-f","rawvideo","-pix_fmt","rgb24","-"],capture_output=True).stdout
    n = W*H*3; fr = [raw[i:i+n] for i in range(0, len(raw)-n+1, n)]
    d = [0.0]*len(fr)
    for i in range(lag, len(fr)):
        a, b = fr[i], fr[i-lag]
        d[i] = sum(abs(x-y) for x, y in zip(a, b))/n
    out = []
    w = int(0.6*fps); ctx = int(1.5*fps)
    for i in range(lag, len(fr)):
        if d[i] < ABS or d[i] < max(d[max(0,i-w):i+w+1]): continue
        around = d[max(lag,i-ctx):i-w] + d[i+w+1:i+ctx+1]
        base = statistics.median(around) if around else 0
        if d[i] > RATIO*max(base, 4.0):
            t = (i - lag/2)/fps
            if not out or t - out[-1] > 0.6: out.append(round(t, 2))
    return out, d
if __name__ == "__main__":
    a = [float(x) for x in sys.argv[2:4]] if len(sys.argv) > 3 else []
    c, _ = cuts(sys.argv[1], *a)
    print(len(c), c)
