#!/bin/sh
# Rebuilds bin/polyflow_remesher_engine.exe. Needs git, python3 and "pip install ziglang".
# Run from this folder:  sh build.sh
set -e
HERE=$(pwd); W=$(mktemp -d); cd "$W"
git clone -q https://github.com/huxingyi/autoremesher.git ar
git -C ar checkout -q 1068b15
(cd ar && patch -s -p1 < "$HERE/autoremesher-1068b15.patch")
T="-target x86_64-windows-gnu -mcpu=x86_64_v2"
I="-I$HERE/shim -Iar/include -Iar/thirdparty/eigen -Iar/thirdparty/isotropicremesher -Iar/thirdparty/meshoptimizer/src"
N=0
for f in "$HERE/main.cpp" ar/src/AutoRemesher/*.cpp ar/thirdparty/isotropicremesher/*.cpp \
         ar/thirdparty/meshoptimizer/src/simplifier.cpp ar/thirdparty/meshoptimizer/src/indexgenerator.cpp; do
  N=$((N+1))
  python3 -m ziglang c++ $T -std=c++14 -O3 -DNDEBUG -DEIGEN_MPL2_ONLY -D_USE_MATH_DEFINES -w $I \
    -include cmath -include cstring -include memory -include functional -c "$f" -o "$N.o"
done
python3 -m ziglang c++ $T *.o -o "$HERE/polyflow_remesher_engine.exe" -static -s
echo "Built $HERE/polyflow_remesher_engine.exe"
