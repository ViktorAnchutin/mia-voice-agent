"""Builds web/mia.riv: a rigged 2D vector version of Mia, drawn and animated in code.

    python3 avatar/rive/build_mia_riv.py            # writes web/mia.riv

No Rive editor involved: the artwork (our own, after avatar/mia.png), the rig, the pose
animations and the state machine are all defined below and written with rivgen.py.
The state machine contract (name, inputs, ranges) is documented in
web/rive-authoring-spec.md; web/face-rive.js drives it. A designer-made .riv that follows
the same contract can replace web/mia.riv with no code change.

All coordinates are artboard pixels (736 x 1120, the size of mia.png). "L"/"R" in names are
the *viewer's* left/right, except the arms, which are named from Mia's side (armR = her
right arm, on the viewer's left).
"""

import math
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rivgen import (CUBIC, LOOP, OP_EQ, File, ellipse, paint_fill, paint_stroke, rect, rgb,  # noqa: E402
                    smooth_path, vertex)

W, H = 736, 1120
PI = math.pi
rnd = random.Random(7)

# palette (after mia.png: warm peach skin, honey hair, washed denim)
SKIN, SKIN_HI, SKIN_LO, SKIN_DEEP, SKIN_LINE = "f2b891", "fcd9bd", "dd9169", "c2734d", "b8694a"
HAIR, HAIR_HI, HAIR_LO, HAIR_DEEP, HAIR_GLOW = "b9763a", "e3a85c", "8e5126", "5f3216", "ffd9a0"
DENIM, DENIM_HI, DENIM_LO, DENIM_DEEP, DENIM_LINE = "86a5bf", "b4cadb", "6989a2", "4d6a84", "527089"
TEE = "f7f4ef"
LIP_UP, LIP_LO, MOUTH_IN, TONGUE = "c5655c", "d98277", "5a1e22", "e0707c"
LASH = "33190e"
FRAME, FRAME_HI, FRAME_DARK = "5e2c17", "c27a36", "2c130a"

f = File("Mia", W, H)
f.sm_name = "Mia"
ab = f.artboard


# ---------------------------------------------------------------------------------------
# small drawing vocabulary
# ---------------------------------------------------------------------------------------
def node(parent, name, wx=None, wy=None, **props):
    """A group at world position (wx, wy); defaults to the parent's origin."""
    px, py = getattr(parent, "wx", 0), getattr(parent, "wy", 0)
    wx, wy = px if wx is None else wx, py if wy is None else wy
    n = parent.add("Node", name=name, x=wx - px, y=wy - py, **props)
    n.wx, n.wy = wx, wy
    return n


def shape(parent, name, **props):
    s = parent.add("Shape", name=name, **props)
    s.wx, s.wy = getattr(parent, "wx", 0), getattr(parent, "wy", 0)
    return s


def grad(s, kind, x0, y0, x1, y1, stops):
    return (kind, (x0 - s.wx, y0 - s.wy, x1 - s.wx, y1 - s.wy), list(stops))


def _paint(s, fill, stroke, width):
    if stroke is not None:
        paint_stroke(s, stroke(s) if callable(stroke) else stroke, width)
    if fill is not None:
        paint_fill(s, fill(s) if callable(fill) else fill)


def blob(parent, name, pts, fill=None, stroke=None, width=3, closed=True, tension=0.5):
    """A smooth path through points given in the parent's world space."""
    s = shape(parent, name)
    s.verts = smooth_path(s, pts, closed=closed, tension=tension, off=(s.wx, s.wy))
    _paint(s, fill, stroke, width)
    return s


def oval(parent, name, cx, cy, w, h, fill=None, stroke=None, width=3):
    s = shape(parent, name)
    ellipse(s, cx - s.wx, cy - s.wy, w, h)
    _paint(s, fill, stroke, width)
    return s


def soft(parent, name, cx, cy, w, h, colour, alpha, mid=0.5, rot=0.0):
    """A soft-edged spot (shadow, glow, blush): colour fading to nothing at the rim."""
    px, py = getattr(parent, "wx", 0), getattr(parent, "wy", 0)
    s = parent.add("Shape", name=name, x=cx - px, y=cy - py, scaleY=h / w, rotation=rot)
    s.wx, s.wy = cx, cy
    ellipse(s, 0, 0, w, w)
    paint_fill(s, ("radial", (0, 0, w / 2, 0), [(0, rgb(colour, alpha)), (mid, rgb(colour, alpha * 0.45)), (1, rgb(colour, 0.0))]))
    return s


def strand(parent, name, pts, colour, width):
    return blob(parent, name, pts, stroke=colour, width=width, closed=False)


def clip(target, source):
    c = target.add("ClippingShape", fillRule=0, isVisible=True)
    c.refs["sourceId"] = source


def lerp_pts(a, b, t):
    return [(ax + (bx - ax) * t, ay + (by - ay) * t) for (ax, ay), (bx, by) in zip(a, b)]


def arc(cx, cy, r, a0, a1, n=5, ry=None):
    ry = r if ry is None else ry
    return [(cx + r * math.cos(a0 + (a1 - a0) * i / (n - 1)), cy + ry * math.sin(a0 + (a1 - a0) * i / (n - 1))) for i in range(n)]


def local(parent, name, **props):
    """A group whose children are drawn in its own space (used for limbs)."""
    n = parent.add("Node", name=name, **props)
    n.wx = n.wy = 0
    return n


def lshape(parent, name, pts=None, fill=None, stroke=None, width=3, closed=True, tension=0.45, **props):
    s = parent.add("Shape", name=name, **props)
    s.wx = s.wy = 0
    if pts:
        s.verts = smooth_path(s, pts, closed=closed, tension=tension)
    _paint(s, fill, stroke, width)
    return s


# =======================================================================================
# Background: soft studio light
# =======================================================================================
bg = shape(ab, "background")
rect(bg, W / 2, H / 2, W, H)
paint_fill(bg, ("radial", (W * 0.46, H * 0.3, W * 0.46, H * 1.02), [(0, rgb("fdf3ee")), (0.45, rgb("f6e4e6")), (1, rgb("e4d6ec"))]))
soft(ab, "background glow", 360, 300, 760, 640, "ffffff", 0.55)
soft(ab, "background warm", 620, 880, 520, 520, "f7cdbb", 0.3)
soft(ab, "background cool", 80, 760, 460, 460, "cfd6f2", 0.3)

# =======================================================================================
# Artwork and rig
# =======================================================================================
root = node(ab, "character", 368, 1120)          # pivot at the bottom centre
body = node(root, "body", 368, 1120)             # breathing scales this from the waist

# ---- torso ---------------------------------------------------------------------------
blob(body, "collar inside", [(312, 566), (372, 584), (432, 566), (446, 612), (372, 630), (298, 612)],
     fill=lambda s: grad(s, "linear", 372, 560, 372, 630, [(0, rgb(DENIM_DEEP)), (1, rgb(DENIM_LO))]))
chest = blob(body, "chest", [(318, 560, "c"), (426, 560, "c"), (446, 640), (436, 770, "c"), (308, 770, "c"), (298, 640)],
             fill=lambda s: grad(s, "linear", 372, 560, 372, 770, [(0, rgb(SKIN_LO)), (0.45, rgb(SKIN)), (1, rgb(SKIN_HI))]))
strand(body, "collarbone L", [(318, 650), (340, 660), (362, 656)], rgb(SKIN_DEEP, 0.28), 2.5)
strand(body, "collarbone R", [(426, 650), (404, 660), (382, 656)], rgb(SKIN_DEEP, 0.28), 2.5)
tee = blob(body, "tee", [(300, 722, "c"), (334, 716), (372, 724), (410, 716), (444, 722, "c"), (446, 1120, "c"), (298, 1120, "c")],
           fill=lambda s: grad(s, "linear", 372, 706, 372, 900, [(0, rgb("dcd6ce")), (0.22, rgb(TEE)), (1, rgb(TEE))]))
strand(body, "tee neckline", [(304, 722), (336, 717), (372, 725), (408, 717), (440, 722)], rgb("cfc8bf"), 5)
strand(body, "tee neckline light", [(306, 727), (336, 722), (372, 730), (408, 722), (438, 727)], rgb("ffffff", 0.8), 2)

shirt = blob(body, "shirt", [(318, 596, "c"), (252, 618), (172, 648), (112, 700), (84, 784), (72, 900), (60, 1120, "c"), (676, 1120, "c"),
                             (664, 900), (652, 784), (624, 700), (564, 648), (484, 618), (418, 596, "c"), (380, 792, "c"), (364, 792, "c")],
             fill=lambda s: grad(s, "linear", 60, 800, 676, 800, [(0, rgb(DENIM_LO)), (0.16, rgb(DENIM)), (0.42, rgb(DENIM_HI)),
                                                                   (0.7, rgb(DENIM)), (1, rgb(DENIM_DEEP))]), tension=0.45)
# big soft light/shade on the cloth, kept inside the shirt
cloth = node(body, "cloth shading")
soft(cloth, "cloth light", 250, 760, 330, 420, "ffffff", 0.2)
soft(cloth, "cloth shade under collar L", 300, 760, 120, 200, DENIM_DEEP, 0.3)
soft(cloth, "cloth shade under collar R", 444, 760, 120, 200, DENIM_DEEP, 0.34)
soft(cloth, "cloth shade waist", 368, 1130, 700, 240, DENIM_DEEP, 0.4)
soft(cloth, "cloth shade side R", 660, 900, 200, 520, DENIM_DEEP, 0.3)
clip(cloth, shirt)
# folds: a dark line with a light one beside it
for i, (pts, d) in enumerate([
    ([(140, 800), (190, 850), (224, 930)], 1), ([(118, 870), (160, 930), (176, 1010)], 1), ([(292, 730), (276, 800), (290, 870)], 1),
    ([(600, 800), (550, 850), (516, 930)], -1), ([(622, 870), (580, 930), (564, 1010)], -1), ([(450, 730), (466, 800), (452, 870)], -1),
    ([(110, 1010), (180, 1050), (262, 1058)], 1), ([(630, 1010), (560, 1050), (478, 1058)], -1),
]):
    strand(body, f"fold {i}", pts, rgb(DENIM_DEEP, 0.26), 5)
    strand(body, f"fold light {i}", [(x + 6 * d, y + 3) for x, y in pts], rgb("ffffff", 0.2), 3)
# placket, stitching, buttons
placket = shape(body, "placket")
rect(placket, 372 - placket.wx, 956 - placket.wy, 42, 336, 4)
paint_stroke(placket, rgb(DENIM_LINE, 0.7), 2)
paint_fill(placket, ("linear", (372 - placket.wx - 21, 0, 372 - placket.wx + 21, 0), [(0, rgb(DENIM)), (0.5, rgb(DENIM_HI)), (1, rgb(DENIM))]))
for dx in (-15, 15):
    strand(body, f"placket stitch {dx}", [(372 + dx, 796), (372 + dx, 1118)], rgb("e8f0f7", 0.55), 1.4)


def button(parent, name, cx, cy, r=8.5):
    oval(parent, name + " shadow", cx + 1.5, cy + 2.5, r * 2, r * 2, fill=rgb(DENIM_DEEP, 0.45))
    oval(parent, name, cx, cy, r * 2, r * 2, stroke=rgb("7f93a6"), width=1.8,
         fill=lambda s: grad(s, "radial", cx - 2, cy - 3, cx + r, cy + r, [(0, rgb("ffffff")), (1, rgb("c3d0dc"))]))
    for hx in (-2.4, 2.4):
        oval(parent, name + f" hole {hx}", cx + hx, cy, 2.2, 2.2, fill=rgb("5c7186"))


for i, by_ in enumerate((842, 942, 1042)):
    button(body, f"button {i}", 372, by_)
for side, sx in (("L", -1), ("R", 1)):
    X = lambda dx, sx=sx: 372 + sx * dx  # noqa: E731
    # yoke and armhole seams
    strand(body, f"yoke seam {side}", [(X(58), 606), (X(140), 646), (X(236), 712)], rgb(DENIM_LINE, 0.6), 2.4)
    strand(body, f"yoke stitch {side}", [(X(56), 613), (X(138), 653), (X(232), 719)], rgb("e8f0f7", 0.4), 1.3)
    strand(body, f"armhole seam {side}", [(X(238), 706), (X(222), 800), (X(230), 900)], rgb(DENIM_LINE, 0.5), 2.4)
    # pocket with a pointed flap
    cx = X(128)
    pk = shape(body, f"pocket {side}")
    rect(pk, cx - pk.wx, 922 - pk.wy, 122, 116, 14)
    paint_stroke(pk, rgb(DENIM_LINE, 0.8), 2.4)
    paint_fill(pk, ("linear", (0, 864 - pk.wy, 0, 980 - pk.wy), [(0, rgb(DENIM_HI, 0.1)), (1, rgb(DENIM_HI, 0.4))]))
    ps = shape(body, f"pocket stitch {side}")
    rect(ps, cx - ps.wx, 924 - ps.wy, 108, 100, 10)
    paint_stroke(ps, rgb("e8f0f7", 0.5), 1.3)
    soft(body, f"pocket flap shadow {side}", cx, 892, 136, 30, DENIM_DEEP, 0.4)
    blob(body, f"pocket flap {side}", [(cx - 66, 852, "c"), (cx + 66, 852, "c"), (cx + 66, 880), (cx, 902), (cx - 66, 880)],
         fill=lambda s: grad(s, "linear", cx, 850, cx, 904, [(0, rgb(DENIM_HI)), (1, rgb(DENIM))]),
         stroke=rgb(DENIM_LINE, 0.85), width=2.4, tension=0.3)
    strand(body, f"pocket flap stitch {side}", [(cx - 59, 858), (cx - 59, 876), (cx, 895), (cx + 59, 876), (cx + 59, 858)], rgb("e8f0f7", 0.5), 1.3)
    button(body, f"pocket button {side}", cx, 882, 7)
strand(body, "shoulder rim light", [(252, 620), (172, 650), (114, 702), (88, 784)], rgb("ffffff", 0.38), 3.5)

# ---- neck (stays with the body; the head moves over it) -------------------------------
neck_group = node(body, "neck group")
neck = blob(neck_group, "neck", [(328, 470, "c"), (416, 470, "c"), (418, 572), (434, 626, "c"), (310, 626, "c"), (326, 572)],
            fill=lambda s: grad(s, "linear", 322, 560, 420, 560, [(0, rgb(SKIN_LO)), (0.35, rgb(SKIN)), (0.6, rgb(SKIN)), (1, rgb(SKIN_DEEP))]),
            tension=0.4)
neck_shade = node(neck_group, "neck shading")
soft(neck_shade, "chin shadow", 374, 520, 190, 120, "9c5230", 0.75)
soft(neck_shade, "neck light", 350, 600, 60, 70, "ffffff", 0.18)
clip(neck_shade, neck)
# collar: a soft shadow under each flap, then the flap with stitching
for side, sx in (("L", -1), ("R", 1)):
    X = lambda dx, sx=sx: 372 + sx * dx  # noqa: E731
    soft(body, f"collar shadow {side}", X(84), 690, 190, 90, DENIM_DEEP, 0.4)
    blob(body, f"collar {side}", [(X(46), 568, "c"), (X(92), 584), (X(146), 628), (X(162), 696, "c"), (X(96), 706), (X(14), 760, "c"),
                                  (X(30), 690), (X(40), 630)],
         fill=lambda s, sx=sx: grad(s, "linear", 372 + sx * 20, 570, 372 + sx * 150, 720, [(0, rgb(DENIM)), (0.5, rgb(DENIM_HI)), (1, rgb(DENIM))]),
         stroke=rgb(DENIM_LINE, 0.85), width=2.4, tension=0.38)
    strand(body, f"collar stitch {side}", [(X(98), 594), (X(140), 632), (X(152), 688), (X(96), 697), (X(26), 744)], rgb("e8f0f7", 0.5), 1.4)
    strand(body, f"collar fold {side}", [(X(50), 580), (X(46), 640), (X(36), 700)], rgb(DENIM_DEEP, 0.3), 3)

# ---- head ----------------------------------------------------------------------------
head_bob = node(root, "head bob", 368, 560)        # idle breathing lifts the head a little
head = node(head_bob, "head", 368, 560)            # headRoll rotates this (pivot: top of the neck)

PARALLAX = {}  # name -> (yaw node, pitch node, depth)


def layer(name, depth):
    """A head layer that slides sideways with headYaw and vertically with headPitch;
    depth > 1 is nearer the camera than the face surface, < 1 is behind it."""
    yaw = node(head, f"{name} (yaw)")
    pitch = node(yaw, f"{name} (pitch)")
    PARALLAX[name] = (yaw, pitch, depth)
    return pitch


L_back = layer("hair back", 0.35)
L_ears = layer("ears", 0.75)
L_face = layer("face", 1.0)
L_feat = layer("features", 1.4)
L_nose = layer("nose", 1.8)
L_hair = layer("hair front", 1.15)
L_glass = layer("glasses", 1.55)

# ---- hair behind the head, and the low side ponytail over her left shoulder -------------
blob(L_back, "hair back", [(372, 30), (470, 36), (556, 80), (606, 160), (626, 260), (614, 350), (582, 420), (540, 462), (372, 482), (200, 454),
                           (150, 400), (124, 310), (126, 220), (156, 130), (226, 62), (300, 36)],
     fill=lambda s: grad(s, "linear", 372, 40, 372, 480, [(0, rgb(HAIR_LO)), (1, rgb(HAIR_DEEP))]))
blob(L_back, "hair back volume", [(470, 34), (544, 54), (602, 116), (626, 200), (628, 280), (600, 200), (560, 124), (500, 70)],
     fill=lambda s: grad(s, "linear", 480, 40, 620, 260, [(0, rgb(HAIR)), (1, rgb(HAIR_LO))]))
strand(L_back, "hair back rim light", [(556, 80), (606, 160), (626, 260), (616, 340)], rgb(HAIR_GLOW, 0.55), 3.5)
pony = node(L_back, "ponytail", 516, 436)          # sways from where it is gathered
blob(pony, "ponytail base", [(490, 432), (536, 424), (572, 470), (588, 540), (580, 612), (560, 676, "c"), (526, 652), (484, 600), (450, 540), (452, 484)],
     fill=lambda s: grad(s, "linear", 450, 440, 600, 640, [(0, rgb(HAIR_DEEP)), (0.5, rgb(HAIR_LO)), (1, rgb(HAIR))]))
blob(pony, "ponytail lock front", [(498, 440), (530, 452), (554, 520), (556, 600), (544, 668, "c"), (518, 624), (494, 552), (486, 484)],
     fill=lambda s: grad(s, "linear", 490, 450, 560, 650, [(0, rgb(HAIR)), (0.5, rgb(HAIR_HI)), (1, rgb(HAIR))]))
blob(pony, "ponytail lock inner", [(462, 486), (486, 500), (500, 560), (522, 630), (504, 620), (470, 574), (456, 530)],
     fill=lambda s: grad(s, "linear", 456, 490, 520, 630, [(0, rgb(HAIR_LO)), (1, rgb(HAIR))]))
for i, (pts, col, wd) in enumerate([
    ([(512, 448), (538, 520), (544, 600), (540, 656)], rgb(HAIR_GLOW, 0.5), 3),
    ([(500, 452), (520, 530), (528, 610)], rgb(HAIR_DEEP, 0.4), 2.5),
    ([(544, 438), (568, 500), (574, 580), (566, 640)], rgb(HAIR_DEEP, 0.5), 3),
    ([(556, 448), (580, 520), (582, 600)], rgb(HAIR_HI, 0.5), 2.5),
    ([(474, 492), (480, 550), (506, 612)], rgb(HAIR_DEEP, 0.4), 2.5),
    ([(560, 664), (566, 690), (552, 706)], rgb(HAIR, 0.95), 3),
    ([(544, 660), (538, 690), (548, 712), (560, 700)], rgb(HAIR_LO, 0.9), 2.5),
    ([(582, 560), (600, 606), (592, 650), (578, 668)], rgb(HAIR, 0.9), 2.5),
]):
    strand(pony, f"ponytail strand {i}", pts, col, wd)
blob(pony, "hair tie", [(488, 432), (514, 424), (540, 428), (544, 444), (516, 448), (490, 452)],
     fill=rgb(HAIR_DEEP), stroke=rgb("3c1d0c"), width=2)

# ---- ears ------------------------------------------------------------------------------
for side, ex, sx in (("L", 206, -1), ("R", 532, 1)):
    blob(L_ears, f"ear {side}", [(ex - sx * 8, 330), (ex + sx * 12, 326), (ex + sx * 22, 350), (ex + sx * 16, 384), (ex + sx * 2, 400), (ex - sx * 10, 386)],
         fill=lambda s, ex=ex, sx=sx: grad(s, "linear", ex - sx * 10, 360, ex + sx * 22, 360, [(0, rgb(SKIN)), (1, rgb(SKIN_LO))]),
         stroke=rgb(SKIN_LINE, 0.45), width=1.8)
    strand(L_ears, f"ear fold {side}", [(ex + sx * 2, 340), (ex + sx * 13, 348), (ex + sx * 11, 372), (ex + sx * 2, 384)], rgb(SKIN_DEEP, 0.6), 2.4)

# ---- face ------------------------------------------------------------------------------
FACE_PTS = [(372, 138), (458, 156), (512, 230), (528, 320), (523, 392), (502, 446), (464, 492), (420, 517), (372, 527), (324, 517), (282, 492),
            (244, 446), (225, 392), (220, 320), (232, 230), (286, 156)]
face = blob(L_face, "face", FACE_PTS,
            fill=lambda s: grad(s, "radial", 340, 310, 340, 610, [(0, rgb(SKIN_HI)), (0.5, rgb(SKIN)), (1, rgb(SKIN_LO))]))
chin, jawL, jawR, jawL2, jawR2 = face.verts[8], face.verts[9], face.verts[7], face.verts[10], face.verts[6]
shade = node(L_face, "face shading")
soft(shade, "hair shadow on forehead", 372, 150, 420, 190, "a0552c", 0.6)
soft(shade, "temple shadow L", 214, 300, 110, 300, "b0623a", 0.3)
soft(shade, "side shade R", 548, 372, 170, 400, "b96a44", 0.5)
soft(shade, "jaw shade", 372, 548, 330, 110, "c4754f", 0.5)
soft(shade, "forehead light", 340, 220, 190, 90, "ffffff", 0.24)
soft(shade, "cheek light L", 262, 372, 100, 60, "ffffff", 0.3)
soft(shade, "cheek light R", 466, 372, 90, 54, "ffffff", 0.16)
soft(shade, "chin light", 372, 500, 70, 34, "ffffff", 0.22)
soft(shade, "under lip shadow", 372, 482, 90, 22, "c4754f", 0.3)
soft(shade, "eye socket L", 290, 318, 130, 90, "d58a66", 0.28)
soft(shade, "eye socket R", 448, 318, 130, 90, "d58a66", 0.28)
clip(shade, face)
cheeks = {}
for side, cx in (("L", 264), ("R", 480)):
    c = node(L_face, f"cheek {side}", cx, 414)
    soft(c, f"blush {side}", cx, 414, 124, 84, "ea6f5e", 0.6)
    cheeks[side] = c
FRECKLES = [(244, 394), (256, 386), (268, 398), (282, 390), (252, 406), (294, 400), (276, 410), (306, 390), (262, 376), (236, 408),
            (500, 394), (488, 386), (476, 398), (462, 390), (492, 406), (450, 400), (468, 410), (438, 390), (482, 376), (508, 408),
            (350, 372), (392, 372), (342, 384), (400, 384), (372, 366), (358, 360), (386, 360)]
for i, (fx, fy) in enumerate(FRECKLES):
    oval(L_face, f"freckle {i}", fx, fy, 4.8 - (i % 3) * 0.8, 4.2 - (i % 2) * 0.7, fill=rgb("b26c46", 0.5))
soft(L_feat, "philtrum", 371, 430, 20, 26, "c4754f", 0.2)

# ---- nose ------------------------------------------------------------------------------
soft(L_nose, "nose bridge shade", 386, 356, 26, 96, "c4754f", 0.26)
soft(L_nose, "nose bridge light", 368, 350, 14, 84, "ffffff", 0.34)
soft(L_nose, "nose wing L", 352, 400, 24, 20, "e58f6c", 0.75)
soft(L_nose, "nose wing R", 390, 400, 24, 20, "dd8460", 0.8)
soft(L_nose, "nose tip", 371, 393, 56, 46, "f3a584", 0.95, mid=0.6)
strand(L_nose, "nose under", [(351, 403), (359, 411), (371, 408), (383, 411), (391, 403)], rgb("b5664a", 0.8), 2.6)
oval(L_nose, "nostril L", 361, 408, 8, 4.5, fill=rgb("8c452c", 0.55))
oval(L_nose, "nostril R", 381, 408, 8, 4.5, fill=rgb("8c452c", 0.55))
soft(L_nose, "nose under shadow", 371, 418, 50, 16, "c4754f", 0.3)
oval(L_nose, "nose shine", 365, 384, 13, 9, fill=rgb("ffffff", 0.6))

# ---- eyes ----------------------------------------------------------------------------
EYES = {}
EX, LID_OPEN, LID_SHUT, LID_C = 45, -22, 23, 14   # eye corner x, lid edge open/shut, corner handle
for side, ex in (("L", 290), ("R", 448)):
    ox = -1 if side == "L" else 1                  # which way is the temple
    eye = node(L_feat, f"eye {side}", ex, 324)
    white = shape(eye, f"eye white {side}")
    ellipse(white, 0, 0, 88, 52)
    paint_fill(white, ("linear", (0, -29, 0, 29), [(0, rgb("cdbab0")), (0.4, rgb("ffffff")), (1, rgb("f6ece6"))]))
    inner = node(eye, f"eye inside {side}")
    clip(inner, white)
    iris_rest = node(inner, f"iris rest {side}", ex - ox * 4, 323)   # she looks at you: eyes converge a touch
    iris = node(iris_rest, f"iris {side}")             # gazeX / gazeY move this
    rim = shape(iris, f"iris rim {side}")
    ellipse(rim, 0, 0, 54, 54)
    paint_fill(rim, rgb("331a0c"))
    ir = shape(iris, f"iris colour {side}")
    ellipse(ir, 0, 0, 49, 49)
    paint_fill(ir, ("radial", (0, 4, 0, 30), [(0, rgb("7a4a24")), (0.6, rgb("5e3619")), (1, rgb("3b1f0e"))]))
    glow = shape(iris, f"iris glow {side}", y=11, scaleY=0.6)
    ellipse(glow, 0, 0, 38, 38)
    paint_fill(glow, ("radial", (0, 0, 19, 0), [(0, rgb("d39650", 0.85)), (0.6, rgb("b87838", 0.4)), (1, rgb("b87838", 0.0))]))
    pu = shape(iris, f"pupil {side}")
    ellipse(pu, 0, 0, 23, 23)
    paint_fill(pu, rgb("1c0d06"))
    hl = shape(iris, f"eye shine {side}")
    ellipse(hl, -9, -10, 13, 13)
    paint_fill(hl, rgb("ffffff", 0.97))
    hl2 = shape(iris, f"eye shine small {side}")
    ellipse(hl2, 10, 9, 5.5, 5.5)
    paint_fill(hl2, rgb("ffffff", 0.65))
    soft(inner, f"lid shadow {side}", ex, 324 - 27, 110, 40, "4a2414", 0.6)
    # lower lid: rises a little when she smiles
    low = shape(inner, f"lower lid {side}")
    lp = low.add("PointsPath", isClosed=True)
    vertex(lp, -54, 60)
    vertex(lp, -50, 30)
    low_mid = vertex(lp, 0, 31, (-28, 31), (28, 31))
    vertex(lp, 50, 30)
    vertex(lp, 54, 60)
    paint_fill(low, rgb("eeb08c"))
    # upper lid: comes down to blink
    lid = shape(inner, f"upper lid {side}")
    up = lid.add("PointsPath", isClosed=True)
    vertex(up, -56, -62)
    vertex(up, 56, -62)
    lid_r = vertex(up, EX, 3, None, (EX, 3 - LID_C))
    lid_mid = vertex(up, 0, LID_OPEN, (26, LID_OPEN), (-26, LID_OPEN))
    lid_l = vertex(up, -EX, 3, (-EX, 3 - LID_C), None)
    paint_fill(lid, ("linear", (0, -40, 0, 26), [(0, rgb("e9a783")), (1, rgb("f3bd9b"))]))
    # crease above the lid, lower lash line, lash line and lashes on top
    crease = shape(eye, f"lid crease {side}")
    cp = crease.add("PointsPath", isClosed=False)
    vertex(cp, -42, -18)
    vertex(cp, 0, -35, (-24, -35), (24, -35))
    vertex(cp, 42, -18)
    paint_stroke(crease, rgb(SKIN_DEEP, 0.75), 2.6)
    lowline = shape(eye, f"lower lash line {side}")
    lw = lowline.add("PointsPath", isClosed=False)
    vertex(lw, -ox * 30, 20)
    vertex(lw, ox * 6, 26.5, (ox * -8, 26.5), (ox * 20, 26.5))
    vertex(lw, ox * 40, 12)
    paint_stroke(lowline, rgb("7a4028", 0.5), 2)
    lash = shape(eye, f"lash line {side}")
    la = lash.add("PointsPath", isClosed=False)
    lash_l = vertex(la, -EX, 3, None, (-EX, 3 - LID_C))
    lash_mid = vertex(la, 0, LID_OPEN, (-26, LID_OPEN), (26, LID_OPEN))
    lash_r = vertex(la, EX, 3, (EX, 3 - LID_C), None)
    paint_stroke(lash, rgb(LASH), 6.5)
    lashes = eye.add("Node", name=f"lashes {side}")
    lashes.wx, lashes.wy = eye.wx, eye.wy
    for j, (a, b) in enumerate((((43, 0), (53, -6)), ((38, -9), (47, -18)), ((29, -15), (35, -25)))):
        ls = lashes.add("Shape", name=f"lash {side} {j}")
        pth = ls.add("PointsPath", isClosed=False)
        vertex(pth, ox * a[0], a[1])
        vertex(pth, ox * b[0], b[1])
        paint_stroke(ls, rgb(LASH), 3.6 - j * 0.4)
    EYES[side] = dict(eye=eye, iris=iris, low_mid=low_mid, lid_mid=lid_mid, lid_l=lid_l, lid_r=lid_r,
                      lash_mid=lash_mid, lash_l=lash_l, lash_r=lash_r, lashes=lashes, crease=crease)

# ---- brows ---------------------------------------------------------------------------
BROWS = {}
for side, bx, sx in (("L", 292, -1), ("R", 448, 1)):
    b = node(L_feat, f"brow {side}", bx, 246)            # browRaise: y and rotation
    soft_n = node(b, f"brow soft {side}")                # browSoft: rotation
    s = shape(soft_n, f"brow shape {side}")
    path = s.add("PointsPath", isClosed=True)
    # inner end is towards the nose (-sx), outer end towards the temple (+sx)
    top = [(-sx * 45, -4), (-sx * 14, -14), (sx * 22, -13), (sx * 50, 7)]
    bot = [(sx * 22, 3), (-sx * 14, 6), (-sx * 44, 14)]
    allp = top + bot
    n = len(allp)
    for i, (x, y) in enumerate(allp):
        px, py = allp[(i - 1) % n]
        nx, ny = allp[(i + 1) % n]
        if i in (0, 3, 6):
            vertex(path, x, y)
        else:
            tx, ty = nx - px, ny - py
            tl = math.hypot(tx, ty)
            vertex(path, x, y, (x - tx / tl * 9, y - ty / tl * 9), (x + tx / tl * 9, y + ty / tl * 9))
    paint_fill(s, ("linear", (-sx * 44, -8, sx * 50, 8), [(0, rgb("6e3e20")), (0.6, rgb("8c5630")), (1, rgb("a66c3c"))]))
    for j in range(5):                                   # a few hairs for texture
        hx = -sx * 34 + sx * j * 17
        hs = soft_n.add("Shape", name=f"brow hair {side} {j}")
        pth = hs.add("PointsPath", isClosed=False)
        vertex(pth, hx, 6 - j * 0.6)
        vertex(pth, hx + sx * 9, -8 + j * 1.2)
        paint_stroke(hs, rgb("5a2f16", 0.35), 1.6)
    BROWS[side] = dict(node=b, soft=soft_n, sx=sx)

# ---- mouth: opening, teeth and tongue inside it, an upper and a lower lip ---------------
mouth = node(L_feat, "mouth", 371, 452)
K = 0.56
MV = {}  # vertex name -> object


def mouth_geom(w, ty, by, cy, cd, tu, tl):
    """Every mouth vertex for one mouth shape: half-width, inner top/bottom, corner height,
    corner roundness, upper/lower lip thickness."""
    g = {
        "cave L": dict(x=-w, y=cy, inDistance=cd, outDistance=cd),
        "cave T": dict(x=0, y=ty, inDistance=w * K, outDistance=w * K),
        "cave R": dict(x=w, y=cy, inDistance=cd, outDistance=cd),
        "cave B": dict(x=0, y=by, inDistance=w * K, outDistance=w * K),
        "up L": dict(x=-w - 4, y=cy + 0.5),
        "up P1": dict(x=-w * 0.36, y=ty - tu, inDistance=w * 0.36, outDistance=w * 0.13),
        "up P2": dict(x=0, y=ty - tu * 0.6, inDistance=w * 0.1, outDistance=w * 0.1),
        "up P3": dict(x=w * 0.36, y=ty - tu, inDistance=w * 0.13, outDistance=w * 0.36),
        "up R": dict(x=w + 4, y=cy + 0.5),
        "up T": dict(x=0, y=ty + 1.2, inDistance=w * K, outDistance=w * K),
        "lo L": dict(x=-w - 4, y=cy + 0.5),
        "lo B": dict(x=0, y=by - 1.2, inDistance=w * K, outDistance=w * K),
        "lo R": dict(x=w + 4, y=cy + 0.5),
        "lo Q": dict(x=0, y=by + tl, inDistance=w * 0.66, outDistance=w * 0.66),
    }
    g["teeth"] = dict(y=ty + 7.5)
    g["tongue"] = dict(y=by - 5)
    g["lip shine"] = dict(y=by + tl * 0.5)
    g["lip shadow"] = dict(y=by + tl + 7)
    return g


MOUTH_REST = (52, 2.4, 3.2, -3.5, 0.6, 7.5, 10.5)
_g0 = mouth_geom(*MOUTH_REST)


def mv(path, name, in_rot=None, out_rot=None):
    if in_rot is None:
        MV[name] = path.add("StraightVertex", **_g0[name])
    else:
        MV[name] = path.add("CubicDetachedVertex", inRotation=in_rot, outRotation=out_rot, **_g0[name])


MV["lip shadow"] = soft(mouth, "lip shadow", 371, 452 + _g0["lip shadow"]["y"], 80, 20, "b5664a", 0.4)
MV["lip shadow"].props["y"] = _g0["lip shadow"]["y"]
cave = shape(mouth, "mouth inside colour")
p = cave.add("PointsPath", isClosed=True)
mv(p, "cave L", PI / 2, -PI / 2)
mv(p, "cave T", PI, 0)
mv(p, "cave R", -PI / 2, PI / 2)
mv(p, "cave B", 0, PI)
paint_fill(cave, ("linear", (0, -14, 0, 36), [(0, rgb("3a1014")), (1, rgb(MOUTH_IN))]))
inside = node(mouth, "mouth inside")
clip(inside, cave)
MV["tongue"] = shape(inside, "tongue", y=_g0["tongue"]["y"])
ellipse(MV["tongue"], 0, 0, 52, 28)
paint_fill(MV["tongue"], ("radial", (0, -6, 0, 20), [(0, rgb("ee8a92")), (1, rgb(TONGUE))]))
MV["teeth"] = shape(inside, "teeth", y=_g0["teeth"]["y"])
rect(MV["teeth"], 0, 0, 80, 18, 6)
paint_fill(MV["teeth"], ("linear", (0, -9, 0, 9), [(0, rgb("e9e2dc")), (0.5, rgb("fffdf8")), (1, rgb("fffdf8"))]))
upper = shape(mouth, "upper lip")
p = upper.add("PointsPath", isClosed=True)
mv(p, "up L")
mv(p, "up P1", PI - 0.5, 0.3)
mv(p, "up P2", PI, 0)
mv(p, "up P3", PI - 0.3, 0.5)
mv(p, "up R")
mv(p, "up T", 0, PI)
paint_stroke(upper, rgb(LIP_UP), 2.2)
paint_fill(upper, ("linear", (0, -14, 0, 6), [(0, rgb("cf7468")), (1, rgb(LIP_UP))]))
lower = shape(mouth, "lower lip")
p = lower.add("PointsPath", isClosed=True)
mv(p, "lo L")
mv(p, "lo B", PI, 0)
mv(p, "lo R")
mv(p, "lo Q", 0, PI)
paint_stroke(lower, rgb(LIP_LO), 2.2)
paint_fill(lower, ("linear", (0, 0, 0, 24), [(0, rgb(LIP_UP)), (0.5, rgb(LIP_LO)), (1, rgb("e39486"))]))
MV["lip shine"] = shape(mouth, "lip shine", y=_g0["lip shine"]["y"], scaleY=0.32)
ellipse(MV["lip shine"], -3, 0, 34, 34)
paint_fill(MV["lip shine"], ("radial", (-3, 0, 14, 0), [(0, rgb("ffffff", 0.55)), (1, rgb("ffffff", 0.0))]))
MOUTH_CORNERS = [(MV["cave L"], MV["cave R"], 0), (MV["up L"], MV["up R"], 4), (MV["lo L"], MV["lo R"], 4)]


def mouth_pose(anim, *params):
    for name, props in mouth_geom(*params).items():
        anim.pose(MV[name], **props)
    return anim


# ---- hair in front: two swoops from the parting, locks, strands, wisps -------------------
PART_TOP, PART = (448, 30), (416, 136)
L_OUT = [PART_TOP, (340, 20), (252, 46), (178, 104), (134, 188), (122, 280), (138, 352)]
L_IN = [PART, (356, 158), (298, 194), (252, 242), (222, 300), (204, 362), (196, 420)]
R_OUT = [PART_TOP, (500, 40), (556, 78), (602, 150), (624, 244), (616, 336), (590, 400)]
R_IN = [PART, (452, 160), (492, 206), (522, 264), (546, 332), (566, 396), (572, 412)]
blob(L_hair, "swoop L", [(PART_TOP[0], PART_TOP[1], "c")] + L_OUT[1:] + [(170, 408, "c"), (196, 424, "c")] + L_IN[-2:0:-1] + [(PART[0], PART[1], "c")],
     fill=lambda s: grad(s, "linear", 400, 40, 150, 400, [(0, rgb(HAIR)), (0.5, rgb(HAIR)), (1, rgb(HAIR_LO))]))
blob(L_hair, "swoop R", [(PART_TOP[0], PART_TOP[1], "c")] + R_OUT[1:] + [(574, 414, "c")] + R_IN[-3:0:-1] + [(PART[0], PART[1], "c")],
     fill=lambda s: grad(s, "linear", 400, 40, 620, 380, [(0, rgb(HAIR)), (0.55, rgb(HAIR_LO)), (1, rgb(HAIR_LO))]))
# locks: lighter bands where the hair catches the light, darker ones in between
LOCKS = [
    ("lock L hairline", lerp_pts(L_IN, L_OUT, 0.0)[0:7] + lerp_pts(L_IN, L_OUT, 0.1)[6:0:-1], HAIR_DEEP, 0.6, HAIR_LO, 0.3),
    ("lock L roll", lerp_pts(L_IN, L_OUT, 0.1)[0:7] + lerp_pts(L_IN, L_OUT, 0.32)[6:0:-1], HAIR_HI, 0.9, HAIR, 0.15),
    ("lock L mid", lerp_pts(L_IN, L_OUT, 0.36)[0:7] + lerp_pts(L_IN, L_OUT, 0.46)[6:0:-1], HAIR_DEEP, 0.4, HAIR_LO, 0.15),
    ("lock L light", lerp_pts(L_IN, L_OUT, 0.54)[0:6] + lerp_pts(L_IN, L_OUT, 0.8)[5:0:-1], HAIR_HI, 0.7, HAIR, 0.2),
    ("lock L crown", lerp_pts(L_IN, L_OUT, 0.86)[0:5] + lerp_pts(L_IN, L_OUT, 1.0)[4:0:-1], HAIR_LO, 0.55, HAIR_DEEP, 0.2),
    ("lock R hairline", lerp_pts(R_IN, R_OUT, 0.0)[0:6] + lerp_pts(R_IN, R_OUT, 0.12)[5:0:-1], HAIR_DEEP, 0.6, HAIR_LO, 0.3),
    ("lock R roll", lerp_pts(R_IN, R_OUT, 0.14)[0:6] + lerp_pts(R_IN, R_OUT, 0.32)[5:0:-1], HAIR_HI, 0.65, HAIR, 0.1),
    ("lock R light", lerp_pts(R_IN, R_OUT, 0.5)[0:6] + lerp_pts(R_IN, R_OUT, 0.76)[5:0:-1], HAIR_HI, 0.6, HAIR, 0.15),
    ("lock R crown", lerp_pts(R_IN, R_OUT, 0.84)[0:5] + lerp_pts(R_IN, R_OUT, 1.0)[4:0:-1], HAIR_DEEP, 0.45, HAIR_DEEP, 0.15),
]
for name, pts, c0, a0, c1, a1 in LOCKS:
    x0, y0 = pts[0]
    x1, y1 = pts[len(pts) // 2 - 1]
    blob(L_hair, name, pts, fill=lambda s, x0=x0, y0=y0, x1=x1, y1=y1, c0=c0, a0=a0, c1=c1, a1=a1:
         grad(s, "linear", x0, y0, x1, y1, [(0, rgb(c0, a0 * 0.3)), (0.45, rgb(c0, a0)), (1, rgb(c1, a1))]))
# combed strands following the same flow
k = 0
for guide_in, guide_out, n_ in ((L_IN, L_OUT, 15), (R_IN, R_OUT, 13)):
    for j in range(n_):
        t = 0.05 + 0.92 * j / (n_ - 1) + rnd.uniform(-0.02, 0.02)
        pts = lerp_pts(guide_in, guide_out, t)
        end = rnd.choice((5, 6, 6, 7))
        pts = [(x + rnd.uniform(-3, 3), y + rnd.uniform(-3, 3)) for x, y in pts[:end]]
        light = j % 3 != 1
        strand(L_hair, f"strand {k}", pts, rgb(HAIR_GLOW if light else HAIR_DEEP, rnd.uniform(0.22, 0.4) if light else rnd.uniform(0.28, 0.45)),
               rnd.uniform(1.6, 3.2))
        k += 1
strand(L_hair, "parting", [(PART[0] + 1, PART[1]), (438, 86), PART_TOP], rgb(HAIR_DEEP, 0.45), 3)
strand(L_hair, "hair rim light R", [(556, 78), (602, 150), (624, 244), (616, 330)], rgb(HAIR_GLOW, 0.65), 3.2)
strand(L_hair, "hair rim light top", [(252, 46), (340, 21), (448, 30)], rgb(HAIR_GLOW, 0.4), 2.6)
# deeper gaps between the locks, so the hair reads as layers and not as one cap
for i, (gi, go, t) in enumerate(((L_IN, L_OUT, 0.34), (L_IN, L_OUT, 0.5), (L_IN, L_OUT, 0.84), (R_IN, R_OUT, 0.36), (R_IN, R_OUT, 0.8))):
    strand(L_hair, f"lock gap {i}", lerp_pts(gi, go, t)[:6], rgb(HAIR_DEEP, 0.38), 4.5)
    strand(L_hair, f"lock edge {i}", lerp_pts(gi, go, t + 0.035)[:6], rgb(HAIR_GLOW, 0.45), 2.6)
# flyaways above the silhouette
for i, pts in enumerate([[(300, 24), (336, 4), (380, 8)], [(470, 30), (512, 28), (548, 56)], [(170, 120), (146, 96), (150, 70)],
                         [(612, 190), (640, 230), (634, 286)], [(380, 20), (410, 2), (448, 12)], [(130, 250), (108, 290), (116, 330)]]):
    strand(L_hair, f"flyaway {i}", pts, rgb(HAIR if i % 2 else HAIR_HI, 0.9), 2.2)
# loose wisps at the temples (they sway)
wisps = node(L_hair, "wisps", 180, 400)
for i, (pts, wd, col) in enumerate([
    ([(176, 392), (154, 438), (160, 486), (186, 512), (202, 496), (192, 478)], 3.4, HAIR),
    ([(190, 410), (176, 462), (190, 506), (206, 524)], 2.6, HAIR_HI),
    ([(164, 372), (138, 420), (140, 468), (152, 492)], 2.6, HAIR_LO),
    ([(150, 350), (124, 384), (122, 420)], 2.2, HAIR),
    ([(212, 300), (226, 330), (220, 358), (210, 370)], 2.4, HAIR_HI),
    ([(566, 398), (584, 440), (574, 480), (558, 494)], 3.0, HAIR),
    ([(578, 380), (600, 420), (598, 458)], 2.4, HAIR_HI),
]):
    strand(wisps, f"wisp {i}", pts, rgb(col, 0.95), wd)

# ---- glasses: tortoiseshell rims, glare on the lenses ------------------------------------
for side, gx in (("L", 282), ("R", 458)):
    gy, r = 340, 63
    tx = -1 if side == "L" else 1
    lens = shape(L_glass, f"lens {side}")
    ellipse(lens, gx - lens.wx, gy - lens.wy, r * 2, r * 2 - 4)
    paint_fill(lens, ("linear", (gx - lens.wx - 50, gy - lens.wy - 55, gx - lens.wx + 50, gy - lens.wy + 55),
                      [(0, rgb("ffffff", 0.2)), (0.45, rgb("ffffff", 0.02)), (1, rgb("ffe9d6", 0.12))]))
    glare = node(L_glass, f"glare {side}")
    blob(glare, f"glare band {side}", [(gx - 70, gy - 10), (gx - 10, gy - 70), (gx + 14, gy - 70), (gx - 70, gy + 22)],
         fill=lambda s, gx=gx: grad(s, "linear", gx - 60, gy - 60, gx - 20, gy - 10, [(0, rgb("ffffff", 0.42)), (1, rgb("ffffff", 0.0))]), tension=0.1)
    blob(glare, f"glare band small {side}", [(gx - 70, gy + 34), (gx + 30, gy - 70), (gx + 40, gy - 70), (gx - 70, gy + 46)],
         fill=rgb("ffffff", 0.14), tension=0.1)
    clip(glare, lens)
    strand(L_glass, f"lens bottom glint {side}", arc(gx, gy, r - 9, 0.35, 1.25, 5, r - 11), rgb("ffffff", 0.3), 2.5)
    rimsh = shape(L_glass, f"rim shadow {side}")
    ellipse(rimsh, gx - rimsh.wx + 1.5, gy - rimsh.wy + 4, r * 2, r * 2 - 4)
    paint_stroke(rimsh, rgb("8a4a30", 0.28), 9)
    rim_ = shape(L_glass, f"rim {side}")
    ellipse(rim_, gx - rim_.wx, gy - rim_.wy, r * 2, r * 2 - 4)
    paint_stroke(rim_, ("linear", (gx - rim_.wx - r, gy - rim_.wy - r, gx - rim_.wx + r, gy - rim_.wy + r),
                        [(0, rgb("7a3c1c")), (0.5, rgb(FRAME)), (1, rgb(FRAME_DARK))]), 9.5)
    # tortoiseshell: amber and dark patches along the rim
    for j, (a0, span, col, al) in enumerate([(-2.9, 0.5, FRAME_HI, 0.95), (-2.0, 0.35, FRAME_DARK, 0.8), (-1.3, 0.55, FRAME_HI, 0.9),
                                             (-0.4, 0.3, FRAME_DARK, 0.75), (0.2, 0.5, FRAME_HI, 0.85), (1.1, 0.35, FRAME_DARK, 0.8),
                                             (1.7, 0.5, FRAME_HI, 0.9), (2.6, 0.3, FRAME_DARK, 0.7)]):
        strand(L_glass, f"tortoise {side} {j}", arc(gx, gy, r, a0 + (0.3 if side == "R" else 0), a0 + span + (0.3 if side == "R" else 0), 4, r - 2),
               rgb(col, al), 6.5)
    strand(L_glass, f"rim highlight {side}", arc(gx, gy, r + 2.5, -2.5, -1.2, 5, r + 0.5), rgb("ffe2b8", 0.75), 2)
    strand(L_glass, f"temple {side}", [(gx + tx * 62, 322), (gx + tx * 80, 314)], rgb(FRAME), 7.5)
    oval(L_glass, f"hinge {side}", gx + tx * 60, 320, 7, 7, fill=rgb("f3d9a6"), stroke=rgb("9a6a30"), width=1.2)
strand(L_glass, "bridge", [(343, 324), (357, 311), (371, 307), (385, 311), (399, 324)], rgb(FRAME), 8)
strand(L_glass, "bridge highlight", [(352, 312), (371, 304), (390, 312)], rgb(FRAME_HI, 0.9), 2.4)

# ---- arms and hands (each joint draws in its own space: the limb hangs along +y) ----------
ARMS = {}
FINGERS = (("index", -21, 54, 13.5), ("middle", -7, 63, 14), ("ring", 7, 58, 13.5), ("pinky", 20.5, 44, 12))
# hand shapes: per finger (spread rotation, length scale), then thumb (rotation, length scale)
HANDS = {
    "relax": ((0.07, 0.9), (0.02, 0.88), (-0.03, 0.85), (-0.09, 0.82), (0.62, 0.92)),
    "open": ((0.2, 1.0), (0.06, 1.0), (-0.07, 1.0), (-0.22, 1.0), (1.0, 1.0)),
    "flat": ((0.05, 1.0), (0.01, 1.0), (-0.03, 1.0), (-0.07, 1.0), (0.45, 0.95)),
    "fist": ((0.03, 0.36), (0.0, 0.36), (-0.02, 0.36), (-0.05, 0.38), (0.25, 0.6)),
    "one": ((0.04, 1.04), (0.0, 0.36), (-0.02, 0.36), (-0.05, 0.38), (0.25, 0.6)),
    "two": ((0.12, 1.04), (-0.04, 1.04), (-0.02, 0.36), (-0.05, 0.38), (0.25, 0.6)),
    "three": ((0.16, 1.04), (0.02, 1.04), (-0.12, 1.04), (-0.05, 0.38), (0.25, 0.6)),
    "cup": ((0.1, 0.8), (0.03, 0.78), (-0.04, 0.76), (-0.12, 0.74), (0.85, 0.95)),
}
skin_x = lambda a, b: ("linear", (a, 0, b, 0), [(0, rgb(SKIN_LO)), (0.5, rgb(SKIN)), (1, rgb(SKIN_HI))])  # noqa: E731
for side, sx_, sy_, m in (("L", 610, 736, -1), ("R", 130, 736, 1)):   # m mirrors x for her left arm
    lit = side == "R"                                                # the light comes from the viewer's left
    upper = local(root, f"arm{side} upper", x=sx_ - root.wx, y=sy_ - root.wy)
    # sleeve over the upper arm
    lshape(upper, f"arm{side} sleeve upper", [(-50, -22), (0, -42), (52, -20), (55, 110), (51, 232), (0, 256), (-49, 232), (-54, 110)],
           fill=("linear", (-62 * m, 0, 64 * m, 0), [(0, rgb(DENIM_LO if lit else DENIM)), (0.45, rgb(DENIM_HI if lit else DENIM)),
                                                     (1, rgb(DENIM if lit else DENIM_DEEP))]), tension=0.5)
    lshape(upper, f"arm{side} shoulder seam", [(-46, -10), (0, -24), (48, -8)], stroke=rgb(DENIM_LINE, 0.55), width=2.2, closed=False)
    for j, pts in enumerate(([(-44, 150), (0, 170), (46, 146)], [(-50, 196), (-4, 214), (44, 190)], [(-30, 100), (6, 112), (40, 96)])):
        lshape(upper, f"arm{side} sleeve fold {j}", pts, stroke=rgb(DENIM_DEEP, 0.3), width=4.5, closed=False)
        lshape(upper, f"arm{side} sleeve fold light {j}", [(x, y + 6) for x, y in pts], stroke=rgb("ffffff", 0.2), width=2.5, closed=False)
    if lit:
        lshape(upper, f"arm{side} rim light", [(-50, -10), (-55, 100), (-50, 220)], stroke=rgb("ffffff", 0.3), width=3, closed=False)
    fore = local(upper, f"arm{side} fore", x=0, y=236)
    hand = local(fore, f"arm{side} hand", x=0, y=254, scaleX=1.24, scaleY=1.24)
    # fingers first (behind the palm)
    fingers = []
    for name, fx, fl, fw in FINGERS:
        fg = local(hand, f"arm{side} {name}", x=fx * m, y=56)
        fs = lshape(fg, f"arm{side} {name} shape")
        fs.add("Rectangle", x=0, y=fl / 2 - 6, width=fw, height=fl + 12, linkCornerRadius=True, cornerRadiusTL=fw / 2)
        paint_stroke(fs, rgb(SKIN_LINE, 0.55), 1.8)
        paint_fill(fs, skin_x(-fw / 2 * m, fw / 2 * m))
        lshape(fg, f"arm{side} {name} knuckle", [(-fw * 0.3, fl * 0.5), (0, fl * 0.5 + 2), (fw * 0.3, fl * 0.5)], stroke=rgb(SKIN_DEEP, 0.4),
               width=1.5, closed=False)
        tip = lshape(fg, f"arm{side} {name} tip light")
        tip.add("Ellipse", x=-1.5 * m, y=fl - 5, width=fw * 0.5, height=fw * 0.7)
        paint_fill(tip, rgb("ffffff", 0.3))
        fingers.append(fg)
    palm = lshape(hand, f"arm{side} palm", [(-30, -2, "c"), (30, -2, "c"), (35, 30), (33, 58), (0, 67), (-33, 58), (-36, 28)],
                  stroke=rgb(SKIN_LINE, 0.55), width=1.8, fill=skin_x(-36 * m, 36 * m), tension=0.5)
    palm_shade = local(hand, f"arm{side} palm shading")
    soft(palm_shade, f"arm{side} thumb pad", -14 * m, 26, 44, 50, "d98a64", 0.45)
    soft(palm_shade, f"arm{side} palm light", 10 * m, 40, 40, 34, "ffffff", 0.3)
    clip(palm_shade, palm)
    lshape(hand, f"arm{side} palm line", [(-20 * m, 50), (0, 44), (24 * m, 46)], stroke=rgb(SKIN_DEEP, 0.3), width=1.5, closed=False)
    thumb = local(hand, f"arm{side} thumb", x=-31 * m, y=16)
    ts = lshape(thumb, f"arm{side} thumb shape")
    ts.add("Rectangle", x=0, y=20, width=16, height=56, linkCornerRadius=True, cornerRadiusTL=8)
    paint_stroke(ts, rgb(SKIN_LINE, 0.55), 1.8)
    paint_fill(ts, skin_x(-9 * m, 9 * m))
    fingers.append(thumb)
    for fg, (rot, sc) in zip(fingers, HANDS["relax"]):
        fg.props["rotation"], fg.props["scaleY"] = rot * m, sc
    # forearm: skin, then the rolled sleeve over it
    lshape(fore, f"arm{side} forearm", [(-38, 100, "c"), (38, 100, "c"), (33, 190), (27, 250), (0, 262), (-27, 250), (-33, 190)],
           fill=skin_x(-38 * m, 38 * m), tension=0.4)
    lshape(fore, f"arm{side} wrist crease", [(-18, 248), (0, 252), (18, 248)], stroke=rgb(SKIN_DEEP, 0.3), width=1.5, closed=False)
    soft(fore, f"arm{side} cuff shadow", 0, 168, 84, 40, "a05a38", 0.45)
    lshape(fore, f"arm{side} sleeve lower", [(-50, -8), (0, -26), (50, -8), (49, 70), (46, 126, "c"), (-46, 126, "c"), (-49, 70)],
           fill=("linear", (-56 * m, 0, 56 * m, 0), [(0, rgb(DENIM_LO if lit else DENIM)), (0.45, rgb(DENIM_HI if lit else DENIM)),
                                                     (1, rgb(DENIM if lit else DENIM_DEEP))]), tension=0.45)
    lshape(fore, f"arm{side} sleeve lower fold", [(-40, 40), (0, 56), (42, 36)], stroke=rgb(DENIM_DEEP, 0.3), width=4.5, closed=False)
    cuff = lshape(fore, f"arm{side} cuff")
    cuff.add("Rectangle", x=0, y=134, width=104, height=46, linkCornerRadius=True, cornerRadiusTL=15)
    paint_stroke(cuff, rgb(DENIM_LINE, 0.85), 2.2)
    paint_fill(cuff, ("linear", (-56 * m, 0, 56 * m, 0), [(0, rgb("a9c3d8")), (0.45, rgb("d6e5f1")), (1, rgb("a3bdd3"))]))
    lshape(fore, f"arm{side} cuff roll", [(-54, 132), (0, 138), (54, 132)], stroke=rgb(DENIM_LINE, 0.6), width=2, closed=False)
    lshape(fore, f"arm{side} cuff stitch", [(-50, 150), (0, 155), (50, 150)], stroke=rgb("ffffff", 0.6), width=1.3, closed=False)
    # painter's order: the forearm (and hand) sits on top of the upper sleeve; inside the forearm the hand is at the back
    upper.kids.remove(fore)
    upper.kids.append(fore)
    fore.kids.remove(hand)
    fore.kids.insert(0, hand)
    ARMS[side] = dict(upper=upper, fore=fore, hand=hand, fingers=fingers, m=m, y0=sy_ - root.wy)

# =======================================================================================
# Animations (poses are one-frame animations that the state machine blends)
# =======================================================================================
# ---- visemes: mouth shapes mixed by weight (direct blend) ---------------------------------
#        width  top  bottom  corner-y  corner roundness  upper/lower lip, chin drop
VIS = {"A": (40, -11, 36, 0, 6, 7, 9, 9), "I": (57, -6, 11, -4, 3, 6, 8, 1.5), "U": (18, -9, 12, 1, 7, 8.5, 10.5, 2.5),
       "E": (48, -8, 20, -2, 4, 6.5, 8.5, 4.5), "O": (27, -15, 27, 1, 9, 7.5, 9.5, 7),
       "PP": (48, 2.6, 3.2, -1.5, 0.6, 4.2, 6.2, 0), "FF": (46, -5.5, 4.5, -2.5, 2, 6.5, 4.5, 0.5)}
vis_anims = {}
for v, (*shape_, drop) in VIS.items():
    a = mouth_pose(f.anim(f"viseme {v}"), *shape_)
    if drop:
        a.pose(chin, y=chin.props["y"] + drop)
        for jv, k_ in ((jawL, 0.7), (jawR, 0.7), (jawL2, 0.3), (jawR2, 0.3)):
            a.pose(jv, y=jv.props["y"] + drop * k_)
    vis_anims[v] = a

# ---- smile (direct blend on top of the visemes) -----------------------------------------
smile = f.anim("smile")
for vl, vr, extra in MOUTH_CORNERS:
    smile.pose(vl, x=-58 - extra, y=-15)
    smile.pose(vr, x=58 + extra, y=-15)
for side in "LR":
    smile.pose(EYES[side]["low_mid"], y=14)
    smile.pose(cheeks[side], y=cheeks[side].props["y"] - 8, scaleX=1.12, scaleY=1.12)

# ---- blink --------------------------------------------------------------------------
blink_open, blink_shut = f.anim("blink open"), f.anim("blink shut")
for side in "LR":
    e = EYES[side]
    for an, mid_y, cd in ((blink_open, LID_OPEN, LID_C), (blink_shut, LID_SHUT, -11)):
        an.pose(e["lid_mid"], y=mid_y).pose(e["lash_mid"], y=mid_y)
        an.pose(e["lid_r"], outDistance=cd).pose(e["lid_l"], inDistance=cd)
        an.pose(e["lash_l"], outDistance=cd).pose(e["lash_r"], inDistance=cd)
    blink_open.pose(e["lashes"], y=0, scaleY=1).pose(e["crease"], opacity=1, y=0)
    blink_shut.pose(e["lashes"], y=14, scaleY=-0.55).pose(e["crease"], opacity=0.25, y=12)

# ---- gaze ---------------------------------------------------------------------------
gaze = {k_: f.anim(f"gaze {k_}") for k_ in ("left", "right", "up", "down", "x centre", "y centre")}
for side in "LR":
    i = EYES[side]["iris"]
    gaze["left"].pose(i, x=-13)
    gaze["x centre"].pose(i, x=0)
    gaze["right"].pose(i, x=13)
    gaze["up"].pose(i, y=-9)
    gaze["y centre"].pose(i, y=0)
    gaze["down"].pose(i, y=9)

# ---- head ---------------------------------------------------------------------------
YAW_PX, PITCH_PX = 15, 11
head_anims = {k_: f.anim(f"head {k_}") for k_ in ("yaw left", "yaw centre", "yaw right", "pitch up", "pitch centre", "pitch down",
                                                  "roll left", "roll centre", "roll right")}
for name, (yaw, pitch, depth) in PARALLAX.items():
    for k_, sgn in (("yaw left", -1), ("yaw centre", 0), ("yaw right", 1)):
        head_anims[k_].pose(yaw, x=sgn * YAW_PX * depth)
    for k_, sgn in (("pitch up", -1), ("pitch centre", 0), ("pitch down", 1)):
        head_anims[k_].pose(pitch, y=sgn * PITCH_PX * depth)
for k_, sgn in (("roll left", -1), ("roll centre", 0), ("roll right", 1)):
    head_anims[k_].pose(head, rotation=sgn * 0.16)

# ---- brows --------------------------------------------------------------------------
brow_up, brow_mid, brow_down, brow_soft = f.anim("brow up"), f.anim("brow neutral"), f.anim("brow down"), f.anim("brow soft")
for side in "LR":
    b, sx = BROWS[side]["node"], BROWS[side]["sx"]
    y0 = b.props["y"]
    brow_up.pose(b, y=y0 - 14, rotation=sx * 0.06)
    brow_mid.pose(b, y=y0, rotation=0)
    brow_down.pose(b, y=y0 + 8, rotation=-sx * 0.2)       # inner ends down: a frown
    brow_soft.pose(BROWS[side]["soft"], rotation=sx * 0.26, y=-5)  # inner ends up: tender, concerned

# ---- idle: breathing and a little life, always running -------------------------------
idle = f.anim("idle", duration=240, loop=LOOP)
idle.track(body, "scaleY", [(0, 1.0), (120, 1.012), (240, 1.0)])
idle.track(body, "scaleX", [(0, 1.0), (120, 1.006), (240, 1.0)])
idle.track(head_bob, "y", [(0, head_bob.props["y"]), (120, head_bob.props["y"] - 4), (240, head_bob.props["y"])])
idle.track(pony, "rotation", [(0, -0.02), (120, 0.035), (240, -0.02)])
idle.track(wisps, "rotation", [(0, 0.0), (90, 0.03), (240, 0.0)])

# ---- gestures -----------------------------------------------------------------------
# One looping animation per gesture. Every gesture keys both arms completely (shoulder
# height, three joints, five fingers), so any two of them blend cleanly.
REST_R = dict(u=0.10, f=-1.30, h=0.12, hand="relax")     # hands loosely together, low in front
REST_L = dict(u=0.10, f=-1.36, h=0.06, hand="relax")


def arm_key(anim, side, frame, u=0.1, f=-1.3, h=0.0, hand="relax", dy=0.0):   # noqa: A002
    arm = ARMS[side]
    m = arm["m"]
    anim.key(arm["upper"], "rotation", u * m, frame, CUBIC)
    anim.key(arm["upper"], "y", arm["y0"] + dy, frame, CUBIC)
    anim.key(arm["fore"], "rotation", f * m, frame, CUBIC)
    anim.key(arm["hand"], "rotation", h * m, frame, CUBIC)
    for fg, (rot, sc) in zip(arm["fingers"], HANDS[hand]):
        anim.key(fg, "rotation", rot * m, frame, CUBIC)
        anim.key(fg, "scaleY", sc, frame, CUBIC)


def gesture(name, duration, frames):
    """frames: [(frame, right-arm pose or None for rest, left-arm pose or None)]"""
    an = f.anim(name, duration=duration, loop=LOOP)
    for fr, r_, l_ in frames:
        breath = -4 * math.sin(PI * fr / duration) ** 2
        for side, pose_, rest_ in (("R", r_, REST_R), ("L", l_, REST_L)):
            p_ = dict(rest_ if pose_ is None else pose_)
            p_["dy"] = p_.get("dy", 0) + breath
            arm_key(an, side, fr, **p_)
    return an


def sway(base, a=0.0, b=0.0, c=0.0, **over):
    return {**base, "u": base["u"] + a, "f": base["f"] + b, "h": base["h"] + c, **over}


G = {}
# 0 rest: hands folded low, breathing, fingers shifting now and then
G["rest"] = gesture("arms rest", 240, [(0, REST_R, REST_L), (80, sway(REST_R, 0.01, 0.03, -0.05), sway(REST_L, 0.0, -0.02, 0.04)),
                                       (160, sway(REST_R, 0.0, -0.02, 0.04, hand="cup"), sway(REST_L, 0.01, 0.03, -0.03)), (240, REST_R, REST_L)])
# 1 wave: her right hand up beside her face
WAVE = dict(u=0.9, f=2.62, h=-0.25, hand="open")
G["wave"] = gesture("gesture wave", 48, [(0, WAVE, None), (24, sway(WAVE, 0, 0.34, 0.5), None), (48, WAVE, None)])
# 2 explain: right forearm in front, palm up, small beats
EXPL = dict(u=0.16, f=-2.2, h=-0.5, hand="open")
G["explain"] = gesture("gesture explain", 100, [(0, EXPL, None), (50, sway(EXPL, 0.05, -0.2, -0.14, hand="cup"), None), (100, EXPL, None)])
# 3 open: both hands open in front
OPEN = dict(u=0.26, f=-2.5, h=-0.35, hand="open")
G["open"] = gesture("gesture open", 120, [(0, OPEN, OPEN), (60, sway(OPEN, 0.06, -0.12, -0.15), sway(OPEN, 0.06, -0.12, -0.15)), (120, OPEN, OPEN)])
# 4 heart: right hand flat on her chest
HEART = dict(u=-0.2, f=-2.42, h=0.5, hand="flat")
G["heart"] = gesture("gesture heart", 160, [(0, HEART, None), (80, sway(HEART, 0, -0.04, 0.03), None), (160, HEART, None)])
# 5 count: right hand up, one, two, three fingers
CNT = dict(u=0.3, f=-3.2, h=0.1)
G["count"] = gesture("gesture count", 168, [
    (0, {**CNT, "hand": "one"}, None), (40, sway(CNT, 0, 0.05, hand="one"), None), (52, sway(CNT, 0, -0.06, hand="two"), None),
    (96, sway(CNT, 0, 0.05, hand="two"), None), (108, sway(CNT, 0, -0.06, hand="three"), None), (150, sway(CNT, 0, 0.05, hand="three"), None),
    (168, {**CNT, "hand": "one"}, None)])
# 6 self: both hands to her chest ("me?")
SELF_R, SELF_L = dict(u=-0.12, f=-2.5, h=0.75, hand="cup"), dict(u=-0.1, f=-2.42, h=0.7, hand="cup")
G["self"] = gesture("gesture self", 140, [(0, SELF_R, SELF_L), (70, sway(SELF_R, 0, -0.05, 0.05), sway(SELF_L, 0, -0.05, 0.05)), (140, SELF_R, SELF_L)])
# 7 together: palms together in front of her chest
TOG = dict(u=0.2, f=-2.34, h=-0.86, hand="flat")
G["together"] = gesture("gesture together", 150, [(0, TOG, TOG), (75, sway(TOG, 0.02, -0.06, 0.04), sway(TOG, 0.02, -0.06, 0.04)), (150, TOG, TOG)])
# 8 shrug: shoulders up, both palms up and out
SHR = dict(u=-0.04, f=3.02, h=0.75, hand="open", dy=-24)
G["shrug"] = gesture("gesture shrug", 110, [(0, SHR, SHR), (55, sway(SHR, 0, 0.08, 0.1, dy=-12), sway(SHR, 0, 0.08, 0.1, dy=-12)), (110, SHR, SHR)])
# 9 flick: right hand in front, flicking outwards from the wrist
FLK = dict(u=0.2, f=-2.05, h=-0.25, hand="cup")
G["flick"] = gesture("gesture flick", 70, [(0, FLK, None), (16, sway(FLK, 0.04, 0.3, -0.85, hand="open"), None), (40, sway(FLK, 0, 0.1, -0.5, hand="open"), None),
                                           (70, FLK, None)])
# 10 explain, other hand
G["explainL"] = gesture("gesture explain left", 110, [(0, None, EXPL), (55, None, sway(EXPL, 0.05, -0.2, -0.14, hand="cup")), (110, None, EXPL)])
# 11 listen: hands held a little higher, one finger tapping; for when the user talks
LIS_R, LIS_L = dict(u=0.12, f=-1.5, h=0.16, hand="relax"), dict(u=0.1, f=-1.56, h=0.1, hand="relax")
G["listen"] = gesture("arms listen", 200, [(0, LIS_R, LIS_L), (50, sway(LIS_R, 0.0, -0.04, 0.05, hand="cup"), sway(LIS_L, 0, 0.02, -0.03)),
                                           (100, sway(LIS_R, 0.01, 0.02, -0.04), sway(LIS_L, 0, -0.03, 0.05, hand="cup")),
                                           (150, sway(LIS_R, 0.0, -0.03, 0.03, hand="cup"), LIS_L), (200, LIS_R, LIS_L)])
GESTURE_ORDER = ["rest", "wave", "explain", "open", "heart", "count", "self", "together", "shrug", "flick", "explainL", "listen"]
# the design pose of the arms is the rest pose
for side, rest_ in (("R", REST_R), ("L", REST_L)):
    arm = ARMS[side]
    arm["upper"].props["rotation"] = rest_["u"] * arm["m"]
    arm["fore"].props["rotation"] = rest_["f"] * arm["m"]
    arm["hand"].props["rotation"] = rest_["h"] * arm["m"]

# =======================================================================================
# State machine "Mia"
# =======================================================================================
rest = f.rest_animation()
IN = {}
for name in ("visemeA", "visemeI", "visemeU", "visemeE", "visemeO", "visemePP", "visemeFF", "smile", "blink", "gazeX", "gazeY",
             "headYaw", "headPitch", "headRoll", "browRaise", "browSoft", "gesture"):
    IN[name] = f.number(name, 0.0)

f.layer("base", [{"kind": "anim", "anim": rest}])
f.layer("idle", [{"kind": "anim", "anim": idle}])
f.layer("head yaw", [{"kind": "blend1d", "input": IN["headYaw"],
                      "stops": [(head_anims["yaw left"], -100), (head_anims["yaw centre"], 0), (head_anims["yaw right"], 100)]}])
f.layer("head pitch", [{"kind": "blend1d", "input": IN["headPitch"],
                        "stops": [(head_anims["pitch up"], -100), (head_anims["pitch centre"], 0), (head_anims["pitch down"], 100)]}])
f.layer("head roll", [{"kind": "blend1d", "input": IN["headRoll"],
                       "stops": [(head_anims["roll left"], -100), (head_anims["roll centre"], 0), (head_anims["roll right"], 100)]}])
f.layer("gaze x", [{"kind": "blend1d", "input": IN["gazeX"], "stops": [(gaze["left"], -100), (gaze["x centre"], 0), (gaze["right"], 100)]}])
f.layer("gaze y", [{"kind": "blend1d", "input": IN["gazeY"], "stops": [(gaze["up"], -100), (gaze["y centre"], 0), (gaze["down"], 100)]}])
f.layer("visemes", [{"kind": "direct", "mixes": [(vis_anims[v], IN["viseme" + v]) for v in ("A", "I", "U", "E", "O", "FF", "PP")]}])
f.layer("smile", [{"kind": "direct", "mixes": [(smile, IN["smile"])]}])
f.layer("blink", [{"kind": "blend1d", "input": IN["blink"], "stops": [(blink_open, 0), (blink_shut, 100)]}])
f.layer("brows", [{"kind": "blend1d", "input": IN["browRaise"], "stops": [(brow_down, -100), (brow_mid, 0), (brow_up, 100)]}])
f.layer("brow soft", [{"kind": "direct", "mixes": [(brow_soft, IN["browSoft"])]}])
gestures = [G[n] for n in GESTURE_ORDER]
f.layer("gesture", [
    {"kind": "anim", "anim": an,
     "transitions": [(j, 380, [(IN["gesture"], OP_EQ, j)]) for j in range(len(gestures)) if j != i]}
    for i, an in enumerate(gestures)
])

if len(sys.argv) > 2 and sys.argv[1] == "--rml":
    # an RML project for the Rive CLI / editor: `rive <dir> --rev=mia.rev`
    proj = Path(sys.argv[2])
    proj.mkdir(parents=True, exist_ok=True)
    (proj / "rive.yaml").write_text("name: mia\n")
    rml = f.to_rml()
    (proj / "mia.rml").write_text(rml)
    print(f"{proj}: mia.rml {len(rml)} chars, {len(f.anims)} animations, {len(f.inputs)} inputs, {len(f.layers)} layers")
    sys.exit(0)

out = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).resolve().parents[2] / "web" / "mia.riv"
data = f.to_bytes()
out.write_bytes(data)
print(f"{out}: {len(data)} bytes, {len(f.anims)} animations, {len(f.inputs)} inputs, {len(f.layers)} layers")
