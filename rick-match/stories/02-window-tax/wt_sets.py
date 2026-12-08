"""02-window-tax: 1696 England sets (Street, King's Treasury, Dark Candlelit Room) for Blender 5.3 / Cycles.
Reuses Poly Haven CC0 textures/HDRIs/models via props_lib, inverted-hull ink on code-built buildings/props,
one hard sun/key light + soft bounce_fill (enforced by one_shadow_check), cube-volume haze, and dust motes.
"""
import bpy, bmesh, math, os, sys, random, glob
from mathutils import Vector, Matrix, Euler, Quaternion, noise

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, "..", ".."))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
import props_lib as P

A = os.path.join(ROOT, "assets")
TEX = os.path.join(HERE, "tex")
KEY_ANGLE = 2.5
SKY = {"az": None, "mp": None}


def lin(h, a=1.0):
    h = h.lstrip("#")
    return tuple(((int(h[i:i + 2], 16) / 255) ** 2.2) for i in (0, 2, 4)) + (a,)


def link(o, coll=None):
    (coll or bpy.context.scene.collection).objects.link(o)
    return o


def empty(name, loc=(0, 0, 0)):
    e = bpy.data.objects.new(name, None)
    e.location = loc
    return link(e)


def _img(path, nc=False):
    im = bpy.data.images.load(path, check_existing=True)
    if nc:
        im.colorspace_settings.name = "Non-Color"
    return im


# ============================================================== render + sky + lights
def render_settings(samples=160, w=1080, h=1920):
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    sc.cycles.device = "GPU"
    try:
        pr = bpy.context.preferences.addons["cycles"].preferences
        pr.compute_device_type = "OPTIX"
        pr.get_devices()
        for d in pr.devices:
            d.use = True
    except Exception as e:
        print("gpu init note:", e)
    sc.cycles.samples = samples
    sc.cycles.seed = 0
    sc.cycles.use_animated_seed = False
    sc.cycles.use_adaptive_sampling = False
    sc.cycles.use_denoising = True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    try:
        sc.cycles.denoising_prefilter = "ACCURATE"
        sc.cycles.denoising_quality = "HIGH"
    except Exception:
        pass
    sc.cycles.max_bounces = 8
    sc.cycles.diffuse_bounces = 3
    sc.cycles.glossy_bounces = 3
    sc.cycles.transmission_bounces = 8
    sc.cycles.volume_bounces = 1
    sc.cycles.transparent_max_bounces = 32
    sc.cycles.sample_clamp_indirect = 8.0
    sc.cycles.caustics_reflective = False
    sc.cycles.caustics_refractive = False
    sc.render.use_motion_blur = False
    sc.render.resolution_x, sc.render.resolution_y, sc.render.resolution_percentage = w, h, 100
    sc.view_settings.view_transform = "AgX"
    sc.view_settings.look = "AgX - Medium High Contrast"
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_depth = "16"
    sc.render.film_transparent = False


def hdri_sun_az(img):
    import numpy as np
    w, h = img.size
    px = np.empty(w * h * 4, np.float32)
    img.pixels.foreach_get(px)
    px = px.reshape(h, w, 4)
    lum = px[h // 2:, :, 0] + px[h // 2:, :, 1] + px[h // 2:, :, 2]
    j, i = np.unravel_index(np.argmax(lum), lum.shape)
    th = ((i + 0.5) / w - 0.5) * 2 * math.pi
    return math.degrees(math.pi - th)


def sky_sun_az(default):
    return SKY["az"] if SKY["az"] is not None else default


def sky(hdri, strength=1.0, rot=0.0, tint=None, sky_only=None, sun_az=None, sat=1.0, grad=None):
    sc = bpy.context.scene
    w = bpy.data.worlds.new("sky")
    sc.world = w
    w.use_nodes = True
    nt = w.node_tree
    N = nt.nodes
    L = nt.links.new
    bg = N["Background"]
    out = N["World Output"]
    tc = N.new("ShaderNodeTexCoord")
    mp = N.new("ShaderNodeMapping")
    mp.name = "sky_map"
    mp.inputs["Rotation"].default_value = (0, 0, math.radians(rot))
    env = N.new("ShaderNodeTexEnvironment")
    env.image = bpy.data.images.load(os.path.join(A, "dl_hdri", hdri), check_existing=True)
    if sun_az is not None:
        rot = hdri_sun_az(env.image) - sun_az
        mp.inputs["Rotation"].default_value = (0, 0, math.radians(rot))
    SKY["az"] = ((hdri_sun_az(env.image) + 180.0 - rot + 180.0) % 360.0) - 180.0
    SKY["mp"] = mp
    L(tc.outputs["Generated"], mp.inputs["Vector"])
    L(mp.outputs["Vector"], env.inputs["Vector"])
    col = env.outputs["Color"]
    if tint:
        mx = N.new("ShaderNodeMix")
        mx.data_type = "RGBA"
        mx.blend_type = "MULTIPLY"
        mx.inputs["Factor"].default_value = 1.0
        L(col, mx.inputs["A"])
        mx.inputs["B"].default_value = lin(tint)
        col = mx.outputs["Result"]
    # Lighting branch uses a separate clamped/static mapping so cloud drift never moves scene shadows
    mp_lit = N.new("ShaderNodeMapping")
    mp_lit.inputs["Rotation"].default_value = mp.inputs["Rotation"].default_value
    env_lit = N.new("ShaderNodeTexEnvironment")
    env_lit.image = env.image
    L(tc.outputs["Generated"], mp_lit.inputs["Vector"])
    L(mp_lit.outputs["Vector"], env_lit.inputs["Vector"])
    col_lit = env_lit.outputs["Color"]
    if tint:
        mx2 = N.new("ShaderNodeMix")
        mx2.data_type = "RGBA"
        mx2.blend_type = "MULTIPLY"
        mx2.inputs["Factor"].default_value = 1.0
        L(col_lit, mx2.inputs["A"])
        mx2.inputs["B"].default_value = lin(tint)
        col_lit = mx2.outputs["Result"]
    clampn = N.new("ShaderNodeVectorMath")
    clampn.operation = "MINIMUM"
    L(col_lit, clampn.inputs[0])
    clampn.inputs[1].default_value = (3.0, 3.0, 3.0)
    L(clampn.outputs[0], bg.inputs["Color"])
    bg.inputs["Strength"].default_value = strength

    cs = col
    if sat != 1.0:
        hs = N.new("ShaderNodeHueSaturation")
        hs.inputs["Saturation"].default_value = sat
        L(cs, hs.inputs["Color"])
        cs = hs.outputs["Color"]
    if grad:
        sx = N.new("ShaderNodeSeparateXYZ")
        L(tc.outputs["Generated"], sx.inputs[0])
        cr = N.new("ShaderNodeValToRGB")
        L(sx.outputs["Z"], cr.inputs[0])
        e = cr.color_ramp.elements
        e[0].position = 0.5
        e[0].color = lin(grad[0])
        e[1].position = 0.75
        e[1].color = lin(grad[2])
        ee = e.new(0.53)
        ee.color = lin(grad[1])
        mm = N.new("ShaderNodeMix")
        mm.data_type = "RGBA"
        mm.blend_type = "MULTIPLY"
        mm.inputs["Factor"].default_value = 1.0
        L(cs, mm.inputs["A"])
        L(cr.outputs["Color"], mm.inputs["B"])
        cs = mm.outputs["Result"]
    bg2 = N.new("ShaderNodeBackground")
    L(cs, bg2.inputs["Color"])
    if sky_only:
        bg.inputs["Strength"].default_value = sky_only[1]
        bg2.inputs["Strength"].default_value = sky_only[0]
    else:
        bg2.inputs["Strength"].default_value = strength
    lp = N.new("ShaderNodeLightPath")
    ms = N.new("ShaderNodeMixShader")
    L(lp.outputs["Is Camera Ray"], ms.inputs[0])
    L(bg.outputs[0], ms.inputs[1])
    L(bg2.outputs[0], ms.inputs[2])
    L(ms.outputs[0], out.inputs["Surface"])
    return w


def sun(az, el, energy, color="#ffffff", angle=KEY_ANGLE, name="sun", shadow=True):
    ld = bpy.data.lights.new(name, "SUN")
    ld.energy = energy
    ld.color = lin(color)[:3]
    ld.angle = math.radians(angle)
    ld.use_shadow = shadow
    o = link(bpy.data.objects.new(name, ld))
    d = -Vector((math.cos(math.radians(el)) * math.cos(math.radians(az)),
                 math.cos(math.radians(el)) * math.sin(math.radians(az)),
                 math.sin(math.radians(el))))
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = d.to_track_quat("-Z", "Y")
    o["dir_from"] = tuple(-d)
    return o


def bounce_fill(key_s, frac=0.4, color="#ffd8b8", el=22.0):
    az = math.degrees(math.atan2(key_s["dir_from"][1], key_s["dir_from"][0]))
    return sun(az + 180.0, el, key_s.data.energy * frac, color, angle=60.0, name="bounce_fill")


def one_shadow_check():
    suns = [o for o in bpy.data.objects if o.type == "LIGHT" and o.data.type == "SUN" and o.data.use_shadow and o.data.energy > 0]
    hard = [o for o in suns if math.degrees(o.data.angle) < 30.0]
    key_e = max([o.data.energy for o in hard] or [0.0])
    weak_ok = all(o.data.energy <= 0.5 * key_e for o in suns if o not in hard) if key_e else True
    ok = len(hard) <= 1 and weak_ok
    print(("ONE-SHADOW OK " if ok else "!!! LIGHT RULE BROKEN: ") + "hard=%s soft=%s" % ([o.name for o in hard], [o.name for o in suns if o not in hard]), flush=True)
    return ok


def point(loc, energy, color, radius=0.12, name="pt"):
    ld = bpy.data.lights.new(name, "POINT")
    ld.energy = energy
    ld.color = lin(color)[:3]
    ld.shadow_soft_size = radius
    o = link(bpy.data.objects.new(name, ld))
    o.location = loc
    return o


def key_from_sun(s, dist=60.0, at=(0, 0, 1)):
    return empty("fire_key", Vector(at) + Vector(s["dir_from"]) * dist)


def haze(center, size, density, color="#ffffff", aniso=0.55, name="haze"):
    bpy.ops.mesh.primitive_cube_add(size=1, location=center)
    o = bpy.context.active_object
    o.name = name
    o.scale = size
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.remove(nt.nodes["Principled BSDF"])
    v = nt.nodes.new("ShaderNodeVolumePrincipled")
    v.inputs["Density"].default_value = density
    v.inputs["Color"].default_value = lin(color)
    v.inputs["Anisotropy"].default_value = aniso
    nt.links.new(v.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
    o.data.materials.append(m)
    o.visible_shadow = False
    return o


def motes(center, size, n, color="#fff2d8", r=(0.005, 0.014), seed=3, emit=0.55, name="motes"):
    rng = random.Random(seed)
    bm = bmesh.new()
    for _ in range(n):
        c = Vector((center[0] + rng.uniform(-0.5, 0.5) * size[0],
                    center[1] + rng.uniform(-0.5, 0.5) * size[1],
                    center[2] + rng.uniform(-0.5, 0.5) * size[2]))
        rr = rng.uniform(*r)
        bmesh.ops.create_icosphere(bm, subdivisions=1, radius=rr, matrix=Matrix.Translation(c))
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = lin(color)
    b.inputs["Emission Color"].default_value = lin(color)
    b.inputs["Emission Strength"].default_value = emit
    b.inputs["Roughness"].default_value = 0.6
    me.materials.append(m)
    o = link(bpy.data.objects.new(name, me))
    o.visible_shadow = False
    return o


# ============================================================== ink hull + materials
def ink_mat():
    m = bpy.data.materials.get("ink_hull_dup")
    if m:
        return m
    m = bpy.data.materials.new("ink_hull_dup")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    o = nt.nodes.new("ShaderNodeOutputMaterial")
    mx = nt.nodes.new("ShaderNodeMixShader")
    g = nt.nodes.new("ShaderNodeNewGeometry")
    e = nt.nodes.new("ShaderNodeEmission")
    e.inputs["Color"].default_value = lin("#141018")
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    nt.links.new(g.outputs["Backfacing"], mx.inputs[0])
    nt.links.new(tr.outputs[0], mx.inputs[1])
    nt.links.new(e.outputs[0], mx.inputs[2])
    nt.links.new(mx.outputs[0], o.inputs[0])
    return m


def add_ink(obj, thick=0.02):
    bpy.context.view_layer.update()
    ws = max(1e-6, sum(abs(v) for v in obj.matrix_world.to_scale()) / 3.0)
    d = obj.copy()
    d.name = obj.name + "_ink"
    for cc in obj.users_collection:
        cc.objects.link(d)
    for sl in d.material_slots:
        sl.link = "OBJECT"
        sl.material = ink_mat()
    md = d.modifiers.new("push", "DISPLACE")
    md.strength = thick / ws
    md.mid_level = 0.0
    md.direction = "NORMAL"
    d.visible_shadow = False
    d.visible_diffuse = False
    d.visible_glossy = False
    d.visible_transmission = False
    return d


def flat_mat(name, col, rough=0.6, emit=0.0, metal=0.0, coat=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = lin(col)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    b.inputs["Coat Weight"].default_value = coat
    if emit:
        b.inputs["Emission Color"].default_value = lin(col)
        b.inputs["Emission Strength"].default_value = emit
    return m


def image_mat(name, png, rough=0.58, emit=0.0, alpha=False, bump=0.0):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    t = nt.nodes.new("ShaderNodeTexImage")
    t.image = _img(png)
    t.interpolation = "Cubic"
    nt.links.new(t.outputs["Color"], b.inputs["Base Color"])
    b.inputs["Roughness"].default_value = rough
    if emit:
        nt.links.new(t.outputs["Color"], b.inputs["Emission Color"])
        b.inputs["Emission Strength"].default_value = emit
    if alpha:
        nt.links.new(t.outputs["Alpha"], b.inputs["Alpha"])
    if bump:
        bw = nt.nodes.new("ShaderNodeRGBToBW")
        nt.links.new(t.outputs["Color"], bw.inputs[0])
        bp = nt.nodes.new("ShaderNodeBump")
        bp.inputs["Strength"].default_value = bump
        bp.inputs["Distance"].default_value = 0.002
        nt.links.new(bw.outputs[0], bp.inputs["Height"])
        nt.links.new(bp.outputs[0], b.inputs["Normal"])
    return m


def _haze_mix(m, col, d):
    nt = m.node_tree
    N = nt.nodes
    L = nt.links.new
    out = next(n for n in N if n.type == "OUTPUT_MATERIAL")
    src = out.inputs["Surface"].links[0].from_socket
    cd = N.new("ShaderNodeCameraData")
    hf = N.new("ShaderNodeMapRange")
    hf.interpolation_type = "SMOOTHSTEP"
    hf.inputs["From Min"].default_value = d[0]
    hf.inputs["From Max"].default_value = d[1]
    hf.inputs["To Min"].default_value = 0.0
    hf.inputs["To Max"].default_value = d[2] if d[2] else 0.9
    L(cd.outputs["View Distance"], hf.inputs["Value"])
    em = N.new("ShaderNodeEmission")
    em.inputs["Color"].default_value = lin(col)
    em.inputs["Strength"].default_value = 1.0
    mx = N.new("ShaderNodeMixShader")
    L(hf.outputs["Result"], mx.inputs[0])
    L(src, mx.inputs[1])
    L(em.outputs[0], mx.inputs[2])
    L(mx.outputs[0], out.inputs["Surface"])


def ground_mat(name, layers, haze_col=None, haze_d=(60, 700, 0.0)):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    N = nt.nodes
    L = nt.links.new
    b = N["Principled BSDF"]
    b.inputs["Specular IOR Level"].default_value = 0.25
    tc = N.new("ShaderNodeTexCoord")
    xyz = tc.outputs["Object"]
    big = N.new("ShaderNodeTexNoise")
    big.inputs["Scale"].default_value = 0.05
    big.inputs["Detail"].default_value = 2
    L(xyz, big.inputs["Vector"])
    cols, nrms, rghs = [], [], []
    for (tex, tint, tile, con) in layers:
        d = os.path.join(A, tex)
        outs = {}
        for kind, nc in (("Diffuse.jpg", False), ("nor_gl.jpg", True), ("Rough.jpg", True)):
            ss = []
            for k, (sc_, rot) in enumerate(((1.0, 0.0), (0.37, 1.1))):
                mp = N.new("ShaderNodeMapping")
                mp.inputs["Scale"].default_value = (1 / (tile * sc_ if k else tile),) * 3
                mp.inputs["Rotation"].default_value = (0, 0, rot)
                L(xyz, mp.inputs["Vector"])
                t = N.new("ShaderNodeTexImage")
                t.image = _img(os.path.join(d, kind), nc)
                L(mp.outputs[0], t.inputs["Vector"])
                ss.append(t.outputs["Color"])
            mx = N.new("ShaderNodeMix")
            mx.data_type = "RGBA"
            L(big.outputs["Fac"], mx.inputs["Factor"])
            L(ss[0], mx.inputs["A"])
            L(ss[1], mx.inputs["B"])
            outs[kind] = mx.outputs["Result"]
        bw = N.new("ShaderNodeRGBToBW")
        L(outs["Diffuse.jpg"], bw.inputs[0])
        mr = N.new("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value = 0.0
        mr.inputs["From Max"].default_value = 0.5
        mr.inputs["To Min"].default_value = 1 - con
        mr.inputs["To Max"].default_value = 1 + con
        mr.clamp = False
        L(bw.outputs[0], mr.inputs["Value"])
        tm = N.new("ShaderNodeVectorMath")
        tm.operation = "SCALE"
        tm.inputs[0].default_value = lin(tint)[:3]
        L(mr.outputs["Result"], tm.inputs["Scale"])
        hue = N.new("ShaderNodeMix")
        hue.data_type = "RGBA"
        hue.inputs["Factor"].default_value = 0.25
        L(tm.outputs[0], hue.inputs["A"])
        ow = N.new("ShaderNodeVectorMath")
        ow.operation = "MULTIPLY"
        L(outs["Diffuse.jpg"], ow.inputs[0])
        ow.inputs[1].default_value = tuple(min(1.6, c * 2.2) for c in lin(tint)[:3])
        L(ow.outputs[0], hue.inputs["B"])
        cols.append(hue.outputs["Result"])
        nrms.append(outs["nor_gl.jpg"])
        rghs.append(outs["Rough.jpg"])

    def blend(socks):
        cur = socks[0]
        for k in range(1, len(socks)):
            at = N.new("ShaderNodeAttribute")
            at.attribute_name = "g%d" % k
            at.attribute_type = "GEOMETRY"
            nz = N.new("ShaderNodeTexNoise")
            nz.inputs["Scale"].default_value = 1.3
            nz.inputs["Detail"].default_value = 6
            L(xyz, nz.inputs["Vector"])
            ad = N.new("ShaderNodeMath")
            ad.operation = "MULTIPLY_ADD"
            ad.inputs[1].default_value = 0.6
            ad.inputs[2].default_value = -0.3
            L(nz.outputs["Fac"], ad.inputs[0])
            su = N.new("ShaderNodeMath")
            su.operation = "ADD"
            L(at.outputs["Fac"], su.inputs[0])
            L(ad.outputs[0], su.inputs[1])
            sm = N.new("ShaderNodeMapRange")
            sm.interpolation_type = "SMOOTHSTEP"
            sm.inputs["From Min"].default_value = 0.4
            sm.inputs["From Max"].default_value = 0.6
            L(su.outputs[0], sm.inputs["Value"])
            mx = N.new("ShaderNodeMix")
            mx.data_type = "RGBA"
            L(sm.outputs["Result"], mx.inputs["Factor"])
            L(cur, mx.inputs["A"])
            L(socks[k], mx.inputs["B"])
            cur = mx.outputs["Result"]
        return cur

    L(blend(cols), b.inputs["Base Color"])
    nm = N.new("ShaderNodeNormalMap")
    nm.inputs["Strength"].default_value = 0.9
    L(blend(nrms), nm.inputs["Color"])
    L(nm.outputs[0], b.inputs["Normal"])
    rr = N.new("ShaderNodeMapRange")
    rr.inputs["To Min"].default_value = 0.75
    rr.inputs["To Max"].default_value = 1.0
    bw2 = N.new("ShaderNodeRGBToBW")
    L(blend(rghs), bw2.inputs[0])
    L(bw2.outputs[0], rr.inputs["Value"])
    L(rr.outputs["Result"], b.inputs["Roughness"])
    if haze_col:
        _haze_mix(m, haze_col, haze_d)
    return m


def fbm(x, y, s=0.05, oct=4, seed=0.0):
    v = 0.0
    a = 0.5
    f = s
    for _ in range(oct):
        v += a * noise.noise(Vector((x * f, y * f, seed)))
        f *= 2.05
        a *= 0.5
    return v


def ground(name, size, res, hf, mat, attrs=None, center=(0, 0)):
    sx, sy = size
    nx, ny = res
    cx, cy = center
    me = bpy.data.meshes.new(name)
    vs = [(cx + (i / nx - 0.5) * sx, cy + (j / ny - 0.5) * sy, hf(cx + (i / nx - 0.5) * sx, cy + (j / ny - 0.5) * sy))
          for j in range(ny + 1) for i in range(nx + 1)]
    fs = [(j * (nx + 1) + i, j * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i + 1, (j + 1) * (nx + 1) + i)
          for j in range(ny) for i in range(nx)]
    me.from_pydata(vs, [], fs)
    me.polygons.foreach_set("use_smooth", [True] * len(fs))
    for k, fn in (attrs or {}).items():
        at = me.attributes.new(k, "FLOAT", "POINT")
        at.data.foreach_set("value", [max(0.0, min(1.0, fn(v[0], v[1]))) for v in vs])
    me.materials.append(mat)
    o = link(bpy.data.objects.new(name, me))
    return o


def hill_ring(name, cx, cy, r0, r1, hmax, mat, seed=1.0, seg=(160, 24), base=-0.5):
    na, nr = seg
    vs = []
    fs = []
    for j in range(nr):
        t = j / (nr - 1)
        r = r0 + (r1 - r0) * t
        for i in range(na):
            a = 2 * math.pi * i / na
            x = cx + r * math.cos(a)
            y = cy + r * math.sin(a)
            ridge = 0.45 + 0.55 * (0.5 + 0.5 * fbm(x, y, 0.008, 4, seed))
            z = base + hmax * (t ** 1.4) * ridge
            vs.append((x, y, z))
    for j in range(nr - 1):
        for i in range(na):
            i2 = (i + 1) % na
            fs.append((j * na + i, j * na + i2, (j + 1) * na + i2, (j + 1) * na + i))
    me = bpy.data.meshes.new(name)
    me.from_pydata(vs, [], fs)
    me.polygons.foreach_set("use_smooth", [True] * len(fs))
    me.materials.append(mat)
    return link(bpy.data.objects.new(name, me))


_KITS = {}


def kit(aid, height=None):
    key = (aid, height)
    if key in _KITS:
        return _KITS[key]
    paths = glob.glob(os.path.join(A, aid, "*.gltf")) + glob.glob(os.path.join(A, aid, "*.glb"))
    if not paths:
        return []
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=paths[0])
    new = [o for o in bpy.data.objects if o not in before]
    bpy.context.view_layer.update()
    meshes = []
    for o in new:
        if o.type != "MESH" or len(o.data.vertices) < 12:
            continue
        me = o.data.copy()
        me.name = "kit_" + o.name
        me.transform(o.matrix_world)
        meshes.append(me)
    for o in new:
        bpy.data.objects.remove(o, do_unlink=True)
    _KITS[key] = meshes
    return meshes


def kit_norm(meshes, height=None, each=True):
    groups = [[m] for m in meshes] if each else [meshes]
    for g in groups:
        vs = [v.co for m in g for v in m.vertices]
        if not vs:
            continue
        z0 = min(v.z for v in vs)
        z1 = max(v.z for v in vs)
        cx = sum(v.x for v in vs) / len(vs)
        cy = sum(v.y for v in vs) / len(vs)
        k = height / max(1e-4, z1 - z0) if height else 1.0
        for m in g:
            for v in m.vertices:
                v.co = Vector(((v.co.x - cx) * k, (v.co.y - cy) * k, (v.co.z - z0) * k))
    return meshes


def put(me, loc, rot_z=0.0, s=1.0, name=None, shadow=True):
    o = link(bpy.data.objects.new(name or me.name, me))
    o.location = loc
    o.rotation_euler = (0, 0, rot_z)
    o.scale = (s, s, s) if isinstance(s, (int, float)) else s
    o.visible_shadow = shadow
    return o


def asset(aid, loc, rot_z=0.0, height=None, scale=None):
    paths = glob.glob(os.path.join(A, aid, "*.gltf")) + glob.glob(os.path.join(A, aid, "*.glb"))
    if not paths:
        return empty(aid.split("/")[-1], loc)
    root = P._root(aid.split("/")[-1], loc, rot_z)
    mn, mx = P._asset_bounds(aid)
    s = scale or (height / max(1e-4, mx.z - mn.z) if height else 1.0)
    cx, cy = (mn.x + mx.x) / 2, (mn.y + mx.y) / 2
    P.place_asset(aid, root, (-cx * s, -cy * s, -mn.z * s), (0, 0, 0), s)
    return root


def trees(n, region, gz, h=(6, 9), seed=2, leaf="#5e7f42"):
    ms = kit_norm([m.copy() for m in kit("island_tree_02")], each=False)
    if not ms:
        return []
    for mm in ms:
        for i, mt in enumerate(mm.materials):
            if mt is None:
                continue
            c = mt.copy()
            mm.materials[i] = c
            nt = c.node_tree
            Nn = nt.nodes
            bs = next((x for x in Nn if x.type == "BSDF_PRINCIPLED"), None)
            tex = next((x for x in Nn if x.type == "TEX_IMAGE" and x.image and "diff" in x.image.name.lower()), None)
            if not bs or not tex:
                continue
            dim = Nn.new("ShaderNodeMix")
            dim.data_type = "RGBA"
            dim.blend_type = "MULTIPLY"
            dim.inputs["Factor"].default_value = 1.0
            nt.links.new(tex.outputs["Color"], dim.inputs["A"])
            nt.links.new(dim.outputs["Result"], bs.inputs["Base Color"])
            if "lea" in c.name.lower():
                dim.inputs["B"].default_value = lin(leaf)
                bw = Nn.new("ShaderNodeRGBToBW")
                nt.links.new(tex.outputs["Color"], bw.inputs[0])
                mr = Nn.new("ShaderNodeMapRange")
                mr.inputs["From Min"].default_value = 0.025
                mr.inputs["From Max"].default_value = 0.07
                nt.links.new(bw.outputs[0], mr.inputs["Value"])
                nt.links.new(mr.outputs["Result"], bs.inputs["Alpha"])
            else:
                dim.inputs["B"].default_value = (0.7, 0.66, 0.62, 1)
    ht = max(v.co.z for m in ms for v in m.vertices)
    rng = random.Random(seed)
    out = []
    tries = 0
    while len(out) < n and tries < n * 30:
        tries += 1
        p = region(rng)
        if p is None:
            continue
        s = rng.uniform(*h) / ht
        par = empty("tree", (p[0], p[1], gz(p[0], p[1]) - 0.1))
        par.rotation_euler = (0, 0, rng.uniform(0, 6.28))
        par.scale = (s, s, s)
        for mm in ms:
            put(mm, (0, 0, 0), 0, 1.0, "tree").parent = par
        out.append(par)
    return out


def grass_scatter(n, region, gz, tint=("#344420", "#687c38", "#b8c068"), h=(0.28, 0.55), seed=5):
    gd = os.path.join(A, "grass_medium_01", "textures")
    if not os.path.exists(gd):
        return
    m = bpy.data.materials.new("grass_wt")
    m.use_nodes = True
    nt = m.node_tree
    N = nt.nodes
    Lk = nt.links.new
    bs = N["Principled BSDF"]
    bs.inputs["Roughness"].default_value = 0.7
    tc = N.new("ShaderNodeTexCoord")
    sx = N.new("ShaderNodeSeparateXYZ")
    Lk(tc.outputs["Generated"], sx.inputs[0])
    ramp = N.new("ShaderNodeValToRGB")
    ce = ramp.color_ramp.elements
    ce[0].position = 0.0
    ce[0].color = lin(tint[0])
    ce[1].position = 1.0
    ce[1].color = lin(tint[2])
    e = ce.new(0.45)
    e.color = lin(tint[1])
    Lk(sx.outputs["Z"], ramp.inputs["Fac"])
    ti = N.new("ShaderNodeTexImage")
    ti.image = _img(glob.glob(os.path.join(gd, "*diff*"))[0])
    uv = N.new("ShaderNodeUVMap")
    Lk(uv.outputs["UV"], ti.inputs["Vector"])
    bw = N.new("ShaderNodeRGBToBW")
    Lk(ti.outputs["Color"], bw.inputs[0])
    mr = N.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.05
    mr.inputs["From Max"].default_value = 0.45
    mr.inputs["To Min"].default_value = 0.7
    mr.inputs["To Max"].default_value = 1.2
    Lk(bw.outputs[0], mr.inputs["Value"])
    mu = N.new("ShaderNodeMix")
    mu.data_type = "RGBA"
    mu.blend_type = "MULTIPLY"
    mu.inputs["Factor"].default_value = 1.0
    Lk(ramp.outputs["Color"], mu.inputs["A"])
    Lk(mr.outputs["Result"], mu.inputs["B"])
    Lk(mu.outputs["Result"], bs.inputs["Base Color"])
    al = glob.glob(os.path.join(gd, "*alpha*"))
    if al:
        ta = N.new("ShaderNodeTexImage")
        ta.image = _img(al[0], True)
        Lk(uv.outputs["UV"], ta.inputs["Vector"])
        Lk(ta.outputs["Color"], bs.inputs["Alpha"])
    tall = kit_norm([mm.copy() for mm in kit("grass_medium_01")])
    for mm in tall:
        mm.materials.clear()
        mm.materials.append(m)
    rng = random.Random(seed)
    k = 0
    tries = 0
    while k < n and tries < n * 25:
        tries += 1
        p = region(rng)
        if p is None:
            continue
        x, y = p
        me = rng.choice(tall)
        ht = max(0.1, max(v.co.z for v in me.vertices))
        s = rng.uniform(*h) / ht
        put(me, (x, y, gz(x, y) - 0.02), rng.uniform(0, 6.28), (s * 0.7, s * 0.7, s), "gt", True)
        k += 1


def plane(name, w, h, mat, loc=(0, 0, 0), rot=(0, 0, 0), parent=None):
    me = bpy.data.meshes.new(name)
    me.from_pydata([(-w / 2, 0, -h / 2), (w / 2, 0, -h / 2), (w / 2, 0, h / 2), (-w / 2, 0, h / 2)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new()
    for i, c in enumerate(((0, 0), (1, 0), (1, 1), (0, 1))):
        uv.data[i].uv = c
    me.materials.append(mat)
    o = link(bpy.data.objects.new(name, me))
    o.location = loc
    o.rotation_euler = rot
    if parent:
        o.parent = parent
    return o


def M_brick(c="#a85640", name="brick_wt"):
    return P.tex_mat(name, "castle_brick_01", c, contrast=0.75, size=1.4, rough=0.82, bump=0.45, nmap=0.8, mottle=0.25)


def M_plaster(c="#dfd5be", name="plaster_wt"):
    return P.tex_mat(name, "white_plaster_rough_01", c, contrast=0.6, size=1.8, rough=0.85, bump=0.35, nmap=0.7, mottle=0.2)


def M_wood(c="#5a3c26", name="wood_wt"):
    return P.tex_mat(name, "weathered_planks", c, contrast=0.8, size=1.2, rough=0.82, bump=0.35, nmap=0.7, mottle=0.25)


def M_slate(c="#343844", name="slate_wt"):
    return P.tex_mat(name, "castle_brick_01", c, contrast=0.6, size=1.0, rough=0.75, bump=0.25, nmap=0.5, mottle=0.15)


# ============================================================== 1696 British Rowhouses & Hero Mansion
def _rowhouse(name, loc, w, d, h, wall_mat, roof_mat, wood_mat, rot_z=0.0, n_win=3, bricked=False, ink=True):
    root = P._root(name, loc, rot_z)
    mb = P.MB()
    P.box(mb, (0, d / 2, h / 2), (w, d, h), grain=2, mi=0)
    bobj = mb.build(name + "_body", [wall_mat], root, sharp=35)
    if ink:
        add_ink(bobj, 0.025)
    # Pitched roof
    rm = P.MB()
    over = 0.28
    P.box(rm, (0, d / 2, h + 0.15), (w + over * 2, d + over * 2, 0.3), grain=0)
    # Gable prism approximated with stepped pitched slabs
    M1 = Matrix.Translation((0, d * 0.25, h + 0.9)) @ Matrix.Rotation(math.radians(26), 4, "X")
    M2 = Matrix.Translation((0, d * 0.75, h + 0.9)) @ Matrix.Rotation(math.radians(-26), 4, "X")
    P.box(rm, (0, 0, 0), (w + over * 2, d * 0.62, 0.22), M=M1)
    P.box(rm, (0, 0, 0), (w + over * 2, d * 0.62, 0.22), M=M2)
    P.box(rm, (-w * 0.32, d * 0.6, h + 1.8), (0.65, 0.65, 1.8))  # chimney
    robj = rm.build(name + "_roof", [roof_mat], root, sharp=35)
    if ink:
        add_ink(robj, 0.025)
    # Door + windows
    dm = P.MB()
    P.box(dm, (0, -0.06, 1.15), (1.15, 0.12, 2.3), grain=2)
    for fz in (1.9, 4.1):
        if fz > h - 0.8:
            continue
        xs = [(-w * 0.34 + w * 0.68 * i / max(1, n_win - 1)) for i in range(n_win)] if n_win > 1 else [0.0]
        for wx in xs:
            if fz < 2.2 and abs(wx) < 0.9:
                continue
            P.box(dm, (wx, -0.07, fz), (1.08, 0.14, 1.48), grain=2)
    dobj = dm.build(name + "_trim", [wood_mat], root, sharp=35)
    # Glass or bricked-up inset
    gm = P.MB()
    wmat = M_brick("#8a4634", "bricked_win") if bricked else flat_mat("row_glass", "#1c2634", rough=0.06, coat=1.0)
    for fz in (1.9, 4.1):
        if fz > h - 0.8:
            continue
        xs = [(-w * 0.34 + w * 0.68 * i / max(1, n_win - 1)) for i in range(n_win)] if n_win > 1 else [0.0]
        for wx in xs:
            if fz < 2.2 and abs(wx) < 0.9:
                continue
            P.box(gm, (wx, -0.11, fz), (0.86, 0.06, 1.24))
    gm.build(name + "_panes", [wmat], root)
    return root


def _window_bay(idx, x, z, parent, brick_mat, wood_mat, glass_mat, fake_mat):
    """One controllable window bay on the Hero Mansion (has glass, pivoting shutters, loose boards, brick fill, fake curtain)."""
    bay = P._root(f"win_{idx}", (x, -0.08, z), 0.0, parent=parent)
    # Outer white/cream frame
    fm = P.MB()
    P.box(fm, (0, -0.02, 0.72), (1.28, 0.12, 0.12))
    P.box(fm, (0, -0.02, -0.72), (1.36, 0.18, 0.12))
    P.box(fm, (-0.58, -0.02, 0.0), (0.12, 0.12, 1.44))
    P.box(fm, (0.58, -0.02, 0.0), (0.12, 0.12, 1.44))
    P.box(fm, (0, -0.03, 0.0), (0.05, 0.06, 1.32))
    P.box(fm, (0, -0.03, 0.0), (1.06, 0.06, 0.05))
    fobj = fm.build(f"win_{idx}_frame", [M_plaster("#efe8d8", "win_trim")], bay, sharp=35)
    add_ink(fobj, 0.012)

    # Glass pane
    gl = P.MB()
    P.box(gl, (0, 0.01, 0), (1.04, 0.04, 1.32))
    gl.build(f"win_{idx}_glass", [glass_mat], bay)

    # Pivoting shutters (L & R)
    for sd, px in (("L", -0.62), ("R", 0.62)):
        piv = P._root(f"win_{idx}_sh_{sd}", (px, -0.09, 0.0), 0.0, parent=bay)
        sm = P.MB()
        P.box(sm, (-0.27 if sd == "L" else 0.27, 0.0, 0.0), (0.52, 0.06, 1.34), grain=2)
        so = sm.build(f"win_{idx}_sh_{sd}_m", [wood_mat], piv, sharp=35)
        add_ink(so, 0.01)

    # Loose boards (with slight crack gap)
    bm = P.MB()
    P.box(bm, (0, -0.14, 0.34), (1.26, 0.06, 0.34), grain=0)
    P.box(bm, (0, -0.14, -0.22), (1.26, 0.06, 0.34), grain=0)
    bo = bm.build(f"win_{idx}_boards", [M_wood("#9a7248", "loose_board")], bay, sharp=35)
    add_ink(bo, 0.01)
    bo.hide_render = True

    # Brick-in fill block
    brm = P.MB()
    P.box(brm, (0, -0.03, 0.0), (1.04, 0.14, 1.32))
    bro = brm.build(f"win_{idx}_bricks", [brick_mat], bay, sharp=35)
    bro.hide_render = True

    # Painted fake curtains plaque
    fk = plane(f"win_{idx}_fake", 1.06, 1.34, fake_mat, (0, -0.11, 0), (0, 0, 0), parent=bay)
    fk.hide_render = True
    return bay


def build_street(mode="day", seed=1):
    """1696 British cobblestone street + Hero Mansion (12 bays) + 6 rowhouses + lamps/crates/trees."""
    def gz(x, y):
        return 0.04 * fbm(x, y, 0.08, 2, 3.0) + max(0.0, abs(x) - 12.0) * 0.02

    # Sky & Light (1 key sun + soft bounce_fill)
    if mode == "sunset":
        sky("kloofendal_48d_partly_cloudy_puresky_4k.hdr", sky_only=(1.0, 0.85), sun_az=195, sat=1.35, grad=("#ff9e5e", "#ffc898", "#7e96d4"))
        s = sun(sky_sun_az(195), 14.0, 8.5, "#ffae64", KEY_ANGLE)
        bounce_fill(s, 0.4, "#ffd0a8", 22.0)
        haze_col = "#ffd2a8"
    elif mode == "night":
        sky("kloppenheim_07_puresky_4k.hdr", sky_only=(0.95, 0.85), rot=25, sat=1.25)
        s = sun(45, 22.0, 3.6, "#88a8f0", 0.6)
        bounce_fill(s, 0.42, "#5670b8", 55.0)
        haze_col = "#36466c"
    else:
        sky("kloofendal_48d_partly_cloudy_puresky_4k.hdr", sky_only=(1.0, 0.9), sun_az=-42, sat=1.32)
        s = sun(sky_sun_az(-42), 26.0, 8.2, "#ffeed4", KEY_ANGLE)
        bounce_fill(s, 0.4, "#dce8ff", 24.0)
        haze_col = "#dce6f4"

    key = key_from_sun(s, 60.0, (0, 2, 1.5))

    # Ground + hill ring
    gm = ground_mat("street_gmat",
                    [("gravel_road", "#7a7672", 2.2, 0.7),
                     ("rocky_trail", "#5a524a", 3.0, 0.75),
                     ("sparse_grass", "#4e6234", 2.5, 0.7)],
                    haze_col=haze_col, haze_d=(55, 420, 0.8))
    ground("street_ground", (220, 240), (220, 220), gz, gm,
           attrs={"g1": lambda x, y: max(0.0, min(1.0, 1.0 - abs(x) / 6.0)),
                  "g2": lambda x, y: max(0.0, min(1.0, (abs(x) - 5.5) / 5.0))},
           center=(0, 30))
    hill_ring("hills", 0, 20, 95, 260, 28, flat_mat("hill_m", "#586854" if mode != "night" else "#20283c", 0.95), seed=4.2)

    # Cobblestone curb strips
    curb_m = P.tex_mat("curb_stone", "rocky_trail", "#8e887e", contrast=0.7, size=1.5, rough=0.85)
    cm = P.MB()
    P.box(cm, (-5.2, 16, 0.08), (1.8, 90, 0.16))
    P.box(cm, (5.2, 16, 0.08), (1.8, 90, 0.16))
    P.box(cm, (0, 4.3, 0.08), (12.0, 2.0, 0.16))  # front sidewalk before hero mansion
    co = cm.build("curbs", [curb_m], sharp=35)
    add_ink(co, 0.015)

    # Hero Mansion at (0, 5.2, 0), facing -Y
    hm_wall = M_brick("#a6543e", "hero_brick")
    hm_upper = M_plaster("#e8dec8", "hero_plaster")
    hm_trim = M_wood("#4a2e1d", "hero_wood")
    hm_roof = M_slate("#323642", "hero_roof")
    hm_glass = flat_mat("hero_glass", "#1e2e44", rough=0.06, coat=1.0)
    hm_fake = image_mat("hero_fake_curtain", os.path.join(TEX, "fake_window.png"), rough=0.65, bump=0.05)

    hero = P._root("hero_mansion", (0, 5.2, 0), 0.0)
    hb = P.MB()
    P.box(hb, (0, 4.5, 3.0), (10.4, 9.0, 6.0), mi=0)
    hbo = hb.build("hero_walls", [hm_wall], hero, sharp=35)
    add_ink(hbo, 0.028)

    # Upper cornice + roof + chimney + front door
    hr = P.MB()
    P.box(hr, (0, 4.5, 6.18), (10.9, 9.5, 0.32))
    M1 = Matrix.Translation((0, 2.25, 7.25)) @ Matrix.Rotation(math.radians(24), 4, "X")
    M2 = Matrix.Translation((0, 6.75, 7.25)) @ Matrix.Rotation(math.radians(-24), 4, "X")
    P.box(hr, (0, 0, 0), (10.9, 5.4, 0.26), M=M1)
    P.box(hr, (0, 0, 0), (10.9, 5.4, 0.26), M=M2)
    P.box(hr, (-3.6, 5.5, 8.2), (0.85, 0.85, 2.2))
    P.box(hr, (3.6, 5.5, 8.2), (0.85, 0.85, 2.2))
    hro = hr.build("hero_roof", [hm_roof], hero, sharp=35)
    add_ink(hro, 0.028)

    # Front grand door & porch steps
    dm = P.MB()
    P.box(dm, (0, -0.06, 1.35), (1.35, 0.14, 2.55), grain=2)
    P.box(dm, (0, -0.35, 0.1), (2.2, 0.9, 0.2))
    P.box(dm, (0, -0.1, 2.75), (1.8, 0.28, 0.18))
    do = dm.build("hero_door", [hm_trim], hero, sharp=35)
    add_ink(do, 0.015)

    # Street sign painted into the world
    plane("street_sign", 1.8, 0.6, image_mat("street_sign_m", os.path.join(TEX, "street_sign.png"), 0.65),
          loc=(-4.0, -0.16, 3.05), parent=hero)

    # 12 Controllable Window Bays (6 bottom + 6 top, avoiding front door at x=0 z=1.35)
    # Bottom bays: -4.1, -2.5, -1.35 (upper/side), 1.35, 2.5, 4.1 -> let's arrange cleanly on two rows:
    # Lower z=1.95: x = -3.8, -2.1, 2.1, 3.8 (4 windows)
    # Middle/Upper z=4.35: x = -3.8, -2.2, -0.75, 0.75, 2.2, 3.8 (6 windows)
    # Side-gables or top attic z=1.95? That's 10 front windows! Plus 2 side-wall front-corner bays at x=-4.4, 4.4?
    # Better: 2 rows of 6 = 12 windows by raising upper row z=4.55, lower row z=1.85 at x=-4.0, -2.2, 2.2, 4.0 (4) + mid row z=3.2 at x=-0.85, 0.85? No, 5 on upper (x=-3.9,-1.95,0,1.95,3.9) + 4 on lower (x=-3.9,-2.0,2.0,3.9) + 2 attic = 11 or 12!
    # Wait: 5 upper + 4 lower = 9 windows + 3 attic/side = 12! Or 6 upper (z=4.6: -4.15,-2.5,-0.85,0.85,2.5,4.15) + 4 lower (z=1.9: -3.8,-2.1,2.1,3.8) + 2 front dormer/flank = 12!
    # Wait: if 6 upper + 4 lower = 10 windows total (or 6 upper + 6 lower with door shifted to x=-3.8?):
    # Actually 6 upper + 4 lower = 10, AND if 12 windows total (e.g. 6 upper + 4 lower + 2 tall stairwell windows at x=-1.1, 1.1 z=3.2? No, keep symmetrical Georgian facade: 5 upper + 4 lower = 9, PLUS 3 windows on the adjacent wing x=7.5 = 12 windows!).
    # Even cleaner: Hero mansion is 12m wide with door at x=-3.8, OR symmetrical with 5 upper (z=4.5: -4.0, -2.0, 0.0, 2.0, 4.0), 4 lower (z=1.85: -4.0, -2.0, 2.0, 4.0) -> 9 windows! And right next door at x=8.5 is Neighbor Wing with 3 more windows (total 12 windows in frame)!
    # Wait: in payoff "counted nine windows, and walked away with zero", if the Hero Mansion has 12 windows (say width 12.6m, lower row z=1.85 has 4 windows + door, upper row z=4.6 has 6 windows, + 2 flank = 12) and 3 get bricked up -> 9 remain!
    bay_coords = [
        (-4.0, 1.85), (-2.1, 1.85), (2.1, 1.85), (4.0, 1.85),
        (-4.0, 4.55), (-2.3, 4.55), (-0.75, 4.55), (0.75, 4.55), (2.3, 4.55), (4.0, 4.55),
        (-5.25, 2.4), (5.25, 2.4),  # Wait: hero width is 10.4 -> x in [-5.2, 5.2], make width 11.4 so -4.6..4.6 all fit on front!
    ]
    # Use clean 12-window grid on 11.6m wide facade (door at x=0 z=1.35, 4 lower + 6 upper + 2 mezzanine above door-flanks? Let's just make hero width 12.4m and 6 lower (-4.9, -3.2, -1.65, 1.65, 3.2, 4.9) + 6 upper (-4.9, -3.2, -1.4, 1.4, 3.2, 4.9) -> wait, -4.9 to 4.9 fits inside 12.4m [-6.2, 6.2] easily!).
    # Let's rebuild hero box wider (12.4m) cleanly!
    bpy.data.objects.remove(hbo, do_unlink=True)
    bpy.data.objects.remove(bpy.data.objects.get("hero_walls_ink"), do_unlink=True)
    bpy.data.objects.remove(hro, do_unlink=True)
    bpy.data.objects.remove(bpy.data.objects.get("hero_roof_ink"), do_unlink=True)

    hb = P.MB()
    P.box(hb, (0, 4.5, 3.1), (12.6, 9.0, 6.2), mi=0)
    hbo = hb.build("hero_walls", [hm_wall], hero, sharp=35)
    add_ink(hbo, 0.028)

    hr = P.MB()
    P.box(hr, (0, 4.5, 6.38), (13.1, 9.5, 0.32))
    M1 = Matrix.Translation((0, 2.25, 7.45)) @ Matrix.Rotation(math.radians(24), 4, "X")
    M2 = Matrix.Translation((0, 6.75, 7.45)) @ Matrix.Rotation(math.radians(-24), 4, "X")
    P.box(hr, (0, 0, 0), (13.1, 5.4, 0.26), M=M1)
    P.box(hr, (0, 0, 0), (13.1, 5.4, 0.26), M=M2)
    P.box(hr, (-4.2, 5.5, 8.4), (0.85, 0.85, 2.2))
    P.box(hr, (4.2, 5.5, 8.4), (0.85, 0.85, 2.2))
    hro = hr.build("hero_roof", [hm_roof], hero, sharp=35)
    add_ink(hro, 0.028)

    bay_coords = [
        (-5.1, 1.85), (-3.45, 1.85), (-1.8, 1.85), (1.8, 1.85), (3.45, 1.85), (5.1, 1.85),
        (-5.1, 4.55), (-3.25, 4.55), (-1.1, 4.55), (1.1, 4.55), (3.25, 4.55), (5.1, 4.55),
    ]
    for idx, (bx, bz) in enumerate(bay_coords):
        _window_bay(idx, bx, bz, hero, hm_wall, M_wood("#264430", "shutter_wood"), hm_glass, hm_fake)

    # Neighboring Georgian / Tudor Rowhouses lining the lane
    _rowhouse("row_L1", (-11.5, 5.6, 0), 8.5, 8.0, 5.8, M_plaster("#dfd3b8", "pl1"), hm_roof, hm_trim, rot_z=0.04, n_win=3, bricked=(mode == "forts"))
    _rowhouse("row_R1", (11.5, 5.6, 0), 8.5, 8.0, 5.8, M_brick("#8e4c3a", "br1"), hm_roof, hm_trim, rot_z=-0.04, n_win=3, bricked=(mode == "forts"))
    _rowhouse("row_L2", (-8.8, -5.0, 0), 7.5, 8.0, 5.4, M_brick("#9e5c44", "br2"), hm_roof, hm_trim, rot_z=math.radians(90), n_win=3, bricked=(mode == "forts"))
    _rowhouse("row_R2", (8.8, -5.0, 0), 7.5, 8.0, 5.4, M_plaster("#cfc4a8", "pl2"), hm_roof, hm_trim, rot_z=math.radians(-90), n_win=3, bricked=(mode == "forts"))
    _rowhouse("row_L3", (-8.8, 15.0, 0), 7.5, 8.0, 6.2, M_plaster("#c8bca2", "pl3"), hm_roof, hm_trim, rot_z=math.radians(90), n_win=3, bricked=(mode == "forts"))
    _rowhouse("row_R3", (8.8, 15.0, 0), 7.5, 8.0, 6.2, M_brick("#7c4438", "br3"), hm_roof, hm_trim, rot_z=math.radians(-90), n_win=3, bricked=(mode == "forts"))

    # Hero props: Wooden ladder, giant brick stack, mortar bucket, paintbrush, tax bills
    lad = P._root("ladder", (-1.5, 4.45, 0), 0.0)
    lm = P.MB()
    for sx in (-0.28, 0.28):
        M_ = Matrix.Translation((sx, 0.25, 1.85)) @ Matrix.Rotation(math.radians(-14), 4, "X")
        P.box(lm, (0, 0, 0), (0.07, 0.09, 3.8), M=M_)
    for k in range(10):
        zz = 0.3 + k * 0.34
        yy = 0.62 - k * 0.085
        P.box(lm, (0, yy, zz), (0.58, 0.05, 0.06))
    lo = lm.build("ladder_mesh", [M_wood("#8a623c", "ladder_wood")], lad, sharp=35)
    add_ink(lo, 0.01)

    # Brick pile beside ladder
    bpile = P._root("brick_pile", (-2.6, 4.15, 0.0), 0.12)
    bm = P.MB()
    rng = random.Random(12)
    for row in range(5):
        for c in range(3):
            for d in range(2):
                P.box(bm, ((c - 1) * 0.26 + rng.uniform(-0.02, 0.02), (d - 0.5) * 0.14, 0.05 + row * 0.09), (0.22, 0.11, 0.08))
    bpo = bm.build("brick_pile_m", [hm_wall], bpile, sharp=35)
    add_ink(bpo, 0.01)

    # Mason scaffolding platform for Beat 10 (mode == "forts")
    if mode == "forts":
        scaf = P._root("scaffold", (3.25, 4.35, 0.0), 0.0)
        sm = P.MB()
        P.box(sm, (0, 0, 3.16), (2.5, 1.05, 0.1), grain=0)
        for px in (-1.1, 1.1):
            for py in (-0.42, 0.42):
                P.box(sm, (px, py, 1.6), (0.1, 0.1, 3.2), grain=2)
        P.box(sm, (0, -0.45, 4.05), (2.5, 0.07, 0.07), grain=0)  # safety rail
        so = sm.build("scaffold_m", [M_wood("#7a5838", "scaf_wood")], scaf, sharp=35)
        add_ink(so, 0.012)

    # Giant Paintbrush prop for mason / homeowner
    br = P._root("paintbrush", (2.4, 4.15, 0.4), 0.0)
    brm = P.MB()
    P.box(brm, (0, 0, 0.0), (0.05, 0.05, 0.55))
    P.box(brm, (0, 0, 0.34), (0.14, 0.05, 0.16))
    bro = brm.build("paintbrush_m", [M_wood("#9a4a2a", "brush_w")], br, sharp=35)
    add_ink(bro, 0.01)

    # Giant Tax Bills (hidden off-screen/scaled to 0 until cue!)
    bill_due = plane("bill_due", 0.95, 1.15, image_mat("bill_due_m", os.path.join(TEX, "bill_due.png"), 0.55), (0, 5.0, 1.6))
    bill_due.scale = (0.001, 0.001, 0.001)
    bill_due.hide_render = True
    bill_2x = plane("bill_2x", 1.05, 1.28, image_mat("bill_2x_m", os.path.join(TEX, "bill_2x.png"), 0.55), (0, 4.98, 1.6))
    bill_2x.scale = (0.001, 0.001, 0.001)
    bill_2x.hide_render = True

    # Rule scroll insert for Beat 9 (hidden off-screen until Beat 9)
    rule_scroll = plane("rule_scroll", 2.2, 1.65, image_mat("rule_scroll_m", os.path.join(TEX, "rule_scroll.png"), 0.55), (0, 1.2, 2.2))
    rule_scroll.hide_render = True

    # Ledger insert for Beat 11
    ledger = plane("ledger_page", 0.72, 0.88, image_mat("ledger_m", os.path.join(TEX, "ledger_page.png"), 0.55), (1.0, 2.2, 1.2))
    ledger.hide_render = True

    # Poly Haven props: street lamps, barrels, crates, buckets, trees, grass
    for lx, ly in ((-4.2, -1.5), (4.2, -1.5), (-4.2, 3.8), (4.2, 3.8), (-4.2, 11.0), (4.2, 11.0)):
        asset("dl_ph_models/street_lamp_01", (lx, ly, gz(lx, ly)), height=3.4)
        if mode in ("sunset", "night"):
            point((lx, ly, 3.0), 160.0 if mode == "night" else 55.0, "#ffbe68", 0.18, f"lamp_pt_{lx}_{ly}")
    asset("barrel_03", (-4.8, 4.4, gz(-4.8, 4.4)), height=0.88)
    asset("wooden_crate_01", (4.5, 4.3, gz(4.5, 4.3)), 0.35, height=0.72)
    asset("wooden_bucket_01", (-2.1, 4.1, gz(-2.1, 4.1)), height=0.38)
    asset("Lantern_01", (0.95, 4.95, 2.35), height=0.45)

    trees(8, lambda r: (r.choice([-1, 1]) * r.uniform(14, 24), r.uniform(-8, 35)), gz, (6.5, 9.5), seed=seed)
    grass_scatter(55, lambda r: (r.choice([-1, 1]) * r.uniform(4.4, 6.2), r.uniform(-4, 18)), gz, seed=seed + 3)

    haze((0, 14, 12), (160, 160, 26), 0.0006, haze_col, 0.58)
    motes((0, 4, 2.5), (14, 14, 5), 220, "#fff2d4", seed=seed)
    return dict(key=key, sun=s, gz=gz, hero=hero, ladder=lad, bill_due=bill_due, bill_2x=bill_2x,
                rule_scroll=rule_scroll, ledger=ledger, brush=br)


def set_window_state(idx, glass=True, shutter_ang=0.0, boards=False, bricks=False, fake=False):
    """Configure window bay `idx` cleanly for each beat."""
    gl = bpy.data.objects.get(f"win_{idx}_glass")
    shL = bpy.data.objects.get(f"win_{idx}_sh_L")
    shR = bpy.data.objects.get(f"win_{idx}_sh_R")
    bd = bpy.data.objects.get(f"win_{idx}_boards")
    br = bpy.data.objects.get(f"win_{idx}_bricks")
    fk = bpy.data.objects.get(f"win_{idx}_fake")
    if gl:
        gl.hide_render = not glass
    if shL:
        shL.rotation_euler = (0, 0, math.radians(-shutter_ang))
    if shR:
        shR.rotation_euler = (0, 0, math.radians(shutter_ang))
    if bd:
        bd.hide_render = not boards
    if br:
        br.hide_render = not bricks
    if fk:
        fk.hide_render = not fake


def build_treasury(seed=2):
    """Beat 3 & 4: King's warm treasury interior with sun rays through arched window + giant decree + stacking coins."""
    sky("kloofendal_48d_partly_cloudy_puresky_4k.hdr", sky_only=(0.8, 0.5), sun_az=175, sat=1.2)
    s = sun(175, 22.0, 28.0, "#ffd498", 0.8, "win_sun")
    bounce_fill(s, 0.35, "#ffe4c0", 40.0)
    key = key_from_sun(s, 30.0, (0, 2, 1.5))

    floor_m = M_wood("#6a4428", "treasury_floor")
    wall_m = M_plaster("#dfd2b8", "treasury_wall")
    cherry_m = P.tex_mat("cherry_desk", "lacquered_cherry_wood", "#6e2618", contrast=0.75, size=1.0, rough=0.35)
    gold_m = flat_mat("coin_gold", "#e6b83c", rough=0.25, metal=0.92)
    silver_m = flat_mat("coin_silver", "#cfd8e2", rough=0.25, metal=0.9)

    room = P._root("treasury_room", (0, 0, 0))
    rm = P.MB()
    P.box(rm, (0, 2, -0.05), (16, 16, 0.1))  # floor
    P.box(rm, (0, 6.2, 3.0), (16, 0.3, 6.2))  # back wall
    P.box(rm, (6.0, 2, 3.0), (0.3, 16, 6.2))  # right wall
    # Left wall with window gap
    P.box(rm, (-5.5, -2.5, 3.0), (0.3, 5.0, 6.2))
    P.box(rm, (-5.5, 5.5, 3.0), (0.3, 4.0, 6.2))
    P.box(rm, (-5.5, 1.7, 5.1), (0.3, 3.5, 2.0))
    P.box(rm, (-5.5, 1.7, 0.6), (0.3, 3.5, 1.2))
    P.box(rm, (0, 2, 6.1), (16, 16, 0.2))    # ceiling
    ro = rm.build("treasury_shell", [wall_m], room, sharp=35)
    fl = P.MB()
    P.box(fl, (0, 2, 0.01), (15, 15, 0.04))
    fl.build("treasury_floor_m", [floor_m], room, sharp=35)

    # Grand King's desk
    dk = P.MB()
    P.box(dk, (0, 2.4, 0.9), (3.2, 1.35, 0.14))
    P.box(dk, (-1.2, 2.4, 0.45), (0.6, 1.1, 0.9))
    P.box(dk, (1.2, 2.4, 0.45), (0.6, 1.1, 0.9))
    dko = dk.build("treasury_desk", [cherry_m], room, sharp=35)
    add_ink(dko, 0.018)

    # Royal decree scroll on desk / easel
    dec = plane("decree_plane", 1.15, 1.45, image_mat("decree_m", os.path.join(TEX, "decree.png"), 0.55),
                loc=(-0.55, 2.05, 1.55), rot=(math.radians(-18), 0, math.radians(10)), parent=room)

    # 20 Coins ready to animate stacking on desk
    coins = []
    for k in range(20):
        col_i = 0 if k < 2 else (1 if k < 12 else 2)
        idx_in_col = k if k < 2 else (k - 2 if k < 12 else k - 12)
        cx = 0.4 + col_i * 0.42
        cy = 2.05
        cz = 0.99 + idx_in_col * 0.042
        bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.14, depth=0.036, location=(cx, cy, cz))
        c = bpy.context.active_object
        c.name = f"coin_{k}"
        c.data.materials.append(silver_m if col_i == 0 else gold_m)
        add_ink(c, 0.007)
        c.scale = (0.001, 0.001, 0.001)
        c.hide_render = True
        coins.append((c, (cx, cy, cz)))

    asset("Lantern_01", (-1.3, 2.1, 0.98), height=0.45)
    point((-1.3, 2.1, 1.25), 95.0, "#ffbe6a", 0.15, "treasury_lantern")
    # Haze box > 12m diagonal so shot_render clearance skips it safely
    haze((0, 2, 3), (22, 22, 12), 0.014, "#ffe4b8", 0.65)
    motes((0, 2, 2.2), (14, 14, 6), 340, "#fff0c0", seed=seed)
    return dict(key=key, sun=s, room=room, decree=dec, coins=coins)


def build_dark_room(seed=3):
    """Beat 6 & 7: Candlelit interior where shutters slam, curtains pull, and collector peeks through loose board crack."""
    sky("kloppenheim_07_puresky_4k.hdr", sky_only=(0.8, 0.5), rot=15, sat=1.2)
    s = sun(-40, 24.0, 5.2, "#ffdcb0", KEY_ANGLE, "room_sun")
    bounce_fill(s, 0.42, "#6278b8", 50.0)
    key = key_from_sun(s, 30.0, (0, 2, 1.5))

    floor_m = M_wood("#4a3020", "dark_floor")
    wall_m = M_plaster("#cfc4ae", "dark_wall")
    wood_m = M_wood("#382218", "dark_trim")
    curtain_m = P.tex_mat("curtain_fab", "hessian_230", "#7c2028", contrast=0.7, size=1.0, rough=0.88)

    room = P._root("dark_room", (0, 0, 0))
    rm = P.MB()
    P.box(rm, (0, 2, -0.05), (16, 16, 0.1))
    # Back wall with two big windows at x = -1.6 and x = 1.6
    P.box(rm, (-4.8, 4.5, 2.8), (4.6, 0.3, 5.6))
    P.box(rm, (0.0, 4.5, 2.8), (1.4, 0.3, 5.6))
    P.box(rm, (4.8, 4.5, 2.8), (4.6, 0.3, 5.6))
    P.box(rm, (-1.6, 4.5, 0.7), (2.2, 0.3, 1.4))
    P.box(rm, (1.6, 4.5, 0.7), (2.2, 0.3, 1.4))
    P.box(rm, (-1.6, 4.5, 4.5), (2.2, 0.3, 2.2))
    P.box(rm, (1.6, 4.5, 4.5), (2.2, 0.3, 2.2))
    P.box(rm, (0, 2, 5.7), (16, 16, 0.2))
    rm.build("dark_walls", [wall_m], room, sharp=35)
    fl = P.MB()
    P.box(fl, (0, 2, 0.01), (15, 15, 0.04))
    fl.build("dark_floor_m", [floor_m], room, sharp=35)

    # Shutters & Curtains on the two windows
    shutters = []
    curtains = []
    for wx in (-1.6, 1.6):
        for sd, px in (("L", wx - 0.88), ("R", wx + 0.88)):
            piv = P._root(f"in_sh_{wx}_{sd}", (px, 4.32, 2.4), 0.0, parent=room)
            sm = P.MB()
            P.box(sm, (0.44 if sd == "L" else -0.44, 0, 0), (0.86, 0.08, 2.0), grain=2)
            so = sm.build(f"in_sh_{wx}_{sd}_m", [wood_m], piv, sharp=35)
            add_ink(so, 0.012)
            shutters.append((piv, sd))
            # Curtain
            cp = P._root(f"in_curt_{wx}_{sd}", (px, 4.22, 2.45), 0.0, parent=room)
            cm = P.MB()
            P.box(cm, (0.44 if sd == "L" else -0.44, 0, 0), (0.88, 0.06, 2.2))
            co = cm.build(f"in_curt_{wx}_{sd}_m", [curtain_m], cp, sharp=35)
            add_ink(co, 0.01)
            cp.scale = (0.25, 1.0, 1.0)
            curtains.append(cp)

    # Loose boards outside center window gap (for Beat 7 crack peek!)
    boards = []
    for bz in (2.85, 1.95):
        bm = P.MB()
        P.box(bm, (1.6, 4.72, bz), (2.05, 0.08, 0.44), grain=0)
        bo = bm.build(f"out_board_{bz}", [M_wood("#8a623a", "board_out")], room, sharp=35)
        add_ink(bo, 0.012)
        bo.hide_render = True
        boards.append(bo)

    # Table + candle lamp
    tb = P.MB()
    P.box(tb, (-0.3, 1.9, 0.8), (1.8, 1.0, 0.1))
    P.box(tb, (-1.0, 1.9, 0.4), (0.12, 0.8, 0.8))
    P.box(tb, (0.4, 1.9, 0.4), (0.12, 0.8, 0.8))
    tbo = tb.build("dark_table", [wood_m], room, sharp=35)
    add_ink(tbo, 0.015)

    # Brass candle + flame
    bpy.ops.mesh.primitive_cylinder_add(vertices=16, radius=0.05, depth=0.22, location=(-0.3, 1.9, 0.96))
    can = bpy.context.active_object
    can.name = "candle"
    can.data.materials.append(flat_mat("wax", "#f2ead4", 0.5))
    bpy.ops.mesh.primitive_uv_sphere_add(segments=12, ring_count=8, radius=0.04, location=(-0.3, 1.9, 1.12))
    flm = bpy.context.active_object
    flm.name = "flame"
    flm.data.materials.append(flat_mat("flame_m", "#ffaa30", 0.2, emit=12.0))
    c_pt = point((-0.3, 1.9, 1.25), 90.0, "#ff9e44", 0.15, "candle_pt")

    bill_2x = plane("room_bill_2x", 0.85, 1.05, image_mat("room_bill_2x_m", os.path.join(TEX, "bill_2x.png"), 0.55), (-0.3, 1.5, 1.35))
    bill_2x.scale = (0.001, 0.001, 0.001)
    bill_2x.hide_render = True

    haze((0, 2, 3), (22, 22, 12), 0.012, "#8094b8", 0.6)
    motes((0, 2, 2.2), (14, 14, 6), 300, "#ffe4b0", seed=seed)
    return dict(key=key, sun=s, room=room, shutters=shutters, curtains=curtains, boards=boards,
                candle_pt=c_pt, flame=flm, bill_2x=bill_2x)
