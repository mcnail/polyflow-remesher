# SPDX-License-Identifier: GPL-3.0-or-later
"""Guide curves: drawing, Bezier fitting, point editing and display.

All guides live in one curve object. Every spline is one guide and its material
slot says what it is: 0 = flow, 1 = edge.
"""
import math

import blf
import bpy
import gpu
import numpy as np
from bpy_extras import view3d_utils
from gpu_extras.batch import batch_for_shader
from mathutils import Quaternion, Vector

from .lang import tr

TAG = "gquad_guides"
COLORS = ((0.16, 0.56, 1.0, 1.0), (1.0, 0.27, 0.16, 1.0))
STEPS = 48            # samples per Bezier segment
PICK = 11             # pixels


# ---------------------------------------------------------------- data
def find_object(collection):
    if collection:
        for ob in collection.all_objects:
            if ob.type == "CURVE" and ob.get(TAG):
                return ob
    return None


def update_names(*blocks):
    """Give data made by an earlier version (Guided Quad) the current name."""
    for block in blocks:
        if block and block.library is None and block.name.startswith("Quad Guide"):
            block.name = block.name.replace("Quad Guide", "Polyflow Guide", 1)


def ensure_object(collection):
    ob = find_object(collection)
    if ob:
        update_names(ob, ob.data, *ob.data.materials)
        return ob
    data = bpy.data.curves.new("Polyflow Guide Curves", "CURVE")
    data.dimensions = "3D"
    for name, colour in zip(("Polyflow Guide Flow", "Polyflow Guide Edge"), COLORS):
        mat = bpy.data.materials.get(name) or bpy.data.materials.new(name)
        mat.diffuse_color = colour
        data.materials.append(mat)
    ob = bpy.data.objects.new("Polyflow Guide Curves", data)
    ob[TAG] = True
    ob.hide_render = True
    collection.objects.link(ob)
    return ob


def add_spline(data, knots, cyclic, kind):
    """`knots` are (point, left handle, right handle, smooth)."""
    sp = data.splines.new("BEZIER")
    sp.bezier_points.add(len(knots) - 1)
    sp.use_cyclic_u = cyclic
    sp.material_index = kind
    for bp, (co, left, right, is_smooth) in zip(sp.bezier_points, knots):
        bp.handle_left_type = bp.handle_right_type = "FREE"
        bp.co, bp.handle_left, bp.handle_right = co, left, right
        if is_smooth:
            bp.handle_left_type = bp.handle_right_type = "ALIGNED"
    return sp


def snapshot(data):
    return [(sp.use_cyclic_u, sp.material_index,
             [(p.co.copy(), p.handle_left.copy(), p.handle_right.copy(),
               p.handle_right_type == "ALIGNED") for p in sp.bezier_points])
            for sp in data.splines if sp.type == "BEZIER"]


def restore(data, state):
    data.splines.clear()
    for cyclic, kind, knots in state:
        add_spline(data, knots, cyclic, kind)


def segments(sp):
    n = len(sp.bezier_points)
    return [(i, (i + 1) % n) for i in range(n if sp.use_cyclic_u and n > 1 else n - 1)]


def bezier(p0, p1, p2, p3, t):
    u = 1.0 - t
    return p0 * (u * u * u) + p1 * (3 * u * u * t) + p2 * (3 * u * t * t) + p3 * (t * t * t)


def sample(sp, steps=STEPS):
    pts = sp.bezier_points
    out = [pts[0].co.copy()] if len(pts) else []
    for a, b in segments(sp):
        out += [bezier(pts[a].co, pts[a].handle_right, pts[b].handle_left, pts[b].co, i / steps)
                for i in range(1, steps + 1)]
    return out


# ---------------------------------------------------------------- fitting
def even_points(points, count):
    """Same path with `count` evenly spaced points."""
    p = np.array(points, dtype=float)
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    keep = np.r_[True, np.diff(s) > 1e-12]
    p, s = p[keep], s[keep]
    if len(p) < 2:
        return None
    t = np.linspace(0.0, s[-1], count)
    return np.stack([np.interp(t, s, p[:, k]) for k in range(3)], axis=1)


def _curve(c, t):
    u = 1.0 - t
    return (np.outer(u ** 3, c[0]) + np.outer(3 * u * u * t, c[1])
            + np.outer(3 * u * t * t, c[2]) + np.outer(t ** 3, c[3]))


def _fit_one(p, t0=None, t1=None):
    """One cubic through both ends. A given tangent fixes that handle's direction."""
    s = np.r_[0.0, np.cumsum(np.linalg.norm(np.diff(p, axis=0), axis=1))]
    t = s / s[-1]
    for _ in range(12):
        u = 1.0 - t
        b1, b2 = 3 * u * u * t, 3 * u * t * t
        rest = p - np.outer(u ** 3 + (b1 if t0 is not None else 0), p[0]) \
                 - np.outer(t ** 3 + (b2 if t1 is not None else 0), p[-1])
        cols = []
        for b, d in ((b1, t0), (b2, t1)):
            for k in range(3):
                if d is None:
                    m = np.zeros_like(p)
                    m[:, k] = b
                    cols.append(m.ravel())
                elif k == 0:
                    cols.append(np.outer(b, d).ravel())
        x = list(np.linalg.lstsq(np.array(cols).T, rest.ravel(), rcond=None)[0])
        ctrl = []
        for end, d in ((p[0], t0), (p[-1], t1)):
            if d is None:
                ctrl.append(np.array([x.pop(0), x.pop(0), x.pop(0)]))
            else:
                ctrl.append(end + d * max(x.pop(0), s[-1] * 0.05))
        c = np.array([p[0], ctrl[0], ctrl[1], p[-1]])
        # Move every sample to the closest parameter (one Newton step)
        d1 = 3 * (np.outer(u * u, c[1] - c[0]) + np.outer(2 * u * t, c[2] - c[1]) + np.outer(t * t, c[3] - c[2]))
        d2 = 6 * (np.outer(u, c[2] - 2 * c[1] + c[0]) + np.outer(t, c[3] - 2 * c[2] + c[1]))
        diff = _curve(c, t) - p
        bottom = (d1 * d1).sum(1) + (diff * d2).sum(1)
        step = np.where(np.abs(bottom) > 1e-12, (diff * d1).sum(1) / np.where(bottom == 0, 1, bottom), 0.0)
        new = np.clip(t - step, 0.0, 1.0)
        new[0], new[-1] = 0.0, 1.0
        if np.any(np.diff(new) <= 0):
            break
        t = new
    err = np.linalg.norm(_curve(c, t) - p, axis=1)
    return c, float(err.max()), int(err.argmax())


def _fit_smooth(points, tolerance, cyclic=False):
    """Corner-free line to as few Bezier knots as the tolerance allows."""
    p = even_points(points, 96)
    if p is None:
        return None
    if cyclic:
        p[-1] = p[0]
    for _ in range(4):  # hand jitter
        mid = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
        if cyclic:
            end = (p[-2] + 2 * p[0] + p[1]) / 4
            p = np.vstack([end, mid, end])
        else:
            p = np.vstack([p[0], mid, p[-1]])
    last = len(p) - 1
    if not cyclic:
        c, err, _ = _fit_one(p)
        if err <= tolerance:
            return [(Vector(c[0]), Vector(2 * c[0] - c[1]), Vector(c[1]), True),
                    (Vector(c[3]), Vector(c[2]), Vector(2 * c[3] - c[2]), True)]

    def tangent(i):
        if cyclic:
            d = p[(i + 3) % last] - p[(i - 3) % last]
        else:
            d = p[min(i + 3, last)] - p[max(i - 3, 0)]
        return d / max(np.linalg.norm(d), 1e-12)

    def piece(a, b):
        free_start, free_end = not cyclic and a == 0, not cyclic and b == last
        return _fit_one(p[a:b + 1], None if free_start else tangent(a), None if free_end else -tangent(b))

    cuts = [0, last // 3, 2 * last // 3, last] if cyclic else [0, last // 2, last]
    while True:
        fits = [piece(a, b) for a, b in zip(cuts, cuts[1:])]
        worst = max(range(len(fits)), key=lambda i: fits[i][1])
        a, b = cuts[worst], cuts[worst + 1]
        if fits[worst][1] <= tolerance or len(cuts) > 12 or b - a < 10:
            break
        cuts.insert(worst + 1, min(max(a + fits[worst][2], a + 5), b - 5))
    knots = []
    for i, cut in enumerate(cuts[:-1] if cyclic else cuts):
        co = p[cut]
        before = fits[i - 1][0][2] if i > 0 or cyclic else None
        after = fits[i][0][1] if i < len(fits) else None
        if before is None:
            before = 2 * co - after
        if after is None:
            after = 2 * co - before
        knots.append((Vector(co), Vector(before), Vector(after), True))
    return knots


def _corners(p, cyclic):
    """Indices where the line turns sharply at one spot. On a tight curve the
    turn keeps growing with the window; at a real corner it does not."""
    n = len(p) - 1 if cyclic else len(p)
    p = p.copy()
    for _ in range(3):  # hand jitter looks like corners at this scale
        inner = (p[:-2] + 2 * p[1:-1] + p[2:]) / 4
        if cyclic:
            p[0] = p[-1] = (p[-2] + 2 * p[0] + p[1]) / 4
        p[1:-1] = inner
    small, large = max(2, n // 45), max(5, n // 16)

    def turn(i, w):
        if cyclic:
            a, b = p[i] - p[(i - w) % n], p[(i + w) % n] - p[i]
        elif i - w < 0 or i + w >= n:
            return 0.0
        else:
            a, b = p[i] - p[i - w], p[i + w] - p[i]
        size = np.linalg.norm(a) * np.linalg.norm(b)
        return math.acos(max(-1.0, min(1.0, float(a @ b) / size))) if size > 0 else 0.0

    turns = [turn(i, small) for i in range(n)]
    found = []
    for i in sorted(range(n), key=lambda k: -turns[k]):
        if turns[i] < math.radians(48):
            break
        gap = min((min(abs(i - j), n - abs(i - j)) if cyclic else abs(i - j) for j in found), default=n)
        if gap > large and turns[i] > 0.72 * turn(i, large):
            found.append(i)
    return sorted(found)


def join(pieces, cyclic):
    """Knot lists that share their end points become one line with corners."""
    knots = list(pieces[0])
    for piece in pieces[1:]:
        co, left, _, _ = knots[-1]
        knots[-1] = (co, left, piece[0][2], False)
        knots += piece[1:]
    if cyclic:
        co, left, _, _ = knots.pop()
        knots[0] = (co, left, knots[0][2], False)
    return knots


def fit(points, tolerance, cyclic=False):
    """Freehand line to Bezier knots; sharp turns stay sharp."""
    p = even_points(points, 180)
    if p is None:
        return None
    if cyclic:
        p[-1] = p[0]
    found = _corners(p, cyclic)
    if not found:
        return _fit_smooth(p, tolerance, cyclic)
    if cyclic:
        p = np.vstack([p[found[0]:-1], p[:found[0] + 1]])
        cuts = [i - found[0] for i in found] + [len(p) - 1]
    else:
        cuts = [0] + found + [len(p) - 1]
    pieces = [_fit_smooth(p[a:b + 1], tolerance) for a, b in zip(cuts, cuts[1:]) if b > a]
    if any(k is None for k in pieces):
        return None
    return join(pieces, cyclic)


def straight(a, b):
    """Two knots with the handles on the line between them."""
    third = (b - a) / 3
    return [(a, a - third, a + third, False), (b, b - third, b + third, False)]


# ---------------------------------------------------------------- surface lines for display
_lines = {}  # spline signature -> points on the surface


def signature(ob, sp):
    n = len(sp.bezier_points)
    buf = np.empty(n * 9, np.float32)
    for k, name in enumerate(("co", "handle_left", "handle_right")):
        sp.bezier_points.foreach_get(name, buf[k * n * 3:(k + 1) * n * 3])
    m = np.array(ob.matrix_world, np.float32)
    return buf.tobytes() + m.tobytes() + bytes([sp.use_cyclic_u])


def on_surface(points, source):
    """World points moved onto the evaluated source object."""
    if source is None:
        return points
    m, inv = source.matrix_world, source.matrix_world.inverted_safe()
    reach = 0.1 * max(source.dimensions[:] or (1.0,))
    out = []
    for p in points:
        ok, hit, _, _ = source.closest_point_on_mesh(inv @ p)
        hit = m @ hit if ok else p
        out.append(hit if (hit - p).length <= reach else p)
    return out


def surface_line(ob, sp, source=None, compute=False):
    key = signature(ob, sp)
    line = _lines.get(key)
    if line is None:
        line = [ob.matrix_world @ p for p in sample(sp)]
        if compute:
            if len(_lines) > 2000:
                _lines.clear()
            line = _lines[key] = on_surface(line, source)
    return line


# ---------------------------------------------------------------- view
class View:
    """Projection between the 3D view and the mouse."""

    def __init__(self, region, rv3d):
        self.region, self.rv3d = region, rv3d

    def to_2d(self, p):
        return view3d_utils.location_3d_to_region_2d(self.region, self.rv3d, p)

    def ray(self, xy):
        return (view3d_utils.region_2d_to_origin_3d(self.region, self.rv3d, xy),
                view3d_utils.region_2d_to_vector_3d(self.region, self.rv3d, xy))

    def at_depth(self, xy, p):
        return view3d_utils.region_2d_to_location_3d(self.region, self.rv3d, xy, p)

    @property
    def size(self):
        return self.region.width, self.region.height


# ---------------------------------------------------------------- editor
class Editor:
    """Mouse and keyboard logic of the guide tool, without any event objects."""

    def __init__(self, get_object, get_source, scale=1.0):
        self.get_object, self.get_source, self.scale = get_object, get_source, scale
        self.selected = []       # spline indices; the last one shows its points
        self.stroke = []         # (world point, mouse) while drawing
        self.drag = None
        self.mouse = Vector((0, 0))
        self.undo_stack, self.redo_stack = [], []
        self.missed = False
        self.tool = "PEN"        # PEN, LINE, CIRCLE or RECT
        self.poly = []           # clicked points of the line tool
        self.poly_next = None    # where the next point would go
        self.poly_snapped = False
        self.shape = None        # circle or rectangle being dragged
        self.transform = None    # running move, scale or rotate
        self.hover = None

    # ---- helpers
    @property
    def data(self):
        return self.get_object().data

    @property
    def active(self):
        self.selected = [i for i in self.selected if i < len(self.data.splines)]
        return self.selected[-1] if self.selected else None

    def remember(self):
        self.undo_stack.append(snapshot(self.data))
        del self.undo_stack[:-100]
        self.redo_stack.clear()

    def step_history(self, source, target):
        if source:
            target.append(snapshot(self.data))
            restore(self.data, source.pop())
            self.refresh()

    def undo(self):
        self.step_history(self.undo_stack, self.redo_stack)

    def redo(self):
        self.step_history(self.redo_stack, self.undo_stack)

    def refresh(self):
        ob, source = self.get_object(), self.get_source()
        for sp in ob.data.splines:
            if sp.type == "BEZIER":
                surface_line(ob, sp, source, compute=True)

    def cast(self, view, xy):
        source = self.get_source()
        origin, direction = view.ray(xy)
        inv = source.matrix_world.inverted_safe()
        a, b = inv @ origin, inv @ (origin + direction)
        ok, hit, _, _ = source.ray_cast(a, (b - a).normalized())
        return source.matrix_world @ hit if ok else None

    def visible(self, view, p):
        """False when the model hides this point."""
        xy = view.to_2d(p)
        if xy is None:
            return False
        hit = self.cast(view, xy)
        if hit is None:
            return True
        origin, direction = view.ray(xy)
        slack = 0.01 * max(self.get_source().dimensions)
        return (p - origin).dot(direction) <= (hit - origin).dot(direction) + slack

    def closest(self, p):
        """Nearest surface point and normal in world space."""
        source = self.get_source()
        m = source.matrix_world
        ok, hit, normal, _ = source.closest_point_on_mesh(m.inverted_safe() @ p)
        if not ok:
            return p, Vector((0, 0, 1))
        return m @ hit, (m.to_3x3().inverted_safe().transposed() @ normal).normalized()

    def normal_near(self, p, radius):
        """Average normal of a patch, so that one uneven face does not matter."""
        n = self.closest(p)[1]
        u = n.orthogonal().normalized()
        v = n.cross(u)
        total = n.copy()
        for k in range(8):
            a = k * math.pi / 4
            other = self.closest(p + (u * math.cos(a) + v * math.sin(a)) * radius)[1]
            if other.dot(n) > 0.3:
                total += other
        return total.normalized()

    def frame(self, view, p):
        """Plane on the surface: normal, and the model axis closest to screen right."""
        source = self.get_source()
        n = self.normal_near(p, 0.004 * max(source.dimensions))
        xy = view.to_2d(p)
        right = view.at_depth(xy + Vector((50, 0)), p) - view.at_depth(xy, p)
        best = right - n * right.dot(n)
        score = 0.0
        for axis in range(3):
            a = source.matrix_world.col[axis].to_3d().normalized()
            flat = a - n * a.dot(n)
            if flat.length > 0.5:
                fit_to = flat.normalized().dot(right.normalized())
                if abs(fit_to) > score:
                    score, best = abs(fit_to), flat * (1 if fit_to > 0 else -1)
        u = best.normalized() if best.length > 1e-9 else n.orthogonal().normalized()
        v = n.cross(u)
        up = view.at_depth(xy + Vector((0, 50)), p) - view.at_depth(xy, p)
        return n, u, v if v.dot(up) >= 0 else -v

    @staticmethod
    def on_plane(view, xy, origin, n):
        """Where the mouse ray meets the plane."""
        start, direction = view.ray(xy)
        slope = direction.dot(n)
        if abs(slope) < 0.05:
            return None
        return start + direction * ((origin - start).dot(n) / slope)

    # ---- transform box
    def box(self, view):
        """Screen frame around the selection: (x0, y0, x1, y1, move handle)."""
        if self.active is None:
            return None
        ob = self.get_object()
        flat = [view.to_2d(p) for i in self.selected for p in surface_line(ob, ob.data.splines[i])]
        flat = [q for q in flat if q is not None]
        if not flat:
            return None
        pad = 26 * self.scale
        x0, x1 = min(q.x for q in flat) - pad, max(q.x for q in flat) + pad
        y0, y1 = min(q.y for q in flat) - pad, max(q.y for q in flat) + pad
        middle = Vector(((x0 + x1) / 2, (y0 + y1) / 2))
        # On a thin frame the middle lies on the line itself, so go below it
        if min(x1 - x0, y1 - y0) < 110 * self.scale or any((q - middle).length < 22 * self.scale for q in flat):
            middle.y = y0 - 20 * self.scale
        return x0, y0, x1, y1, middle

    def box_handles(self, view):
        box = self.box(view)
        if box is None:
            return []
        x0, y0, x1, y1, middle = box
        return [("MOVE", middle), ("ROTATE", Vector(((x0 + x1) / 2, y1 + 24 * self.scale)))] \
            + [("SCALE", Vector(c)) for c in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]

    def begin_transform(self, view, kind, xy, by_key):
        if self.active is None:
            return
        ob = self.get_object()
        points = [p for i in self.selected for p in surface_line(ob, ob.data.splines[i])]
        centre = sum(points, Vector()) / len(points)
        size = max((p - centre).length for p in points)
        flat = view.to_2d(centre)
        base = self.cast(view, flat) or self.closest(centre)[0]
        state = snapshot(self.data)
        self.transform = {
            "kind": kind, "by_key": by_key, "start": xy.copy(), "centre": centre, "flat": flat,
            "base": base, "base_flat": view.to_2d(base), "radius": 0.4 * size,
            "normal": self.normal_near(base, 0.4 * size), "state": state, "text": ""}
        self.drag = ("transform",)

    def update_transform(self, view, xy, ctrl):
        tf = self.transform
        ob = self.get_object()
        m, inv = ob.matrix_world, ob.matrix_world.inverted_safe()
        turn, factor, origin, target = Quaternion(), 1.0, tf["centre"], tf["centre"]
        if tf["kind"] == "MOVE":
            target = self.cast(view, tf["base_flat"] + xy - tf["start"])
            if target is None:
                return
            origin = tf["base"]
            turn = tf["normal"].rotation_difference(self.normal_near(target, tf["radius"]))
        else:
            a, b = tf["start"] - tf["flat"], xy - tf["flat"]
            if tf["kind"] == "SCALE":
                reach = max(a.length, 40 * self.scale)
                factor = max(0.02, 1.0 + (b.length - a.length) / reach)
                if ctrl:
                    factor = max(0.1, round(factor * 10) / 10)
                tf["text"] = f"{factor * 100:.0f}%"
            else:
                angle = math.atan2(b.y, b.x) - math.atan2(a.y, a.x)
                angle = (angle + math.pi) % (2 * math.pi) - math.pi
                if ctrl:
                    angle = round(angle / math.radians(15)) * math.radians(15)
                axis = tf["normal"]
                if axis.dot(view.ray(tf["flat"])[1]) > 0:
                    axis = -axis
                turn = Quaternion(axis, angle)
                tf["text"] = f"{math.degrees(angle):.0f}\u00b0"
        source = self.get_source()
        for i in self.selected:
            sp = ob.data.splines[i]
            for bp, (co, left, right, _) in zip(sp.bezier_points, tf["state"][i][2]):
                world = [m @ p for p in (co, left, right)]
                moved = [target + turn @ ((p - origin) * factor) for p in world]
                new = on_surface([moved[0]], source)[0]
                shift = new - moved[0]
                bp.co, bp.handle_left, bp.handle_right = (inv @ (p + shift) for p in moved)
            surface_line(ob, sp, source, compute=True)

    def end_transform(self, keep=True):
        tf, self.transform, self.drag = self.transform, None, None
        if keep:
            if not tf.get("copied"):  # a copy was remembered before it was made
                self.undo_stack.append(tf["state"])
                del self.undo_stack[:-100]
            self.redo_stack.clear()
        else:
            restore(self.data, tf["state"])
            if tf.get("copied"):
                self.undo()
                self.redo_stack.clear()
                self.selected = tf["copied"]
        self.refresh()

    def duplicate(self, view, xy):
        if self.active is None:
            return
        self.remember()
        before, count = list(self.selected), len(self.data.splines)
        state = snapshot(self.data)
        for i in before:
            add_spline(self.data, state[i][2], state[i][0], state[i][1])
        self.selected = list(range(count, len(self.data.splines)))
        self.refresh()
        self.begin_transform(view, "MOVE", xy, True)
        self.transform["copied"] = before

    # ---- line tool
    def poly_target(self, view, xy, strict):
        """Next corner; pulls towards 45 degree steps. Returns (point, snapped)."""
        free = self.cast(view, xy)
        a = self.poly[-1]
        n, u, v = self.frame(view, a)
        q = self.on_plane(view, xy, a, n)
        if q is None:
            return free, False
        d = q - a
        if d.length < 1e-9:
            return free, False
        angle, starts = math.atan2(d.dot(v), d.dot(u)), [0.0]
        if len(self.poly) > 1:
            last = a - self.poly[-2]
            starts.insert(0, math.atan2(last.dot(v), last.dot(u)))
        step = math.pi / 4
        for start in starts:
            near = start + round((angle - start) / step) * step
            if strict or abs(angle - near) < math.radians(6):
                along = u * math.cos(near) + v * math.sin(near)
                length = d.length * math.cos(angle - near)
                if len(self.poly) > 1:
                    # Stop level with the first point, so that the shape closes square
                    level = (self.poly[0] - a).dot(along)
                    mark, here = view.to_2d(a + along * level), view.to_2d(a + along * length)
                    if level > 0 and mark and here and (mark - here).length < 10 * self.scale:
                        length = level
                p = a + along * length
                flat = view.to_2d(p)
                hit = self.cast(view, flat) if flat is not None else None
                return hit or self.closest(p)[0], True
        return free, False

    def path(self, view, a, b):
        """Surface points under the straight screen line from a to b."""
        p, q = view.to_2d(a), view.to_2d(b)
        out = [a]
        if p is not None and q is not None:
            for k in range(1, 40):
                hit = self.cast(view, p.lerp(q, k / 40))
                if hit is not None:
                    out.append(hit)
        return out + [b]

    def finish_poly(self, view, close=False):
        points, self.poly, self.poly_next = self.poly, [], None
        if len(points) < 2:
            return
        inv = self.get_object().matrix_world.inverted_safe()
        pairs = list(zip(points, points[1:])) + ([(points[-1], points[0])] if close else [])
        pieces = []
        for a, b in pairs:
            path = [inv @ p for p in self.path(view, a, b)]
            length = sum((y - x).length for x, y in zip(path, path[1:]))
            knots = fit(path, 0.006 * length)
            if knots and len(knots) == 2 and length < (path[-1] - path[0]).length * 1.0005:
                knots = straight(path[0], path[-1])
            if knots:
                pieces.append(knots)
        if pieces:
            self.add_knots(join(pieces, close), close)

    def add_knots(self, knots, cyclic, kind=0):
        self.remember()
        add_spline(self.data, knots, cyclic, kind)
        self.selected = [len(self.data.splines) - 1]
        self.refresh()

    # ---- circle and rectangle
    def shape_knots(self):
        """World-space knots of the shape being dragged."""
        sh = self.shape
        o, n, u, v, x, y = (sh[k] for k in ("origin", "n", "u", "v", "x", "y"))
        if sh["tool"] == "CIRCLE":
            radius, k = math.hypot(x, y), 0.5522847
            plane = []
            for i in range(4):
                a = i * math.pi / 2
                c, t = u * math.cos(a) + v * math.sin(a), v * math.cos(a) - u * math.sin(a)
                co = o + c * radius
                plane.append((co, co - t * radius * k, co + t * radius * k, True))
        else:
            corners = [o, o + u * x, o + u * x + v * y, o + v * y]
            plane = []
            for i, co in enumerate(corners):
                before, after = corners[i - 1], corners[(i + 1) % 4]
                plane.append((co, co.lerp(before, 1 / 3), co.lerp(after, 1 / 3), False))
        out = []
        source = self.get_source()
        for co, left, right, is_smooth in plane:
            shift = on_surface([co], source)[0] - co
            out.append((co + shift, left + shift, right + shift, is_smooth))
        return out

    # ---- corners
    def toggle_corners(self, knot=None):
        """Sharp <-> smooth, for one knot or the whole selection."""
        if self.active is None:
            return
        self.remember()
        for i in [self.active] if knot is not None else self.selected:
            sp = self.data.splines[i]
            pts, n = sp.bezier_points, len(sp.bezier_points)
            chosen = [knot] if knot is not None else range(n)
            sharpen = any(pts[k].handle_right_type == "ALIGNED" for k in chosen)
            for k in chosen:
                bp = pts[k]
                before = pts[(k - 1) % n].co if sp.use_cyclic_u or k > 0 else None
                after = pts[(k + 1) % n].co if sp.use_cyclic_u or k < n - 1 else None
                before = before if before is not None else 2 * bp.co - after
                after = after if after is not None else 2 * bp.co - before
                if sharpen:
                    left, right = bp.co.lerp(before, 1 / 3), bp.co.lerp(after, 1 / 3)
                else:
                    d = (after - before).normalized()
                    left = bp.co - d * (bp.co - before).length / 3
                    right = bp.co + d * (after - bp.co).length / 3
                bp.handle_left_type = bp.handle_right_type = "FREE"
                bp.handle_left, bp.handle_right = left, right
                if not sharpen:
                    bp.handle_left_type = bp.handle_right_type = "ALIGNED"
        self.refresh()

    # ---- picking
    def pick(self, view, xy):
        """('handle'|'point', knot, side) on the active guide, ('line', spline, segment, t) or None."""
        ob = self.get_object()
        m, reach = ob.matrix_world, PICK * self.scale
        near = lambda p: (lambda q: (q - xy).length if q else 1e9)(view.to_2d(m @ p))
        if self.active is not None:
            sp = ob.data.splines[self.active]
            found = []
            for i, bp in enumerate(sp.bezier_points):
                found.append((near(bp.co), 0, ("point", i, 0)))
                for side, h in self.handles(sp, i):
                    found.append((near(h) + 1, 1, ("handle", i, side)))
            found.sort(key=lambda f: (f[0], f[1]))
            if found and found[0][0] <= reach:
                return found[0][2]
            for name, q in self.box_handles(view):
                if (q - xy).length <= (16 if name == "MOVE" else 11) * self.scale:
                    return ("box", name)
        best = None
        for s, sp in enumerate(ob.data.splines):
            if sp.type != "BEZIER" or len(sp.bezier_points) < 2:
                continue
            line = surface_line(ob, sp)
            flat = [view.to_2d(p) for p in line]
            for k, (a, b) in enumerate(zip(flat, flat[1:])):
                if a is None or b is None:
                    continue
                d = b - a
                f = max(0.0, min(1.0, (xy - a).dot(d) / d.length_squared)) if d.length_squared else 0.0
                dist = (a + d * f - xy).length - (2 if s == self.active else 0)
                if dist <= reach and (best is None or dist < best[0]) and self.visible(view, line[k]):
                    best = (dist, s, k, f)
        if best:
            _, s, k, f = best
            return ("line", s, k // STEPS, (k % STEPS + f) / STEPS)
        return None

    @staticmethod
    def handles(sp, i):
        """Handles that shape the curve at this knot."""
        n, pts = len(sp.bezier_points), sp.bezier_points
        out = []
        if sp.use_cyclic_u or i > 0:
            out.append((-1, pts[i].handle_left))
        if sp.use_cyclic_u or i < n - 1:
            out.append((1, pts[i].handle_right))
        return out

    # ---- mouse
    def press(self, view, xy, shift=False, ctrl=False, alt=False):
        self.mouse, self.missed = xy, False
        if self.transform:
            self.end_transform()
            return
        if self.poly:
            first = view.to_2d(self.poly[0])
            if len(self.poly) > 2 and (first - xy).length < 14 * self.scale:
                self.finish_poly(view, close=True)
                return
            p, _ = self.poly_target(view, xy, shift)
            if p is not None and (view.to_2d(p) - view.to_2d(self.poly[-1])).length > 4:
                self.poly.append(p)
            return
        hit = self.pick(view, xy)
        if hit is None:
            if shift or ctrl:
                return
            p = self.cast(view, xy)
            if p is None:
                self.missed = True
                self.selected = []
                return
            if self.tool == "PEN":
                self.stroke = [(p, xy)]
                self.drag = ("draw",)
            elif self.tool == "LINE":
                self.poly, self.poly_next = [p], None
                self.drag = ("poly", xy.copy())
            else:
                n, u, v = self.frame(view, p)
                self.shape = {"tool": self.tool, "origin": p, "n": n, "u": u, "v": v, "x": 0.0, "y": 0.0, "start": xy.copy()}
                self.drag = ("shape",)
            return
        if hit[0] == "box":
            self.begin_transform(view, hit[1], xy, False)
            return
        if hit[0] == "line":
            if shift:
                if hit[1] in self.selected:
                    self.selected.remove(hit[1])
                else:
                    self.selected.append(hit[1])
                return
            self.selected = [hit[1]]
            if ctrl:
                self.remember()
                self.insert_point(*hit[1:])
                return
        elif hit[0] == "point" and ctrl:
            self.remove_point(hit[1])
            return
        self.drag = (*hit, xy.copy(), False)

    def move(self, view, xy, alt=False, shift=False, ctrl=False):
        self.mouse = xy
        if self.poly:
            p, self.poly_snapped = self.poly_target(view, xy, shift)
            self.poly_next = p
            return
        if self.drag is None:
            self.hover = self.pick(view, xy)
            return
        if self.transform:
            self.update_transform(view, xy, ctrl)
            return
        if self.drag[0] == "shape":
            sh = self.shape
            q = self.on_plane(view, xy, sh["origin"], sh["n"])
            if q is not None:
                d = q - sh["origin"]
                sh["x"], sh["y"] = d.dot(sh["u"]), d.dot(sh["v"])
                if shift and sh["tool"] == "RECT":
                    side = max(abs(sh["x"]), abs(sh["y"]))
                    sh["x"], sh["y"] = math.copysign(side, sh["x"]), math.copysign(side, sh["y"])
            return
        if self.drag[0] == "draw":
            if (xy - self.stroke[-1][1]).length >= 2:
                p = self.cast(view, xy)
                if p is not None:
                    self.stroke.append((p, xy.copy()))
            return
        *what, start, moving = self.drag
        if not moving:
            if (xy - start).length < 4 * self.scale:
                return
            self.remember()
        ob = self.get_object()
        inv = ob.matrix_world.inverted_safe()
        sp = ob.data.splines[self.active]
        pts = sp.bezier_points
        if what[0] == "point":
            p = self.cast(view, xy)
            if p is not None:
                bp = pts[what[1]]
                offset = inv @ p - bp.co
                left, right, co = bp.handle_left + offset, bp.handle_right + offset, bp.co + offset
                bp.co, bp.handle_left, bp.handle_right = co, left, right
        elif what[0] == "handle":
            bp, side = pts[what[1]], what[2]
            name, other = ("handle_right", "handle_left") if side > 0 else ("handle_left", "handle_right")
            new = inv @ view.at_depth(xy, ob.matrix_world @ getattr(bp, name))
            if alt:
                bp.handle_left_type = bp.handle_right_type = "FREE"
            opposite = getattr(bp, other).copy()
            if bp.handle_right_type == "ALIGNED":
                d = bp.co - new
                if d.length > 1e-9:
                    opposite = bp.co + d.normalized() * (opposite - bp.co).length
            setattr(bp, name, new)
            setattr(bp, other, opposite)
        elif what[0] == "line":
            # Bend the segment: move both handles so that the grabbed spot follows
            a, b = segments(sp)[what[2]]
            t = max(0.15, min(0.85, what[3]))
            here = bezier(pts[a].co, pts[a].handle_right, pts[b].handle_left, pts[b].co, t)
            target = inv @ view.at_depth(xy, ob.matrix_world @ here)
            push = (target - here) / (3 * t * (1 - t))
            for bp, name, other in ((pts[a], "handle_right", "handle_left"), (pts[b], "handle_left", "handle_right")):
                new, opposite = getattr(bp, name) + push, getattr(bp, other).copy()
                if bp.handle_right_type == "ALIGNED" and (bp.co - new).length > 1e-9:
                    opposite = bp.co + (bp.co - new).normalized() * (opposite - bp.co).length
                setattr(bp, name, new)
                setattr(bp, other, opposite)
        self.drag = (*what, start, True)
        surface_line(ob, sp, self.get_source(), compute=True)

    def release(self, view, xy):
        if self.transform:
            if not self.transform["by_key"]:
                self.end_transform(keep=(xy - self.transform["start"]).length >= 2)
            return
        drag, self.drag = self.drag, None
        if drag is None:
            return
        if drag[0] == "poly":
            # A drag is one straight line; a click starts a chain of them
            if (xy - drag[1]).length > 12 * self.scale:
                if self.poly_next is not None:
                    self.poly.append(self.poly_next)
                self.finish_poly(view)
            return
        if drag[0] == "shape":
            if (xy - self.shape["start"]).length > 8 * self.scale:
                inv = self.get_object().matrix_world.inverted_safe()
                knots = [(*(inv @ p for p in k[:3]), k[3]) for k in self.shape_knots()]
                self.shape = None
                self.add_knots(knots, True)
            else:
                self.selected = []
            self.shape = None
            return
        if drag[0] != "draw":
            return
        stroke, self.stroke = self.stroke, []
        pixels = sum((b[1] - a[1]).length for a, b in zip(stroke, stroke[1:]))
        if len(stroke) < 3 or pixels < 12 * self.scale:
            self.selected = []
            return
        points = [p for p, _ in stroke]
        length = sum((b - a).length for a, b in zip(points, points[1:]))
        cyclic = pixels > 80 * self.scale and (stroke[0][1] - stroke[-1][1]).length < 16 * self.scale
        self.add_line(points, max(0.012 * length, 5 * self.scale * length / pixels), cyclic)

    def add_line(self, points, tolerance, cyclic, kind=0):
        ob = self.get_object()
        inv = ob.matrix_world.inverted_safe()
        knots = fit([inv @ p for p in points], tolerance / max(1e-12, ob.matrix_world.median_scale), cyclic)
        if knots is not None:
            self.add_knots(knots, cyclic, kind)

    def abort(self):
        """Esc: give up what is in progress. False when there is nothing."""
        if self.transform:
            self.end_transform(keep=False)
            return True
        if self.poly:
            self.poly, self.poly_next, self.drag = [], None, None
            return True
        if self.drag is None:
            return False
        if self.drag[0] == "shape":
            self.shape, self.drag = None, None
            return True
        moved = self.drag[0] != "draw" and self.drag[-1]
        self.drag, self.stroke = None, []
        if moved:
            restore(self.data, self.undo_stack.pop())
        return True

    # ---- edits
    def insert_point(self, spline, segment, t):
        state = snapshot(self.data)
        cyclic, kind, knots = state[spline]
        a, b = segments(self.data.splines[spline])[segment]
        p0, p1, p2, p3 = knots[a][0], knots[a][2], knots[b][1], knots[b][0]
        q0, q1, q2 = p0.lerp(p1, t), p1.lerp(p2, t), p2.lerp(p3, t)
        r0, r1 = q0.lerp(q1, t), q1.lerp(q2, t)
        knots[a] = (p0, knots[a][1], q0, knots[a][3])
        knots[b] = (p3, q2, knots[b][2], knots[b][3])
        knots.insert(a + 1, (r0.lerp(r1, t), r0, r1, True))
        restore(self.data, state)
        self.refresh()

    def remove_point(self, index):
        state = snapshot(self.data)
        if len(state[self.active][2]) <= 2:
            self.delete()
            return
        self.remember()
        del state[self.active][2][index]
        restore(self.data, state)
        self.refresh()

    def set_kind(self, kind):
        if self.active is None:
            return
        self.remember()
        for i in self.selected:
            self.data.splines[i].material_index = kind

    def delete(self):
        if self.active is None:
            return
        self.remember()
        for i in sorted(self.selected, reverse=True):
            self.data.splines.remove(self.data.splines[i])
        self.selected = []

    def select_all(self):
        everything = list(range(len(self.data.splines)))
        self.selected = [] if len(self.selected) == len(everything) else everything


editor = None  # the running Editor, or None
view_area = None  # pointer of the area it runs in


# ---------------------------------------------------------------- drawing
def toolbar(width, scale):
    """Buttons at the bottom of the view: [key, label, x, y, w, h, colour, pressed]."""
    data, chosen = editor.data, editor.selected
    kinds = {data.splines[i].material_index for i in chosen if i < len(data.splines)}
    rows = [[(tool, tr("tool_" + tool.lower()) + f"  {n}", None, editor.tool == tool)
             for n, tool in enumerate(("PEN", "LINE", "CIRCLE", "RECT"), 1)]
            + [("DONE", tr("finish") + "  Enter", None, False)]]
    if chosen:
        rows.append([("FLOW", tr("flow") + "  F", COLORS[0], kinds == {0}),
                     ("EDGE", tr("edge") + "  E", COLORS[1], kinds == {1}),
                     ("MOVE", tr("move") + "  G", None, False),
                     ("SCALE", tr("scale") + "  S", None, False),
                     ("ROTATE", tr("rotate") + "  R", None, False),
                     ("CORNER", tr("corner") + "  V", None, False),
                     ("DELETE", tr("delete") + "  X", None, False)])
    blf.size(0, 13 * scale)
    items, pad, h = [], 12 * scale, 30 * scale
    for level, entries in enumerate(rows):
        x, row = 0, []
        for key, label, colour, pressed in entries:
            w = blf.dimensions(0, label)[0] + 2 * pad
            row.append([key, label, x, 18 * scale + level * (h + 6 * scale), w, h, colour, pressed])
            x += w + 6 * scale
        for it in row:
            it[2] += (width - x) / 2
        items += row
    return items


def toolbar_hit(xy, width, scale):
    for key, _, x, y, w, h, _, _ in toolbar(width, scale):
        if x <= xy[0] <= x + w and y <= xy[1] <= y + h:
            return key
    return None


def _pos(points):
    # The built-in shaders take three components in every Blender version
    return {"pos": [(p[0], p[1], p[2] if len(p) > 2 else 0.0) for p in points]}


def _polyline(points, colour, width):
    if len(points) < 2:
        return
    shader = gpu.shader.from_builtin("POLYLINE_UNIFORM_COLOR")
    shader.bind()
    shader.uniform_float("viewportSize", gpu.state.viewport_get()[2:])
    shader.uniform_float("lineWidth", width)
    shader.uniform_float("color", colour)
    batch_for_shader(shader, "LINE_STRIP", _pos(points)).draw(shader)


def _fill(points, colour):
    shader = gpu.shader.from_builtin("UNIFORM_COLOR")
    shader.bind()
    shader.uniform_float("color", colour)
    tris = [(0, i, i + 1) for i in range(1, len(points) - 1)]
    batch_for_shader(shader, "TRIS", _pos(points), indices=tris).draw(shader)


def _dot(p, radius, colour):
    a = np.linspace(0, 2 * np.pi, 20, endpoint=False)
    _fill(np.c_[p[0] + radius * np.cos(a), p[1] + radius * np.sin(a)].tolist(), colour)


def _dashes(a, b, dash):
    d = b - a
    n = max(1, int(d.length / dash))
    return [(a + d * (i / n), a + d * ((i + 0.55) / n)) for i in range(n)]


def _draw_box(view, scale):
    x0, y0, x1, y1, middle = editor.box(view) or (0, 0, 0, 0, None)
    if middle is None:
        return
    grey, hover = (1, 1, 1, 0.35), editor.hover if editor.hover and editor.hover[0] == "box" else (None, None)
    c = [Vector(q) for q in ((x0, y0), (x1, y0), (x1, y1), (x0, y1))]
    for a, b in zip(c, c[1:] + c[:1]):
        for p, q in _dashes(a, b, 9 * scale):
            _polyline([p, q], grey, 1.2 * scale)

    def tone(name):
        return (1.0, 0.82, 0.2, 1) if hover[1] == name else (1, 1, 1, 0.95)
    for q in c:
        for e, colour in ((6.5, (0, 0, 0, 0.7)), (5, tone("SCALE"))):
            e *= scale
            _fill([(q.x - e, q.y - e), (q.x + e, q.y - e), (q.x + e, q.y + e), (q.x - e, q.y + e)], colour)
    top = Vector(((x0 + x1) / 2, y1))
    knob = top + Vector((0, 24 * scale))
    _polyline([top, knob], grey, 1.2 * scale)
    _dot(knob, 7 * scale, (0, 0, 0, 0.7))
    _dot(knob, 5.5 * scale, tone("ROTATE"))
    _dot(middle, 15 * scale, (0, 0, 0, 0.6))
    for d in (Vector((1, 0)), Vector((0, 1)), Vector((-1, 0)), Vector((0, -1))):
        side = Vector((-d.y, d.x))
        _polyline([middle, middle + d * 8 * scale], tone("MOVE"), 2 * scale)
        _fill([middle + d * 12 * scale, middle + d * 7 * scale + side * 4 * scale,
               middle + d * 7 * scale - side * 4 * scale], tone("MOVE"))


def draw_lines():
    """Every guide, hidden behind the model where it is on the far side."""
    context = bpy.context
    s = getattr(context.scene, "gquad", None)
    ob = find_object(s.guides) if s else None
    if ob is None or not s.show_guides or not ob.visible_get():
        return
    rv3d = context.region_data
    eye = rv3d.view_matrix.inverted()
    chosen = editor.selected if editor else []
    gpu.state.blend_set("ALPHA")
    gpu.state.depth_test_set("LESS_EQUAL")
    for i, sp in enumerate(ob.data.splines):
        if sp.type != "BEZIER" or (editor and i == editor.active):
            continue
        lifted = []
        for p in surface_line(ob, sp):
            # Towards the viewer, so that the surface does not swallow the line
            to_eye = eye.translation - p if rv3d.is_perspective else eye.col[2].to_3d() * rv3d.view_distance
            lifted.append(p + to_eye * 0.006)
        _polyline(lifted, COLORS[min(sp.material_index, 1)], 5.0 if i in chosen else 2.5)
    gpu.state.depth_test_set("NONE")
    gpu.state.blend_set("NONE")


def draw_overlay():
    """Points, handles, the stroke being drawn and the buttons."""
    context = bpy.context
    if editor is None or context.area is None or context.area.as_pointer() != view_area:
        return
    region, scale = context.region, editor.scale
    view = View(region, context.region_data)
    ob = editor.get_object()
    gpu.state.blend_set("ALPHA")
    if editor.stroke:
        _polyline([xy for _, xy in editor.stroke], (1.0, 0.82, 0.2, 1.0), 3.0 * scale)
    yellow = (1.0, 0.82, 0.2, 1.0)
    if editor.shape:
        knots = editor.shape_knots()
        pts = []
        for a, b in zip(knots, knots[1:] + knots[:1]):
            pts += [bezier(a[0], a[2], b[1], b[0], i / 16) for i in range(17)]
        _polyline([q for q in map(view.to_2d, pts) if q], yellow, 3.0 * scale)
    if editor.poly:
        corners = editor.poly + ([editor.poly_next] if editor.poly_next else [])
        flat = [q for q in map(view.to_2d, corners) if q]
        _polyline(flat, yellow, 3.0 * scale)
        for i, q in enumerate(flat):
            fixed = i < len(editor.poly)
            _dot(q, 5.5 * scale, (1, 1, 1, 1) if fixed else (0.3, 1.0, 0.5, 1) if editor.poly_snapped else yellow)
    active = editor.active
    busy = editor.transform is not None
    if active is not None and not busy and not editor.poly and not editor.shape and not editor.stroke:
        _draw_box(view, scale)
    if active is not None:
        sp = ob.data.splines[active]
        colour = COLORS[min(sp.material_index, 1)]
        flat = [view.to_2d(p) for p in surface_line(ob, sp)]
        flat = [p for p in flat if p is not None]
        _polyline(flat, (0, 0, 0, 0.55), 6.0 * scale)
        _polyline(flat, colour, 3.5 * scale)
        m = ob.matrix_world
        hover = editor.hover or (None,)
        for i, bp in enumerate(sp.bezier_points):
            centre = view.to_2d(m @ bp.co)
            if centre is None or busy:
                continue
            grow = 1.35 if hover[:2] == ("point", i) else 1.0
            for side, h in editor.handles(sp, i):
                tip = view.to_2d(m @ h)
                if tip is None:
                    continue
                big = 1.35 if hover == ("handle", i, side) else 1.0
                for a, b in _dashes(centre, tip, 10 * scale):
                    _polyline([a, b], (1, 1, 1, 0.75), 1.5 * scale)
                _dot(tip, 5.5 * big * scale, (0, 0, 0, 0.7))
                _dot(tip, 4.2 * big * scale, yellow)
            _dot(centre, 7.5 * grow * scale, (0, 0, 0, 0.7))
            _dot(centre, 6.0 * grow * scale, (1, 1, 1, 1))
            _dot(centre, 3.6 * grow * scale, colour)
    blf.size(0, 13 * scale)
    if busy and editor.transform["text"]:
        blf.color(0, *yellow)
        blf.position(0, editor.mouse[0] + 18 * scale, editor.mouse[1] + 12 * scale, 0)
        blf.draw(0, editor.transform["text"])
    buttons = toolbar(region.width, scale)
    for key, label, x, y, w, h, colour, pressed in buttons:
        back = (*(colour or (0.28, 0.45, 0.7))[:3], 0.95) if pressed else (0.12, 0.12, 0.12, 0.88)
        _fill([(x, y), (x + w, y), (x + w, y + h), (x, y + h)], back)
        if colour and not pressed:
            _fill([(x, y), (x + w, y), (x + w, y + 3 * scale), (x, y + 3 * scale)], colour)
        blf.color(0, 1, 1, 1, 1)
        blf.position(0, x + 12 * scale, y + 10 * scale, 0)
        blf.draw(0, label)
    text = tr("missed") if editor.missed else tr("poly_hint") if editor.poly \
        else tr("hint_" + editor.tool.lower()) if not editor.selected and not busy else ""
    if text:
        blf.color(0, 1.0, 0.85, 0.3, 1)
        blf.position(0, (region.width - blf.dimensions(0, text)[0]) / 2, 62 * scale, 0)
        blf.draw(0, text)
    gpu.state.blend_set("NONE")


_handlers = []


def add_handlers():
    if not _handlers and not bpy.app.background:
        space = bpy.types.SpaceView3D
        _handlers.append(space.draw_handler_add(draw_lines, (), "WINDOW", "POST_VIEW"))
        _handlers.append(space.draw_handler_add(draw_overlay, (), "WINDOW", "POST_PIXEL"))


def remove_handlers():
    while _handlers:
        bpy.types.SpaceView3D.draw_handler_remove(_handlers.pop(), "WINDOW")
