"""Bake 02-window-tax slots (slot1_hook .. slot5_loophole) into shots/<slot>/ for parallel shot_render.py.
Usage:
    python -I wt_bake.py --plan              -> computes exact slot frame ranges from audio/vo_words.json -> shots/slots.json
    blender -b -y --factory-startup -P wt_bake.py -- --slot slot1_hook
"""
import os, sys, json, math, hashlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
PROJ = os.path.abspath(os.path.join(ROOT, ".."))
for p in (HERE, ROOT, os.path.join(ROOT, "kit2"), os.path.join(HERE, "rig")):
    if p not in sys.path:
        sys.path.insert(0, p)

FPS = 24
WORDS_PATH = os.path.join(PROJ, "audio", "vo_words.json")
AUDIO_PATH = os.path.join(PROJ, "audio", "vo_master.wav")


def _norm(w):
    return "".join(c for c in w.lower() if c.isalnum())


def compute_slots(words):
    """Split VO deterministically into 5 coherent visual slots by anchor phrases."""
    def find_phrase(seq, start_idx=0):
        tgt = [_norm(x) for x in seq.split()]
        for i in range(start_idx, len(words) - len(tgt) + 1):
            if [_norm(words[i + k]["w"]) for k in range(len(tgt))] == tgt:
                return i
        raise RuntimeError(f"Anchor phrase not found in words.json: {seq!r}")

    i1 = 0
    i2 = find_phrase("You see the king's", i1 + 5)
    i3 = find_phrase("Inspectors stood on", i2 + 5)
    i4 = find_phrase("So families blew", i3 + 5)
    i5 = find_phrase("Then one homeowner", i4 + 5)

    bounds = [
        ("slot1_hook", 0.0, words[i2]["s"]),
        ("slot2_tax", words[i2]["s"], words[i3]["s"]),
        ("slot3_curb", words[i3]["s"], words[i4]["s"]),
        ("slot4_dark", words[i4]["s"], words[i5]["s"]),
        ("slot5_loophole", words[i5]["s"], words[-1]["e"] + 0.65),
    ]
    out = []
    f_cursor = 1
    for idx, (name, t0, t1) in enumerate(bounds):
        if idx < len(bounds) - 1:
            f_next = int(round(t1 * FPS)) + 1
            nf = max(24, f_next - f_cursor)
        else:
            f_end_total = int(round(t1 * FPS)) + 1
            nf = max(24, f_end_total - f_cursor + 1)
        out.append({
            "slot": name,
            "t0": round(t0, 4),
            "t1": round(t1, 4),
            "f_global_start": f_cursor,
            "nf": nf,
        })
        f_cursor += nf
    return out


if "--plan" in sys.argv:
    words = json.load(open(WORDS_PATH, encoding="utf-8"))
    slots = compute_slots(words)
    os.makedirs(os.path.join(HERE, "shots"), exist_ok=True)
    out_p = os.path.join(HERE, "shots", "slots.json")
    json.dump({"fps": FPS, "total_frames": sum(s["nf"] for s in slots), "slots": slots}, open(out_p, "w"), indent=2)
    print("Planned slots ->", out_p, json.dumps(slots, indent=2), flush=True)
    sys.exit(0)


# ============================================================== Blender bake path
import bpy
from mathutils import Vector, Matrix
import wt_sets as WS
import r4lib as R4
import toonrig as TR
import shotlib as SL
import chars.cast as CAST

a = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
def arg(k, d=None):
    return a[a.index(k) + 1] if k in a else d


SLOT = arg("--slot", "slot1_hook")
words = json.load(open(WORDS_PATH, encoding="utf-8"))
slots = compute_slots(words)
META_SLOT = next(s for s in slots if s["slot"] == SLOT)
NF = META_SLOT["nf"]
T0 = META_SLOT["t0"]
T1 = META_SLOT["t1"]
SHOT_DIR = os.path.abspath(arg("--shot", os.path.join(HERE, "shots", SLOT)))
os.makedirs(SHOT_DIR, exist_ok=True)


def ease(t):
    t = max(0.0, min(1.0, t))
    return t * t * (3.0 - 2.0 * t)


def smoother(t):
    t = max(0.0, min(1.0, t))
    return t * t * t * (t * (t * 6.0 - 15.0) + 10.0)


def smooth(x0, x1, f):
    return ease((f - x0) / max(1e-6, (x1 - x0)))


def V(*c):
    return Vector(c)


def f_of(phrase, fallback_frac=0.5):
    tgt = [_norm(x) for x in phrase.split()]
    for i in range(len(words) - len(tgt) + 1):
        if [_norm(words[i + k]["w"]) for k in range(len(tgt))] == tgt:
            return max(1, min(NF, int(round((words[i]["s"] - T0) * FPS)) + 1))
    return max(1, min(NF, int(round(NF * fallback_frac))))


def span_of(phrase_a, phrase_b):
    ta = None
    tb = None
    ta_w = [_norm(x) for x in phrase_a.split()]
    tb_w = [_norm(x) for x in phrase_b.split()]
    for i in range(len(words) - len(ta_w) + 1):
        if [_norm(words[i + k]["w"]) for k in range(len(ta_w))] == ta_w:
            ta = words[i]["s"]
            break
    for i in range(len(words) - len(tb_w) + 1):
        if [_norm(words[i + k]["w"]) for k in range(len(tb_w))] == tb_w:
            tb = words[i + len(tb_w) - 1]["e"]
            break
    return [(ta or T0, tb or T1)]


def apply_expr(t, f, expr_name, **extra):
    p = dict(CAST.EXPR[expr_name])
    mname = p.pop("mouth", None)
    if mname and mname in CAST.MOUTH_P:
        p.update(CAST.MOUTH_P[mname])
    for k, v in p.items():
        if isinstance(v, bool):
            p[k] = 1.0 if v else 0.0
    p.update(extra)
    t.key(f, **p)


def key_walk(t, root_fn, f_a, f_b, stride=0.85):
    """Distance-driven leg stepping (no ice-skating) across [f_a, f_b]."""
    dist = 0.0
    prev = root_fn(f_a)
    for f in range(f_a, f_b + 1, 3):
        cur = root_fn(f)
        dist += (cur - prev).length
        prev = cur
        ph = (dist / stride) * 2.0 * math.pi
        if (cur - root_fn(max(f_a, f - 1))).length < 1e-4:
            t.key(f, lLx=-0.28, lLy=0.0, lRx=0.28, lRy=0.0, hop=0.0)
        else:
            sL = math.sin(ph)
            sR = math.sin(ph + math.pi)
            t.key(f,
                  lLx=-0.2 + 0.42 * sL, lLy=max(0.0, 0.22 * math.cos(ph)),
                  lRx=0.2 + 0.42 * sR, lRy=max(0.0, 0.22 * math.cos(ph + math.pi)),
                  hop=0.06 * abs(math.sin(ph)))


def key_pop_scale(obj, f_start, target_scale=1.0):
    """Animate scale from 0 -> 1.15 -> 1.0 over 10 frames (never pop visibility in 1 frame)."""
    if not obj:
        return
    WS.set_hide(obj, False)
    obj.keyframe_insert("hide_render", frame=max(1, f_start - 1))
    obj.scale = (0.001, 0.001, 0.001)
    obj.keyframe_insert("scale", frame=max(1, f_start - 1))
    obj.scale = (target_scale * 1.16, target_scale * 1.16, target_scale * 1.16)
    obj.keyframe_insert("scale", frame=min(NF, f_start + 5))
    obj.scale = (target_scale, target_scale, target_scale)
    obj.keyframe_insert("scale", frame=min(NF, f_start + 10))


def setup_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    WS.render_settings(samples=8, w=1080, h=1920)
    sc = bpy.context.scene
    sc.render.fps = FPS
    sc.frame_start = 1
    sc.frame_end = NF
    sc.render.use_persistent_data = True
    cam = bpy.data.objects.new("cam", bpy.data.cameras.new("cam"))
    sc.collection.objects.link(cam)
    sc.camera = cam
    cam.data.sensor_fit = "AUTO"
    cam.data.sensor_width = 36.0
    cam.data.clip_start = 0.03
    cam.data.clip_end = 450.0
    cam.rotation_mode = "QUATERNION"
    cam.data.dof.use_dof = True
    cam.data.dof.aperture_blades = 7
    cam.data.dof.aperture_fstop = 4.0
    return sc, cam


sc, cam = setup_scene()
TOONS = []
HOOK_FNS = []


# ============================================================== SLOT BUILDERS
if SLOT == "slot1_hook":
    W = WS.build_street(mode="day", seed=11)
    # 6 of 12 windows already bricked; bay 7 (x=-3.25, z=4.55) being bricked by HE
    for idx in (0, 2, 4, 6, 8, 10):
        WS.set_window_state(idx, glass=False, bricks=True)
    f_mock = f_of("His neighbors", 0.48)

    KEYS = [
        (1, V(-3.6, -1.6, 2.35), V(-1.45, 4.7, 2.65), 26.0),
        (max(20, f_mock - 18), V(-2.9, -0.8, 2.5), V(-1.4, 4.7, 2.7), 29.0),
        (f_mock + 14, V(2.4, -3.6, 1.55), V(0.8, 3.8, 1.75), 24.0),
        (NF, V(2.65, -3.4, 1.58), V(0.75, 3.85, 1.78), 24.5),
    ]
    PATH = R4.FlowCamL(KEYS)
    PATH.key_camera(cam, range(1, NF + 1))

    he = TR.Toon("he", "he_wt", 1.72, W["key"], cam, seed=1, root=lambda f: V(-1.25, 4.3, 1.35))
    n1 = TR.Toon("n1", "neighbor1", 1.68, W["key"], cam, seed=2, root=lambda f: V(1.6, 1.4, 0.0))
    n2 = TR.Toon("n2", "neighbor2", 1.74, W["key"], cam, seed=3, root=lambda f: V(2.8, 1.8, 0.0))
    TOONS = [he, n1, n2]

    # HE bricking up on ladder, then looking down smirking
    he.key(1, lean=8.0, turn=0.4, dir=-1.0, aRx=0.65, aRy=2.6, aLx=-0.45, aLy=2.2, fR=1.0)
    he.key(18, lean=10.0, turn=0.4, dir=-1.0, aRx=0.4, aRy=2.95, aLx=-0.4, aLy=2.3, fR=1.0)
    he.key(36, lean=4.0, turn=0.35, dir=-1.0, aRx=0.55, aRy=2.45, aLx=-0.45, aLy=2.1, fR=1.0)
    apply_expr(he, 1, "sly")
    apply_expr(he, f_mock, "smirk")

    # Neighbors staring & laughing + neighbor1 delivers quote
    apply_expr(n1, 1, "shock", look=-0.6)
    apply_expr(n1, f_mock, "laugh", look=-0.5)
    n1.key(1, turn=0.3, dir=-1.0, aLx=-0.45, aLy=1.5)
    n1.key(f_mock - 8, lean=-8.0, aLx=-0.9, aLy=2.7, fL=1.0)
    n1.key(f_mock + 10, lean=12.0, hop=0.14, aLx=-0.85, aLy=2.6, fL=1.0)
    n1.key(NF - 12, lean=6.0, hop=0.04, aLx=-0.7, aLy=2.3, fL=1.0)
    n1.speak(span_of("Why would", "dark"), T0, WORDS_PATH, AUDIO_PATH, FPS, nf=NF)

    apply_expr(n2, 1, "shock", look=-0.6)
    apply_expr(n2, f_mock + 4, "laugh", look=-0.5)
    n2.key(1, turn=0.3, dir=-1.0)
    n2.key(f_mock, lean=-10.0, hop=0.12, aLx=-0.75, aLy=2.2, aRx=0.65, aRy=1.8)
    n2.key(NF - 10, lean=8.0, hop=0.05)


elif SLOT == "slot2_tax":
    W = WS.build_treasury(seed=22)
    f_coins = f_of("Two shillings", 0.52)
    f_ten = f_of("ten windows", 0.72)
    f_twenty = f_of("twenty", 0.88)

    KEYS = [
        (1, V(0.0, -3.3, 1.52), V(0.0, 2.1, 1.45), 28.0),
        (max(18, f_coins - 18), V(0.1, -2.7, 1.48), V(0.0, 2.05, 1.42), 30.0),
        (f_coins + 16, V(0.7, -0.5, 1.55), V(0.65, 2.05, 1.18), 32.0),
        (NF, V(0.8, -0.4, 1.52), V(0.72, 2.05, 1.22), 33.5),
    ]
    PATH = R4.FlowCamL(KEYS)
    PATH.key_camera(cam, range(1, NF + 1))

    king = TR.Toon("king", "king", 1.78, W["key"], cam, seed=4, root=lambda f: V(-1.05, 2.65, 0.0))
    insp = TR.Toon("insp", "inspector", 1.80, W["key"], cam, seed=5, root=lambda f: V(1.15, 2.65, 0.0))
    TOONS = [king, insp]

    apply_expr(king, 1, "proud")
    apply_expr(king, max(12, f_coins - 12), "sly")
    king.key(1, lean=5.0, aRx=0.85, aRy=2.55, fR=1.0)
    king.key(24, lean=-6.0, aRx=0.75, aRy=1.55, fR=1.0)
    king.key(f_coins, lean=3.0, aRx=0.65, aRy=2.2, fR=1.0)

    apply_expr(insp, 1, "sly", look=-0.5)
    apply_expr(insp, f_coins, "grin")
    insp.key(1, turn=0.25, dir=-1.0, aLx=-0.65, aLy=2.1, fL=1.0)
    insp.key(f_coins + 12, lean=-6.0, aLx=-0.8, aLy=1.8, fL=1.0)
    insp.key(NF - 10, lean=4.0, aLx=-0.7, aLy=2.2, fL=1.0)

    # Animate stacking silver & gold coins on desk
    for k, (cobj, _) in enumerate(W["coins"]):
        if k < 2:
            fk = f_coins + k * 4
        elif k < 12:
            fk = f_ten + (k - 2) * 2
        else:
            fk = f_twenty + (k - 12) * 2
        key_pop_scale(cobj, min(NF - 10, fk), 1.0)


elif SLOT == "slot3_curb":
    W = WS.build_street(mode="sunset", seed=33)
    for idx in (0, 2, 4, 6):
        WS.set_window_state(idx, glass=True, shutter_ang=75.0)
    f_slap = f_of("slapping huge", 0.65)

    KEYS = [
        (1, V(-3.6, -3.5, 1.35), V(-1.2, 2.2, 1.35), 26.0),
        (max(18, f_slap - 24), V(-1.4, -1.8, 1.45), V(-0.4, 4.6, 2.2), 28.0),
        (f_slap + 14, V(-0.55, 1.85, 1.48), V(0.0, 5.0, 1.55), 32.0),
        (NF, V(-0.45, 2.05, 1.52), V(0.0, 5.0, 1.6), 34.0),
    ]
    PATH = R4.FlowCamL(KEYS)
    PATH.key_camera(cam, range(1, NF + 1))

    # Inspector walks down lane to front door, tallies windows, slaps giant TAX DUE bill
    def insp_root(f):
        u = smooth(1, max(20, f_slap - 16), f)
        return V(-2.8 + 2.1 * u, 0.2 + 3.75 * u, 0.0)

    insp = TR.Toon("insp", "inspector", 1.80, W["key"], cam, seed=6, root=insp_root)
    TOONS = [insp]

    apply_expr(insp, 1, "sly", look=0.4)
    apply_expr(insp, f_slap - 12, "smirk")
    apply_expr(insp, f_slap, "proud")
    insp.key(1, turn=0.45, dir=1.0, aRx=0.65, aRy=2.6, fR=1.0)
    insp.key(f_slap - 14, turn=0.35, lean=-8.0, aRx=0.7, aRy=2.9, fR=1.0)
    insp.key(f_slap + 2, lean=14.0, squash=0.9, aRx=0.85, aRy=2.25, fR=1.0)
    insp.key(f_slap + 14, lean=0.0, squash=1.0, aRx=0.45, aRy=1.8, fR=1.0)
    key_walk(insp, insp_root, 1, max(20, f_slap - 14))

    key_pop_scale(W["bill_due"], f_slap, 1.0)


elif SLOT == "slot4_dark":
    W = WS.build_dark_room(seed=44)
    f_shut = f_of("nailed wooden", 0.25)
    f_boards = f_of("loose boards", 0.50)
    f_peek = f_of("collector peeked", 0.68)
    f_double = f_of("doubled", 0.88)

    KEYS = [
        (1, V(-0.4, -2.8, 1.55), V(0.1, 3.2, 1.7), 24.0),
        (f_shut + 14, V(0.4, -1.8, 1.65), V(1.1, 4.2, 2.2), 26.0),
        (f_boards + 12, V(1.1, 0.5, 2.0), V(1.6, 4.5, 2.35), 32.0),
        (f_peek + 12, V(1.35, 2.35, 2.28), V(1.6, 4.7, 2.38), 40.0),
        (NF, V(0.1, -1.2, 1.55), V(-0.35, 1.8, 1.42), 26.0),
    ]
    PATH = R4.FlowCamL(KEYS)
    PATH.key_camera(cam, range(1, NF + 1))

    he = TR.Toon("he", "he_wt", 1.72, W["key"], cam, seed=7, root=lambda f: V(-0.55, 2.3, 0.0))
    # Collector stands outside behind the window boards at y=5.15, x=1.6!
    insp = TR.Toon("insp", "inspector", 1.80, W["key"], cam, seed=8, root=lambda f: V(1.6, 5.25, 0.85))
    TOONS = [he, insp]

    apply_expr(he, 1, "panic")
    apply_expr(he, f_boards, "sad")
    apply_expr(he, f_double, "horror")
    he.key(1, lean=-10.0, aLx=-0.6, aLy=2.5, aRx=0.6, aRy=2.4)
    he.key(f_shut + 8, lean=10.0, squash=0.92, aRx=0.85, aRy=2.9)
    he.key(f_double, lean=-14.0, hop=0.1, aLx=-0.85, aLy=2.9, aRx=0.85, aRy=2.9)

    apply_expr(insp, 1, "sly")
    apply_expr(insp, f_peek, "grin", look=0.0)
    insp.key(f_peek - 8, hdy=-0.2)
    insp.key(f_peek + 6, hdy=0.02, lean=6.0)

    # Animate shutters closing, curtains pulling, room light dimming, boards appearing, bill_2x slamming
    def dark_hook(f):
        u_sh = smooth(8, f_shut + 12, f)
        ang = 95.0 * (1.0 - u_sh)
        for piv, sd in W["shutters"]:
            # Left window shuts completely; right window stays ajar slightly behind boards so collector eye reads!
            if "-1.6" in piv.name:
                piv.rotation_euler = (0, 0, math.radians(-ang if sd == "L" else ang))
            else:
                ang_r = max(28.0, ang)
                piv.rotation_euler = (0, 0, math.radians(-ang_r if sd == "L" else ang_r))
        u_cu = smooth(f_shut + 4, f_boards - 6, f)
        for cp in W["curtains"]:
            if "-1.6" in cp.name:
                cp.scale = (0.25 + 0.78 * u_cu, 1.0, 1.0)
            else:
                cp.scale = (0.25 + 0.25 * u_cu, 1.0, 1.0)
        W["sun"].data.energy = 5.2 * (1.0 - 0.82 * u_sh)
        W["bounce"].data.energy = W["sun"].data.energy * 0.42
        W["candle_pt"].data.energy = 90.0 + 40.0 * math.sin(f * 0.25)
        for bo in W["boards"]:
            WS.set_hide(bo, f < f_boards)

    HOOK_FNS.append(dark_hook)
    key_pop_scale(W["bill_2x"], f_double, 1.0)


elif SLOT == "slot5_loophole":
    W = WS.build_street(mode="forts", seed=55)
    f_weeks = f_of("Weeks later", 0.16)
    f_stone = f_of("You see the rule", 0.38)
    f_paint = f_of("painted fake", 0.56)
    f_years = f_of("155 years", 0.70)
    f_zero = f_of("with zero", 0.94)

    # 9 windows remain glass (indices 0..8), 1 bricked-only (9) and 2 painted-curtain bricked (10, 11)!
    WS.set_window_state(9, glass=False, bricks=True, fake=False)
    for idx in (10, 11):
        WS.set_window_state(idx, glass=False, bricks=True, fake=True)

    KEYS = [
        (1, V(-2.2, -1.8, 1.45), V(-1.4, 2.2, 1.45), 28.0),
        (f_weeks - 6, V(0.0, -4.5, 2.1), V(0.0, 5.2, 3.0), 22.0),
        (f_weeks + 28, V(0.02, -4.48, 2.1), V(0.0, 5.2, 3.0), 22.0),  # locked frame during cloud time-lapse!
        (f_stone + 12, V(0.0, -1.6, 2.15), V(0.0, 1.2, 2.2), 30.0),    # rule_scroll insert
        (f_paint + 12, V(2.4, 0.2, 3.85), V(3.25, 5.1, 4.45), 32.0),   # mason painting fake curtains
        (f_years + 10, V(0.0, -11.5, 6.2), V(0.0, 6.5, 3.2), 21.0),    # EWS crane up for 155 years!
        (f_zero - 28, V(-0.6, -0.5, 1.48), V(0.6, 3.2, 1.7), 28.0),    # land on inspector squinting
        (f_zero - 8, V(-0.55, -0.35, 1.48), V(0.65, 3.2, 1.72), 29.0),  # hold before payoff
        (NF, V(-0.5, -0.3, 1.48), V(0.7, 3.2, 1.72), 29.5),
    ]
    PATH = R4.FlowCamL(KEYS)
    PATH.key_camera(cam, range(1, NF + 1))

    he = TR.Toon("he", "he_wt", 1.72, W["key"], cam, seed=9, root=lambda f: V(-1.4, 2.0, 0.0))
    mason = TR.Toon("mason", "mason", 1.70, W["key"], cam, seed=10, root=lambda f: V(3.15, 4.2, 3.2))

    def insp_root5(f):
        if f < f_weeks + 12:
            return V(2.8, 2.2, 0.0)
        if f < f_years:
            return V(2.5, 2.4, 0.0)
        if f < f_zero - 12:
            u = smooth(f_years, f_zero - 14, f)
            return V(2.5 - 1.9 * u, 2.4 - 0.4 * u, 0.0)
        if f < f_zero:
            return V(0.6, 2.0, 0.0)
        u2 = smooth(f_zero, NF, f)
        return V(0.6 + 2.6 * u2, 2.0, 0.0)

    insp = TR.Toon("insp", "inspector", 1.80, W["key"], cam, seed=11, root=insp_root5)
    TOONS = [he, mason, insp]

    apply_expr(he, 1, "grin")
    he.key(1, aRx=0.65, aRy=2.85, fR=1.0)
    apply_expr(mason, 1, "smirk")
    mason.key(1, aRx=0.7, aRy=2.6, fR=1.0)
    mason.key(f_paint + 10, lean=10.0, aRx=0.85, aRy=2.85, fR=1.0)

    apply_expr(insp, 1, "shock")
    apply_expr(insp, f_zero - 24, "sly", look=-0.4)
    apply_expr(insp, f_zero - 8, "sad")
    insp.key(f_zero - 24, lean=-10.0, tilt=-12.0, aLx=-0.65, aLy=2.3, fL=1.0)
    insp.key(f_zero, turn=0.45, dir=1.0, lean=6.0)
    key_walk(insp, insp_root5, f_years, NF)

    # Cloud race during "Weeks later" + smooth scale-in/out on rule_scroll & ledger
    def loophole_hook(f):
        if WS.SKY.get("mp") is not None:
            if f >= f_weeks - 6:
                u = smooth(f_weeks - 6, f_weeks + 28, f)
                rot_deg = 42.0 * u + (f * 0.06)
            else:
                rot_deg = f * 0.06
            WS.SKY["mp"].inputs["Rotation"].default_value = (0.0, 0.0, math.radians(rot_deg))
        # Smooth rule_scroll scale in/out (no 1-frame visibility pop)
        rs_in = smooth(f_stone - 8, f_stone, f)
        rs_out = 1.0 - smooth(f_paint - 10, f_paint - 2, f)
        rs_s = rs_in * rs_out
        W["rule_scroll"].hide_render = (rs_s <= 0.01)
        W["rule_scroll"].scale = (max(0.001, rs_s), max(0.001, rs_s), max(0.001, rs_s))
        # Smooth ledger scale in
        lg_s = smooth(f_zero - 22, f_zero - 12, f)
        W["ledger"].hide_render = (lg_s <= 0.01)
        W["ledger"].scale = (max(0.001, lg_s), max(0.001, lg_s), max(0.001, lg_s))

    HOOK_FNS.append(loophole_hook)


# Solve all toons + paint faces + bake state.pkl + save shot.blend
for t in TOONS:
    t.solve(range(1, NF + 1))

FACEPNG = TR.paint_faces(TOONS, range(1, NF + 1), python="python3")

rec = SL.Recorder()
for f in range(1, NF + 1):
    sc.frame_set(f)
    l_, a_, n_ = PATH.at(f)
    cam.location = l_
    cam.rotation_quaternion = (a_ - l_).to_track_quat("-Z", "Y")
    cam.data.lens = n_
    cam.data.dof.focus_distance = max(0.3, (a_ - l_).length)
    for fn in HOOK_FNS:
        fn(f)
    for t in TOONS:
        t.pose(f, FACEPNG[(t.name, f)], 0.0)
    rec.grab(f)

n_var = rec.save(os.path.join(SHOT_DIR, "state.pkl"))

ck = getattr(PATH, "k", [])
with open(os.path.join(SHOT_DIR, "cam.json"), "w") as fh:
    json.dump({
        "keys": [[k[0], list(k[1]), list(k[2]), k[3]] for k in ck],
        "fstop": 4.0,
        "flow": "FlowCamL",
    }, fh, indent=1)

src_fp = {}
for m in list(sys.modules.values()):
    fp = getattr(m, "__file__", None)
    if fp and os.path.abspath(fp).startswith(ROOT) and fp.endswith(".py"):
        src_fp[os.path.relpath(os.path.abspath(fp), ROOT)] = hashlib.sha256(open(fp, "rb").read()).hexdigest()
src_fp[os.path.relpath(os.path.abspath(__file__), ROOT)] = hashlib.sha256(open(__file__, "rb").read()).hexdigest()

with open(os.path.join(SHOT_DIR, "meta.json"), "w") as fh:
    json.dump({
        "script": "wt_bake.py",
        "slot": SLOT,
        "nf": NF,
        "t0": T0,
        "t1": T1,
        "fps": FPS,
        "pct": 50,
        "spp": 8,
        "varying": n_var,
        "sources": src_fp,
    }, fh, indent=1)

sc.frame_set(1)
light_ok = WS.one_shadow_check()
assert light_ok, "LIGHT RULE BROKEN during bake!"

# Bake-time camera bounding-box clearance check (catches shot_render clips early!)
_st_chk = SL.State(os.path.join(SHOT_DIR, "state.pkl"))
_inside = []
for _f in range(1, NF + 1):
    sc.frame_set(_f)
    _st_chk.apply(_f)
    _l_, _a_, _n_ = PATH.at(_f)
    cam.location = _l_
    cam.rotation_quaternion = (_a_ - _l_).to_track_quat("-Z", "Y")
    bpy.context.view_layer.update()
    _cl = cam.matrix_world.translation
    for _o in bpy.data.objects:
        if _o.type != "MESH" or _o.hide_render or not _o.visible_get():
            continue
        _bb = [_o.matrix_world @ Vector(c) for c in _o.bound_box]
        _lo = Vector([min(v[i] for v in _bb) for i in range(3)])
        _hi = Vector([max(v[i] for v in _bb) for i in range(3)])
        if (_hi - _lo).length > 12 or (_hi - _lo).length < 0.3:
            continue
        if all(_lo[i] - 0.1 <= _cl[i] <= _hi[i] + 0.1 for i in range(3)):
            _inside.append((_f, _o.name))
if _inside:
    print("BAKE CAMERA CLIPS:", _inside[:10], flush=True)
    assert False, f"Camera clips inside {len(_inside)} object boxes: {_inside[:5]}"

bpy.ops.wm.save_as_mainfile(filepath=os.path.join(SHOT_DIR, "shot.blend"), copy=True, compress=False)
print("WT BAKE DONE:", SLOT, "NF=", NF, "->", SHOT_DIR, flush=True)
