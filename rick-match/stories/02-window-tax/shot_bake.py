"""Bake a clip into a shot folder (2026-12-02, generic). The clip script is not edited: its source is patched in memory
and exec'd. It runs exactly as before (rendering --frames as the reference), then steps through every frame, records what
Python posed, and saves  <shot>/shot.blend  state.pkl  cam.json  meta.json (with source fingerprints).
blender -b -y --factory-startup -P shot_bake.py -- --script anim_r4_s1b3.py --shot DIR [--frames 20,60,96] [--pct 50]
        [--samples 8] [--inject clipA_night.py] [--pass "--ne 226 ..."]
--inject: a .py defining INJECT = [(anchor_text, code, "before"|"after"|"replace"), ...] applied to the clip source."""
import bpy, os, sys, time, shlex, hashlib, json
HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path: sys.path.insert(0, HERE)
a0 = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
def _arg(k, d=None): return a0[a0.index(k) + 1] if k in a0 else d
SCRIPT = _arg("--script", "anim_r4_s1b3.py")
SHOT_DIR = os.path.abspath(_arg("--shot")); os.makedirs(SHOT_DIR, exist_ok=True)
sys.argv = [sys.argv[0], "--", "--out", os.path.join(SHOT_DIR, "ref"), "--frames", _arg("--frames", "20,60,96"),
            "--pct", _arg("--pct", "50"), "--samples", _arg("--samples", "8")] + shlex.split(_arg("--pass", ""))
src = open(os.path.join(HERE, SCRIPT), encoding="utf-8").read()
INJ_FILES = []
if _arg("--inject"):
    _p = os.path.abspath(_arg("--inject")); INJ_FILES.append(_p); _g = {}; exec(open(_p, encoding="utf-8").read(), _g)
    for anchor, code, how in _g["INJECT"]:
        assert src.count(anchor) == 1, "inject anchor not found exactly once: %r" % anchor[:80]
        src = src.replace(anchor, {"before": code + anchor, "after": anchor + code, "replace": code}[how])

# per-script: how to pose frame f for the record (the same calls its render loop makes)
POSE = {
    "anim_r4_s1b3.py": '''
    l_, a_, n_ = PATH.at(f); cam.data.lens = n_
    cam.data.dof.aperture_fstop = 4.0; cam.data.dof.focus_distance = max(0.3, (a_ - l_).length)
    if LANT_GLOW: LANT_GLOW.data.energy = lantern_at(f)
    if SKYROT: SKYROT(f)
    H.pose(f, FACEPNG[(H.name, f)], 0.0); hat_fix(f)
''',
    "anim_r4_s1a.py": '''
    loc, at, _ln = cam_full(f); hp = HEP[f]
    if f <= CSW: cam.data.dof.focus_distance = (Vector((hp.x, hp.y, 1.2)) - loc).dot((at - loc).normalized())
    else: cam.data.dof.focus_distance = max(0.5, (at - loc).length)
    for t_ in TOONS: t_.pose(f, FACEPNG[(t_.name, f)], 0.0)
    _jab_hand(f)
''',
}[SCRIPT]
NFV = {"anim_r4_s1b3.py": "NF", "anim_r4_s1a.py": "NE"}[SCRIPT]
CAMKEYS = {"anim_r4_s1b3.py": "getattr(PATH, 'k', [])", "anim_r4_s1a.py": "[]"}[SCRIPT]
tail = 'print("DONE", flush=True)'
assert src.rstrip().endswith(tail), "script tail changed"
src += '''
# ================================================================ shot bake (shot_bake.py)
import json as _json, shotlib as _SL, hashlib as _hl
_tb = time.time(); _rec = _SL.Recorder(); _NF = %s
for f in range(1, _NF + 1):
    sc.frame_set(f)
%s
    _rec.grab(f)
_n = _rec.save(os.path.join(SHOT_DIR, "state.pkl"))
_ck = %s
with open(os.path.join(SHOT_DIR, "cam.json"), "w") as _fh:
    _json.dump({"keys": [[k[0], list(k[1]), list(k[2]), k[3]] for k in _ck], "fstop": 4.0,
                "flow": ("ease" if type(PATH).__name__ == "EaseCam" else "FlowCamL") if _ck else "baked",
                "note": "frame, camera position, look-at point, lens (mm). Edit and re-render with shot_render.py --cam."}, _fh, indent=1)
_ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
_SRC = {}
for _m in list(sys.modules.values()):
    _fp = getattr(_m, "__file__", None)
    if _fp and os.path.abspath(_fp).startswith(_ROOT) and _fp.endswith(".py"): _SRC[os.path.relpath(os.path.abspath(_fp), _ROOT)] = _hl.sha256(open(_fp, "rb").read()).hexdigest()
for _fp in [os.path.join(HERE, SCRIPT)] + INJ_FILES:
    _SRC[os.path.relpath(_fp, _ROOT)] = _hl.sha256(open(_fp, "rb").read()).hexdigest()
with open(os.path.join(SHOT_DIR, "meta.json"), "w") as _fh:
    _json.dump({"script": SCRIPT, "inject": INJ_FILES, "nf": _NF, "fps": FPS, "pct": PCT, "spp": SPP, "varying": _n, "sources": _SRC}, _fh, indent=1)
sc.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=os.path.join(SHOT_DIR, "shot.blend"), copy=True, compress=False)
print("SHOT baked in %%.1fs -> %%s" %% (time.time() - _tb, SHOT_DIR), flush=True)
''' % (NFV, POSE.rstrip("\n"), CAMKEYS)
exec(compile(src, SCRIPT + "[bake]", "exec"), dict(__name__="__main__", __file__=os.path.join(HERE, SCRIPT), SHOT_DIR=SHOT_DIR,
                                                   SCRIPT=SCRIPT, INJ_FILES=INJ_FILES))
