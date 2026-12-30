"""Compile upstream DSP excerpts with minimal test ports, without the UI stack."""

from pathlib import Path
import subprocess
import sys

root = Path(sys.argv[1])
build = Path("build")
build.mkdir(exist_ok=True)


def source(ref, file):
    """Read the exact version under comparison from a local Git checkout."""
    return subprocess.check_output(["git", "-C", root, "show", f"{ref}:src/{file}"], text=True)


base = "7cc3bd89b6ec7b652288421f86d135f0192c1d75"
header = source(base, "ToobTremolo.hpp")
gate_header = source(base, "ToobNoiseGate.hpp")
prefix = r"""
#include <cmath>
#include <cstdint>
#include <chrono>
#include <cstdio>
#include <cassert>
#include <limits>
#include <algorithm>
/** @brief Convert a test control from dB to linear amplitude. */
double Db2Af(double db, double cutoff=-192) { return db <= cutoff ? 0 : pow(10.,db/20); }
#define Db2AF Db2Af
struct Port {
    float data[64]{};
    /** @brief Get the test host buffer. */
    float* Get() { return data; }
    /** @brief Return the selected gate floor. */
    double GetDbNoLimit() { return -60; }
    /** @brief Ignore display updates in the DSP measurement. */
    void SetValue(float, uint32_t) {}
};
struct ToobNoiseGate {
    Port in,out,gate_level,trigger_led,reduction;
    void Mix(uint32_t);
"""
prefix += gate_header[gate_header.index("enum class GateState"):]
prefix += header[header.index("class ShapeMap"):header.index("};\n\nclass ToobTremolo :")]
prefix += """
struct ToobTremolo {
    Port inl,outl;
    ShapeMap shapeMap;
    SinLfo sinLfo;
    struct Depth {
        /** @brief Keep the depth constant across both runs. */
        float Tick() { return 0.75f; }
    } depthDezipper;
    void RunNormalMono(uint32_t);
};
"""
driver = r"""
/** @brief Check negative hold and time the isolated upstream LFO loop. */
int main() {
    ToobNoiseGate g;
    g.holdSamples=8;
    g.thresholdValue=0.25;
    g.hysteresisValue=0.0625;
    std::fill_n(g.in.data,64,-0.125f);
    g.in.data[0]=-1;
    g.Mix(64);
    printf("gate_last=%g ",g.out.data[63]);
    ToobTremolo t;
    t.sinLfo.SetFrequency(48000);
    t.sinLfo.SetRate(4);
    t.shapeMap.SetShape(0.5);
    std::fill_n(t.inl.data,64,1.f);
    double sum=0;
    auto start=std::chrono::steady_clock::now();
    for (int i=0;i<100000;++i) {
        t.RunNormalMono(64);
        sum+=t.outl.data[i%64];
    }
    auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(
        std::chrono::steady_clock::now()-start).count();
    printf("mean_ns=%.1f checksum=%.12g\n",ns/100000.,sum);
}
"""
for patched in [False, True]:
    gate = source("fix/gate-polarity" if patched else base, "ToobNoiseGate.cpp")
    trem = source("perf/tremolo" if patched else base, "ToobTremolo.cpp")
    code = prefix + gate[gate.index("void ToobNoiseGate::Mix"):gate.index("static size_t msToSamples")]
    code += "\n".join(line for line in trem.splitlines() if line.startswith("#pragma GCC")) + "\n"
    code += trem[trem.index("void ToobTremolo::RunNormalMono"):trem.index("void ToobTremolo::RunHarmonicStereo")]
    path = build / f"reference-{int(patched)}.cpp"
    path.write_text(code + "\n#pragma GCC reset_options\n" + driver)
    binary = path.with_suffix("")
    subprocess.run(["g++", "-std=c++20", "-O3", path, "-o", binary], check=True)
    output = subprocess.check_output([binary], text=True)
    print(f"patched={patched}", output.strip())
    if patched:
        assert output.startswith("gate_last=-0.125 ")
        assert output.split("checksum=")[1] == checksum
    else:
        assert not output.startswith("gate_last=-0.125 ")
        checksum = output.split("checksum=")[1]
