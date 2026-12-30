# SPDX-License-Identifier: GPL-3.0-or-later
import os

import bpy
import numpy as np
from bpy.props import (BoolProperty, BoolVectorProperty, EnumProperty, FloatProperty, IntProperty,
                       PointerProperty, StringProperty)
from mathutils import Vector

from . import core, guides
from .lang import tr

_job = None       # the running core.Job
_message = ""     # last result or error, shown in the panel; "!" starts a warning line
_shared = (None, 0)  # mesh checked last, and its edges with three or more faces
GUIDE_TYPES = (
    ("FLOW", tr("flow"), tr("flow_tip")),
    ("EDGE", tr("edge"), tr("edge_tip")))

MODES = {"OBJECT", "PAINT_GREASE_PENCIL", "PAINT_WEIGHT", "EDIT_CURVE", "EDIT_MESH"}


def busy():
    return _job is not None or guides.editor is not None


def redraw(context):
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.type == "VIEW_3D":
                area.tag_redraw()


def guide_collection(context):
    s = context.scene.gquad
    if s.guides is None:
        s.guides = bpy.data.collections.new("Polyflow Guides")
    guides.update_names(s.guides)
    if s.guides not in context.scene.collection.children_recursive:
        context.scene.collection.children.link(s.guides)
    return s.guides


class GQUAD_Settings(bpy.types.PropertyGroup):
    source: PointerProperty(
        name=tr("source"), description=tr("source_tip"), type=bpy.types.Object,
        poll=lambda self, ob: ob.type == "MESH")
    guides: PointerProperty(
        name=tr("guides"), description=tr("guides_tip"), type=bpy.types.Collection)
    show_guides: BoolProperty(name=tr("show"), description=tr("show_tip"), default=True)
    target_quads: IntProperty(
        name=tr("quads"), description=tr("quads_tip"),
        default=5000, min=50, soft_max=100000, max=2000000)
    mirror: BoolProperty(name=tr("mirror"), description=tr("mirror_tip"), default=False)
    mirror_axes: BoolVectorProperty(
        name=tr("axes"), description=tr("axes_tip"), size=3, subtype="XYZ",
        default=(True, False, False))
    fix_normals: BoolProperty(name=tr("normals"), description=tr("normals_tip"), default=True)
    repair: BoolProperty(name=tr("repair"), description=tr("repair_tip"), default=True)
    crease_angle: FloatProperty(
        name=tr("angle"), description=tr("angle_tip"), default=90.0, min=30.0, max=180.0)
    adaptivity: FloatProperty(
        name=tr("adapt"), description=tr("adapt_tip"), default=0.5, min=0.0, max=1.0)
    anisotropy: FloatProperty(
        name=tr("stretch"), description=tr("stretch_tip"), default=0.0, min=0.0, max=1.0)
    density_group: StringProperty(name=tr("density"), description=tr("density_tip"))
    density_strength: FloatProperty(
        name=tr("strength"), description=tr("strength_tip"), default=4.0, min=1.0, max=20.0)



def shared_edges(ob):
    """Edges of the target with three or more faces; checked again when the mesh changes."""
    global _shared
    me = ob.data
    key = (me.as_pointer(), len(me.vertices), len(me.edges), len(me.polygons))
    if _shared[0] != key:
        _shared = (key, int((core.edge_use(me) > 2).sum()))
    return _shared[1]


def pick_source(operator, context):
    """The target mesh, taken from the selection when none is set."""
    s = context.scene.gquad
    if s.source is None and context.active_object and context.active_object.type == "MESH":
        s.source = context.active_object
    if s.source is None:
        operator.report({"ERROR"}, tr("need_source"))
    elif not s.source.visible_get():
        operator.report({"ERROR"}, tr("hidden_source", name=s.source.name))
    else:
        return s.source
    return None


def stop_editor(context):
    """End the drawing tool; its modal operator leaves at the next event."""
    if guides.editor is None:
        return
    area_pointer = guides.view_area
    guides.editor, guides.view_area = None, None
    for win in context.window_manager.windows:
        for area in win.screen.areas:
            if area.as_pointer() == area_pointer:
                area.header_text_set(None)
                win.cursor_modal_restore()
    redraw(context)


class GQUAD_OT_edit_guides(bpy.types.Operator):
    bl_idname = "gquad.edit_guides"
    bl_label = tr("edit")
    bl_description = tr("edit_tip")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _job is None and guides.editor is None and context.mode in MODES \
            and context.area is not None and context.area.type == "VIEW_3D"

    def invoke(self, context, event):
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        source = pick_source(self, context)
        if source is None:
            return {"CANCELLED"}
        curve = guides.ensure_object(guide_collection(context))
        curve.hide_viewport = False
        curve.hide_set(False)
        context.scene.gquad.show_guides = True
        self.source_name, self.curve_name = source.name, curve.name
        self.evaluated = None

        def get_source():
            if self.evaluated is None:
                self.evaluated = bpy.data.objects[self.source_name].evaluated_get(
                    bpy.context.evaluated_depsgraph_get())
            return self.evaluated

        self.area = context.area
        guides.view_area = self.area.as_pointer()
        guides._lines.clear()
        guides.editor = guides.Editor(
            lambda: bpy.data.objects[self.curve_name], get_source,
            context.preferences.system.ui_scale)
        guides.editor.refresh()
        context.window.cursor_modal_set("PAINT_CROSS")
        self.area.header_text_set(tr("edit_help"))
        context.window_manager.modal_handler_add(self)
        redraw(context)
        return {"RUNNING_MODAL"}

    def finish(self, context):
        stop_editor(context)
        return {"FINISHED", "PASS_THROUGH"}

    def cancel(self, context):  # file load or window close
        guides.editor, guides.view_area = None, None

    def modal(self, context, event):
        editor = guides.editor
        if editor is None or context.mode != "OBJECT" or self.area not in context.window.screen.areas[:] \
                or self.area.type != "VIEW_3D" \
                or self.curve_name not in bpy.data.objects or self.source_name not in bpy.data.objects:
            return self.finish(context)
        if event.type.startswith("TIMER"):
            return {"PASS_THROUGH"}
        self.evaluated = None
        region = next(rg for rg in self.area.regions if rg.type == "WINDOW")

        def inside(rg):
            return rg.x <= event.mouse_x < rg.x + rg.width and rg.y <= event.mouse_y < rg.y + rg.height

        over_view = inside(region) and not any(
            inside(rg) for rg in self.area.regions if rg.type != "WINDOW" and rg.width > 1 and rg.height > 1)
        if not over_view and editor.drag is None:
            return {"PASS_THROUGH"}

        xy = Vector((event.mouse_x - region.x, event.mouse_y - region.y))
        view = guides.View(region, self.area.spaces.active.region_3d)
        kind, pressed = event.type, event.value in {"PRESS", "DOUBLE_CLICK"}
        result = {"RUNNING_MODAL"}
        if kind == "LEFTMOUSE":
            if pressed:
                emulate = context.preferences.inputs.use_mouse_emulate_3_button
                if event.alt and emulate:
                    return {"PASS_THROUGH"}
                running = editor.transform or editor.poly
                button = None if running else guides.toolbar_hit(xy, region.width, editor.scale)
                if button == "DONE":
                    return self.finish(context)
                if button:
                    self.command(editor, button, view, xy)
                elif event.value == "DOUBLE_CLICK" and editor.poly:
                    editor.finish_poly(view)
                else:
                    editor.press(view, xy, event.shift, event.ctrl)
            elif event.value == "RELEASE":
                editor.release(view, xy)
        elif kind in {"MOUSEMOVE", "INBETWEEN_MOUSEMOVE"}:
            before = editor.hover
            editor.move(view, xy, event.alt, event.shift, event.ctrl)
            if editor.drag is None and not editor.poly:
                if editor.hover != before:
                    self.area.tag_redraw()
                return {"PASS_THROUGH"}
        elif editor.transform or editor.poly or editor.drag is not None:
            navigate = kind == "MIDDLEMOUSE" or kind.startswith(("WHEEL", "TRACKPAD", "NDOF"))
            if editor.poly and editor.drag is None and navigate:
                return {"PASS_THROUGH"}
            if pressed and kind == "ESC" or kind == "RIGHTMOUSE" and pressed and not editor.poly:
                editor.abort()
            elif pressed and editor.poly and kind in {"RET", "NUMPAD_ENTER", "RIGHTMOUSE"}:
                editor.finish_poly(view)
            elif pressed and editor.poly and (kind == "BACK_SPACE" or kind == "Z" and event.ctrl):
                editor.poly.pop()
            elif pressed and editor.transform and kind in {"RET", "NUMPAD_ENTER"}:
                editor.end_transform()
        elif kind in {"MIDDLEMOUSE", "HOME", "F3"} or kind.startswith(("WHEEL", "TRACKPAD", "NDOF", "NUMPAD_")) \
                and kind != "NUMPAD_ENTER":
            return {"PASS_THROUGH"}
        elif pressed:
            if kind in {"RET", "NUMPAD_ENTER", "ESC"}:
                return self.finish(context)
            if kind == "Z" and (event.ctrl or event.oskey):
                (editor.redo if event.shift else editor.undo)()
            elif kind == "A":
                editor.select_all()
            elif kind == "D" and event.shift:
                editor.duplicate(view, xy)
            elif kind == "V":
                hover = editor.hover or (None,)
                editor.toggle_corners(hover[1] if hover[0] == "point" else None)
            elif kind in self.KEYS and not event.ctrl:
                self.command(editor, self.KEYS[kind], view, xy)
        self.area.tag_redraw()
        return result

    KEYS = {"F": "FLOW", "E": "EDGE", "X": "DELETE", "DEL": "DELETE",
            "G": "MOVE", "S": "SCALE", "R": "ROTATE",
            "ONE": "PEN", "TWO": "LINE", "THREE": "CIRCLE", "FOUR": "RECT"}

    @staticmethod
    def command(editor, name, view, xy):
        if name == "DELETE":
            editor.delete()
        elif name in {"FLOW", "EDGE"}:
            editor.set_kind(1 if name == "EDGE" else 0)
        elif name in {"MOVE", "SCALE", "ROTATE"}:
            editor.begin_transform(view, name, xy, True)
        elif name == "CORNER":
            editor.toggle_corners()
        else:
            editor.tool = name


class GQUAD_OT_new_guides(bpy.types.Operator):
    bl_idname = "gquad.new_guides"
    bl_label = tr("new_guides")
    bl_description = tr("new_guides_tip")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _job is None and guides.editor is None

    def execute(self, context):
        s = context.scene.gquad
        s.guides = None
        guides.ensure_object(guide_collection(context))
        s.show_guides = True
        redraw(context)
        return {"FINISHED"}


class GQUAD_OT_paint_density(bpy.types.Operator):
    bl_idname = "gquad.paint_density"
    bl_label = tr("paint")
    bl_description = tr("paint_tip")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _job is None and context.mode in MODES

    def execute(self, context):
        s = context.scene.gquad
        ob = pick_source(self, context)
        if ob is None:
            return {"CANCELLED"}
        stop_editor(context)  # or it would keep the left mouse button
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        group = ob.vertex_groups.get(s.density_group) or ob.vertex_groups.get("Polyflow Density") \
            or ob.vertex_groups.get("Quad Density") or ob.vertex_groups.new(name="Polyflow Density")
        s.density_group = group.name
        ob.vertex_groups.active_index = group.index
        for o in context.selected_objects:
            o.select_set(False)
        ob.hide_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        bpy.ops.object.mode_set(mode="WEIGHT_PAINT")
        paint = context.tool_settings.weight_paint
        unified = getattr(paint, "unified_paint_settings", None) \
            or getattr(context.tool_settings, "unified_paint_settings", None)
        if unified and unified.weight < 0.05:  # would paint nothing
            unified.weight = 1.0
        return {"FINISHED"}


def importable(context):
    """Selected curves and strokes, plus strokes that already serve as guides."""
    s = context.scene.gquad
    found = [o for o in context.selected_objects
             if o.type in {"CURVE", "GREASEPENCIL"} and not o.get(guides.TAG)]
    if s.guides:
        found += [o for o in s.guides.all_objects
                  if o.type == "GREASEPENCIL" and o.visible_get() and o not in found]
    return found


class GQUAD_OT_import_guides(bpy.types.Operator):
    bl_idname = "gquad.import_guides"
    bl_label = tr("import")
    bl_description = tr("import_tip")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return _job is None and guides.editor is None and context.mode in MODES and bool(importable(context))

    def execute(self, context):
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        objects = importable(context)
        coll = guide_collection(context)
        data = guides.ensure_object(coll).data
        count = 0
        for ob in objects:
            for is_edge, points in core.read_guides([ob]):
                length = sum((b - a).length for a, b in zip(points, points[1:]))
                cyclic = len(points) > 8 and (points[0] - points[-1]).length < 0.03 * length
                knots = guides.fit(points, 0.015 * length, cyclic)
                if knots:
                    guides.add_spline(data, knots, cyclic, int(is_edge))
                    count += 1
            ob.hide_set(True)  # kept, but no longer counted twice
        self.report({"INFO"}, tr("imported", count=count))
        redraw(context)
        return {"FINISHED"}


class GQUAD_OT_show_shared(bpy.types.Operator):
    bl_idname = "gquad.show_shared"
    bl_label = tr("show_shared")
    bl_description = tr("show_shared_tip")
    bl_options = {"REGISTER", "UNDO"}

    @classmethod
    def poll(cls, context):
        return not busy() and context.mode in MODES

    def execute(self, context):
        ob = pick_source(self, context)
        if ob is None:
            return {"CANCELLED"}
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        me = ob.data
        shared = core.edge_use(me) > 2
        if not shared.any():
            self.report({"INFO"}, tr("shared_none"))
            return {"CANCELLED"}
        ev = np.empty(len(me.edges) * 2, np.int32)
        me.edges.foreach_get("vertices", ev)
        verts = np.zeros(len(me.vertices), bool)
        verts[ev.reshape(-1, 2)[shared].ravel()] = True
        me.polygons.foreach_set("select", np.zeros(len(me.polygons), bool))
        me.edges.foreach_set("select", shared)
        me.vertices.foreach_set("select", verts)
        for o in context.selected_objects:
            o.select_set(False)
        ob.select_set(True)
        context.view_layer.objects.active = ob
        context.tool_settings.mesh_select_mode = (False, True, False)
        bpy.ops.object.mode_set(mode="EDIT")
        self.report({"INFO"}, tr("shared", count=int(shared.sum())))
        return {"FINISHED"}


class GQUAD_OT_remesh(bpy.types.Operator):
    bl_idname = "gquad.remesh"
    bl_label = tr("run")
    bl_description = tr("run_tip")
    bl_options = {"REGISTER", "UNDO"}
    _timer = None

    @classmethod
    def poll(cls, context):
        return _job is None and context.mode in MODES

    def invoke(self, context, event):
        return self.execute(context)

    def execute(self, context):
        global _job, _message
        _message = ""
        s = context.scene.gquad
        if context.mode != "OBJECT":
            bpy.ops.object.mode_set(mode="OBJECT")
        ob = s.source or context.active_object
        if ob is None or ob.type != "MESH":
            self.report({"ERROR"}, tr("need_source"))
            return {"CANCELLED"}
        context.window.cursor_set("WAIT")
        try:
            _job = core.Job(context, ob, s)
        except core.LinkError as ex:
            return self._fail(context, str(ex))
        finally:
            context.window.cursor_set("DEFAULT")
        wm = context.window_manager
        self._timer = wm.event_timer_add(0.1, window=context.window)
        wm.modal_handler_add(self)
        return {"RUNNING_MODAL"}

    def modal(self, context, event):
        if event.type == "ESC" or _job is None or _job.cancelled:
            self._finish(context, tr("cancelled"))
            return {"CANCELLED"}
        if event.type != "TIMER":
            return {"PASS_THROUGH"}
        redraw(context)
        try:
            if not _job.step():
                return {"PASS_THROUGH"}
        except core.LinkError as ex:
            return self._fail(context, str(ex))
        except Exception as ex:
            self._fail(context, tr("unexpected", error=ex))
            raise
        made = bpy.data.objects[_job.result]
        text = tr("done", faces=len(made.data.polygons), guides=_job.guide_count)
        if _job.flipped:
            text += tr("fixed")
        lines = [text]
        if _job.notes["repaired"]:
            lines.append(tr("repaired"))
        elif _job.notes["shared"] and _job.notes["open"] and context.scene.gquad.repair:
            lines.append("!" + tr("not_repaired"))
        if _job.holes:
            lines.append("!" + tr("holes", count=_job.holes))
            if _job.notes["shared"] and not context.scene.gquad.repair:
                lines.append("!" + tr("holes_hint"))
        for o in context.selected_objects:
            o.select_set(False)
        made.select_set(True)
        context.view_layer.objects.active = made
        self._finish(context, "\n".join(lines))
        self.report({"WARNING" if _holes(lines) else "INFO"}, " / ".join(l.lstrip("!") for l in lines))
        return {"FINISHED"}

    def cancel(self, context):  # file load or window close while running
        self._finish(context, "")

    def _fail(self, context, text):
        self._finish(context, text)
        self.report({"ERROR"}, text)
        return {"CANCELLED"}

    def _finish(self, context, text):
        global _job, _message
        if _job:
            _job.close()
        _job, _message = None, text
        if self._timer:
            context.window_manager.event_timer_remove(self._timer)
            self._timer = None
        redraw(context)


def _holes(lines):
    return any(l.startswith("!") for l in lines)


class GQUAD_OT_cancel(bpy.types.Operator):
    bl_idname = "gquad.cancel"
    bl_label = tr("cancel")
    bl_description = tr("cancel_tip")

    def execute(self, context):
        if _job:
            _job.cancelled = True
        return {"FINISHED"}


class GQUAD_PT_panel(bpy.types.Panel):
    bl_label = "polyflow-remesher"
    bl_space_type = "VIEW_3D"
    bl_region_type = "UI"
    bl_category = "polyflow-remesher"

    def draw(self, context):
        layout, s = self.layout, context.scene.gquad
        if not os.path.isfile(core.ENGINE):
            layout.label(text=tr("no_engine"), icon="ERROR")
            return
        if _job:
            layout.progress(factor=_job.percent / 100, text=tr(_job.status))
            layout.operator("gquad.cancel", icon="X")
            return
        layout.prop(s, "source")
        count = shared_edges(s.source) if s.source and context.mode == "OBJECT" else 0
        if count:
            col = layout.column(align=True)
            col.label(text=tr("shared", count=count), icon="ERROR")
            col.label(text=tr("will_repair" if s.repair else "holes_likely"), icon="BLANK1")
            row = col.row(align=True)
            row.prop(s, "repair", toggle=True)
            row.operator("gquad.show_shared", icon="RESTRICT_SELECT_OFF")

        box = layout.box()
        box.label(text=tr("guide_box"), icon="GREASEPENCIL")
        row = box.row(align=True)
        row.prop(s, "guides", text="")
        row.operator("gquad.new_guides", text="" if s.guides else tr("new"), icon="ADD")
        row = box.row()
        row.scale_y = 1.4
        row.operator("gquad.edit_guides", icon="CURVE_BEZCURVE", depress=guides.editor is not None)
        curve = guides.find_object(s.guides)
        if curve:
            kinds = [sp.material_index for sp in curve.data.splines]
            row = box.row()
            row.label(text=tr("count", flow=kinds.count(0), edge=len(kinds) - kinds.count(0)))
            row.prop(s, "show_guides", text="", icon="HIDE_OFF" if s.show_guides else "HIDE_ON")
        if guides.editor is None and importable(context):
            box.operator("gquad.import_guides", icon="IMPORT")

        box = layout.box()
        box.label(text=tr("density"), icon="MOD_VERTEX_WEIGHT")
        if s.source:
            box.prop_search(s, "density_group", s.source, "vertex_groups", text="")
        box.operator("gquad.paint_density", icon="BRUSH_DATA")
        if s.density_group:
            box.prop(s, "density_strength")

        col = layout.column()
        col.use_property_split = True
        col.use_property_decorate = False
        for p in ("target_quads", "adaptivity", "anisotropy", "mirror"):
            col.prop(s, p)
        if s.mirror:
            row = col.row(align=True, heading=tr("axes"))
            for i, axis in enumerate("XYZ"):
                row.prop(s, "mirror_axes", index=i, text=axis, toggle=True)
        for p in ("crease_angle", "fix_normals"):
            col.prop(s, p)
        row = layout.row()
        row.scale_y = 1.5
        row.operator("gquad.remesh", icon="MOD_REMESH")
        for line in _message.split("\n") if _message else ():
            warn = line.startswith("!")
            layout.label(text=line[warn:], icon="ERROR" if warn else "NONE")


classes = (GQUAD_Settings, GQUAD_OT_edit_guides, GQUAD_OT_new_guides, GQUAD_OT_paint_density, GQUAD_OT_import_guides,
           GQUAD_OT_show_shared, GQUAD_OT_remesh,
           GQUAD_OT_cancel, GQUAD_PT_panel)


def register():
    for c in classes:
        bpy.utils.register_class(c)
    bpy.types.Scene.gquad = PointerProperty(type=GQUAD_Settings)
    bpy.types.Object.gquad_type = EnumProperty(name=tr("guide_type"), items=GUIDE_TYPES)
    guides.add_handlers()


def unregister():
    global _job
    if _job:
        _job.close()
        _job = None
    guides.editor = None
    guides.remove_handlers()
    del bpy.types.Object.gquad_type
    del bpy.types.Scene.gquad
    for c in reversed(classes):
        bpy.utils.unregister_class(c)
