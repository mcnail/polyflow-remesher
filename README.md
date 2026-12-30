# polyflow-remesher

**English** | [한국어](README.ko.md)

A quad remesher for Blender. Draw the flow on the mesh as editable Bezier curves, paint where you need more quads, and remesh.

| No guides | Flow and edge guides | Guides + painted density |
|---|---|---|
| ![Result without guides](docs/images/head-none.webp) | ![Quads follow the lines around the eyes, nose and mouth](docs/images/head-edge.webp) | ![Denser quads in the painted face](docs/images/head-density.webp) |
| 7,203 faces | 7,365 faces | 7,383 faces |

Remeshed from a panther bust with 572,960 faces, with the same target (8,000 quads) in all three. Blue lines are flow guides, red lines are edge guides, the red tint is the painted density.

## Manual

Installation, usage, settings and how to support the project are in the [manual](https://polyflow.kr/en/polyflow-remesher).

[Download the latest version](https://github.com/mcnail/polyflow-remesher/releases/latest)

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
