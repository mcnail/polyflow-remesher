# SPDX-License-Identifier: GPL-3.0-or-later
"""Interface text. Each entry is (English, Korean)."""
import bpy

TEXT = {
    # guide types
    "flow": ("Flow", "흐름"),
    "flow_tip": ("Quads only follow the direction of the line", "쿼드의 방향만 선을 따라갑니다"),
    "edge": ("Edge", "엣지"),
    "edge_tip": ("Also places an edge loop on the line", "선 위치에 엣지 루프를 놓습니다"),
    "guide_type": ("Guide Type", "가이드 종류"),
    # settings
    "source": ("Target Mesh", "대상 메시"),
    "source_tip": ("Mesh to remesh. The original is not changed",
                   "리메시할 메시입니다. 원본은 바뀌지 않습니다"),
    "guides": ("Guide Collection", "가이드 컬렉션"),
    "guides_tip": ("Visible curves and Grease Pencil objects in this collection are used as guides",
                   "이 컬렉션에서 보이는 커브와 그리스펜을 가이드로 씁니다"),
    "quads": ("Target Quads", "목표 쿼드 수"),
    "quads_tip": ("Approximate goal. With mirroring this counts all sides",
                  "대략적인 목표치입니다. 대칭을 켜면 모든 쪽을 합친 수입니다"),
    "mirror": ("Mirror", "대칭"),
    "mirror_tip": ("Remesh only the positive side of the chosen axes and add a Mirror modifier. "
                   "Guides can be drawn on any side",
                   "고른 축의 + 쪽만 리메시하고 Mirror 모디파이어를 붙입니다. "
                   "가이드는 어느 쪽에 그려도 됩니다"),
    "axes": ("Mirror Axes", "대칭 축"),
    "axes_tip": ("Local axes of the target mesh, measured from its origin. "
                 "Several can be on; with none the whole mesh is remeshed",
                 "대상 메시의 로컬 축이며 원점이 기준입니다. "
                 "여러 개를 함께 켤 수 있고, 모두 끄면 전체를 리메시합니다"),
    "normals": ("Fix Flipped Faces", "뒤집힌 면 자동 수정"),
    "normals_tip": ("Repairs only the copy sent to the engine. The original is not changed",
                    "엔진에 보내는 사본에서만 고칩니다. 원본은 바뀌지 않습니다"),
    "repair": ("Repair Input", "입력 메시 정리"),
    "repair_tip": ("Rebuilds the copy sent to the engine as one closed surface when edges are shared by "
                   "three or more faces. Inner faces and detail much smaller than a quad are lost. "
                   "The original is not changed",
                   "면 3장 이상이 붙은 엣지가 있으면 엔진에 보내는 사본을 닫힌 표면 하나로 다시 만듭니다. "
                   "안쪽 면과 쿼드보다 훨씬 작은 디테일은 사라집니다. 원본은 바뀌지 않습니다"),
    "angle": ("Keep Sharp Above", "모서리 유지 각도"),
    "angle_tip": ("Corners sharper than this angle (degrees) keep an edge. Lower it for hard-surface models",
                  "이 각도(도)보다 꺾인 곳에 엣지를 놓습니다. 하드서피스 모델이면 낮추세요"),
    "adapt": ("Adaptivity", "굴곡 적응"),
    "adapt_tip": ("Puts more quads where the surface curves. 0 keeps the size even",
                  "굴곡진 곳에 쿼드를 더 배분합니다. 0이면 크기가 균일합니다"),
    "stretch": ("Stretch", "길쭉한 쿼드"),
    "stretch_tip": ("Allows long quads along tubes and folds. 0 keeps them square",
                    "관이나 주름을 따라 길쭉한 쿼드를 허용합니다. 0이면 정사각형에 가깝습니다"),
    "density": ("Density", "밀도"),
    "density_tip": ("Vertex group that marks where quads should be denser",
                    "쿼드를 더 촘촘하게 할 곳을 표시한 버텍스 그룹입니다"),
    "strength": ("Painted Density ×", "칠한 곳의 밀도 배수"),
    "strength_tip": ("How many times more quads per area a fully painted (red) spot gets. "
                     "The total stays near the target",
                     "완전히 칠한(빨간) 곳에 면적당 쿼드를 몇 배로 넣을지 정합니다. 전체 수는 목표치 근처로 유지됩니다"),
    "paint": ("Paint Density", "밀도 칠하기"),
    "paint_tip": ("Enter Weight Paint to mark where quads should be denser",
                  "웨이트 페인트로 들어가 쿼드를 촘촘하게 할 곳을 칠합니다"),
    # operators and panel
    "new": ("New", "새로 만들기"),
    "new_guides": ("New Guide Collection", "새 가이드 컬렉션"),
    "new_guides_tip": ("Make an empty guide collection and use it. The current guides stay in their own collection",
                       "빈 가이드 컬렉션을 만들어 연결합니다. 지금 쓰던 가이드는 원래 컬렉션에 그대로 남습니다"),
    "edit": ("Draw / Edit Guides", "가이드 그리기 · 편집"),
    "edit_tip": ("Draw lines on the mesh. Each one becomes a Bezier curve whose points you can drag; "
                 "choose flow or edge afterwards",
                 "메시 위에 선을 그리면 베지어 커브가 됩니다. 점을 끌어 고치고, 흐름·엣지는 그린 뒤에 정합니다"),
    "edit_help": ("Pull a line: bend  |  Ctrl+Click: add or remove a point  |  Alt+Handle: break  |  "
                  "Shift+Click: select more  |  A: all  |  Shift+D: copy  |  Ctrl+Z: undo",
                  "선 끌기: 휘기  |  Ctrl+클릭: 점 추가·삭제  |  Alt+핸들: 꺾기  |  "
                  "Shift+클릭: 여러 개 선택  |  A: 전체  |  Shift+D: 복제  |  Ctrl+Z: 되돌리기"),
    "tool_pen": ("Pen", "펜"),
    "tool_line": ("Line", "직선"),
    "tool_circle": ("Circle", "원"),
    "tool_rect": ("Rectangle", "사각형"),
    "move": ("Move", "이동"),
    "scale": ("Scale", "크기"),
    "rotate": ("Rotate", "회전"),
    "corner": ("Corner", "각지게"),
    "hint_pen": ("Drag on the mesh to draw", "메시 위를 드래그해 그리세요"),
    "hint_line": ("Drag: one line. Click: start a chain of lines that snaps to 45 and 90 degrees",
                  "드래그: 직선 하나 · 클릭: 45도·90도에 맞춰지는 꺾은선 시작"),
    "hint_circle": ("Drag from the centre outwards", "중심에서 바깥으로 드래그하세요"),
    "hint_rect": ("Drag from corner to corner (Shift: square)", "모서리에서 대각선으로 드래그하세요 (Shift: 정사각형)"),
    "poly_hint": ("Click: next corner  |  Shift: force 45 degree steps  |  Click the first point: close  |  "
                  "Right click: finish  |  Backspace: step back",
                  "클릭: 다음 꼭짓점  |  Shift: 45도 고정  |  첫 점 클릭: 닫기  |  우클릭: 끝내기  |  Backspace: 한 점 취소"),
    "delete": ("Delete", "삭제"),
    "finish": ("Finish", "완료"),
    "missed": ("Draw on the target mesh", "대상 메시 위에 그려 주세요"),
    "show": ("Show Guides", "가이드 표시"),
    "show_tip": ("Show the guides in the viewport. Hidden guides still count",
                 "뷰포트에 가이드를 표시합니다. 꺼도 리메시에는 쓰입니다"),
    "count": ("Flow {flow} · Edge {edge}", "흐름 {flow} · 엣지 {edge}"),
    "import": ("Convert Strokes and Curves", "그리스펜·커브를 가이드로 변환"),
    "import_tip": ("Turn selected curves and existing Grease Pencil guides into editable guides. "
                   "The originals are kept and hidden",
                   "선택한 커브와 이미 그린 그리스펜 가이드를 편집 가능한 가이드로 바꿉니다. 원본은 숨긴 채 남겨 둡니다"),
    "imported": ("Converted {count} guides", "가이드 {count}개를 변환했습니다"),
    "hidden_source": ("\"{name}\" is hidden. Show it first.", "\"{name}\"이(가) 숨겨져 있습니다. 먼저 보이게 해 주세요."),
    "shared": ("{count:,} edges shared by 3+ faces", "면 3장 이상이 붙은 엣지 {count:,}개"),
    "will_repair": ("A repaired copy will be remeshed", "정리한 사본으로 리메시합니다"),
    "holes_likely": ("The result is likely to have holes", "결과에 구멍이 생길 수 있습니다"),
    "show_shared": ("Select Them", "선택해서 보기"),
    "show_shared_tip": ("Enter Edit Mode with the edges shared by three or more faces selected",
                        "면 3장 이상이 붙은 엣지를 선택한 채 편집 모드로 들어갑니다"),
    "shared_none": ("No edges shared by three or more faces.", "면 3장 이상이 붙은 엣지가 없습니다."),
    "run": ("Remesh", "리메시 실행"),
    "run_tip": ("Remesh to quads along the guides and create a new object (Esc: cancel)",
                "가이드를 따라 쿼드로 리메시해 새 오브젝트로 만듭니다 (Esc: 취소)"),
    "cancel": ("Cancel", "취소"),
    "cancel_tip": ("Stop the running remesh", "실행 중인 리메시를 멈춥니다"),
    "guide_box": ("Guides", "가이드"),
    # messages
    "cancelled": ("Cancelled.", "취소했습니다."),
    "done": ("Done: {faces:,} faces, {guides} guide lines", "완료: {faces:,} 페이스, 가이드 {guides}개"),
    "fixed": (" (flipped faces fixed)", " (뒤집힌 면 수정됨)"),
    "repaired": ("Input repaired before remeshing", "입력 메시를 정리한 뒤 리메시했습니다"),
    "not_repaired": ("Input not repaired: the mesh is open", "열린 메시라서 입력을 정리하지 않았습니다"),
    "holes": ("{count} new holes in the result", "결과에 새 구멍 {count}개"),
    "holes_hint": ("Turn on Repair Input and remesh again", "입력 메시 정리를 켜고 다시 리메시하세요"),
    "need_source": ("Choose a target mesh first.", "대상 메시를 먼저 지정하세요."),
    "no_engine": ("Engine file is missing. Check whether antivirus software blocked it.",
                  "엔진 파일이 없습니다. 백신이 막았는지 확인하세요."),
    "unexpected": ("Unexpected error: {error}", "예상하지 못한 오류: {error}"),
    "no_faces": ("The mesh has no faces.", "면이 없는 메시입니다."),
    "no_side": ("No faces on the {side} side of the object origin. Move the origin to the mirror centre.",
                "오브젝트 원점의 {side} 쪽에 면이 없습니다. 원점을 대칭 중심에 맞춰 주세요."),
    "bad_size": ("The mesh has zero size or invalid coordinates.", "메시 크기가 0이거나 좌표가 잘못되었습니다."),
    "zero_scale": ("The object scale contains a zero.", "오브젝트 스케일에 0이 있습니다."),
    "empty": ("The engine returned an empty result. Try another quad count or clean up the mesh.",
              "엔진이 빈 결과를 돌려줬습니다. 목표 쿼드 수를 바꾸거나 메시를 정리해 보세요."),
    "no_start": ("Could not start the engine: {error}", "엔진을 실행하지 못했습니다: {error}"),
    "failed": ("The engine failed (code {code}). {log}", "엔진이 실패했습니다(코드 {code}). {log}"),
    # progress
    "p_start": ("Preparing", "준비 중"),
    "p_analyse": ("Analysing mesh", "메시 분석 중"),
    "p_flow": ("Solving flow", "흐름 계산 중"),
    "p_place": ("Placing quads", "쿼드 배치 중"),
}


def is_korean():
    addon = bpy.context.preferences.addons.get(__package__)
    choice = addon.preferences.language if addon and addon.preferences else "AUTO"
    if choice == "AUTO":
        return (bpy.app.translations.locale or "").startswith("ko")
    return choice == "KO"


def tr(key, **values):
    text = TEXT[key][is_korean()]
    return text.format(**values) if values else text
