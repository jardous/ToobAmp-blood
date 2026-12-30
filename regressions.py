"""Exercise the upstream callback excerpts before and after applying local patches."""
from pathlib import Path
import subprocess
import sys

repo = Path(sys.argv[1]).resolve()
build = Path("build")
build.mkdir(exist_ok=True)


def excerpt(file, start, end, branch):
    """Extract a versioned callback body without requiring the LV2 UI generator."""
    text = subprocess.check_output(["git", "-C", repo, "show", f"{branch}:src/{file}"], text=True)
    begin = text.index(start)
    return text[begin:text.index(end, begin)]


def fixture(branch, namespace):
    """Compile original state transitions with controlled test buffers."""
    base = "7cc3bd89b6ec7b652288421f86d135f0192c1d75"
    delay = "fix/realtime-delay" if branch else base
    tone = "fix/stereo-tone" if branch else base
    result = f"namespace {namespace} {{\n"
    result += excerpt("ToobDelay.cpp", "const float MAX_DELAY_MS", "ToobDelay::ToobDelay", delay)
    result += "struct ToobDelay {\n"
    result += excerpt("ToobDelay.h", "float*delay", "public:", delay)
    result += "void Activate(); void Run(uint32_t); };\n"
    result += excerpt("ToobDelay.cpp", "void ToobDelay::clear", "void ToobDelay::Deactivate", delay)
    result += """
    struct Filter {
        double x[2]{}, y[2]{}, xR[2]{}, yR[2]{};
        struct { double a[3]{1,0,0}, b[3]{0.5,0.5,0}; } zTransformCoefficients;
    """
    result += excerpt("Filters/AudioFilter2.h", "inline double Tick(", "double GetFrequencyResponse", tone)
    result += """
    };
    /** @brief Send an impulse down the left side with a silent right input. */
    float right() {
        Filter shelvingFilter;
        float in[2]{1,0}, inR[2]{}, out[2]{}, outR[2]{}, gain=1;
        for (int i=0; i<2; ++i) {
    """
    result += excerpt("ToobTone.cpp", "out[i] = shelvingFilter.Tick", "}", tone)
    return result + "}\nreturn outR[0]; }\n}\n"


def ir_fixture(branch, namespace):
    """Extract the normalization functions with a minimal AudioData container."""
    base = "7cc3bd89b6ec7b652288421f86d135f0192c1d75"
    version = "fix/silent-ir" if branch else base
    text = subprocess.check_output(["git", "-C", repo, "show",
                                    f"{version}:src/ToobConvolutionReverb.cpp"], text=True)
    begin = text.index("static bool HasDiracImpulse")
    body = text[begin:text.index("static void RemovePredelay", begin)]
    return f"""namespace {namespace} {{
struct AudioData {{
    std::vector<std::vector<float>> data;
    size_t size = 0;
    std::vector<float> &operator[](size_t c) {{ return data[c]; }}
    const std::vector<float> &operator[](size_t c) const {{ return data[c]; }}
    std::vector<float> &getChannel(size_t c) {{ return data[c]; }}
    const std::vector<float> &getChannel(size_t c) const {{ return data[c]; }}
    size_t getSize() const {{ return size; }}
    size_t getChannelCount() const {{ return data.size(); }}
    void setSize(size_t n) {{ size = n; for (auto &c : data) c.resize(n); }}
    size_t sampleRate = 0;
    void setSampleRate(size_t r) {{ sampleRate = r; }}
    size_t getSampleRate() const {{ return sampleRate; }}
    void setChannelCount(size_t n) {{ data.resize(n); for (auto &c : data) c.resize(size); }}
}};
{body}
float normalize(bool legacy, bool peak) {{
    AudioData d;
    d.setChannelCount(2);
    d.setSize(8);
    if (legacy) LegacyNormalizeConvolution(d);
    else if (peak) PeakNormalizeConvolution(d);
    else NormalizeConvolution(d);
    float total = 0;
    for (auto &c : d.data)
        for (float v : c) {{
            if (!std::isfinite(v)) return v;
            total += v;
        }}
    return total;
}}
}}
"""


def overdub_fixture(branch, namespace):
    """Extract the stereo looping branch that mixes playback and recording."""
    base = "7cc3bd89b6ec7b652288421f86d135f0192c1d75"
    version = "fix/overdub-right" if branch else base
    text = subprocess.check_output(["git", "-C", repo, "show",
                                    f"{version}:src/record_plugins/ToobLoopers.cpp"], text=True)
    begin = text.index("float recordLevel = this->recordLevel.Tick();")
    body = text[begin:text.index("if (state == LoopState::Stopping", begin)]
    return f"""namespace {namespace} {{
struct Loop {{
    struct Fader {{
        float record;
        float Tick() {{ return record; }}
        bool IsComplete() {{ return true; }}
    }};
    Fader recordLevel{{1}}, playbackLevel{{0}};
    float left[2]{{0,0}}, right[2]{{0,0}};
    size_t length = 2, play_cursor = 0;
    unsigned state = 0;
    float &atL(size_t i) {{ return left[i]; }}
    float &atR(size_t i) {{ return right[i]; }}
    void run(const float *inL, const float *inR, float *outL, float *outR, size_t n_samples) {{
        size_t index = 0;
        while (index < n_samples) {{
{body}
    }}
}};
float right_sum() {{
    Loop loop;
    const float inL[2]{{0,0}}, inR[2]{{1,1}};
    float outL[2]{{0,0}}, outR[2]{{0,0}};
    loop.run(inL, inR, outL, outR, 2);
    return loop.right[0] + loop.right[1];
}}
}}
"""


def tuner_fixture(branch, namespace):
    """Extract the history matcher with the upstream MIDI conversion."""
    base = "7cc3bd89b6ec7b652288421f86d135f0192c1d75"
    version = "fix/tuner-history" if branch else base
    text = subprocess.check_output(["git", "-C", repo, "show",
                                    f"{version}:src/ToobTuner.h"], text=True)
    begin = text.index("bool PitchMatches")
    body = text[begin:text.index("float Filter", begin)]
    return f"""namespace {namespace} {{
struct Filter {{
    bool PitchMatches(float currentValue, float historicalValue) {{
        if (historicalValue == 0 || currentValue == 0) return false;
{body.split('if (historicalValue == 0 || currentValue == 0) return false;',1)[1]}
}};
bool match(double a, double b) {{ Filter f; return f.PitchMatches(a, b); }}
}}
"""


cpp = r"""
#include <gtest/gtest.h>
#include <cmath>
#include <vector>
#include <string>
namespace LsNumerics {
/** @brief The impulse test never reaches denormal magnitudes. */
double Undenormalize(double x) { return x; }
double Db2Af(double db) { return std::pow(10.0, db / 20.0); }
double FrequencyToMidiNote(double hz, double ref = 440.0) { return 12.0 * std::log2(hz / ref) + 69.0; }
}
using namespace LsNumerics;
"""
cpp += fixture(False, "before") + fixture(True, "after")
cpp += ir_fixture(False, "ir_before") + ir_fixture(True, "ir_after")
cpp += overdub_fixture(False, "loop_before") + overdub_fixture(True, "loop_after")
cpp += tuner_fixture(False, "tuner_before") + tuner_fixture(True, "tuner_after")
cpp += """
/** @brief Compare backing storage across an automated 340 to 3000 ms jump. */
template<class Delay> bool grows() {
    Delay d;
    float ms=340, level=50, feedback=10, input=1, out=0;
    d.rate=48000;
    d.delay=&ms; d.level=&level; d.feedback=&feedback; d.inL=&input; d.outL=&out;
    d.Activate();
    const auto capacity=d.delayLine.capacity();
    ms=3000;
    d.Run(1);
    return capacity!=d.delayLine.capacity();
}
TEST(Delay, Automation) {
    EXPECT_TRUE(grows<before::ToobDelay>());
    EXPECT_FALSE(grows<after::ToobDelay>());
}
TEST(Tone, Leakage) {
    EXPECT_FLOAT_EQ(before::right(),0.5f);
    EXPECT_FLOAT_EQ(after::right(),0.0f);
}
TEST(ImpulseResponse, SilentInput) {
    EXPECT_FALSE(std::isfinite(ir_before::normalize(false, false)));
    EXPECT_FALSE(std::isfinite(ir_before::normalize(true, false)));
    EXPECT_FLOAT_EQ(ir_after::normalize(false, false), 0.0f);
    EXPECT_FLOAT_EQ(ir_after::normalize(true, false), 0.0f);
    EXPECT_FLOAT_EQ(ir_after::normalize(false, true), 0.0f);
}
TEST(Looper, StereoOverdub) {
    EXPECT_FLOAT_EQ(loop_before::right_sum(), 0.0f);
    EXPECT_FLOAT_EQ(loop_after::right_sum(), 2.0f);
}
TEST(Tuner, PitchHistory) {
    EXPECT_TRUE(tuner_before::match(880.0, 440.0));
    EXPECT_TRUE(tuner_before::match(440.0, 460.0));
    EXPECT_TRUE(tuner_after::match(880.0, 440.0));
    EXPECT_FALSE(tuner_after::match(440.0, 460.0));
    const double low = 440.0 * std::pow(2.0, (71.99 - 69.0) / 12.0);
    const double high = 440.0 * std::pow(2.0, (72.01 - 69.0) / 12.0);
    EXPECT_TRUE(tuner_after::match(high, low));
}
"""
path = build / "regressions.cpp"
path.write_text(cpp)
subprocess.run(["g++", "-std=c++20", "-O2", path, "-lgtest_main", "-lgtest", "-pthread",
                "-o", path.with_suffix("")], check=True)
subprocess.run([path.with_suffix("")], check=True)
