// Command line front end of the polyflow-remesher engine (no GUI, no Qt).
#include <AutoRemesher/AutoRemesher>
#include <AutoRemesher/Guides>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <fstream>
#include <iostream>
#include <tbb/tbb.h>
#include <string>

using namespace AutoRemesher;

static int progressPass = 0;
static void onProgress(void*, float progress, const char* status)
{
    progress = (progressPass + progress) / 3.0f;
    printf("%d%% done. %s\n", (int)(progress * 100), status ? status : "");
    fflush(stdout);
}

static bool loadObj(const char* name, std::vector<Vector3>& v, std::vector<std::vector<size_t>>& f)
{
    FILE* fp = fopen(name, "rb");
    if (!fp)
        return false;
    char line[4096];
    while (fgets(line, sizeof(line), fp)) {
        char* p = line + 2;
        if (line[0] == 'v' && line[1] == ' ') {
            const double x = strtod(p, &p), y = strtod(p, &p), z = strtod(p, &p);
            v.push_back(Vector3(x, y, z));
        } else if (line[0] == 'f' && line[1] == ' ') {
            std::vector<size_t> face;
            for (;;) {
                char* end;
                const long i = strtol(p, &end, 10);
                if (end == p)
                    break;
                if (i < 1 || (size_t)i > v.size()) {
                    fclose(fp);
                    return false;
                }
                face.push_back((size_t)i - 1);
                for (p = end; *p && *p != ' '; ++p) { }
            }
            for (size_t i = 2; i < face.size(); ++i)
                f.push_back({ face[0], face[i - 1], face[i] });
        }
    }
    fclose(fp);
    return !f.empty();
}

int main(int argc, char** argv)
{
    std::string input, output, guideFile, densityFile;
    double quads = 5000, adaptivity = 0.0, anisotropy = 0.0, sharp = 90.0, smooth = 0.0;
    for (int i = 1; i < argc; ++i) {
        const std::string a = argv[i];
        if (i + 1 >= argc) {
            std::cerr << "Unknown or incomplete option: " << a << std::endl;
            return 2;
        }
        const char* value = argv[++i];
        if (a == "--input") input = value;
        else if (a == "--output") output = value;
        else if (a == "--guides") guideFile = value;
        else if (a == "--density") densityFile = value;
        else if (a == "--target-quads") quads = atof(value);
        else if (a == "--adaptivity") adaptivity = atof(value);
        else if (a == "--anisotropy") anisotropy = atof(value);
        else if (a == "--sharp-edge") sharp = atof(value);
        else if (a == "--smooth-normal") smooth = atof(value);
        else if (a == "--threads") tbb::pool::wanted() = atoi(value);
        else {
            std::cerr << "Unknown or incomplete option: " << a << std::endl;
            return 2;
        }
    }
    try {
        std::vector<Vector3> vertices;
        std::vector<std::vector<size_t>> triangles;
        if (!loadObj(input.c_str(), vertices, triangles)) {
            std::cerr << "Error: cannot read the input mesh" << std::endl;
            return 3;
        }
        Guides guides;
        if (!guideFile.empty() && !guides.loadLines(guideFile)) {
            std::cerr << "Error: cannot read the guide file" << std::endl;
            return 4;
        }
        if (!densityFile.empty() && !guides.loadDensity(densityFile, vertices)) {
            std::cerr << "Error: cannot read the density file" << std::endl;
            return 5;
        }
        double area = 0.0;
        for (const auto& t : triangles)
            area += Vector3::area(vertices[t[0]], vertices[t[1]], vertices[t[2]]);
        guides.addCurvatureDensity(adaptivity, std::sqrt(area / quads), vertices, triangles);
        guides.finishDensity(vertices, triangles);
        // Clean-up steps change the quad count, so correct the target.
        std::vector<Vector3> bestVertices;
        std::vector<std::vector<size_t>> bestQuads;
        double request = quads;
        for (int pass = 0; pass < 3; ++pass) {
        progressPass = pass;
        ::AutoRemesher::AutoRemesher remesher(vertices, triangles);
        remesher.setTargetTriangleCount((size_t)(request * 2));
        remesher.setScaling(1.0);
        remesher.setGradientAdaptivity(0.0);
        remesher.setAnisotropy(anisotropy);
        remesher.setSharpEdgeDegrees(sharp);
        remesher.setSmoothNormalDegrees(smooth);
        remesher.setGuides(&guides);
        remesher.setProgressHandler(onProgress);
        const bool good = remesher.remesh() && !remesher.remeshedQuads().empty();
        if (good && (bestQuads.empty() || std::fabs(std::log(remesher.remeshedQuads().size() / quads)) < std::fabs(std::log(bestQuads.size() / quads)))) {
            bestVertices = remesher.remeshedVertices();
            bestQuads = remesher.remeshedQuads();
        }
        if (!good || std::fabs(bestQuads.size() / quads - 1.0) < 0.1)
            break;
        request *= std::max(0.4, std::min(2.5, quads / bestQuads.size()));
        }
        if (bestQuads.empty()) {
            std::cerr << "Error: remeshing produced no result" << std::endl;
            return 6;
        }
        FILE* fp = fopen(output.c_str(), "wb");
        if (!fp) {
            std::cerr << "Error: cannot write the output" << std::endl;
            return 7;
        }
        for (const auto& v : bestVertices)
            fprintf(fp, "v %.8f %.8f %.8f\n", v.x(), v.y(), v.z());
        for (const auto& q : bestQuads) {
            fputc('f', fp);
            for (const size_t i : q)
                fprintf(fp, " %zu", i + 1);
            fputc('\n', fp);
        }
        fclose(fp);
        return 0;
    } catch (const std::exception& e) {
        std::cerr << "Error: " << e.what() << std::endl;
        return 8;
    }
}
