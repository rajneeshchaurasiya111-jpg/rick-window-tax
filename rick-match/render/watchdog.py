"""Render watchdog (user 2026-11-27: "a multi hour render for 3 seconds is unacceptable" - nothing may hang for hours).

python render/watchdog.py --watch OUTDIR [--stall 600] [--max 3600] [--log FILE] -- <command ...>

Runs the command and kills its whole process tree (taskkill /T /F) when
  * no new or changed file has appeared anywhere under OUTDIR for --stall seconds (a hung frame or a crashed GPU that
    leaves Blender sitting), or
  * the whole run passes --max seconds.
Before starting it refuses to run if a blender.exe is already running (one GPU render at a time; a leftover from a
crashed run would otherwise eat the GPU) unless --kill-stale is given, which kills it first.
Exit code: the command's own, or 124 on a stall / timeout."""
import argparse, os, subprocess, sys, time


def blender_pids():
    out = subprocess.run(["tasklist", "/FI", "IMAGENAME eq blender.exe", "/FO", "CSV", "/NH"], capture_output=True, text=True).stdout
    return [int(l.split('","')[1]) for l in out.splitlines() if l.startswith('"blender.exe"')]


def kill_tree(pid):
    subprocess.run(["taskkill", "/T", "/F", "/PID", str(pid)], capture_output=True)


def newest(d):
    t, n = 0.0, 0
    for r, _, fs in os.walk(d):
        for f in fs:
            try: t = max(t, os.path.getmtime(os.path.join(r, f))); n += 1
            except OSError: pass
    return t, n


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--watch", required=True); ap.add_argument("--stall", type=float, default=600)
    ap.add_argument("--max", type=float, default=3600); ap.add_argument("--log"); ap.add_argument("--kill-stale", action="store_true")
    ap.add_argument("cmd", nargs=argparse.REMAINDER); a = ap.parse_args()
    cmd = a.cmd[1:] if a.cmd and a.cmd[0] == "--" else a.cmd
    def say(m):
        line = time.strftime("%H:%M:%S ") + "WATCHDOG " + m; print(line, flush=True)
        if a.log: open(a.log, "a").write(line + "\n")
    stale = blender_pids()
    if stale:
        if not a.kill_stale: say(f"blender.exe already running {stale}: refusing (pass --kill-stale)"); sys.exit(3)
        for p in stale: kill_tree(p)
        say(f"killed stale blender {stale}"); time.sleep(2)
    os.makedirs(a.watch, exist_ok=True)
    t0 = time.time(); last_t, last_n = newest(a.watch); last_change = t0
    say(f"start (stall {a.stall:.0f}s, max {a.max:.0f}s): {' '.join(cmd)}")
    pr = subprocess.Popen(cmd)
    while True:
        try: rc = pr.wait(timeout=15); say(f"done rc={rc} in {time.time() - t0:.0f}s"); sys.exit(rc)
        except subprocess.TimeoutExpired: pass
        t, n = newest(a.watch); now = time.time()
        if t > last_t or n != last_n: last_t, last_n, last_change = t, n, now
        why = None
        if now - last_change > a.stall: why = f"stall: nothing new in {a.watch} for {now - last_change:.0f}s"
        elif now - t0 > a.max: why = f"timeout: run passed {a.max:.0f}s"
        if why:
            say(why + " -> killing the process tree"); kill_tree(pr.pid)
            for p in blender_pids(): kill_tree(p)
            sys.exit(124)


if __name__ == "__main__":
    main()
