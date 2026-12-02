"""Minimal writer for Rive's binary runtime format (.riv, major version 7).

Just enough to build a rigged vector character without the Rive editor: nodes, shapes,
paths, fills/strokes, gradients, clipping, linear animations and a state machine with
number inputs, blend states and transitions.

Format reference (open source, MIT): https://github.com/rive-app/rive-runtime
  - header: "RIVE", varuint major, varuint minor, varuint file id, property-key table
  - then a flat list of objects: varuint typeKey, (varuint propertyKey, value)*, 0
  - type/property keys below come from include/rive/generated/**/*_base.hpp
Stdlib only.  Used by build_mia_riv.py.
"""

import math
import struct

U, S, D, C, B = "uint", "string", "double", "color", "bool"

# property name -> (key, field type), grouped by the class that declares it
_COMPONENT = {"name": (4, S), "parentId": (5, U)}
_NODE = {**_COMPONENT, "x": (13, D), "y": (14, D), "rotation": (15, D), "scaleX": (16, D), "scaleY": (17, D), "opacity": (18, D)}
_DRAWABLE = {**_NODE, "blendModeValue": (23, U), "drawableFlags": (129, U)}
_PATH = {**_NODE, "pathFlags": (128, U)}
_PARAMETRIC = {**_PATH, "width": (20, D), "height": (21, D), "originX": (123, D), "originY": (124, D)}
_VERTEX = {**_COMPONENT, "x": (24, D), "y": (25, D)}
_PAINT = {**_COMPONENT, "isVisible": (41, B)}
_GRADIENT = {**_COMPONENT, "startX": (42, D), "startY": (33, D), "endX": (34, D), "endY": (35, D), "opacity": (46, D)}
_KEYFRAME = {"frame": (67, U), "interpolationType": (68, U), "interpolatorId": (69, U)}
_SM_COMPONENT = {"name": (138, S)}
_TRANSITION = {"stateToId": (151, U), "flags": (152, U), "duration": (158, U), "exitTime": (160, U)}

TYPES = {
    "Backboard": (23, {}),
    "Artboard": (1, {**_DRAWABLE, "width": (7, D), "height": (8, D), "clip": (196, B), "originX": (11, D), "originY": (12, D)}),
    "Node": (2, _NODE),
    "Shape": (3, _DRAWABLE),
    "PointsPath": (16, {**_PATH, "isClosed": (32, B)}),
    "StraightVertex": (5, {**_VERTEX, "radius": (26, D)}),
    "CubicDetachedVertex": (6, {**_VERTEX, "inRotation": (84, D), "inDistance": (85, D), "outRotation": (86, D), "outDistance": (87, D)}),
    "Ellipse": (4, _PARAMETRIC),
    "Rectangle": (7, {**_PARAMETRIC, "linkCornerRadius": (164, B), "cornerRadiusTL": (31, D), "cornerRadiusTR": (161, D),
                      "cornerRadiusBL": (162, D), "cornerRadiusBR": (163, D)}),
    "Fill": (20, {**_PAINT, "fillRule": (40, U)}),
    "Stroke": (24, {**_PAINT, "thickness": (47, D), "cap": (48, U), "join": (49, U), "transformAffectsStroke": (50, B)}),
    "SolidColor": (18, {**_COMPONENT, "colorValue": (37, C)}),
    "LinearGradient": (22, _GRADIENT),
    "RadialGradient": (17, _GRADIENT),
    "GradientStop": (19, {**_COMPONENT, "colorValue": (38, C), "position": (39, D)}),
    "ClippingShape": (42, {**_COMPONENT, "sourceId": (92, U), "fillRule": (93, U), "isVisible": (94, B)}),
    "CubicEaseInterpolator": (28, {"x1": (63, D), "y1": (64, D), "x2": (65, D), "y2": (66, D)}),
    "LinearAnimation": (31, {"name": (55, S), "fps": (56, U), "duration": (57, U), "speed": (58, D), "loopValue": (59, U)}),
    "KeyedObject": (25, {"objectId": (51, U)}),
    "KeyedProperty": (26, {"propertyKey": (53, U)}),
    "KeyFrameDouble": (30, {**_KEYFRAME, "value": (70, D)}),
    "StateMachine": (53, {"name": (55, S)}),
    "StateMachineNumber": (56, {**_SM_COMPONENT, "value": (140, D)}),
    "StateMachineBool": (59, {**_SM_COMPONENT, "value": (141, B)}),
    "StateMachineTrigger": (58, _SM_COMPONENT),
    "StateMachineLayer": (57, _SM_COMPONENT),
    "AnimationState": (61, {"animationId": (149, U), "speed": (292, D)}),
    "AnyState": (62, {}),
    "EntryState": (63, {}),
    "ExitState": (64, {}),
    "BlendState1DInput": (76, {"inputId": (167, U)}),
    "BlendStateDirect": (73, {}),
    "BlendAnimation1D": (75, {"animationId": (165, U), "value": (166, D)}),
    "BlendAnimationDirect": (77, {"animationId": (165, U), "inputId": (168, U), "mixValue": (297, D), "blendSource": (298, U)}),
    "StateTransition": (65, _TRANSITION),
    "TransitionNumberCondition": (70, {"inputId": (155, U), "opValue": (156, U), "value": (157, D)}),
}
HOLD, LINEAR, CUBIC = 0, 1, 2
ONESHOT, LOOP, PINGPONG = 0, 1, 2
OP_EQ, OP_NE, OP_LE, OP_GE, OP_LT, OP_GT = range(6)


def varuint(n):
    n = int(n)
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


def encode(type_name, props):
    key, table = TYPES[type_name]
    out = bytearray(varuint(key))
    for name, value in props.items():
        pkey, ftype = table[name]
        out += varuint(pkey)
        if ftype == U:
            out += varuint(value)
        elif ftype == S:
            raw = str(value).encode("utf-8")
            out += varuint(len(raw)) + raw
        elif ftype == D:
            out += struct.pack("<f", float(value))
        elif ftype == C:
            out += struct.pack("<I", value & 0xFFFFFFFF)
        elif ftype == B:
            out += bytes([1 if value else 0])
    out += b"\x00"
    return bytes(out)


class Obj:
    """One artboard object. `kids` are in painter's order (first = furthest back)."""

    def __init__(self, type_name, parent=None, **props):
        self.type, self.props, self.kids, self.parent, self.id = type_name, props, [], parent, None
        self.refs = {}  # property -> Obj, resolved to that object's id when written
        if parent is not None:
            parent.kids.append(self)

    def add(self, type_name, **props):
        return Obj(type_name, self, **props)

    @property
    def drawn(self):
        return self.type in ("Node", "Shape")


class Anim:
    def __init__(self, name, duration=1, fps=60, loop=ONESHOT):
        self.name, self.duration, self.fps, self.loop = name, duration, fps, loop
        self.keys = {}  # (obj, prop) -> [(frame, value, interp)]

    def key(self, obj, prop, value, frame=0, interp=LINEAR):
        self.keys.setdefault((obj, prop), []).append((frame, value, interp))
        return self

    def pose(self, obj, **props):
        for p, v in props.items():
            self.key(obj, p, v)
        return self

    def track(self, obj, prop, frames, interp=CUBIC):
        for f, v in frames:
            self.key(obj, prop, v, f, interp)
        return self


class File:
    def __init__(self, name, width, height):
        self.artboard = Obj("Artboard", None, name=name, width=width, height=height)
        self.ease = Obj("CubicEaseInterpolator", None, x1=0.42, y1=0.0, x2=0.58, y2=1.0)
        self.anims, self.inputs, self.layers = [], [], []
        self.sm_name = "State Machine 1"

    # -- animations and state machine ------------------------------------------------
    def anim(self, *a, **k):
        an = Anim(*a, **k)
        self.anims.append(an)
        return an

    def number(self, name, value=0.0):
        self.inputs.append(("StateMachineNumber", name, value))
        return len(self.inputs) - 1

    def layer(self, name, states):
        """states: list of dicts {kind, ...}; the layer adds Any/Entry/Exit itself.
        kind 'anim': {anim, transitions:[(to_index, duration_ms, [(input, op, value)])]}
        kind 'blend1d': {input, stops:[(anim, value)]}
        kind 'direct': {mixes:[(anim, input or None)]}  (None = always 100 %)
        The first state is entered from Entry. Indices in transitions refer to `states`."""
        self.layers.append((name, states))

    # -- writing -----------------------------------------------------------------------
    def _order(self):
        """Artboard objects in file order. Rive draws the *last* drawable first, so
        siblings that draw (nodes, shapes) are written front-to-back; everything else
        (vertices, paints, gradient stops) keeps its own order."""
        out = []

        def visit(o):
            o.id = len(out)
            out.append(o)
            plain = [k for k in o.kids if not k.drawn]
            drawn = [k for k in o.kids if k.drawn]
            for k in plain + drawn[::-1]:
                visit(k)

        visit(self.artboard)
        self.ease.id = len(out)
        out.append(self.ease)
        return out

    def rest_animation(self):
        """One-frame animation holding every animated property at its design value. Played
        on the first layer, it resets the rig each frame so blends on later layers are
        absolute (Rive mixes into whatever value the property currently has)."""
        rest = Anim("rest")
        for an in self.anims:
            for (obj, prop) in an.keys:
                if (obj, prop) not in rest.keys:
                    rest.key(obj, prop, obj.props.get(prop, _DEFAULTS.get(prop, 0.0)))
        self.anims.insert(0, rest)
        return rest

    def to_bytes(self):
        objs = self._order()
        out = bytearray(b"RIVE" + varuint(7) + varuint(0) + varuint(0) + varuint(0))
        out += encode("Backboard", {})
        for o in objs:
            props = dict(o.props)
            for p, target in o.refs.items():
                props[p] = target.id
            if o.parent is not None:
                props = {"parentId": o.parent.id, **props}
            out += encode(o.type, props)
        aidx = {an: i for i, an in enumerate(self.anims)}
        for an in self.anims:
            out += encode("LinearAnimation", {"name": an.name, "fps": an.fps, "duration": an.duration, "loopValue": an.loop})
            by_obj = {}
            for (obj, prop), frames in an.keys.items():
                by_obj.setdefault(obj, []).append((prop, frames))
            for obj, plist in by_obj.items():
                out += encode("KeyedObject", {"objectId": obj.id})
                for prop, frames in plist:
                    out += encode("KeyedProperty", {"propertyKey": TYPES[obj.type][1][prop][0]})
                    for frame, value, interp in sorted(frames, key=lambda f: f[0]):
                        kf = {"frame": frame, "interpolationType": interp, "value": value}
                        if interp == CUBIC:
                            kf["interpolatorId"] = self.ease.id
                        out += encode("KeyFrameDouble", kf)
        out += encode("StateMachine", {"name": self.sm_name})
        for kind, name, value in self.inputs:
            out += encode(kind, {"name": name, "value": value})
        for name, states in self.layers:
            out += encode("StateMachineLayer", {"name": name})
            # state indices: 0 Any, 1 Entry, 2 Exit, then ours
            out += encode("AnyState", {})
            out += encode("EntryState", {})
            out += encode("StateTransition", {"stateToId": 3, "duration": 0})
            out += encode("ExitState", {})
            for st in states:
                if st["kind"] == "anim":
                    out += encode("AnimationState", {"animationId": aidx[st["anim"]]})
                    for to, ms, conds in st.get("transitions", []):
                        out += encode("StateTransition", {"stateToId": to + 3, "duration": ms})
                        for inp, op, val in conds:
                            out += encode("TransitionNumberCondition", {"inputId": inp, "opValue": op, "value": val})
                elif st["kind"] == "blend1d":
                    out += encode("BlendState1DInput", {"inputId": st["input"]})
                    for an, val in sorted(st["stops"], key=lambda s: s[1]):
                        out += encode("BlendAnimation1D", {"animationId": aidx[an], "value": val})
                elif st["kind"] == "direct":
                    out += encode("BlendStateDirect", {})
                    for an, inp in st["mixes"]:
                        if inp is None:
                            out += encode("BlendAnimationDirect", {"animationId": aidx[an], "blendSource": 1, "mixValue": 100.0})
                        else:
                            out += encode("BlendAnimationDirect", {"animationId": aidx[an], "inputId": inp})
        return bytes(out)


    # -- RML (Rive Markup Language): the same file as editable text ----------------------
    def to_rml(self):
        """The same file as RML, for the Rive CLI: `rive <dir> --rev=x.rev` turns it into a
        project the Rive editor opens. Draw order matches to_bytes (first sibling in front)."""
        from xml.sax.saxutils import quoteattr

        objs = self._order()
        rid = lambda n: f"0:{n + 1}"  # 0:0 is reserved
        for o in objs:
            o.rid = rid(o.id)
        nxt = [len(objs)]

        def new_id():
            nxt[0] += 1
            return rid(nxt[0])

        def attr(type_name, name, value):
            ftype = TYPES[type_name][1][name][1]
            if ftype == C:
                return f'{name}="{value & 0xFFFFFFFF:08X}"'
            if ftype == B:
                return f'{name}="{"true" if value else "false"}"'
            if ftype == S:
                return f"{name}={quoteattr(str(value))}"
            if ftype == D:
                return f'{name}="{float(value):.6g}"'
            return f'{name}="{int(value)}"'

        def tag(type_name, props, extra=""):
            parts = [type_name] + [attr(type_name, k, v) for k, v in props.items()]
            return " ".join(parts) + (" " + extra if extra else "")

        aid = {an: new_id() for an in self.anims}
        sm_id = new_id()
        style_id = new_id()
        lines = ['<Rive version="1" kind="fragment">']

        def visit(o, depth):
            pad = "    " * depth
            props = {k: v for k, v in o.props.items()}
            extra = [f'id="{o.rid}"']
            for p, target in o.refs.items():
                extra.append(f'{p}="{target.rid}"')
            if o.type == "Artboard":
                extra += [f'defaultStateMachineId="{sm_id}"', f'styleId="{style_id}"']
            plain = [k for k in o.kids if not k.drawn]
            drawn = [k for k in o.kids if k.drawn]
            kids = plain + drawn[::-1]
            head = tag(o.type, props, " ".join(extra))
            if not kids and o.type != "Artboard":
                lines.append(f"{pad}<{head}/>")
                return
            lines.append(f"{pad}<{head}>")
            if o.type == "Artboard":
                lines.append(f'{pad}    <LayoutComponentStyle name="Artboard Style" id="{style_id}"/>')
            for k in kids:
                visit(k, depth + 1)
            if o.type == "Artboard":
                state_machine(depth + 1)
                animations(depth + 1)
            lines.append(f"{pad}</{o.type}>")

        def state_machine(depth):
            pad = "    " * depth
            lines.append(f"{pad}<StateMachine name={quoteattr(self.sm_name)} id=\"{sm_id}\">")
            in_ids = []
            for kind, name, value in self.inputs:
                i = new_id()
                in_ids.append(i)
                lines.append(f"{pad}    <{kind} name={quoteattr(name)} value=\"{value:g}\" id=\"{i}\"/>")
            ops = ["equal", "notEqual", "lessThanOrEqual", "greaterThanOrEqual", "lessThan", "greaterThan"]
            for name, states in self.layers:
                p2 = pad + "        "
                lines.append(f"{pad}    <StateMachineLayer name={quoteattr(name)} id=\"{new_id()}\">")
                sids = [new_id() for _ in states]
                lines.append(f'{p2}<AnyState x="0" y="-120"/>')
                lines.append(f'{p2}<ExitState x="{160 * (len(states) + 1)}" y="-120"/>')
                lines.append(f'{p2}<EntryState x="0" y="0"><StateTransition stateToId="{sids[0]}"/></EntryState>')
                for n, (st, sid) in enumerate(zip(states, sids)):
                    pos = f'x="{160 * (n + 1)}" y="{0 if n % 2 == 0 else 120}"'
                    if st["kind"] == "anim":
                        trans = st.get("transitions", [])
                        if not trans:
                            lines.append(f'{p2}<AnimationState {pos} animationId="{aid[st["anim"]]}" id="{sid}"/>')
                            continue
                        lines.append(f'{p2}<AnimationState {pos} animationId="{aid[st["anim"]]}" id="{sid}">')
                        for to, ms, conds in trans:
                            lines.append(f'{p2}    <StateTransition stateToId="{sids[to]}" duration="{ms}">')
                            for inp, op, val in conds:
                                lines.append(f'{p2}        <TransitionNumberCondition inputId="{in_ids[inp]}" '
                                             f'opValue="{ops[op]}" value="{val:g}"/>')
                            lines.append(f"{p2}    </StateTransition>")
                        lines.append(f"{p2}</AnimationState>")
                    elif st["kind"] == "blend1d":
                        lines.append(f'{p2}<BlendState1DInput {pos} inputId="{in_ids[st["input"]]}" id="{sid}">')
                        for an, val in sorted(st["stops"], key=lambda s: s[1]):
                            lines.append(f'{p2}    <BlendAnimation1D animationId="{aid[an]}" value="{val:g}"/>')
                        lines.append(f"{p2}</BlendState1DInput>")
                    elif st["kind"] == "direct":
                        lines.append(f'{p2}<BlendStateDirect {pos} id="{sid}">')
                        for an, inp in st["mixes"]:
                            if inp is None:
                                lines.append(f'{p2}    <BlendAnimationDirect animationId="{aid[an]}" '
                                             f'blendSource="mixValue" mixValue="100"/>')
                            else:
                                lines.append(f'{p2}    <BlendAnimationDirect animationId="{aid[an]}" '
                                             f'inputId="{in_ids[inp]}"/>')
                        lines.append(f"{p2}</BlendStateDirect>")
                lines.append(f"{pad}    </StateMachineLayer>")
            lines.append(f"{pad}</StateMachine>")

        def animations(depth):
            pad = "    " * depth
            loops = ["oneShot", "loop", "pingPong"]
            interps = {HOLD: "hold", LINEAR: "linear", CUBIC: "cubic"}
            e = self.ease.props
            for an in self.anims:
                lines.append(f"{pad}<LinearAnimation name={quoteattr(an.name)} fps=\"{an.fps}\" "
                             f"duration=\"{an.duration}\" loopValue=\"{loops[an.loop]}\" id=\"{aid[an]}\">")
                by_obj = {}
                for (obj, prop), frames in an.keys.items():
                    by_obj.setdefault(obj, []).append((prop, frames))
                for obj, plist in by_obj.items():
                    lines.append(f'{pad}    <KeyedObject objectId="{obj.rid}">')
                    for prop, frames in plist:
                        lines.append(f'{pad}        <KeyedProperty property="{prop}">')
                        for frame, value, interp in sorted(frames, key=lambda f: f[0]):
                            kf = (f'KeyFrameDouble frame="{frame}" value="{float(value):.6g}" '
                                  f'interpolationType="{interps[interp]}"')
                            if interp == CUBIC:
                                lines.append(f"{pad}            <{kf}><CubicEaseInterpolator x1=\"{e['x1']:g}\" "
                                             f"y1=\"{e['y1']:g}\" x2=\"{e['x2']:g}\" y2=\"{e['y2']:g}\"/></KeyFrameDouble>")
                            else:
                                lines.append(f"{pad}            <{kf}/>")
                        lines.append(f"{pad}        </KeyedProperty>")
                    lines.append(f"{pad}    </KeyedObject>")
                lines.append(f"{pad}</LinearAnimation>")

        visit(self.artboard, 1)
        lines.append("</Rive>")
        return "\n".join(lines) + "\n"


_DEFAULTS = {"scaleX": 1.0, "scaleY": 1.0, "opacity": 1.0}


# ---------------------------------------------------------------------------------------
# Drawing helpers
# ---------------------------------------------------------------------------------------
def rgb(hex_, a=1.0):
    return (int(round(a * 255)) << 24) | int(hex_.lstrip("#"), 16)


def paint_fill(shape, paint):
    f = shape.add("Fill")
    _paint(f, paint)
    return f


def paint_stroke(shape, paint, thickness, cap=1, join=1):
    s = shape.add("Stroke", thickness=thickness, cap=cap, join=join)
    _paint(s, paint)
    return s


def _paint(owner, paint):
    """paint: int colour, or ('linear'|'radial', (x0, y0, x1, y1), [(pos, colour), ...])"""
    if isinstance(paint, int):
        owner.add("SolidColor", colorValue=paint)
        return
    kind, (x0, y0, x1, y1), stops = paint
    g = owner.add("LinearGradient" if kind == "linear" else "RadialGradient", startX=x0, startY=y0, endX=x1, endY=y1)
    for pos, col in stops:
        g.add("GradientStop", position=pos, colorValue=col)


def vertex(path, x, y, cin=None, cout=None):
    """A path vertex at (x, y) with optional absolute in/out control points."""
    if cin is None and cout is None:
        return path.add("StraightVertex", x=x, y=y)
    cin, cout = cin or (x, y), cout or (x, y)
    return path.add(
        "CubicDetachedVertex", x=x, y=y,
        inRotation=math.atan2(cin[1] - y, cin[0] - x), inDistance=math.hypot(cin[0] - x, cin[1] - y),
        outRotation=math.atan2(cout[1] - y, cout[0] - x), outDistance=math.hypot(cout[0] - x, cout[1] - y),
    )


def smooth_path(shape, pts, closed=True, tension=0.5, off=(0, 0)):
    """Catmull-Rom style curve through pts. A point may be (x, y, 'c') for a sharp corner.
    Returns the list of vertex objects."""
    path = shape.add("PointsPath", isClosed=closed)
    n = len(pts)
    P = [(p[0] - off[0], p[1] - off[1]) for p in pts]
    verts = []
    for i, p in enumerate(pts):
        x, y = P[i]
        corner = len(p) > 2 and p[2] == "c"
        has_prev, has_next = closed or i > 0, closed or i < n - 1
        prev, nxt = P[(i - 1) % n], P[(i + 1) % n]
        if corner or not (has_prev and has_next):
            verts.append(vertex(path, x, y))
            continue
        tx, ty = (nxt[0] - prev[0]), (nxt[1] - prev[1])
        tl = math.hypot(tx, ty) or 1
        tx, ty = tx / tl, ty / tl
        din = math.hypot(x - prev[0], y - prev[1]) * tension * 0.66
        dout = math.hypot(nxt[0] - x, nxt[1] - y) * tension * 0.66
        verts.append(vertex(path, x, y, (x - tx * din, y - ty * din), (x + tx * dout, y + ty * dout)))
    return verts


def ellipse(shape, cx, cy, w, h):
    return shape.add("Ellipse", x=cx, y=cy, width=w, height=h)


def rect(shape, cx, cy, w, h, r=0):
    return shape.add("Rectangle", x=cx, y=cy, width=w, height=h, linkCornerRadius=True, cornerRadiusTL=r)
