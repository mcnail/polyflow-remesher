# polyflow-remesher

[English](README.md) | **한국어**

블렌더용 쿼드 리메셔입니다. 메시 위에 베지어 커브로 흐름을 그리고, 촘촘해야 할 곳을 칠한 뒤 리메시합니다.

| 가이드 없음 | Flow(흐름) · Edge(엣지) 가이드 | 가이드 + Density(밀도) |
|---|---|---|
| ![가이드 없는 결과](docs/images/head-none.webp) | ![쿼드가 눈, 코, 입 둘레의 선을 따르는 결과](docs/images/head-edge.webp) | ![칠한 얼굴이 촘촘해진 결과](docs/images/head-density.webp) |
| 7,203면 | 7,365면 | 7,383면 |

572,960면짜리 팬텀 흉상을 리메시한 결과이고, Target Quads(목표 쿼드 수)는 모두 8,000입니다. 파란 선은 Flow, 붉은 선은 Edge 가이드이고 붉은 면은 칠한 Density입니다.

## 설치

Windows x64, Blender 4.3 이상 (5.2에서 테스트). 리메시 엔진이 들어 있습니다.

1. [Releases](https://github.com/mcnail/polyflow-remesher/releases/latest)에서 `polyflow_remesher-x.y.z.zip`을 받습니다. 압축은 풀지 않습니다.
2. 블렌더에서 **Edit > Preferences > Add-ons**(편집 > 환경 설정 > 애드온)를 열고, 오른쪽 위 화살표에서 **Install from Disk**(디스크에서 설치)를 고릅니다.
3. 받은 zip을 선택합니다. 3D 뷰포트에서 `N`을 누르면 사이드바에 **polyflow-remesher** 탭이 있습니다.

언어는 애드온 환경 설정에서 영어와 한국어 중에 고릅니다.

> 엔진은 서명되지 않은 `.exe`입니다. 패널에 엔진 파일이 없다고 나오면 백신이 지웠는지 확인하세요.

## 사용법

1. **Target Mesh**(대상 메시)를 지정합니다.
2. **Draw / Edit Guides**(가이드 그리기 · 편집)를 누르고 메시 위에 선을 그립니다. 선마다 *Flow*(흐름)나 *Edge*(엣지)를 정합니다.
3. 더 촘촘해야 할 곳이 있으면 **Paint Density**(밀도 칠하기)로 칠합니다.
4. **Target Quads**(목표 쿼드 수)를 정하고 **Remesh**(리메시 실행)를 누릅니다.

결과는 `<이름>_remesh`라는 새 오브젝트로 생깁니다. 원본은 바뀌지 않습니다.

### Flow(흐름)와 Edge(엣지)

| 가이드 없음 | Flow(흐름) `F` | Edge(엣지) `E` |
|---|---|---|
| ![가이드 없음](docs/images/dome-none.webp) | ![흐름 가이드](docs/images/dome-flow.webp) | ![엣지 가이드](docs/images/dome-edge.webp) |
| | 쿼드가 선의 방향을 따라갑니다 | 선 위치에 엣지 루프까지 놓입니다 |

근육, 주름, 눈과 입 둘레에는 Flow를 씁니다. 패널 라인, 각진 모서리, 재질 경계처럼 위치가 중요한 곳에는 Edge를 씁니다.

### 그리기

| 입력 | 동작 |
|---|---|
| `1` `2` `3` `4` | Pen(펜), Line(직선), Circle(원), Rectangle(사각형) |
| Line: 클릭 | 45°·90°에 맞춰지는 꺾은선. 첫 점을 클릭하면 닫히고, 우클릭하면 끝납니다 |
| Rectangle: `Shift` | 정사각형 |
| 점, 핸들, 선을 드래그 | 커브 조절 |
| `G` / `S` / `R` 또는 점선 틀 | Move(이동), Scale(크기), Rotate(회전). `Ctrl`: 10%·15° 단위 |
| `V` | Corner(각지게) 켜고 끄기. 끄면 둥근 점 |
| `Alt` + 핸들 드래그 | 한쪽 핸들만 움직이기 |
| `Ctrl` + 클릭 | 점 추가·삭제 |
| `Shift` + 클릭, `A` | 선 여러 개 선택, 전체 선택 |
| `Shift` + `D`, `X` | 복제, Delete(삭제) |
| `F` / `E` | Flow, Edge로 바꾸기 |
| `Ctrl` + `Z`, `Enter` | 되돌리기, Finish(완료) |

이미 그려 둔 그리스펜이나 커브는 선택한 뒤 **Convert Strokes and Curves**(그리스펜·커브를 가이드로 변환)를 누르면 됩니다. 원본은 지워지지 않고 숨겨집니다.

### 설정

| 설정 | 기본값 | 효과 |
|---|---|---|
| Target Quads(목표 쿼드 수) | 5000 | 대략적인 쿼드 수. Mirror를 켜면 모든 쪽을 합친 수 |
| Adaptivity(굴곡 적응) | 0.5 | 굴곡진 곳에 쿼드를 더 배분. 0이면 크기가 균일 |
| Stretch(길쭉한 쿼드) | 0 | 관이나 주름을 따라 길쭉한 쿼드를 허용 |
| Mirror(대칭) | 꺼짐 | 고른 축의 + 쪽만 리메시하고 Mirror 모디파이어를 붙임. 오브젝트 원점이 대칭 중심 |
| Mirror Axes(대칭 축) | X | Mirror를 켜면 나타남. X·Y·Z를 자유롭게 함께 켤 수 있고, 모두 끄면 전체를 리메시 |
| Keep Sharp Above(모서리 유지 각도) | 90° | 이보다 꺾인 곳에 엣지를 유지. 하드서피스 모델이면 낮춤 |
| Fix Flipped Faces(뒤집힌 면 자동 수정) | 켜짐 | 엔진에 보내는 사본에서 뒤집힌 면을 고침 |
| Painted Density ×(칠한 곳의 밀도 배수) | 4 | 완전히 칠한 곳의 면적당 쿼드 수(칠하지 않은 곳 대비) |

## 한계

- 쿼드 수가 목표와 10% 정도 다를 수 있습니다.
- 삼각형이나 오각형이 몇 개 남을 수 있습니다.
- 수염처럼 쿼드보다 가는 부분은 결과에서 빠집니다. 따로 분리해 두세요.
- Target Quads가 적으면 얇은 부분이 거칠어지고, 열린 경계의 모서리가 잘릴 수 있습니다.
- 칠한 영역이 작으면 정한 배수만큼 촘촘해지지 않을 수 있습니다.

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
