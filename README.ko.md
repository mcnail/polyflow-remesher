# polyflow-remesher

[English](README.md) | **한국어**

블렌더용 쿼드 리메셔입니다. 메시 위에 베지어 커브로 흐름을 그리고, 촘촘해야 할 곳을 칠한 뒤 리메시합니다.

| 가이드 없음 | Flow(흐름) · Edge(엣지) 가이드 | 가이드 + Density(밀도) |
|---|---|---|
| ![가이드 없는 결과](docs/images/head-none.webp) | ![쿼드가 눈, 코, 입 둘레의 선을 따르는 결과](docs/images/head-edge.webp) | ![칠한 얼굴이 촘촘해진 결과](docs/images/head-density.webp) |
| 7,203면 | 7,365면 | 7,383면 |

572,960면짜리 팬텀 흉상을 리메시한 결과이고, Target Quads(목표 쿼드 수)는 모두 8,000입니다. 파란 선은 Flow, 붉은 선은 Edge 가이드이고 붉은 면은 칠한 Density입니다.

## 매뉴얼

설치 · 사용법 · 설정 설명과 후원 안내는 [매뉴얼](https://polyflow.kr/polyflow-remesher)에 있습니다.

[최신 버전 받기](https://github.com/mcnail/polyflow-remesher/releases/latest)

## 빌드

애드온은 `polyflow_remesher/` 폴더입니다. zip은 이렇게 만듭니다.

```
blender --command extension build --source-dir polyflow_remesher
```

엔진은 AutoRemesher 원본 소스에서 다시 빌드할 수 있습니다. (git과 Python이 있는 Linux, macOS, WSL)

```
pip install ziglang
cd polyflow_remesher/engine_source
sh build.sh
```

만들어진 `polyflow_remesher_engine.exe`를 `polyflow_remesher/bin/`으로 옮깁니다.

## 출처와 라이선스

엔진은 Jeremy HU의 **[AutoRemesher](https://github.com/huxingyi/autoremesher)를 수정해 빌드한 것**입니다(커밋 1068b15). GUI를 빼고 흐름·엣지 가이드, 칠한 밀도, 밀도를 고려한 방향 계산, 더 부드러운 굴곡 적응, 목표 쿼드 수 보정을 넣었으며, TBB는 작은 스레드 풀로 바꿨습니다. 전체 변경 내용은 [`autoremesher-1068b15.patch`](polyflow_remesher/engine_source/autoremesher-1068b15.patch)에 있습니다. 원작자와 제휴하거나 보증을 받은 프로젝트가 아닙니다.

애드온 코드는 [GPL-3.0-or-later](LICENSE)입니다. 제3자 고지는 [`licenses/`](polyflow_remesher/licenses)에 있습니다.

| 구성 요소 | 라이선스 |
|---|---|
| AutoRemesher, isotropicremesher, meshoptimizer | MIT |
| Eigen 5.0.1 ([소스](https://gitlab.com/libeigen/eigen/-/tree/5.0.1)) | MPL-2.0 |
| libc++, mingw-w64, Zig 런타임 | `licenses/` 참고 |
