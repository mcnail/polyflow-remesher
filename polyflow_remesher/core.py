# SPDX-License-Identifier: GPL-3.0-or-later
"""Mesh exchange and engine process handling (no UI code)."""
import os
import re
import shutil
import subprocess
import tempfile
import threading
from collections import deque

import bmesh
import bpy
import numpy as np
from mathutils import Matrix, Vector

from . import guides as guide_curves
from .lang import tr

ENGINE = os.path.join(os.path.dirname(__file__), "bin", "polyflow_remesher_engine.exe")
PROGRESS = re.compile(r"^(\d+)% done")


class LinkError(Exception):
    """A problem the user can act on; the text is shown in the UI."""


# ---------------------------------------------------------------- export
def _loop_arrays(me):
    lv = np.empty(len(me.loops), np.int32)
    le = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("vertex_index", lv)
    me.loops.foreach_get("edge_index", le)
    ev = np.empty(len(me.edges) * 2, np.int32)
    me.edges.foreach_get("vertices", ev)
    return lv, le, ev.reshape(-1, 2)


def count_flipped_edges(me):
    """Edges whose two faces run in the same direction (inconsistent normals)."""
    lv, le, ev = _loop_arrays(me)
    count = np.bincount(le, minlength=len(ev))
    forward = np.bincount(le[lv == ev[le, 0]], minlength=len(ev))
    return int(((count == 2) & (forward != 1)).sum())


def mirror_axes(s):
    """Indices of the axes to mirror; empty when mirroring is off."""
    return [a for a in range(3) if s.mirror and s.mirror_axes[a]]


def edge_use(me):
    """How many faces meet at every edge."""
    le = np.empty(len(me.loops), np.int32)
    me.loops.foreach_get("edge_index", le)
    return np.bincount(le, minlength=len(me.edges))


def _labels(count, pairs):
    """Label of the connected group of every item, given linked pairs."""
    label = np.arange(count)
    while len(pairs):
        a, b = label[pairs[:, 0]], label[pairs[:, 1]]
        if (a == b).all():
            break
        np.minimum.at(label, np.maximum(a, b), np.minimum(a, b))
        while True:  # shorten the chains just made
            shorter = label[label]
            if (shorter == label).all():
                break
            label = shorter
    return label


def open_loops(me, axes=()):
    """Number of separate open borders, not counting the mirror planes."""
    _, le, ev = _loop_arrays(me)
    border = ev[np.bincount(le, minlength=len(ev)) == 1]
    if axes and len(border):
        co = np.empty(len(me.vertices) * 3, np.float32)
        me.vertices.foreach_get("co", co)
        co = np.abs(co.reshape(-1, 3))
        tol = 1e-5 * float(co.max())
        seam = np.zeros(len(border), bool)
        for a in axes:
            seam |= (co[border[:, 0], a] <= tol) & (co[border[:, 1], a] <= tol)
        border = border[~seam]
    if not len(border):
        return 0
    ids, pairs = np.unique(border, return_inverse=True)
    return len(np.unique(_labels(len(ids), pairs.reshape(-1, 2))))


def _drop_shells(me):
    """Remove specks and enclosed cavities left by the voxel rebuild."""
    _, _, ev = _loop_arrays(me)
    label = _labels(len(me.vertices), ev)
    me.calc_loop_triangles()
    tri = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    tri = tri.reshape(-1, 3)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3).astype(np.float64)
    co -= co.mean(0)
    a, b, c = co[tri[:, 0]], co[tri[:, 1]], co[tri[:, 2]]
    n = len(me.vertices)
    volume = np.bincount(label[tri[:, 0]], np.einsum("ij,ij->i", a, np.cross(b, c)), n)
    faces = np.bincount(label[tri[:, 0]], minlength=n)
    keep = (volume > 0) & (faces >= 100)
    if not keep.any():
        keep[faces.argmax()] = True
    drop = ~keep[label]
    if not drop.any():
        return
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bmesh.ops.delete(bm, geom=[bm.verts[i] for i in np.flatnonzero(drop)], context="VERTS")
    bm.to_mesh(me)
    bm.free()


def rebuild(me, obj, target_quads, with_groups):
    """Return a closed voxel copy of `me`, or None when that gave nothing.

    Voxels are about an eighth of a quad, so only detail the result could not
    show anyway is lost. Vertex groups are carried over from `obj`.
    """
    area = np.empty(len(me.polygons), np.float32)
    me.polygons.foreach_get("area", area)
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    size = float((co.max(0) - co.min(0)).max())
    if not np.isfinite(size) or size <= 0:
        return None
    voxel = max((float(area.sum()) / max(target_quads, 1)) ** 0.5 / 8, size / 600)
    tmp = bpy.data.objects.new("polyflow temp", me)
    scene = bpy.context.scene
    try:
        tmp.matrix_world = obj.matrix_world
        scene.collection.objects.link(tmp)
        mod = tmp.modifiers.new("Voxel", "REMESH")
        mod.mode, mod.voxel_size, mod.adaptivity = "VOXEL", voxel, 0.0
        if with_groups:
            for g in obj.vertex_groups:
                tmp.vertex_groups.new(name=g.name)
            mod = tmp.modifiers.new("Groups", "DATA_TRANSFER")
            mod.object, mod.use_vert_data = obj, True
            mod.data_types_verts = {"VGROUP_WEIGHTS"}
            mod.vert_mapping = "POLYINTERP_NEAREST"
            mod.layers_vgroup_select_src, mod.layers_vgroup_select_dst = "ALL", "NAME"
        deps = bpy.context.evaluated_depsgraph_get()
        new = bpy.data.meshes.new_from_object(
            tmp.evaluated_get(deps), preserve_all_data_layers=True, depsgraph=deps)
    finally:
        bpy.data.objects.remove(tmp)
    if not new.polygons:
        bpy.data.meshes.remove(new)
        return None
    _drop_shells(new)
    return new


def prepare_mesh(obj, depsgraph, fix_normals, axes, repair_quads=0, with_groups=False):
    """Return (temporary mesh in local space, number of flipped edges repaired, notes).

    Only the positive side of every mirrored axis is kept. `repair_quads` is the
    quad target used to size the voxel rebuild of a mesh the engine cannot
    follow; 0 leaves the mesh as it is. The notes are `shared` (edges with three
    or more faces), `repaired` and `open` (the mesh has too many open borders
    to rebuild).
    """
    me = bpy.data.meshes.new_from_object(
        obj.evaluated_get(depsgraph), preserve_all_data_layers=True, depsgraph=depsgraph)
    try:
        if not me.polygons:
            raise LinkError(tr("no_faces"))
        use = edge_use(me)
        notes = {"shared": int((use > 2).sum()), "repaired": False,
                 "open": int((use == 1).sum()) > 0.002 * len(use)}
        if notes["shared"] and repair_quads and not notes["open"]:
            new = rebuild(me, obj, repair_quads, with_groups)
            if new:
                bpy.data.meshes.remove(me)
                me, notes["repaired"] = new, True
        flipped = count_flipped_edges(me) if fix_normals else 0
        if flipped or axes:
            bm = bmesh.new()
            bm.from_mesh(me)
            if flipped:
                bmesh.ops.recalc_face_normals(bm, faces=bm.faces[:])
            tol = 1e-5 * max(abs(c) for v in bm.verts for c in v.co) if axes else 0
            for axis in axes:
                # Vertices almost on the plane would leave sliver faces behind.
                for v in bm.verts:
                    if abs(v.co[axis]) < tol:
                        v.co[axis] = 0.0
                bmesh.ops.bisect_plane(
                    bm, geom=bm.verts[:] + bm.edges[:] + bm.faces[:], dist=tol,
                    plane_co=(0, 0, 0), plane_no=[float(i == axis) for i in range(3)],
                    clear_inner=True)
                if not bm.faces:
                    bm.free()
                    raise LinkError(tr("no_side", side=" ".join("+" + "XYZ"[a] for a in axes)))
            bm.to_mesh(me)
            bm.free()
        return me, flipped, notes
    except Exception:
        bpy.data.meshes.remove(me)
        raise


def write_density(me, group_index, strength, path):
    """Painted weight 0 keeps the base density, 1 multiplies it by `strength`."""
    weights = np.zeros(len(me.vertices))
    for v in me.vertices:
        for g in v.groups:
            if g.group == group_index:
                weights[v.index] = g.weight
                break
    if not weights.any():
        return False
    np.savetxt(path, 1.0 + (strength - 1.0) * weights, fmt="%.4f")
    return True


def write_obj(me, matrix, path):
    """Write world-space geometry, centred and scaled to about -1..1.

    The engine saves 6 significant digits, so a model far from the origin would
    lose precision without this. Returns the matrix that undoes the change.
    """
    n = len(me.vertices)
    co = np.empty(n * 3, np.float32)
    me.vertices.foreach_get("co", co)
    m = np.array(matrix, dtype=np.float64)
    co = co.reshape(-1, 3).astype(np.float64) @ m[:3, :3].T + m[:3, 3]
    lo, hi = co.min(0), co.max(0)
    centre, half = (lo + hi) / 2, float((hi - lo).max()) / 2
    if not np.isfinite(half) or half <= 0:
        raise LinkError(tr("bad_size"))
    co = (co - centre) / half

    me.calc_loop_triangles()
    tri = np.empty(len(me.loop_triangles) * 3, np.int32)
    me.loop_triangles.foreach_get("vertices", tri)
    tri = tri.reshape(-1, 3) + 1
    if matrix.determinant() < 0:  # negative scale turns faces inside out
        tri = tri[:, ::-1]

    step = 100_000
    with open(path, "w", encoding="ascii", newline="\n") as f:
        for line, data in (("v %.8f %.8f %.8f\n", co), ("f %d %d %d\n", tri)):
            for i in range(0, len(data), step):
                part = data[i:i + step]
                f.write((line * len(part)) % tuple(part.ravel().tolist()))
    area = np.linalg.norm(np.cross(co[tri[:, 1] - 1] - co[tri[:, 0] - 1],
                                   co[tri[:, 2] - 1] - co[tri[:, 0] - 1]), axis=1).sum() / 2
    return Matrix.Translation(Vector(centre)) @ Matrix.Scale(half, 4), float(area)


# ---------------------------------------------------------------- import
def read_obj(path):
    verts, faces = [], []
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if line.startswith("v "):
                verts.append(tuple(map(float, line.split()[1:4])))
            elif line.startswith("f "):
                faces.append([int(t.split("/")[0]) - 1 for t in line.split()[1:]])
    return verts, faces


def build_object(path, name, restore, src_matrix, collection, axes, source=None):
    verts, faces = read_obj(path)
    if not faces:
        raise LinkError(tr("empty"))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    matrix = src_matrix.copy()
    if abs(matrix.determinant()) < 1e-12:
        matrix = Matrix.Identity(4)
    me.transform(matrix.inverted() @ restore)
    if matrix.determinant() < 0:
        me.flip_normals()
    me.validate()
    me.update()
    if source:
        project(me, source)
    if axes:
        snap_seam(me, axes, source)
    me.update()
    obj = bpy.data.objects.new(name, me)
    obj.matrix_world = matrix
    collection.objects.link(obj)
    if axes:
        mod = obj.modifiers.new("Mirror", "MIRROR")
        mod.use_axis = [a in axes for a in range(3)]
        mod.use_clip = True
        mod.merge_threshold = 1e-4 * max(obj.dimensions[:] or (1.0,))
    return obj


def project(me, source):
    """Put the result on the full-detail surface; the engine works on a
    simplified copy. Both meshes share the same local space."""
    length = np.zeros(len(me.vertices))
    count = np.zeros(len(me.vertices))
    for e in me.edges:
        a, b = e.vertices
        d = (me.vertices[a].co - me.vertices[b].co).length
        length[a] += d
        length[b] += d
        count[a] += 1
        count[b] += 1
    length /= np.maximum(count, 1)
    normals = [n.vector.copy() for n in me.vertex_normals]
    for v in me.vertices:
        ok, hit, normal, _ = source.closest_point_on_mesh(v.co, distance=0.3 * length[v.index])
        # A normal facing away means the other side of a thin part.
        if ok and abs(normal.dot(normals[v.index])) > 0.5:
            v.co = hit
    me.update()


def snap_seam(me, axes, source=None):
    """Put open-border vertices next to the mirror planes exactly on them.

    Where two planes meet, the border needs one vertex on both of them, or the
    mirrored copies leave a hole there.
    """
    lv, le, ev = _loop_arrays(me)
    count = np.bincount(le, minlength=len(ev))
    co = np.empty(len(me.vertices) * 3, np.float32)
    me.vertices.foreach_get("co", co)
    co = co.reshape(-1, 3)
    length = float(np.median(np.linalg.norm(co[ev[:, 0]] - co[ev[:, 1]], axis=1)))
    border = ev[count == 1].tolist()
    near = {}
    for a, b in border:
        near.setdefault(a, []).append(b)
        near.setdefault(b, []).append(a)

    def closest(v, choice=axes):
        return min(choice, key=lambda a: abs(co[v, a]))

    plane = {v: closest(v) for v in near if abs(co[v, closest(v)]) < 0.75 * length}
    # A notch of one or two vertices is a missing corner, not a real opening.
    for v in set(near) - set(plane):
        chain = {v} | {n for n in near[v] if n not in plane}
        ends = {n for c in chain for n in near[c]} - chain
        if len(chain) <= 2 and ends and all(n in plane for n in ends):
            choice = {plane[n] for n in ends}
            if all(abs(co[c, closest(c, choice)]) < 2 * length for c in chain):
                plane.update({c: closest(c, choice) for c in chain})

    # Close to where two planes meet, single vertices can pick the wrong one.
    for v in plane:
        sides = {plane.get(n) for n in near[v]}
        if len(sides) == 1 and None not in sides:
            other = sides.pop()
            if abs(co[v, other]) < 0.75 * length:
                plane[v] = other

    on = {v: {a} for v, a in plane.items()}
    split = []
    for a, b in border:
        if a not in plane or b not in plane or plane[a] == plane[b] \
                or on[a] & on[b]:
            continue
        both = {plane[a], plane[b]}
        dist, v = min((abs(co[a, plane[b]]), a), (abs(co[b, plane[a]]), b))
        if dist < 0.75 * length:
            on[v] |= both
        else:
            split.append((a, b, both))
    for v, sides in on.items():
        co[v, list(sides)] = 0.0
    me.vertices.foreach_set("co", co.ravel())
    # A face with all corners on one plane would double up with its mirror image.
    flat = [p.index for p in me.polygons
            if set.intersection(*(on.get(v, set()) for v in p.vertices))]
    if not split and not flat:
        return
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.verts.ensure_lookup_table()
    bm.faces.ensure_lookup_table()
    pairs = [(bm.verts[a], bm.verts[b], both) for a, b, both in split]
    drop = [bm.faces[i] for i in flat]
    for a, b, both in pairs:
        _, new = bmesh.utils.edge_split(bm.edges.get((a, b)), a, 0.5)
        for _ in range(8):  # walk along the line where the planes meet
            for axis in both:
                new.co[axis] = 0.0
            ok, hit = source.closest_point_on_mesh(new.co)[:2] if source else (False, None)
            if not ok or (hit - new.co).length > 2 * length:
                break
            new.co = hit
        for axis in both:
            new.co[axis] = 0.0
    bmesh.ops.delete(bm, geom=drop, context="FACES")
    bm.to_mesh(me)
    bm.free()


# ---------------------------------------------------------------- guides
def edge_chains(me):
    """Split a wire mesh into ordered polylines."""
    near = {}
    for e in me.edges:
        a, b = e.vertices
        near.setdefault(a, []).append(b)
        near.setdefault(b, []).append(a)
    left, chains = set(near), []
    # Open ends first, so that every open line is walked from its end.
    for start in sorted(near, key=lambda v: len(near[v])):
        if start not in left:
            continue
        chain, v = [start], start
        left.discard(start)
        while True:
            nxt = next((w for w in near[v] if w in left), None)
            if nxt is None:
                break
            left.discard(nxt)
            chain.append(nxt)
            v = nxt
        if len(chain) > 2 and start in near[v]:
            chain.append(start)
        chains.append([me.vertices[i].co.copy() for i in chain])
    return chains


def read_guides(objects):
    """World-space guide lines as (is_edge, [points])."""
    out = []
    for ob in objects:
        if not ob.visible_get():
            continue
        is_edge = ob.gquad_type == "EDGE"
        if ob.type == "GREASEPENCIL":
            for layer in ob.data.layers:
                # Strokes drawn on a later frame still count.
                frame = layer.current_frame() or next(iter(layer.frames), None)
                if layer.hide or frame is None:
                    continue
                name = layer.name.lower()
                kind = True if name.startswith("edge") else False if name.startswith("flow") else is_edge
                m = ob.matrix_world @ layer.matrix_local
                for st in frame.drawing.strokes:
                    pts = [m @ p.position for p in st.points]
                    if st.cyclic and len(pts) > 2:
                        pts.append(pts[0].copy())
                    out.append((kind, pts))
        elif ob.type == "CURVE" and ob.get(guide_curves.TAG):
            m = ob.matrix_world
            for sp in ob.data.splines:
                if sp.type == "BEZIER":
                    out.append((sp.material_index == 1, [m @ p for p in guide_curves.sample(sp)]))
        elif ob.type == "CURVE":
            # A plain copy without bevel or extrusion gives the centre line.
            data = ob.data.copy()
            data.bevel_depth = data.extrude = data.offset = 0.0
            data.bevel_mode, data.fill_mode = "ROUND", "FULL" if data.dimensions == "3D" else "NONE"
            tmp = bpy.data.objects.new("gquad_tmp", data)
            try:
                m = ob.matrix_world
                out += [(is_edge, [m @ p for p in c]) for c in edge_chains(tmp.to_mesh())]
                tmp.to_mesh_clear()
            finally:
                bpy.data.objects.remove(tmp)
                bpy.data.curves.remove(data)
    return [g for g in out if len(g[1]) > 1]


def resample(points, step):
    out = [points[0]]
    for a, b in zip(points, points[1:]):
        n = max(1, int((b - a).length / step))
        out += [a.lerp(b, i / n) for i in range(1, n + 1)]
    return out


def project_guides(guides, obj, depsgraph, restore, spacing, axes):
    """Snap guides to the surface and convert them to engine space.

    Parts far from the surface are dropped; with mirroring every part is folded
    onto the positive side and cut where it crosses a mirror plane.
    """
    ev = obj.evaluated_get(depsgraph)
    world, local = obj.matrix_world, obj.matrix_world.inverted()
    to_engine = restore.inverted()
    unit = restore.to_scale()[0]          # world length of one engine unit
    reach = 0.08 * unit
    scale = [c.length for c in world.to_3x3().col]
    lines = []
    for is_edge, pts in guides:
        run, side = [], None
        def flush():
            if len(run) > 1:
                lines.append((is_edge, smooth(run)))
            run.clear()
        for p in resample(pts, spacing * unit / 3):
            q = local @ p
            ok, hit, _, _ = ev.closest_point_on_mesh(q)
            if not ok or (world @ hit - p).length > reach:
                flush()
                continue
            if axes:
                now = [hit[a] < 0 for a in axes]
                if side is not None and now != side:
                    flush()
                side = now
                hit = Vector([abs(c) if a in axes else c for a, c in enumerate(hit)])
                # The centre line wins next to a plane, or the seam opens up.
                if any(hit[a] * scale[a] < spacing * unit for a in axes):
                    flush()
                    continue
            e = to_engine @ (world @ hit)
            if not run or (e - run[-1]).length > spacing * 0.05:
                run.append(e)
        flush()
    return lines


def smooth(pts):
    """Take hand jitter out of a line; end points stay."""
    closed = len(pts) > 3 and (pts[0] - pts[-1]).length < 1e-6
    for _ in range(3):
        mid = [(a + b * 2 + c) / 4 for a, b, c in zip(pts, pts[1:], pts[2:])]
        if closed:
            end = (pts[-2] + pts[0] * 2 + pts[1]) / 4
            pts = [end, *mid, end.copy()]
        else:
            pts = [pts[0], *mid, pts[-1]]
    return pts


def write_guides(lines, path):
    with open(path, "w", encoding="ascii", newline="\n") as f:
        for is_edge, pts in lines:
            f.write(f"stroke {int(is_edge)} {len(pts)}\n")
            f.writelines("%.8f %.8f %.8f\n" % tuple(p) for p in pts)


# ---------------------------------------------------------------- engine process
class Job:
    """Export the mesh and guides, then watch one engine run."""

    def __init__(self, context, obj, s, engine=ENGINE):
        if not obj.visible_get():
            raise LinkError(tr("hidden_source", name=obj.name))
        self.name, self.source, self.matrix = obj.name, obj.name, obj.matrix_world.copy()
        if abs(self.matrix.determinant()) < 1e-12:
            raise LinkError(tr("zero_scale"))
        self.collection = (obj.users_collection or (context.collection,))[0].name
        self.axes, self.result = mirror_axes(s), None
        self.cancelled, self.percent, self.status = False, 0, "p_start"
        self.log, self.proc = deque(maxlen=200), None
        self.folder = tempfile.mkdtemp(prefix="gquad_")
        try:
            deps = context.evaluated_depsgraph_get()
            group = obj.vertex_groups.get(s.density_group) if s.density_group else None
            me, self.flipped, self.notes = prepare_mesh(
                obj, deps, s.fix_normals, self.axes,
                s.target_quads if s.repair else 0, group is not None)
            self.holes = 0
            try:
                self.open = open_loops(me, self.axes)
                self.restore, area = write_obj(me, self.matrix, os.path.join(self.folder, "in.obj"))
                density = group is not None and write_density(
                    me, group.index, s.density_strength, os.path.join(self.folder, "density.txt"))
            finally:
                bpy.data.meshes.remove(me)
            target = max(20, s.target_quads / 2 ** len(self.axes))
            guides = []
            if s.guides:
                guides = read_guides(s.guides.all_objects)
                guides = project_guides(guides, obj, deps, self.restore,
                                        (area / target) ** 0.5, self.axes)
            self.guide_count = len(guides)
            cmd = [engine, "--input", "in.obj", "--output", "out.obj",
                   "--target-quads", str(round(target)),
                   "--adaptivity", f"{s.adaptivity:.3f}",
                   "--anisotropy", f"{s.anisotropy:.3f}",
                   "--sharp-edge", f"{s.crease_angle:.3f}"]
            if density:
                cmd += ["--density", "density.txt"]
            if guides:
                write_guides(guides, os.path.join(self.folder, "guides.txt"))
                cmd += ["--guides", "guides.txt"]
            flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            try:
                self.proc = subprocess.Popen(
                    cmd, cwd=self.folder, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.STDOUT, creationflags=flags)
            except OSError as ex:
                raise LinkError(tr("no_start", error=ex)) from ex
            self.thread = threading.Thread(target=self._read, daemon=True)
            self.thread.start()
        except Exception:
            self.close()
            raise

    def _read(self):
        for raw in self.proc.stdout:
            line = raw.decode("utf-8", "replace").strip()
            hit = PROGRESS.match(line)
            if hit:
                self.percent = max(self.percent, int(hit[1]))
                part = int(hit[1]) % 33  # the engine makes up to three passes
                self.status = "p_analyse" if part < 6 else "p_flow" if part < 17 else "p_place"
                continue
            if line:
                self.log.append(line)

    def step(self):
        """True once the result object exists."""
        if self.proc.poll() is None:
            return False
        self.thread.join(2)
        path = os.path.join(self.folder, "out.obj")
        if self.proc.returncode or not os.path.isfile(path):
            code = self.proc.returncode & 0xFFFFFFFF
            tail = " / ".join(list(self.log)[-2:])
            raise LinkError(tr("failed", code=f"{code:#x}", log=tail))
        coll = bpy.data.collections.get(self.collection) or bpy.context.scene.collection
        ob = bpy.data.objects.get(self.source)
        if ob:
            ob = ob.evaluated_get(bpy.context.evaluated_depsgraph_get())
        made = build_object(path, self.name + "_remesh", self.restore,
                            self.matrix, coll, self.axes, ob)
        self.holes = max(0, open_loops(made.data, self.axes) - self.open)
        self.result = made.name
        return True

    def close(self):
        if self.proc and self.proc.poll() is None:
            self.proc.kill()
            self.proc.wait(5)
        shutil.rmtree(self.folder, ignore_errors=True)
