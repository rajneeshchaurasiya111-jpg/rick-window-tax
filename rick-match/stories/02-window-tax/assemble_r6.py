"""01 salted cows r6 (2026-12-04): the full reel from the user-approved section renders.
python -I assemble_r6.py NAME [slot=folder ...]  ->  clips/NAME.mp4 (1080x1920, 24 fps). Never overwrites.
Audio: the voice (-14 LUFS), ONE calm music bed under it (~-31 LUFS, fades in/out), and a few quiet REAL recorded foley hits
on real actions (~-38 LUFS each). No meme sounds, no whooshes, no risers (user rules).
Slot folders can be swapped for their full-quality finals as they finish: e.g. flood=dbg/r6f_flood_v1"""
import os, sys, re, subprocess
HERE = os.path.dirname(os.path.abspath(__file__)); FPS = 24; W, H = 1080, 1920
LIB = os.path.abspath(os.path.join(HERE, "..", "..", "..", "sfx_library"))
NAME = sys.argv[1]; OUT = os.path.join(HERE, "clips", NAME + ".mp4"); assert not os.path.exists(OUT), "never overwrite: " + OUT
WORK = os.path.join(HERE, "clips", NAME); os.makedirs(WORK, exist_ok=False)
SLOTS = [("clipA", "dbg/r6p_clipA_v12", 350), ("pen", "dbg/r6p_pen_v6fard", 86), ("bird", "dbg/r6p_s3_v4e", 132),
         ("gate", "clips/s13_r3e_v7", 61), ("river", "dbg/r6p_river_v12", 233), ("scale", "dbg/r5_scale_v3", 261),
         ("xray", "dbg/r6p_xray_v9", 330), ("flood", "dbg/r6p_flood_v15", 180), ("wallst", "dbg/r5_wallst_v2", 228)]
over = dict(a.split("=", 1) for a in sys.argv[2:])
SLOTS = [(k, over.get(k, d), n) for k, d, n in SLOTS]
# v3 (user: "I want real Sfx like walking and salt and mooing and the gate falling and all such things"): a full foley track of
# REAL recordings on what is on screen. (t s, file, length s, level LUFS, start in the file: seconds or "auto" = its loudest hit, why)
FL = "foley/"; MOO1 = FL + "177253_cow_moos_by_josephsardin.mp3"; MOO2 = FL + "163727_cow_mooing_in_south_of_france_limousin_b.mp3"
HOOF = FL + "352870_footsteps_dirt_gravel_by_potatokingxii.mp3"; SHOE = FL + "353799_footsteps_6_dirt_shoe_wav_by_monte32.mp3"
SALT = FL + "26773_powder_bath_salt_wav_by_walter_odington.mp3"; LICK = FL + "78469_slurping_sound_wav_6066_wav_by_mkoenig.mp3"
CANE = FL + "138291_cane_hit_on_gravel_2_wav_by_tdude9000.mp3"; CANE2 = FL + "138296_cane_hitting_pavement_2_wav_by_tdude9000.mp3"
STRAW = FL + "344593_slurpping_straw_wav_by_kmyers1316.mp3"; BUB = FL + "17783_elements_water_02_phasin_bubbles_wav_by_.mp3"
RUN = FL + "416967_running_ice_a_wav_by_inspectorj.mp3"; SPLASH = FL + "442773_big_water_splash_by_qubodup.mp3"
FOLEY = [
    # clip A - sunset salt pile, cowhands, night lick
    (0.0, SALT, 4.6, -40, 2.0, "cows licking the salt pile (grainy crunch)"),
    (0.8, MOO1, 2.4, -36, "auto", "a cow moos at the salt"),
    (2.3, LICK, 1.3, -38, 0.0, "tongue on the salt"),
    (6.4, MOO2, 2.2, -40, "auto", "distant moo behind the cowhands"),
    (8.2, LICK, 0.9, -38, 1.2, "the cows lick his hand"),
    (11.5, HOOF, 1.8, -40, 4.0, "the cow walks up to the dozing cowhand"),
    (12.4, FL + "545476_heavy_bag_drop_by_ienba.mp3", 1.1, -34, "auto", "he is knocked over (thud)"),
    (13.1, LICK, 1.4, -36, 2.0, "it licks his face"),
    # pen / town - the buyer struts
    (14.58, SHOE, 3.6, -39, 0.5, "the buyer's footsteps on the dirt street"),
    (15.05, CANE, 0.3, -36, 0.0, "cane tap"), (16.05, CANE2, 0.3, -36, 0.0, "cane tap"), (17.05, CANE, 0.3, -36, 0.0, "cane tap"),
    # bird - the skinny herd on the night road
    (18.17, HOOF, 5.5, -40, 10.0, "the herd's hooves on the road"),
    (19.2, MOO2, 2.0, -40, "auto", "a tired moo"),
    (22.72, CANE2, 0.3, -33, 0.0, "the hat swat"),
    # gate kick - the gate breaks and falls, the herd runs out
    (24.85, FL + "352513_destruction_wooden_a_wav_by_inspectorj.mp3", 2.0, -31, "auto", "the gate is kicked and breaks"),
    (25.15, FL + "95078_the_crash_wav_by_sandyrb.mp3", 1.4, -35, "auto", "the gate falls on the ground"),
    (25.0, FL + "274898_maxheadroom_s_galloping_horse_39_sec_loo.mp3", 1.5, -38, 3.0, "hooves running out"),
    # river - they dive in and drink
    (26.4, MOO1, 2.0, -38, 6.0, "moo at the river"),
    (28.85, FL + "389501_13_ducks_near_jumping_into_water_wav_by_.mp3", 2.6, -34, "auto", "the cows hit the water"),
    (29.0, FL + "320330_jump_into_water_splash_sound_wav_by_nikh.mp3", 1.5, -34, "auto", "big splash"),
    (30.3, STRAW, 2.2, -36, 0.0, "slurping through the straw"),
    (31.6, BUB, 4.0, -40, 5.0, "the water level bubbling down"),
    (33.2, STRAW, 1.8, -38, 0.2, "more slurping"),
    # scale - they step on, it breaks
    (36.8, FL + "545494_tin_metal_can_by_ienba.mp3", 1.0, -36, "auto", "hooves on the metal scale"),
    (41.62, FL + "46754_20_0_destruction_wav_by_dangerbabe.mp3", 1.8, -32, "auto", "the scale breaks"),
    (41.85, FL + "545476_heavy_bag_drop_by_ienba.mp3", 1.1, -34, "auto", "the cow lands on the floor"),
    # x-ray - walking, salt in, water in
    (46.79, HOOF, 4.0, -40, 20.0, "hooves on the road"),
    (50.9, SALT, 1.6, -38, 6.0, "salt going down"),
    (52.3, LICK, 1.4, -37, 0.4, "gulping the water"),
    (52.6, BUB, 2.4, -40, 12.0, "the stomach filling"),
    (56.5, MOO2, 2.0, -38, "auto", "a full, heavy moo"),
    # flood - the buyer struts, tails up, jets, the wave
    (60.54, SHOE, 1.3, -39, 3.0, "the buyer's footsteps"), (60.9, CANE, 0.3, -36, 0.0, "cane tap"), (61.5, CANE2, 0.3, -36, 0.0, "cane tap"),
    (61.8, HOOF, 3.0, -40, 26.0, "the herd shuffling"),
    (64.2, MOO1, 1.8, -36, 10.0, "tails up"),
    (65.2, FL + "322453_valve_turning_water_rushing_2_wav_by_goo.mp3", 1.2, -34, 6.0, "every cow lets go (water rushing)"),
    (66.27, SPLASH, 1.6, -30, "auto", "the wave crashes on him"),
    (66.6, RUN, 1.4, -38, 2.0, "water running"),
    # wall street - the water spills, the burst
    (68.1, RUN, 3.0, -40, 6.0, "water running off the chart"),
    (76.35, FL + "41348_glass_shatter_wav_by_datasoundsample.mp3", 1.0, -34, 0.0, "the burst"),
    (76.45, SPLASH, 1.0, -36, "auto", "the water bursts out"),
]


def loudest(path, win=0.25):
    """start (s) of the loudest moment of a file, a little before its peak"""
    import numpy as np
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-ac", "1", "-ar", "8000", "-f", "s16le", "-"], capture_output=True).stdout
    x = np.frombuffer(raw, np.int16).astype(np.float32); n = int(win * 8000)
    e = np.convolve(x * x, np.ones(n), "valid"); return max(0.0, e.argmax() / 8000.0 - 0.12)


MUSIC = os.path.join(LIB, "music", "699748_western_theme_by_humanoide9000.mp3")
VO = os.path.join(HERE, "audio", "vo.mp3")

rep = []; lst = os.path.join(WORK, "_frames.txt"); n_all = 0
with open(lst, "w") as fh:
    for k, d, n in SLOTS:
        src = os.path.join(HERE, d); fs = [os.path.join(src, "f%04d.png" % f) for f in range(1, n + 1)]
        miss = [f for f in fs if not os.path.exists(f)]; assert not miss, "%s missing %d frames (%s)" % (k, len(miss), miss[:2])
        for f in fs: fh.write("file '%s'\nduration %.6f\n" % (f.replace("\\", "/"), 1.0 / FPS))
        rep.append("%-7s %-26s %4d frames at %6.2fs" % (k, d, n, n_all / FPS)); n_all += n
    fh.write("file '%s'\n" % fs[-1].replace("\\", "/"))
T = n_all / FPS
silent = os.path.join(WORK, "_video.mp4")
subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", lst,
                "-vf", "scale=%d:%d:flags=lanczos,fps=%d,format=yuv420p" % (W, H, FPS), "-frames:v", str(n_all),
                "-c:v", "libx264", "-crf", "16", "-preset", "slow", silent], check=True)
# audio: each layer levelled on its own, then mixed (no normalising of the mix, so the layers keep their levels)
ins = ["-i", VO, "-i", MUSIC] + sum([["-i", os.path.join(LIB, c[1])] for c in FOLEY], [])
fc = ["[0:a]aresample=48000,loudnorm=I=-14:TP=-2:LRA=11,aresample=48000,apad[vo]",
      "[1:a]aresample=48000,aloop=loop=-1:size=2e9,atrim=0:%.3f,loudnorm=I=-31:TP=-9:LRA=7,aresample=48000,afade=t=in:d=1.5,afade=t=out:st=%.3f:d=2.5[mu]" % (T, T - 2.5)]
mix = "[vo][mu]"
for i, (t, f, d, lu, off, _) in enumerate(FOLEY):
    off = loudest(os.path.join(LIB, f)) if off == "auto" else off
    fo = min(0.35, d * 0.4)
    fc.append("[%d:a]aresample=48000,atrim=%.3f:%.3f,asetpts=PTS-STARTPTS,afade=t=in:d=0.02,afade=t=out:st=%.3f:d=%.3f,loudnorm=I=%d:TP=-9,aresample=48000,adelay=%d:all=1[f%d]"
              % (i + 2, off, off + d, d - fo, fo, lu, int(t * 1000), i))
    mix += "[f%d]" % i
fc.append("%samix=inputs=%d:normalize=0:duration=first,atrim=0:%.3f,alimiter=limit=0.89[a]" % (mix, 2 + len(FOLEY), T))
mixed = os.path.join(WORK, "_mix.wav")
subprocess.run(["ffmpeg", "-v", "error", "-y"] + ins + ["-filter_complex", ";".join(fc), "-map", "[a]", "-ar", "48000", mixed], check=True)
subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", silent, "-i", mixed, "-map", "0:v", "-map", "1:a", "-c:v", "copy",
                "-c:a", "aac", "-b:a", "192k", "-shortest", "-movflags", "+faststart", OUT], check=True)
fz = subprocess.run(["ffmpeg", "-v", "info", "-i", OUT, "-vf", "freezedetect=n=0.001:d=0.2", "-map", "0:v", "-f", "null", "-"],
                    capture_output=True, text=True).stderr
starts = re.findall(r"freeze_start: ([\d.]+)", fz)
lu = subprocess.run(["ffmpeg", "-v", "info", "-i", OUT, "-af", "ebur128", "-f", "null", "-"], capture_output=True, text=True).stderr
I_ = re.findall(r"I:\s+(-?[\d.]+) LUFS", lu)
rep.append("video %.2fs %d frames, freezes %d %s, mix %s LUFS" % (T, n_all, len(starts), starts[:10], I_[-1] if I_ else "?"))
rep += ["foley %.2fs %s %.1fs %d LUFS (%s)" % (c[0], os.path.basename(c[1])[:40], c[2], c[3], c[5]) for c in FOLEY]
open(os.path.join(WORK, "_report.txt"), "w").write("\n".join(rep)); print("\n".join(rep)); print("->", OUT)
