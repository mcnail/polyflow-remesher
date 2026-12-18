# SPDX-License-Identifier: GPL-3.0-or-later
import importlib

import bpy
from bpy.props import EnumProperty

from . import lang, ui


def reload_ui():
    """Labels and tooltips are fixed at registration, so register them again."""
    if ui.busy():
        return 0.5  # try again once the running remesh is over
    ui.unregister()
    importlib.reload(ui)
    ui.register()
    for win in bpy.context.window_manager.windows:
        for area in win.screen.areas:
            area.tag_redraw()
    return None


def language_changed(self, context):
    # Classes cannot be replaced while Blender is still inside this callback.
    if not bpy.app.timers.is_registered(reload_ui):
        bpy.app.timers.register(reload_ui, first_interval=0.0)


class GQUAD_Preferences(bpy.types.AddonPreferences):
    bl_idname = __package__
    language: EnumProperty(
        name="Language / 언어",
        description="Language of this add-on / 이 애드온의 언어",
        items=(("AUTO", "Auto / 자동", "Same as Blender / 블렌더 설정을 따름"),
               ("EN", "English", "English"),
               ("KO", "한국어", "한국어")),
        default="AUTO", update=language_changed)

    def draw(self, context):
        self.layout.row().prop(self, "language", expand=True)


def register():
    bpy.utils.register_class(GQUAD_Preferences)
    # The preferences exist only now, so read the language again.
    importlib.reload(ui)
    ui.register()


def unregister():
    if bpy.app.timers.is_registered(reload_ui):
        bpy.app.timers.unregister(reload_ui)
    ui.unregister()
    bpy.utils.unregister_class(GQUAD_Preferences)
