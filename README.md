# polyflow-remesher

**English** | [한국어](README.ko.md)

A quad remesher for Blender. Draw the flow on the mesh as editable Bezier curves, paint where you need more quads, and remesh.

| No guides | Flow and edge guides | Guides + painted density |
|---|---|---|
| ![Result without guides](docs/images/head-none.webp) | ![Quads follow the lines around the eyes, nose and mouth](docs/images/head-edge.webp) | ![Denser quads in the painted face](docs/images/head-density.webp) |
| 7,203 faces | 7,365 faces | 7,383 faces |

Remeshed from a panther bust with 572,960 faces, with the same target (8,000 quads) in all three. Blue lines are flow guides, red lines are edge guides, the red tint is the painted density.

## Install

Windows x64, Blender 4.3 or later (tested with 5.2). The remeshing engine is included.

1. Download `polyflow_remesher-x.y.z.zip` from [Releases](https://github.com/mcnail/polyflow-remesher/releases/latest). Do not unpack it.
2. In Blender open **Edit > Preferences > Add-ons**, click the arrow at the top right and choose **Install from Disk**.
3. Pick the zip. The panel is in the 3D viewport sidebar: press `N`, then open the **polyflow-remesher** tab.

The interface is in English and Korean. Change it in the add-on's preferences.

> The engine is an unsigned `.exe`. If the panel says that the engine file is missing, check whether your antivirus software removed it.

## Use

1. Choose the **Target Mesh**.
2. Press **Draw / Edit Guides** and draw on the mesh. Set each line to *Flow* or *Edge*.
3. If some areas need more quads, press **Paint Density** and paint them.
4. Set **Target Quads** and press **Remesh**.

The result is a new object named `<name>_guided`. The original is not changed.

### Flow and edge guides

| No guide | Flow (`F`) | Edge (`E`) |
|---|---|---|
| ![No guide](docs/images/dome-none.webp) | ![Flow guide](docs/images/dome-flow.webp) | ![Edge guide](docs/images/dome-edge.webp) |
| | Quads run in the direction of the line | An edge loop also sits on the line |

Use flow for muscles, folds and eye or mouth rings. Use edge where the position matters: panel lines, hard corners, material borders.

### Drawing

| Input | Action |
|---|---|
| `1` `2` `3` `4` | Pen, line, circle, rectangle |
| Line tool: click | Chain of lines that snaps to 45° and 90°. Click the first point to close, right-click to finish |
| Rectangle: `Shift` | Square |
| Drag a point, a handle or the line | Adjust the curve |
| `G` / `S` / `R`, or the dashed frame | Move, scale, rotate. `Ctrl`: 10% and 15° steps |
| `V` | Corner or smooth point |
| `Alt` + drag a handle | Move one handle only |
| `Ctrl` + click | Add or remove a point |
| `Shift` + click, `A` | Select several lines, all lines |
| `Shift` + `D`, `X` | Copy, delete |
| `F` / `E` | Set to flow or edge |
| `Ctrl` + `Z`, `Enter` | Undo, finish |

Already have Grease Pencil strokes or curves? Select them and press **Convert Strokes and Curves**. The originals are hidden, not deleted.

### Settings

| Setting | Default | Effect |
|---|---|---|
| Target Quads | 5000 | Approximate number of quads. With mirroring it counts all sides |
| Adaptivity | 0.5 | More quads where the surface curves. 0 keeps the size even |
| Stretch | 0 | Allows long quads along tubes and folds |
| Mirror | off | Remeshes only the positive side of the chosen axes and adds a Mirror modifier. The object origin is the mirror centre |
| Mirror Axes | X | Shown when Mirror is on. Any mix of X, Y and Z; with none, the whole mesh is remeshed |
| Keep Sharp Above | 90° | Corners sharper than this keep an edge. Lower it for hard-surface models |
| Fix Flipped Faces | on | Repairs flipped faces in the copy that goes to the engine |
| Painted Density × | 4 | Quads per area in fully painted spots, compared with unpainted ones |

## Limits

- The number of quads can be about 10% off the target.
- A few triangles or pentagons can remain.
- Parts thinner than a quad, such as whiskers, are dropped. Keep them as a separate object.
- With a low target, thin parts can become ragged and the corners of open borders can be cut off.
- In small painted areas the density can stay below the chosen factor.

## Build

The add-on is the `polyflow_remesher/` folder. To make the zip:

```
blender --command extension build --source-dir polyflow_remesher
```

To rebuild the engine from the original AutoRemesher source (Linux, macOS or WSL with git and Python):

```
pip install ziglang
cd polyflow_remesher/engine_source
sh build.sh
```

Then move `polyflow_remesher_engine.exe` to `polyflow_remesher/bin/`.

## Credits and licenses

The engine is a **modified build of [AutoRemesher](https://github.com/huxingyi/autoremesher)** (commit 1068b15) by Jeremy HU. Changes: no GUI, flow and edge guides, painted density, a direction field that takes density into account, smoother adaptivity, correction toward the target count, and a small thread pool in place of TBB. The full diff is [`autoremesher-1068b15.patch`](polyflow_remesher/engine_source/autoremesher-1068b15.patch). This project is not affiliated with or endorsed by the original author.

The add-on code is [GPL-3.0-or-later](LICENSE). Third-party notices are in [`licenses/`](polyflow_remesher/licenses):

| Component | License |
|---|---|
| AutoRemesher, isotropicremesher, meshoptimizer | MIT |
| Eigen 5.0.1 ([source](https://gitlab.com/libeigen/eigen/-/tree/5.0.1)) | MPL-2.0 |
| libc++, mingw-w64 and Zig runtime | see `licenses/` |
