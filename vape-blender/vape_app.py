"""Vape App for Blender: builds an animated box-mod vape and a live control panel.

Open vape_app.blend (allow scripts when asked), or open this file in Blender's
Scripting tab and press Run. Then: 3D View > press N > "Vape" tab > Start app.
"""
bl_info = {
    "name": "Vape App",
    "author": "",
    "version": (1, 0, 0),
    "blender": (4, 0, 0),
    "location": "3D View > Sidebar > Vape",
    "description": "Animated vape with live controls and smoke tricks",
    "category": "3D View",
}

import math
import random
import time

import bmesh
import bpy

CTRL = "VAPE_Control"
COLL = "Vape"
FPS = 30
TIP = 13.05  # height of the mouthpiece opening
TRICKS = ["CLOUD", "RINGS", "TORNADO", "DRAGON"]
LIGHTS = ["SOLID", "RAINBOW", "PULSE", "PARTY"]
FLAVOURS = [("Blue razz", 0.56), ("Grape", 0.76), ("Watermelon", 0.96),
            ("Mango", 0.09), ("Mint", 0.42)]

# name: (default, min, max, description)
PROPS = {
    "fire": (0.0, 0.0, 1.0, "Fire button pressed"),
    "heat": (0.0, 0.0, 1.0, "Coil temperature"),
    "cloud": (0.0, 0.0, 1.0, "How much smoke comes out"),
    "watts": (80.0, 5.0, 200.0, "Power. More watts, bigger clouds"),
    "liquid": (0.85, 0.0, 1.0, "Liquid left in the tank"),
    "battery": (0.92, 0.0, 1.0, "Battery left"),
    "puffs": (0.0, 0.0, 99999.0, "Puff counter"),
    "hue": (0.56, 0.0, 1.0, "Colour of the lights and the liquid"),
    "trick": (0, 0, 3, "Smoke trick"),
    "light_mode": (1, 0, 3, "Light mode"),
    "explode": (0.0, 0.0, 1.0, "Pull the vape apart"),
    "turn": (0.0, -6.3, 6.3, "Turn the vape"),
    "spin": (0.0, 0.0, 3.0, "Auto spin speed"),
}


# ------------------------------------------------------------------ helpers

def ctrl():
    return bpy.data.objects.get(CTRL)


def drive(owner, path, expr, index=-1):
    """Drive a value from the controller. Every expression stays in Blender's
    built-in "simple" subset, so drivers work even with scripts blocked."""
    fc = owner.driver_add(path, index) if index >= 0 else owner.driver_add(path)
    d = fc.driver
    d.type = "SCRIPTED"
    for name in PROPS:
        if name in expr:
            v = d.variables.new()
            v.name = name
            v.targets[0].id = ctrl()
            v.targets[0].data_path = '["%s"]' % name
    d.expression = expr
    return d


HUE = "(fmod(hue + frame / 150, 1) if light_mode == 1 else hue)"
GLOW = ("(3 + 2.4 * sin(frame / 9) if light_mode == 2 else "
        "((7 if fmod(frame, 12) < 6 else 0.6) if light_mode == 3 else 3.5)) + heat * 4")


def sock(sockets, key):
    if isinstance(key, int):
        return [s for s in sockets if s.enabled][key]
    for s in sockets:
        if s.enabled and s.name == key:
            return s
    raise KeyError("%s not in %s" % (key, [s.name for s in sockets]))


class Tree:
    """Small wrapper that keeps node building readable."""

    def __init__(self, tree):
        self.t = tree
        self.x = 0

    def n(self, kind, props=None, **inputs):
        node = self.t.nodes.new(kind)
        node.location = (self.x % 3000, -300 * (self.x // 3000))
        self.x += 190
        for k, v in (props or {}).items():
            setattr(node, k, v)
        for k, v in inputs.items():
            self.put(node, k.replace("_", " "), v)
        return node

    def put(self, node, key, v):
        s = sock(node.inputs, key)
        if isinstance(v, bpy.types.Node):
            v = sock(v.outputs, 0)
        if isinstance(v, bpy.types.NodeSocket):
            self.t.links.new(v, s)
        else:
            s.default_value = v

    def math(self, op, a, b=None, c=None):
        node = self.n("ShaderNodeMath", {"operation": op})
        for i, v in enumerate((a, b, c)):
            if v is not None:
                self.put(node, i, v)
        return node.outputs[0]

    def vec(self, op, a, b=None, scale=None):
        node = self.n("ShaderNodeVectorMath", {"operation": op})
        self.put(node, 0, a)
        if b is not None:
            self.put(node, 1, b)
        if scale is not None:
            self.put(node, "Scale", scale)
        return node.outputs["Value"] if op in ("LENGTH", "DOT_PRODUCT") else node.outputs["Vector"]

    def xyz(self, x, y, z):
        return self.n("ShaderNodeCombineXYZ", X=x, Y=y, Z=z).outputs[0]

    def value(self, expr):
        node = self.n("ShaderNodeValue")
        drive(node.outputs[0], "default_value", expr)
        return node.outputs[0]


# ---------------------------------------------------------------- materials

def new_mat(name):
    m = bpy.data.materials.new("Vape " + name)
    m.use_nodes = True
    m.node_tree.nodes.clear()
    return m, Tree(m.node_tree)


def finish(t, shader):
    t.n("ShaderNodeOutputMaterial", Surface=shader.outputs[0])


def blended(m):
    if hasattr(m, "surface_render_method"):
        m.surface_render_method = "BLENDED"
    else:
        m.blend_method = "BLEND"
        m.shadow_method = "NONE"
    for attr in ("show_transparent_back", "use_transparency_overlap"):
        if hasattr(m, attr):
            setattr(m, attr, True)


def pbr(name, color, metal=0.0, rough=0.3, coat=0.0, bump=0.0):
    m, t = new_mat(name)
    p = t.n("ShaderNodeBsdfPrincipled")
    t.put(p, "Base Color", (*color, 1))
    t.put(p, "Metallic", metal)
    t.put(p, "Roughness", rough)
    t.put(p, "Coat Weight", coat)
    if bump:
        noise = t.n("ShaderNodeTexNoise", Scale=60.0)
        t.put(p, "Normal", t.n("ShaderNodeBump", Strength=bump, Height=noise.outputs[0]))
    finish(t, p)
    m.diffuse_color = (*color, 1)
    return m


def led_color(t, sat=0.9, val=1.0, shift=0.0):
    h = t.math("FRACT", t.math("ADD", t.value(HUE), shift))
    return t.n("ShaderNodeCombineColor", {"mode": "HSV"}, Red=h, Green=sat, Blue=val).outputs[0]


def make_materials():
    M = {}
    M["steel"] = pbr("steel", (0.62, 0.64, 0.68), 1.0, 0.2)
    M["dark"] = pbr("gunmetal", (0.045, 0.05, 0.06), 1.0, 0.32)
    M["glassy"] = pbr("front glass", (0.004, 0.005, 0.008), 0.0, 0.06, 1.0)
    M["cotton"] = pbr("cotton", (0.45, 0.4, 0.33), 0.0, 0.95, bump=0.5)
    M["floor"] = pbr("floor", (0.012, 0.011, 0.018), 0.0, 0.5)

    # Body: colour-shift paint that slides between two hues as it turns
    m, t = new_mat("body")
    facing = t.n("ShaderNodeLayerWeight", Blend=0.45).outputs["Facing"]
    pos = t.n("ShaderNodeTexCoord").outputs["Object"]
    z = t.n("ShaderNodeSeparateXYZ", Vector=pos).outputs["Z"]
    k = t.math("ADD", t.math("MULTIPLY", facing, 0.45), t.math("MULTIPLY", z, 0.045))
    hue = t.math("FRACT", t.math("ADD", t.value("hue"), k))
    col = t.n("ShaderNodeCombineColor", {"mode": "HSV"}, Red=hue, Green=0.85, Blue=0.55)
    p = t.n("ShaderNodeBsdfPrincipled", Metallic=0.85, Roughness=0.27)
    t.put(p, "Base Color", col)
    t.put(p, "Coat Weight", 1.0)
    t.put(p, "Coat Roughness", 0.05)
    finish(t, p)
    M["body"] = m

    # Lights
    m, t = new_mat("led")
    finish(t, t.n("ShaderNodeEmission", Color=led_color(t), Strength=t.value(GLOW)))
    M["led"] = m

    m, t = new_mat("screen")
    finish(t, t.n("ShaderNodeEmission", Color=(0.85, 0.95, 1, 1), Strength=2.2))
    M["screen"] = m
    m, t = new_mat("screen colour")
    finish(t, t.n("ShaderNodeEmission", Color=led_color(t, 0.75), Strength=2.6))
    M["screen2"] = m
    m, t = new_mat("screen track")
    finish(t, t.n("ShaderNodeEmission", Color=(0.05, 0.06, 0.09, 1), Strength=1.0))
    M["track"] = m

    # Coil: cold metal to white-hot orange
    m, t = new_mat("coil")
    p = t.n("ShaderNodeBsdfPrincipled", Metallic=1.0, Roughness=0.35)
    t.put(p, "Base Color", (0.35, 0.3, 0.28, 1))
    t.put(p, "Emission Color", (1.0, 0.16, 0.015, 1))
    t.put(p, "Emission Strength", t.value("heat * heat * (5 + watts * 0.05)"))
    finish(t, p)
    M["coil"] = m

    # Tank glass: a clear shell that only shows at its edges
    m, t = new_mat("glass")
    f = t.n("ShaderNodeLayerWeight", Blend=0.35).outputs["Facing"]
    gl = t.n("ShaderNodeBsdfGlossy", Roughness=0.03)
    t.put(gl, "Color", (0.9, 0.95, 1, 1))
    mix = t.n("ShaderNodeMixShader")
    t.put(mix, 0, t.math("ADD", t.math("MULTIPLY", f, 0.55), 0.05))
    t.put(mix, 1, t.n("ShaderNodeBsdfTransparent"))
    t.put(mix, 2, gl)
    finish(t, mix)
    blended(m)
    M["glass"] = m

    # Liquid: tinted, glows as the coil heats
    m, t = new_mat("liquid")
    c = t.n("ShaderNodeCombineColor", {"mode": "HSV"}, Red=t.value("hue"), Green=0.8, Blue=0.9)
    f = t.n("ShaderNodeLayerWeight", Blend=0.4).outputs["Facing"]
    em = t.n("ShaderNodeEmission", Color=c, Strength=t.value("0.55 + heat * 1.1"))
    mix = t.n("ShaderNodeMixShader")
    t.put(mix, 0, t.math("ADD", t.math("MULTIPLY", f, 0.5), 0.28))
    t.put(mix, 1, t.n("ShaderNodeBsdfTransparent"))
    t.put(mix, 2, em)
    finish(t, mix)
    blended(m)
    M["liquid"] = m

    m, t = new_mat("bubble")
    f = t.n("ShaderNodeLayerWeight", Blend=0.5).outputs["Facing"]
    mix = t.n("ShaderNodeMixShader")
    t.put(mix, 0, t.math("ADD", t.math("MULTIPLY", f, 0.8), 0.1))
    t.put(mix, 1, t.n("ShaderNodeBsdfTransparent"))
    t.put(mix, 2, t.n("ShaderNodeEmission", Color=(1, 1, 1, 1), Strength=1.6))
    finish(t, mix)
    blended(m)
    M["bubble"] = m

    # Mouthpiece: swirled resin
    m, t = new_mat("resin")
    pos = t.n("ShaderNodeTexCoord").outputs["Object"]
    noise = t.n("ShaderNodeTexNoise", Vector=pos, Scale=1.6, Detail=4.0, Distortion=2.2)
    hue = t.math("FRACT", t.math("ADD", t.value("hue"), t.math("MULTIPLY", noise.outputs[0], 0.55)))
    col = t.n("ShaderNodeCombineColor", {"mode": "HSV"}, Red=hue, Green=0.8, Blue=0.6)
    p = t.n("ShaderNodeBsdfPrincipled", Roughness=0.12)
    t.put(p, "Base Color", col)
    t.put(p, "Coat Weight", 1.0)
    finish(t, p)
    M["resin"] = m

    # Smoke: soft-edged puffs, tinted by the lights while fresh
    m, t = new_mat("smoke")
    age = t.n("ShaderNodeAttribute", {"attribute_type": "INSTANCER", "attribute_name": "age01"}).outputs["Fac"]
    dens = t.n("ShaderNodeAttribute", {"attribute_type": "INSTANCER", "attribute_name": "dens"}).outputs["Fac"]
    geo = t.n("ShaderNodeNewGeometry")
    facing = t.math("ABSOLUTE", t.vec("DOT_PRODUCT", geo.outputs["Normal"], geo.outputs["Incoming"]))
    soft = t.math("POWER", facing, 2.6)
    noise = t.n("ShaderNodeTexNoise", Vector=geo.outputs["Position"], Scale=0.75, Detail=3.0)
    wisps = t.n("ShaderNodeMapRange", Value=noise.outputs[0])
    t.put(wisps, "From Min", 0.34)
    t.put(wisps, "From Max", 0.62)
    alpha = t.math("MULTIPLY", t.math("MULTIPLY", soft, wisps.outputs[0]), dens)
    nz = t.n("ShaderNodeSeparateXYZ", Vector=geo.outputs["Normal"]).outputs["Z"]
    shade = t.math("ADD", t.math("MULTIPLY", nz, 0.18), 0.62)
    tint = t.math("MULTIPLY", t.math("SUBTRACT", 1.0, age), 0.75)
    sat = t.math("ADD", t.math("MULTIPLY", tint, 0.75), 0.12)
    col = t.n("ShaderNodeCombineColor", {"mode": "HSV"}, Red=t.value(HUE), Green=sat, Blue=1.0)
    em = t.n("ShaderNodeEmission", Color=col, Strength=shade)
    mix = t.n("ShaderNodeMixShader")
    t.put(mix, 0, alpha)
    t.put(mix, 1, t.n("ShaderNodeBsdfTransparent"))
    t.put(mix, 2, em)
    finish(t, mix)
    blended(m)
    M["smoke"] = m
    return M


# ------------------------------------------------------------------- meshes

def add(name, data, mat=None, loc=(0, 0, 0), parent=True):
    ob = bpy.data.objects.new("VAPE_" + name, data)
    bpy.data.collections[COLL].objects.link(ob)
    ob.location = loc
    if mat:
        data.materials.append(mat)
    if parent:
        ob.parent = ctrl()
    return ob


def to_mesh(name, bm, smooth=True):
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new("VAPE_" + name)
    bm.to_mesh(me)
    bm.free()
    if smooth:
        # Smooth curved parts while keeping crisp edges on caps and rims
        for p in me.polygons:
            p.use_smooth = True
        bm = bmesh.new()
        bm.from_mesh(me)
        for e in bm.edges:
            if len(e.link_faces) == 2 and e.calc_face_angle(0) > math.radians(38):
                e.smooth = False
        bm.to_mesh(me)
        bm.free()
    return me


def rounded(w, d, r, seg=12):
    pts = []
    for cx, cy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(seg + 1):
            a = math.radians(a0 + 90 * i / seg)
            pts.append((cx * (w / 2 - r) + r * math.cos(a), cy * (d / 2 - r) + r * math.sin(a)))
    return pts


def slab(name, w, d, h, r, edge=0.08, seg=12):
    """Rounded box standing on z=0 with softened top and bottom edges."""
    bm = bmesh.new()
    rings = []
    levels = [(edge * (1 - math.sin(a)), edge * (1 - math.cos(a))) for a in (0, .4, .8, 1.2, math.pi / 2)]
    prof = [(ins, z) for ins, z in levels]
    prof = prof[::1] if prof[0][1] < prof[-1][1] else prof[::-1]
    prof += [(ins, h - z) for ins, z in prof[::-1]]
    for ins, z in prof:
        rings.append([bm.verts.new((x, y, z)) for x, y in rounded(w - 2 * ins, d - 2 * ins, max(r - ins, 0.01), seg)])
    for a, b in zip(rings, rings[1:]):
        for i in range(len(a)):
            j = (i + 1) % len(a)
            bm.faces.new((a[i], a[j], b[j], b[i]))
    bm.faces.new(rings[0][::-1])
    bm.faces.new(rings[-1])
    return to_mesh(name, bm)


def lathe(name, prof, seg=64, knurl=0.0, closed=False):
    """Spin a (radius, height) profile around Z."""
    bm = bmesh.new()
    rings = []
    for r, z in prof:
        ring = []
        for i in range(seg):
            a = 2 * math.pi * i / seg
            rr = r - (knurl if (i % 4 < 2 and knurl) else 0)
            ring.append(bm.verts.new((rr * math.cos(a), rr * math.sin(a), z)))
        rings.append(ring)
    pairs = list(zip(rings, rings[1:]))
    if closed:
        pairs.append((rings[-1], rings[0]))
    for a, b in pairs:
        for i in range(seg):
            j = (i + 1) % seg
            bm.faces.new((a[i], a[j], b[j], b[i]))
    if not closed:
        bm.faces.new(rings[0])
        bm.faces.new(rings[-1])
    return to_mesh(name, bm)


def tube(name, pts, radius, mat):
    cu = bpy.data.curves.new("VAPE_" + name, "CURVE")
    cu.dimensions = "3D"
    cu.bevel_depth = radius
    cu.bevel_resolution = 4
    s = cu.splines.new("POLY")
    s.points.add(len(pts) - 1)
    for p, co in zip(s.points, pts):
        p.co = (*co, 1)
    s.use_smooth = True
    return add(name, cu, mat)


def quad(name, w, h, mat, loc):
    """Flat bar facing the front, with its origin on the left end."""
    bm = bmesh.new()
    bm.faces.new([bm.verts.new(v) for v in ((0, 0, 0), (w, 0, 0), (w, 0, h), (0, 0, h))])
    return add(name, to_mesh(name, bm, False), mat, loc)


def label(name, text, size, mat, loc, align="LEFT"):
    cu = bpy.data.curves.new("VAPE_" + name, "FONT")
    cu.body = text
    cu.size = size
    cu.align_x = align
    ob = add(name, cu, mat, loc)
    ob.rotation_euler = (math.pi / 2, 0, 0)
    return ob


def geo_tree(name):
    g = bpy.data.node_groups.new("VAPE_" + name, "GeometryNodeTree")
    g.interface.new_socket("Geometry", in_out="INPUT", socket_type="NodeSocketGeometry")
    g.interface.new_socket("Geometry", in_out="OUTPUT", socket_type="NodeSocketGeometry")
    return g, Tree(g)


def readout(name, expr, size, mat, loc):
    """Live number drawn by geometry nodes, so it follows the controller by itself."""
    g, t = geo_tree(name)
    s = t.n("FunctionNodeValueToString", Value=t.value(expr))
    c = t.n("GeometryNodeStringToCurves", String=s, Size=size)
    f = t.n("GeometryNodeFillCurve", Curve=c.outputs[0])
    m = t.n("GeometryNodeSetMaterial", Geometry=f, Material=mat)
    t.n("NodeGroupOutput", Geometry=t.n("GeometryNodeRealizeInstances", Geometry=m))
    ob = add(name, bpy.data.meshes.new("VAPE_" + name), None, loc)
    ob.rotation_euler = (math.pi / 2, 0, 0)
    ob.modifiers.new("Readout", "NODES").node_group = g
    return ob


def build_vape(M):
    lift = {}  # object -> how far it travels in the exploded view

    # Body
    body = add("Body", slab("Body", 5.0, 2.9, 8.0, 1.15, 0.16, 16), M["body"])
    lift[body] = 0
    for s in (-1, 1):
        strip = add("LED_%s" % ("L" if s < 0 else "R"), slab("LED", 0.16, 0.34, 6.0, 0.07, 0.05, 5),
                    M["led"], (s * 2.46, 0, 1.0))
        lift[strip] = 0
        rail = add("Rail_%s" % ("L" if s < 0 else "R"), slab("Rail", 0.12, 0.62, 6.3, 0.055, 0.04, 5),
                   M["dark"], (s * 2.46, 0, 0.85))
        lift[rail] = 0
    base = add("Base", slab("Base", 4.7, 2.6, 0.22, 1.0, 0.05), M["dark"], (0, 0, -0.16))
    lift[base] = -1.2
    port = add("USB_C", slab("USB_C", 0.95, 0.06, 0.34, 0.029, 0.01), M["glassy"], (0, -1.45, 0.42))
    lift[port] = 0

    # Front panel. slab() stands up, so the panel is a thin slab laid against the body
    def plate(name, w, h, depth, r, mat, loc):
        me = slab(name, w, h, depth, r, min(depth * .4, .04))
        ob = add(name, me, mat, loc)
        ob.rotation_euler = (math.pi / 2, 0, 0)
        return ob

    front = -1.45
    items = []
    items.append(plate("Front", 2.65, 6.7, 0.1, 0.42, M["glassy"], (0, front + 0.02, 4.15)))

    # Fire button with a light ring
    fire = add("FireButton", lathe("FireButton", [(0.42, 0), (0.46, 0.04), (0.46, 0.13), (0.42, 0.18), (0.3, 0.16), (0.02, 0.15)]),
               M["steel"], (0, front - 0.06, 6.7))
    fire.rotation_euler = (math.pi / 2, 0, 0)
    ring = add("FireRing", lathe("FireRing", [(0.52, 0), (0.62, 0), (0.62, 0.06), (0.52, 0.06)], closed=True),
               M["led"], (0, front - 0.07, 6.7))
    ring.rotation_euler = (math.pi / 2, 0, 0)
    for nm, x, sign in (("Down", -0.55, "-"), ("Up", 0.55, "+")):
        b = plate(nm + "Button", 0.85, 0.5, 0.14, 0.2, M["steel"], (x, front - 0.05, 1.45))
        g = label(nm + "Sign", sign, 0.5, M["dark"], (x, front - 0.2, 1.3), "CENTER")
        items += [b, g]

    # Screen contents
    y = front - 0.095
    items.append(readout("Watts", "floor(watts + 0.5)", 1.05, M["screen"], (-1.08, y, 4.72)))
    items.append(label("WattsLabel", "WATTS", 0.27, M["screen2"], (-1.05, y, 4.36)))
    items.append(label("PuffLabel", "PUFFS", 0.21, M["screen2"], (0.36, y, 4.36)))
    items.append(readout("Puffs", "floor(puffs)", 0.3, M["screen"], (0.36, y, 4.05)))
    for i, name in enumerate(TRICKS):
        o = label("Trick_" + name, name, 0.27, M["screen"], (-1.05, y, 4.03))
        o["trick_scale"] = i
        for ax in range(3):
            drive(o, "scale", "1 if trick == %d else 0" % i, ax)
        items.append(o)
    for i, (name, prop) in enumerate((("BATTERY", "battery"), ("LIQUID", "liquid"), ("HEAT", "heat"))):
        z = 3.42 - i * 0.5
        items.append(label(name + "Label", name, 0.2, M["screen2"], (-1.05, y, z + 0.16)))
        items.append(quad(name + "Track", 2.1, 0.09, M["track"], (-1.05, y, z)))
        bar = quad(name + "Bar", 2.1, 0.09, M["screen2" if prop != "heat" else "coil"], (-1.05, y - 0.01, z))
        if prop == "heat":
            bar.data.materials[0] = M["screen"]
        drive(bar, "scale", "max(0.001, %s)" % prop, 0)
        items.append(bar)

    # Whole front assembly slides forward when exploded
    for o in items + [ring]:
        drive(o, "location", "%.4f - explode * 2.4" % o.location.y, 1)
    drive(fire, "location", "%.4f + fire * 0.09 - explode * 3.6" % fire.location.y, 1)

    # Tank
    deck = add("TankBase", lathe("TankBase", [(0.95, 0), (1.32, 0.02), (1.36, 0.08), (1.36, 0.34), (1.3, 0.4), (1.3, 0.52), (1.1, 0.56)]),
               M["steel"], (0, 0, 8.0))
    lift[deck] = 1.0
    for i in range(6):
        a = math.radians(60 * i)
        v = add("Airflow_%d" % i, slab("Airflow", 0.5, 0.06, 0.12, 0.028, 0.01, 4), M["glassy"],
                (1.345 * math.sin(a), -1.345 * math.cos(a), 8.15))
        v.rotation_euler.z = a
        lift[v] = 1.0
    glow = add("TankRing", lathe("TankRing", [(1.2, 0), (1.31, 0), (1.31, 0.07), (1.2, 0.07)], closed=True), M["led"], (0, 0, 8.5))
    lift[glow] = 1.0

    wick = add("Wick", lathe("Wick", [(0.3, 0), (0.33, 0.05), (0.33, 1.2), (0.3, 1.25)]), M["cotton"], (0, 0, 8.55))
    lift[wick] = 2.2
    turns, steps = 7, 220
    coil = tube("Coil", [(0.41 * math.cos(2 * math.pi * turns * i / steps), 0.41 * math.sin(2 * math.pi * turns * i / steps),
                          8.7 + 0.95 * i / steps) for i in range(steps + 1)], 0.05, M["coil"])
    lift[coil] = 2.2
    pipe = add("Chimney", lathe("Chimney", [(0.46, 0), (0.46, 0.12), (0.3, 0.22), (0.3, 1.35), (0.18, 1.35), (0.18, 0)], closed=True),
               M["steel"], (0, 0, 9.8))
    lift[pipe] = 2.2

    glass = add("Glass", lathe("Glass", [(1.26, 0), (1.32, 0.3), (1.34, 1.25), (1.32, 2.2), (1.26, 2.5)], closed=False), M["glass"], (0, 0, 8.54))
    # Open the glass at both ends
    bm = bmesh.new()
    bm.from_mesh(glass.data)
    bmesh.ops.delete(bm, geom=[f for f in bm.faces if len(f.verts) > 4], context="FACES")
    bm.to_mesh(glass.data)
    bm.free()
    lift[glass] = 3.6
    liquid = add("Liquid", lathe("Liquid", [(1.2, 0), (1.25, 0.05), (1.25, 2.35), (1.23, 2.38), (0.5, 2.38)]), M["liquid"], (0, 0, 8.58))
    lift[liquid] = 3.6
    drive(liquid, "scale", "max(0.002, liquid)", 2)

    rnd = random.Random(4)
    for i in range(18):
        bm = bmesh.new()
        bmesh.ops.create_icosphere(bm, subdivisions=2, radius=rnd.uniform(0.035, 0.085))
        a, r = rnd.uniform(0, 6.283), rnd.uniform(0.55, 1.05)
        b = add("Bubble_%02d" % i, to_mesh("Bubble", bm), M["bubble"], (r * math.cos(a), r * math.sin(a), 8.7))
        speed, off = rnd.uniform(0.012, 0.03), rnd.random()
        drive(b, "location", "8.7 + fmod(frame * %.4f + %.3f, 1) * 2.2 * liquid + explode * 3.6" % (speed, off), 2)
        for ax in range(3):
            drive(b, "scale", "min(1, heat * 1.5) if liquid > 0.04 else 0", ax)

    cap = add("TopCap", lathe("TopCap", [(1.2, 0), (1.34, 0.03), (1.38, 0.1), (1.38, 0.5), (1.3, 0.6), (0.75, 0.68)], 96, 0.05), M["steel"], (0, 0, 11.02))
    lift[cap] = 4.8
    band = add("CapRing", lathe("CapRing", [(0.66, 0), (0.78, 0), (0.78, 0.07), (0.66, 0.07)], closed=True), M["led"], (0, 0, 11.69))
    lift[band] = 4.8
    tip = add("Mouthpiece", lathe("Mouthpiece", [(0.62, 0), (0.7, 0.05), (0.66, 0.3), (0.52, 0.62), (0.5, 0.95), (0.56, 1.22), (0.55, 1.32),
                                                 (0.49, 1.36), (0.36, 1.33), (0.32, 1.1), (0.3, 0)], closed=True), M["resin"], (0, 0, 11.7))
    lift[tip] = 6.2

    for ob, d in lift.items():
        if d:
            drive(ob, "location", "%.4f + explode * %.3f" % (ob.location.z, d), 2)


# -------------------------------------------------------------------- smoke

def build_smoke(M):
    """Smoke runs as a geometry-nodes simulation, so it reacts live."""
    g, t = geo_tree("Smoke")
    cloud, trick = t.value("cloud"), t.value("trick")
    power = t.value("0.65 + watts / 200 * 0.75")
    tip = t.value("%.3f + explode * 6.2" % TIP)
    clock = t.n("GeometryNodeInputSceneTime")
    frame, secs = clock.outputs["Frame"], clock.outputs["Seconds"]

    def named(name, kind="FLOAT"):
        node = t.n("GeometryNodeInputNamedAttribute", {"data_type": kind}, Name=name)
        return sock(node.outputs, 0)  # Blender 4.0 keeps a hidden socket per type

    def store(geo, name, val, kind="FLOAT"):
        return t.n("GeometryNodeStoreNamedAttribute", {"data_type": kind, "domain": "POINT"},
                   Geometry=geo, Name=name, Value=val).outputs[0]

    def is_kind(v, i):
        return t.math("COMPARE", v, float(i), 0.4)

    def rand(lo, hi, seed):
        r = t.n("FunctionNodeRandomValue", {"data_type": "FLOAT"}, Min=lo, Max=hi)
        t.put(r, "Seed", t.math("ADD", t.math("MULTIPLY", frame, 13.0), float(seed)))
        return sock(r.outputs, 0)

    def total(*vecs):
        out = vecs[0]
        for v in vecs[1:]:
            out = t.vec("ADD", out, v)
        return out

    sim_in = t.n("GeometryNodeSimulationInput")
    sim_out = t.n("GeometryNodeSimulationOutput")
    sim_in.pair_with_output(sim_out)
    dt = sim_in.outputs["Delta Time"]
    state = sim_in.outputs["Geometry"]

    # Move what is already in the air
    kind, vel, age = named("kind"), named("vel", "FLOAT_VECTOR"), named("age")
    life = t.math("ADD", 3.1, t.math("MULTIPLY", is_kind(kind, 1), 0.7))
    pos = t.n("GeometryNodeInputPosition").outputs[0]
    drift = t.vec("ADD", t.vec("SCALE", pos, scale=0.32), t.xyz(0.0, 0.0, t.math("MULTIPLY", secs, -0.7)))
    noise = t.n("ShaderNodeTexNoise", Vector=drift, Scale=1.0, Detail=2.0)
    swirl = t.vec("SUBTRACT", noise.outputs["Color"], (0.5, 0.5, 0.5))
    wild = t.math("ADD", t.math("MULTIPLY", is_kind(kind, 0), 26.0), t.math("MULTIPLY", is_kind(kind, 3), 20.0))
    wild = t.math("ADD", wild, t.math("MULTIPLY", is_kind(kind, 2), 3.0))
    wild = t.math("ADD", wild, 0.4)
    push = t.vec("SCALE", swirl, scale=t.math("MULTIPLY", wild, dt))
    # Tornado: push sideways round the axis, and pull towards a funnel shape
    sep = t.n("ShaderNodeSeparateXYZ", Vector=pos)
    flat = t.xyz(sep.outputs["X"], sep.outputs["Y"], 0.0)
    out_dir = t.vec("NORMALIZE", flat)
    side = t.vec("CROSS_PRODUCT", (0, 0, 1), out_dir)
    want = t.math("ADD", 0.35, t.math("MULTIPLY", t.math("MAXIMUM", t.math("SUBTRACT", sep.outputs["Z"], tip), 0.0), 0.3))
    pull = t.math("MULTIPLY", t.math("SUBTRACT", want, t.vec("LENGTH", flat)), 5.0)
    funnel = t.vec("ADD", t.vec("SCALE", side, scale=9.0), t.vec("SCALE", out_dir, scale=pull))
    funnel = t.vec("SCALE", funnel, scale=is_kind(kind, 2))
    # Air drag, except on rings, which should glide
    drag = t.math("MULTIPLY", dt, t.math("SUBTRACT", 0.75, t.math("MULTIPLY", is_kind(kind, 1), 0.6)))
    vel2 = t.vec("ADD", t.vec("SCALE", vel, scale=t.math("SUBTRACT", 1.0, drag)), push)
    moved = store(state, "vel", vel2, "FLOAT_VECTOR")
    step = t.vec("SCALE", t.vec("ADD", named("vel", "FLOAT_VECTOR"), funnel), scale=dt)
    moved = t.n("GeometryNodeSetPosition", Geometry=moved, Offset=step).outputs[0]
    moved = store(moved, "age", t.math("ADD", age, t.math("DIVIDE", dt, life)))
    moved = t.n("GeometryNodeDeleteGeometry", {"domain": "POINT"}, Geometry=moved,
                Selection=t.math("GREATER_THAN", named("age"), 1.0)).outputs[0]

    # Breathe out new smoke
    t_ring, t_twist, t_dragon = (is_kind(trick, i) for i in (1, 2, 3))
    t_cloud = is_kind(trick, 0)
    steady = t.math("CEIL", t.math("MULTIPLY", cloud, t.math("MULTIPLY", power, 7.0)))
    beat = t.math("LESS_THAN", t.math("MODULO", frame, 17.0), 0.5)
    on = t.math("GREATER_THAN", cloud, 0.02)
    ring_n = t.math("MULTIPLY", t.math("MULTIPLY", beat, on), 60.0)
    count = t.math("ADD", t.math("MULTIPLY", steady, t.math("SUBTRACT", 1.0, t_ring)), t.math("MULTIPLY", ring_n, t_ring))
    idx = t.n("GeometryNodeInputIndex").outputs[0]
    ang = t.math("ADD", t.math("MULTIPLY", t.math("MULTIPLY", idx, math.tau / 60), t_ring),
                 t.math("MULTIPLY", rand(0.0, math.tau, 1), t.math("SUBTRACT", 1.0, t_ring)))
    circ = t.xyz(t.math("COSINE", ang), t.math("SINE", ang), 0.0)
    # Rings tip towards the viewer so they read as an O
    ring_c = t.xyz(t.math("COSINE", ang), t.math("MULTIPLY", t.math("SINE", ang), 0.75), t.math("MULTIPLY", t.math("SINE", ang), 0.66))
    circ = t.vec("ADD", t.vec("SCALE", circ, scale=t.math("SUBTRACT", 1.0, t_ring)), t.vec("SCALE", ring_c, scale=t_ring))
    rad = t.math("ADD", t.math("MULTIPLY", t_ring, 0.5), t.math("MULTIPLY", rand(0.0, 0.25, 2), t.math("SUBTRACT", 1.0, t_ring)))
    start = t.vec("ADD", t.vec("SCALE", circ, scale=rad), t.xyz(0.0, 0.0, t.math("ADD", tip, rand(0.0, 0.12, 3))))
    sign = t.math("SUBTRACT", t.math("MULTIPLY", t.math("MODULO", idx, 2.0), 2.0), 1.0)
    v_cloud = t.vec("ADD", t.vec("SCALE", circ, scale=rand(0.0, 1.5, 4)), t.xyz(0.0, 0.0, t.math("MULTIPLY", rand(4.5, 7.5, 5), power)))
    v_ring = t.vec("ADD", t.vec("SCALE", circ, scale=0.62), (0, 0, 3.6))
    v_twist = t.xyz(0.0, 0.0, rand(4.2, 5.4, 6))
    v_dragon = t.xyz(t.math("MULTIPLY", sign, rand(6.0, 8.5, 7)), rand(-2.6, -0.6, 8), rand(1.8, 3.2, 9))
    v0 = total(*(t.vec("SCALE", v, scale=w) for v, w in
                 ((v_cloud, t_cloud), (v_ring, t_ring), (v_twist, t_twist), (v_dragon, t_dragon))))
    fresh = t.n("GeometryNodePoints", Count=count, Position=start).outputs[0]
    fresh = store(fresh, "vel", v0, "FLOAT_VECTOR")
    fresh = store(fresh, "age", 0.0)
    fresh = store(fresh, "kind", trick)
    fresh = store(fresh, "size", rand(0.75, 1.25, 10))

    join = t.n("GeometryNodeJoinGeometry")
    t.t.links.new(moved, join.inputs[0])
    t.t.links.new(fresh, join.inputs[0])
    t.t.links.new(join.outputs[0], sim_out.inputs["Geometry"])

    # Draw every point as a soft puff that grows and fades
    pts = sim_out.outputs["Geometry"]
    age, kind = named("age"), named("kind")
    pts = store(pts, "age01", age)
    fade = t.math("POWER", t.math("SUBTRACT", 1.0, t.math("MINIMUM", age, 1.0)), 1.3)
    fade = t.math("MULTIPLY", fade, t.math("MINIMUM", t.math("ADD", t.math("MULTIPLY", age, 14.0), 0.25), 1.0))
    thick = t.math("ADD", 0.34, t.math("MULTIPLY", is_kind(kind, 1), 0.2))
    pts = store(pts, "dens", t.math("MULTIPLY", fade, thick))
    grow = t.math("ADD", 0.3, t.math("MULTIPLY", t.math("POWER", age, 0.75), 2.7))
    tight = t.math("ADD", 0.2, t.math("MULTIPLY", age, 0.45))
    twist = t.math("ADD", 0.28, t.math("MULTIPLY", age, 0.9))
    r1, r2 = is_kind(kind, 1), is_kind(kind, 2)
    rest = t.math("SUBTRACT", 1.0, t.math("ADD", r1, r2))
    size = t.math("ADD", t.math("MULTIPLY", grow, rest), t.math("ADD", t.math("MULTIPLY", tight, r1), t.math("MULTIPLY", twist, r2)))
    ball = t.n("GeometryNodeMeshIcoSphere", Radius=1.0, Subdivisions=3)
    smooth = t.n("GeometryNodeSetShadeSmooth")
    t.put(smooth, 0, ball.outputs[0])
    ball = smooth.outputs[0]
    ball = t.n("GeometryNodeSetMaterial", Geometry=ball, Material=M["smoke"]).outputs[0]
    inst = t.n("GeometryNodeInstanceOnPoints", Points=pts, Instance=ball)
    t.put(inst, "Scale", t.math("MULTIPLY", size, named("size")))
    t.n("NodeGroupOutput", Geometry=inst.outputs[0])

    me = bpy.data.meshes.new("VAPE_Smoke")
    me.materials.append(M["smoke"])
    ob = add("Smoke", me, parent=False)
    ob.modifiers.new("Smoke", "NODES").node_group = g
    ob.visible_shadow = False


# -------------------------------------------------------------------- stage

def build_stage(M):
    sc = bpy.context.scene
    add("Floor", lathe("Floor", [(60, -0.02), (60, 0.0)], 96), M["floor"], (0, 0, -0.62), False)
    add("Plinth", lathe("Plinth", [(4.4, 0), (4.4, 0.32), (4.3, 0.42), (0.02, 0.42)], 128), M["dark"], (0, 0, -0.6), False)
    add("PlinthRing", lathe("PlinthRing", [(4.41, 0), (4.47, 0), (4.47, 0.07), (4.41, 0.07)], 128, closed=True), M["led"], (0, 0, -0.42), False)

    def lamp(name, loc, energy, size, color, target=(0, 0, 6)):
        li = bpy.data.lights.new("VAPE_" + name, "AREA")
        li.energy, li.size, li.color = energy, size, color
        ob = add(name, li, loc=loc, parent=False)
        aim(ob, target)
        return li

    lamp("Key", (-11, -14, 17), 2600, 7, (1, 0.95, 0.9))
    lamp("Fill", (14, -10, 6), 700, 9, (0.65, 0.75, 1))
    lamp("RimL", (-10, 11, 12), 2600, 4, (0.8, 0.45, 1))
    lamp("RimR", (11, 10, 13), 2600, 4, (0.35, 0.85, 1))
    li = bpy.data.lights.new("VAPE_CoilLight", "POINT")
    li.color, li.shadow_soft_size = (1, 0.3, 0.06), 0.4
    ob = add("CoilLight", li, loc=(0, 0, 9.3))
    drive(li, "energy", "heat * heat * (8 + watts * 0.1)")

    cam = bpy.data.cameras.new("VAPE_Camera")
    cam.lens = 50
    ob = add("Camera", cam, loc=(0, -34, 16.5), parent=False)
    aim(ob, (0, 0, 9.4))
    sc.camera = ob

    w = bpy.data.worlds.new("Vape world")
    w.use_nodes = True
    w.node_tree.nodes.clear()
    t = Tree(w.node_tree)
    win = t.n("ShaderNodeTexCoord").outputs["Window"]
    d = t.vec("LENGTH", t.vec("MULTIPLY", t.vec("SUBTRACT", win, (0.5, 0.52, 0)), (1.0, 0.85, 0)))
    ramp = t.n("ShaderNodeMapRange", Value=d)
    for k, v in (("From Min", 0.0), ("From Max", 0.65), ("To Min", 0.16), ("To Max", 0.006)):
        t.put(ramp, k, v)
    col = t.n("ShaderNodeCombineColor", {"mode": "HSV"}, Red=t.value(HUE), Green=0.72, Blue=ramp.outputs[0])
    t.n("ShaderNodeOutputWorld", Surface=t.n("ShaderNodeBackground", Color=col, Strength=1.0).outputs[0])
    sc.world = w

    for engine in ("BLENDER_EEVEE_NEXT", "BLENDER_EEVEE"):
        try:
            sc.render.engine = engine
            break
        except TypeError:
            pass
    if hasattr(sc.eevee, "use_bloom"):
        sc.eevee.use_bloom = True
    if hasattr(sc.eevee, "taa_render_samples"):
        sc.eevee.taa_render_samples = 32
    sc.cycles.samples = 32
    sc.cycles.use_denoising = True
    sc.cycles.transparent_max_bounces = 512
    r = sc.render
    r.resolution_x, r.resolution_y, r.fps = 1080, 1350, FPS
    r.resolution_percentage = 100
    sc.frame_start, sc.frame_end = 1, DEMO_END
    for look in ("AgX - Medium High Contrast", "Medium High Contrast"):
        try:
            sc.view_settings.look = look
            break
        except TypeError:
            pass


def aim(ob, target):
    from mathutils import Vector
    ob.rotation_euler = (Vector(target) - ob.location).to_track_quat("-Z", "Y").to_euler()


# --------------------------------------------------------------------- demo

DEMO_END = 540


def build_demo():
    """A canned show that plays without the app running."""
    c = ctrl()

    def key(prop, *pairs):
        for f, v in pairs:
            c[prop] = v
            c.keyframe_insert('["%s"]' % prop, frame=f)

    key("turn", (1, -0.5), (90, 0.28), (210, -0.3), (330, 0.35), (430, -0.35), (540, -0.5))
    fire, heat, cloud, puffs = [(1, 0.0)], [(1, 0.0)], [(1, 0.0)], [(1, 0.0)]
    # (start of the pull, trick, how long the smoke lasts)
    acts = [(12, 0, 55), (125, 1, 75), (245, 2, 80), (365, 3, 45)]
    for n, (f, _, span) in enumerate(acts, 1):
        fire += [(f, 0.0), (f + 3, 1.0), (f + 28, 1.0), (f + 31, 0.0)]
        heat += [(f, 0.0), (f + 14, 0.9), (f + 28, 1.0), (f + 60, 0.0)]
        cloud += [(f + 28, 0.0), (f + 33, 1.0), (f + 28 + span, 0.8), (f + 36 + span, 0.0)]
        puffs += [(f + 27, float(n - 1)), (f + 28, float(n))]
    key("fire", *fire)
    key("heat", *heat)
    key("cloud", *cloud)
    key("puffs", *puffs)
    # Hold each trick until the next pull starts, with no blending in between
    key("trick", (1, 0), (acts[1][0] - 1, 0), (acts[1][0], 1), (acts[2][0] - 1, 1), (acts[2][0], 2), (acts[3][0] - 1, 2), (acts[3][0], 3))
    key("watts", (1, 80.0), (110, 80.0), (125, 60.0), (235, 60.0), (250, 120.0), (355, 120.0), (370, 200.0), (540, 200.0))
    key("liquid", (1, 0.9), (540, 0.55))
    key("battery", (1, 0.95), (540, 0.7))
    key("explode", (448, 0.0), (478, 1.0), (508, 1.0), (536, 0.0))
    c.animation_data.action.use_fake_user = True


def clear_scene():
    for ob in [o for o in bpy.data.objects if o.name.startswith("VAPE_")]:
        bpy.data.objects.remove(ob, do_unlink=True)
    for blocks in (bpy.data.node_groups, bpy.data.meshes, bpy.data.curves, bpy.data.lights, bpy.data.cameras):
        for b in [b for b in blocks if b.name.startswith("VAPE_")]:
            blocks.remove(b)
    for blocks in (bpy.data.materials, bpy.data.worlds):
        for b in [b for b in blocks if b.name.startswith("Vape ")]:
            blocks.remove(b)
    co = bpy.data.collections.get(COLL)
    if co:
        bpy.data.collections.remove(co)


def build():
    clear_scene()
    co = bpy.data.collections.new(COLL)
    bpy.context.scene.collection.children.link(co)
    c = bpy.data.objects.new(CTRL, None)
    c.empty_display_type = "CIRCLE"
    c.empty_display_size = 4.8
    c.rotation_euler = (0, 0, 0)
    co.objects.link(c)
    for name, (val, lo, hi, tip) in PROPS.items():
        c[name] = val
        c.id_properties_ui(name).update(min=lo, max=hi, soft_min=lo, soft_max=hi, description=tip)
    M = make_materials()
    drive(c, "rotation_euler", "turn + frame * spin / 30", 2)
    build_vape(M)
    build_smoke(M)
    build_stage(M)
    build_demo()
    bpy.context.scene.frame_set(1)


# ----------------------------------------------------------------- live app

class Engine:
    """The vape's behaviour. No UI in here, so it can be tested by itself."""

    def __init__(self):
        self.reset()

    def reset(self):
        self.held = False
        self.pull = 0.0      # seconds inhaled so far
        self.exhale = 0.0    # seconds of smoke left to breathe out
        self.locked = False  # safety cut-off, until the button is let go
        self.message = ""

    def press(self, down):
        if down and not self.held:
            self.pull = 0.0
            self.message = ""
        if not down:
            self.locked = False
        self.held = down

    def tick(self, c, dt):
        dt = min(dt, 0.1)
        ready = c["liquid"] > 0.001 and c["battery"] > 0.001
        firing = self.held and ready and not self.locked
        if self.held and not ready:
            self.message = "Refill the tank" if c["liquid"] <= 0.001 else "Charge the battery"
        w = c["watts"] / 200
        if firing:
            self.pull += dt
            self.exhale = 0.0
            c["heat"] = min(1.0, c["heat"] + dt * (0.9 + 2.2 * w))
            c["liquid"] = max(0.0, c["liquid"] - dt * (0.006 + 0.03 * w))
            c["battery"] = max(0.0, c["battery"] - dt * (0.004 + 0.02 * w))
            if self.pull > 8:
                self.locked = True
                self.message = "8 second cut-off"
        else:
            c["heat"] = max(0.0, c["heat"] - dt * 0.9)
        if self.pull > 0.15 and not firing:
            self.exhale = 0.7 + min(self.pull, 5) * 0.8
            c["puffs"] = c["puffs"] + 1.0
            self.pull = 0.0
        self.exhale = max(0.0, self.exhale - dt)
        want = min(1.0, self.exhale * 2) if self.exhale > 0 else 0.0
        c["cloud"] = want
        c["fire"] = 1.0 if self.held else 0.0


ENGINE = Engine()
RUN = {"on": False, "stop": False, "saved": None}


def tag(c):
    c.update_tag()


def bump(c, prop, amount):
    _, lo, hi, _ = PROPS[prop]
    c[prop] = min(hi, max(lo, c[prop] + amount))
    tag(c)


def begin_live(context):
    c = ctrl()
    ad = c.animation_data
    sc = context.scene
    RUN["saved"] = (ad.action.name if ad and ad.action else None, sc.frame_start, sc.frame_end,
                    {p: c[p] for p in PROPS})
    if ad and ad.action:
        ad.action = None
    for p, v in (("fire", 0.0), ("heat", 0.0), ("cloud", 0.0), ("explode", 0.0), ("turn", 0.25), ("puffs", 0.0), ("watts", 80.0), ("trick", 0)):
        c[p] = v
    tag(c)
    ENGINE.reset()
    sc.frame_start, sc.frame_end = 1, 1000000
    sc.frame_set(1)
    RUN["on"] = True


def end_live(context):
    c, sc = ctrl(), context.scene
    name, a, b, look = RUN["saved"]
    RUN["on"] = False
    sc.frame_start, sc.frame_end = a, b
    act = bpy.data.actions.get(name) if name else None
    if c:
        for p, v in look.items():
            c[p] = v
        tag(c)
    if c and act:
        ad = c.animation_data
        ad.action = act
        if hasattr(ad, "action_slot") and ad.action_slot is None and act.slots:
            ad.action_slot = act.slots[0]
    sc.frame_set(1)


HELP = ("Hold F or the metal button: inhale, let go to blow",
        "1 Cloud   2 Rings   3 Tornado   4 Dragon",
        "+ / -  watts    C  flavour    L  lights    X  take apart",
        "R  refill and charge    Esc  stop")


def draw_help():
    if not RUN["on"]:
        return
    import blf
    lines = list(HELP[::-1])
    if ENGINE.message:
        lines.append(ENGINE.message)
    for i, text in enumerate(lines):
        big = bool(ENGINE.message) and i == len(HELP)
        try:
            blf.size(0, 22 if big else 14)
        except TypeError:
            blf.size(0, 22 if big else 14, 72)
        blf.color(0, 1, 1, 1, 1 if big else 0.75)
        blf.position(0, 24, 24 + i * 22, 0)
        blf.draw(0, text)


class VAPE_OT_app(bpy.types.Operator):
    bl_idname = "vape.app"
    bl_label = "Start app"
    bl_description = "Take live control of the vape"

    def invoke(self, context, event):
        if RUN["on"]:
            RUN["stop"] = True
            return {"FINISHED"}
        if not ctrl():
            build()
        area = context.area if context.area and context.area.type == "VIEW_3D" else next(
            (a for a in context.screen.areas if a.type == "VIEW_3D"), None)
        if not area:
            self.report({"ERROR"}, "Open a 3D View first")
            return {"CANCELLED"}
        begin_live(context)
        RUN["stop"] = False
        self.area = area
        sp = area.spaces.active
        sp.shading.type = "RENDERED"
        sp.overlay.show_overlays = False
        sp.region_3d.view_perspective = "CAMERA"
        sp.show_region_ui = True
        for region in area.regions:
            if region.type == "UI":
                try:
                    region.active_panel_category = "Vape"
                except (AttributeError, TypeError):
                    pass  # read-only before Blender 4.2
        self.handle = bpy.types.SpaceView3D.draw_handler_add(draw_help, (), "WINDOW", "POST_PIXEL")
        self.timer = context.window_manager.event_timer_add(1 / FPS, window=context.window)
        self.last = time.time()
        self.key = self.mouse = False
        if not context.screen.is_animation_playing:
            bpy.ops.screen.animation_play()
        context.window_manager.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def finish(self, context):
        if context.screen.is_animation_playing:
            bpy.ops.screen.animation_cancel(restore_frame=False)
        context.window_manager.event_timer_remove(self.timer)
        bpy.types.SpaceView3D.draw_handler_remove(self.handle, "WINDOW")
        end_live(context)
        self.area.spaces.active.overlay.show_overlays = True
        self.area.tag_redraw()
        return {"FINISHED"}

    def region_xy(self, event):
        """Mouse position inside the 3D view, or None when it is elsewhere."""
        for r in self.area.regions:
            inside = r.x <= event.mouse_x < r.x + r.width and r.y <= event.mouse_y < r.y + r.height
            if r.type != "WINDOW" and inside and r.width > 1 and r.height > 1:
                return None
        r = next(r for r in self.area.regions if r.type == "WINDOW")
        x, y = event.mouse_x - r.x, event.mouse_y - r.y
        return (r, (x, y)) if 0 <= x < r.width and 0 <= y < r.height else None

    def under_mouse(self, context, event):
        from bpy_extras import view3d_utils as vu
        hit = self.region_xy(event)
        if not hit:
            return ""
        region, xy = hit
        rv = self.area.spaces.active.region_3d
        start = vu.region_2d_to_origin_3d(region, rv, xy)
        way = vu.region_2d_to_vector_3d(region, rv, xy)
        ok, _, _, _, ob, _ = context.scene.ray_cast(context.evaluated_depsgraph_get(), start, way)
        return ob.name if ok and ob else ""

    def modal(self, context, event):
        c = ctrl()
        if RUN.get("stop") or not c or (event.type == "ESC" and event.value == "PRESS"):
            return self.finish(context)
        if event.type == "TIMER":
            now = time.time()
            ENGINE.tick(c, now - self.last)
            self.last = now
            tag(c)
            self.area.tag_redraw()
            return {"PASS_THROUGH"}
        if event.type == "LEFTMOUSE":
            if event.value == "PRESS":
                name = self.under_mouse(context, event)
                if name.startswith("VAPE_Fire"):
                    self.mouse = True
                    ENGINE.press(True)
                    return {"RUNNING_MODAL"}
                if name.startswith(("VAPE_Up", "VAPE_Down")):
                    bump(c, "watts", 5 if name.startswith("VAPE_Up") else -5)
                    return {"RUNNING_MODAL"}
            elif event.value == "RELEASE" and self.mouse:
                self.mouse = False
                ENGINE.press(self.key)
                return {"RUNNING_MODAL"}
            return {"PASS_THROUGH"}
        if not self.region_xy(event) and not (event.type == "F" and self.key):
            return {"PASS_THROUGH"}
        if event.type == "F" and not (event.ctrl or event.alt):
            if event.value == "PRESS":
                self.key = True
            elif event.value == "RELEASE":
                self.key = False
            ENGINE.press(self.key or self.mouse)
            return {"RUNNING_MODAL"}
        if event.value == "PRESS" and not (event.ctrl or event.alt):
            keys = {"ONE": 0, "TWO": 1, "THREE": 2, "FOUR": 3, "NUMPAD_1": 0, "NUMPAD_2": 1, "NUMPAD_3": 2, "NUMPAD_4": 3}
            if event.type in keys:
                c["trick"] = keys[event.type]
            elif event.type in {"EQUAL", "PLUS", "NUMPAD_PLUS", "UP_ARROW"}:
                bump(c, "watts", 5)
            elif event.type in {"MINUS", "NUMPAD_MINUS", "DOWN_ARROW"}:
                bump(c, "watts", -5)
            elif event.type == "C":
                next_flavour(c)
            elif event.type == "L":
                c["light_mode"] = (c["light_mode"] + 1) % 4
            elif event.type == "X":
                c["explode"] = 0.0 if c["explode"] > 0.5 else 1.0
            elif event.type == "R":
                refill(c)
            else:
                return {"PASS_THROUGH"}
            tag(c)
            return {"RUNNING_MODAL"}
        return {"PASS_THROUGH"}


def next_flavour(c):
    hues = [h for _, h in FLAVOURS]
    near = min(range(len(hues)), key=lambda i: abs(hues[i] - c["hue"]))
    c["hue"] = hues[(near + 1) % len(hues)]


def refill(c):
    c["liquid"] = c["battery"] = 1.0
    ENGINE.message = ""


class VAPE_OT_set(bpy.types.Operator):
    bl_idname = "vape.set"
    bl_label = "Set"
    bl_description = "Change this vape setting"
    prop: bpy.props.StringProperty()
    value: bpy.props.FloatProperty()

    def execute(self, context):
        c = ctrl()
        if self.prop == "refill":
            refill(c)
        elif self.prop == "fire":
            ENGINE.press(not ENGINE.held)
        else:
            c[self.prop] = int(self.value) if isinstance(PROPS[self.prop][0], int) else self.value
        tag(c)
        return {"FINISHED"}


class VAPE_OT_build(bpy.types.Operator):
    bl_idname = "vape.build"
    bl_label = "Build vape"
    bl_description = "Create the vape, replacing the one in this file"

    @classmethod
    def poll(cls, context):
        return not RUN["on"]

    def execute(self, context):
        build()
        return {"FINISHED"}


class VAPE_PT_panel(bpy.types.Panel):
    bl_label = "Vape"
    bl_idname = "VAPE_PT_panel"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "Vape"

    def draw(self, context):
        lay, c = self.layout, ctrl()
        if not c:
            lay.operator("vape.build")
            return
        live = RUN["on"]
        row = lay.row()
        row.scale_y = 1.8
        row.operator("vape.app", text="Stop app" if live else "Start app", icon="PAUSE" if live else "PLAY")
        if not live:
            lay.label(text="Start the app to take control.")
            lay.operator("vape.build", text="Rebuild vape")
            return

        def choose(title, prop, options):
            lay.label(text=title)
            grid = lay.grid_flow(row_major=True, columns=2, even_columns=True, align=True)
            for text, value in options:
                op = grid.operator("vape.set", text=text, depress=abs(c[prop] - value) < 0.001)
                op.prop, op.value = prop, value

        row = lay.row()
        row.scale_y = 2.2
        row.operator("vape.set", text="Blow it out" if ENGINE.held else "Take a pull", depress=ENGINE.held).prop = "fire"
        lay.prop(c, '["watts"]', text="Watts", slider=True)
        choose("Smoke trick", "trick", [(n.capitalize(), i) for i, n in enumerate(TRICKS)])
        choose("Flavour", "hue", FLAVOURS)
        lay.prop(c, '["hue"]', text="Custom colour", slider=True)
        choose("Lights", "light_mode", [(n.capitalize(), i) for i, n in enumerate(LIGHTS)])
        col = lay.column(align=True)
        col.prop(c, '["explode"]', text="Take apart", slider=True)
        col.prop(c, '["turn"]', text="Turn", slider=True)
        col.prop(c, '["spin"]', text="Auto spin", slider=True)
        lay.operator("vape.set", text="Refill and charge").prop = "refill"


CLASSES = (VAPE_OT_app, VAPE_OT_set, VAPE_OT_build, VAPE_PT_panel)


def register():
    for k in CLASSES:
        old = getattr(bpy.types, k.__name__, None)
        if old:
            bpy.utils.unregister_class(old)
        bpy.utils.register_class(k)


def unregister():
    for k in reversed(CLASSES):
        bpy.utils.unregister_class(k)


if __name__ == "__main__":
    register()
    if not ctrl():
        build()
