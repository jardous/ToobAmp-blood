/*
 * Native support services for the Blood port.
 *
 * Pitch detection and FFT spectrum rendering are specialized numeric services.
 * The upstream PitchDetector, Fft and Window sources are vendored under MIT
 * terms (Copyright (c) 2022 Robin E. R. Davies) and wrapped with a small C ABI.
 */
#include "PitchDetector.hpp"
#include "Fft.hpp"
#include "LsMath.hpp"
#include "Window.hpp"

#include <algorithm>
#include <cmath>
#include <complex>
#include <cstdint>
#include <cstring>
#include <iomanip>
#include <sstream>
#include <string>
#include <vector>

using namespace LsNumerics;

namespace {

struct PitchService {
    PitchDetector detector;
    std::vector<float> history;

    /** Keep at most six recent pitch estimates, matching TunerWorker::PitchFilter. */
    void filterHistory(float value) {
        while (history.size() > 5) history.erase(history.begin());
        history.push_back(value);
    }

    /** Filter an estimate against the recent history as upstream does. */
    float filterPitch(float value) {
        filterHistory(value);
        if (value != 0.0f) {
            size_t matching = 0;
            for (size_t i = 0; i < history.size(); ++i) {
                float h = history[i];
                if (h == 0.0f || value == 0.0f) continue;
                double m0 = FrequencyToMidiNote(value, 440.0);
                double m1 = FrequencyToMidiNote(h, 440.0);
                if (std::abs(std::remainder(m0 - m1, 12.0)) < 0.5) ++matching;
            }
            if (matching < history.size()) value = 0.0f;
        }
        return value;
    }
};

struct SpectrumService {
    Fft fft;
    size_t blockSize = 0;
    double sampleRate = 48000.0;
    size_t samplesPerUpdate = 0;
    size_t holdSamples = 0;
    float holdDecay = 0.0f;
    std::vector<float> holdValues;
    std::vector<int64_t> holdTimes;
    bool resetHold = true;

    /** Recompute FFT, peak hold state and SVG paths for one spectrum frame. */
    void calculate(const double *ring, size_t ringSize, size_t capturePosition,
                   float minFrequency, float maxFrequency, float dbLevel,
                   int reset, std::string &svgPath, std::string &svgHoldPath) {
        if (reset) resetHold = true;
        if (resetHold) {
            resetHold = false;
            std::fill(holdValues.begin(), holdValues.end(), -200.0f);
        }
        std::vector<std::complex<double>> fftResult(blockSize);
        size_t captureStart;
        if (capturePosition < blockSize) {
            captureStart = ringSize - (blockSize - capturePosition);
        } else {
            captureStart = capturePosition - blockSize;
        }
        size_t captureEnd = captureStart + blockSize;
        size_t ix = 0;
        if (captureEnd <= ringSize) {
            for (size_t i = captureStart; i < captureEnd; ++i) {
                fftResult[ix++] = std::complex<double>(ring[i], 0.0);
            }
        } else {
            captureEnd -= ringSize;
            for (size_t i = captureStart; i < ringSize; ++i) {
                fftResult[ix++] = std::complex<double>(ring[i], 0.0);
            }
            for (size_t i = 0; i < captureEnd; ++i) {
                fftResult[ix++] = std::complex<double>(ring[i], 0.0);
            }
        }
        std::vector<std::complex<double>> output(blockSize);
        fft.Forward(fftResult, output);
        const double norm = 2.0 / std::sqrt((double)blockSize);
        std::vector<float> fftValues(blockSize / 2);
        for (size_t i = 0; i < fftValues.size(); ++i) {
            fftValues[i] = Af2Db((float)(norm * std::abs(output[i]))) + dbLevel;
        }
        for (size_t i = 0; i < fftValues.size(); ++i) {
            float x = holdValues[i];
            int64_t t = holdTimes[i];
            t -= (int64_t)samplesPerUpdate;
            if (t <= 0) {
                t = 0;
                x += holdDecay;
                if (x < -200.0f) x = -200.0f;
            }
            float result = fftValues[i];
            if (result > x) {
                x = result;
                t = (int64_t)holdSamples;
            }
            holdValues[i] = x;
            holdTimes[i] = t;
        }
        svgPath = toSvg(fftValues, minFrequency, maxFrequency);
        svgHoldPath = toSvg(holdValues, minFrequency, maxFrequency);
    }

    /** Convert one spectrum frame into the upstream SVG path string. */
    std::string toSvg(const std::vector<float> &fft, float minFrequency, float maxFrequency) {
        const int SPECTRUM_POINTS = 200;
        int lastX = 0;
        int lastValue = 1000;
        float logMinF = std::log(minFrequency);
        float logMaxF = std::log(maxFrequency);
        std::ostringstream s;
        s << std::setprecision(4);
        s << "M0,1000";
        for (size_t i = 1; i < fft.size(); ++i) {
            float mag = fft[i];
            if (mag < -150.0f) mag = -150.0f;
            float f = (float)i * (float)sampleRate / (float)blockSize;
            float logF = std::log(f);
            int x = (int)((logF - logMinF) * SPECTRUM_POINTS / (logMaxF - logMinF));
            constexpr float MAX_DB = 0;
            constexpr float MIN_DB = -80;
            constexpr float MAX_Y = 0;
            constexpr float MIN_Y = 1000;
            constexpr float SCALE = (MAX_Y - MIN_Y) / (MAX_DB - MIN_DB);
            float value = (mag - MIN_DB) * SCALE + MIN_Y;
            if (lastX != x) {
                if (x >= 0) {
                    if (x >= SPECTRUM_POINTS) {
                        float blend = (SPECTRUM_POINTS - lastX) / (float)(x - lastX);
                        float xN = lastValue * (1 - blend) + value * blend;
                        s << " L" << SPECTRUM_POINTS << ',' << (int)std::round(xN);
                        break;
                    } else if (lastX < 0 && x != 0) {
                        float blend = -lastX / (float)(x - lastX);
                        float x0 = lastValue * (1 - blend) + value * blend;
                        s << " L" << 0 << ',' << (int)std::round(x0);
                        s << " L" << x << ',' << (int)std::round(value);
                    } else {
                        s << " L" << x << ',' << value;
                    }
                }
                lastX = x;
                lastValue = value;
            } else {
                if (x == lastX && value < lastValue) lastValue = value;
            }
        }
        s << " L" << lastX << "," << (int)std::round(lastValue);
        s << " L" << lastX << "," << 1000;
        s << " L" << 0 << "," << 1000;
        return s.str();
    }
};

} // namespace

extern "C" {

/** Create a pitch detector at the decimated sample rate. */
void *toob_pitch_create(int sampleRate) {
    try {
        PitchService *s = new PitchService();
        s->detector.Initialize(sampleRate, 4096);
        return s;
    } catch (...) {
        return nullptr;
    }
}

/** Release a pitch detector service. */
void toob_pitch_destroy(void *handle) {
    delete static_cast<PitchService *>(handle);
}

/** Detect and history-filter one pitch estimate from 4096 float samples. */
double toob_pitch_detect(void *handle, const float *data, float threshold) {
    PitchService *s = static_cast<PitchService *>(handle);
    if (!s || !data) return 0.0;
    bool above = false;
    for (size_t i = 0; i < 4096; ++i) {
        if (std::abs(data[i]) > threshold) { above = true; break; }
    }
    float result = 0.0f;
    if (above) result = (float)s->detector.detectPitch(data);
    return (double)s->filterPitch(result);
}

/** Create a spectrum analyzer service for the selected block size and rate. */
void *toob_spectrum_create(int blockSize, double sampleRate) {
    SpectrumService *s = new SpectrumService();
    s->blockSize = (size_t)blockSize;
    s->sampleRate = sampleRate;
    s->fft.SetSize(s->blockSize);
    s->samplesPerUpdate = (size_t)(sampleRate / 15.0);
    constexpr float HOLD_TIME_SECONDS = 2.0f;
    s->holdSamples = (size_t)(sampleRate * HOLD_TIME_SECONDS);
    if (s->holdSamples < s->blockSize) s->holdSamples = s->blockSize;
    constexpr float DECAY_TIME = 2.0f;
    s->holdDecay = -60.0f * ((float)s->samplesPerUpdate / (DECAY_TIME * (float)sampleRate));
    s->holdValues.assign(s->blockSize / 2, 0.0f);
    s->holdTimes.assign(s->blockSize / 2, 0);
    return s;
}

/** Release a spectrum service. */
void toob_spectrum_destroy(void *handle) {
    delete static_cast<SpectrumService *>(handle);
}

/** Compute SVG paths into caller buffers; returns 0 on overflow. */
int toob_spectrum_calculate(void *handle, const double *ring, size_t ringSize,
                            size_t capturePosition, float minFrequency,
                            float maxFrequency, float dbLevel, int reset,
                            char *svg, size_t svgCap, char *hold, size_t holdCap) {
    SpectrumService *s = static_cast<SpectrumService *>(handle);
    if (!s || !ring || !svg || !hold) return 0;
    std::string a, b;
    s->calculate(ring, ringSize, capturePosition, minFrequency, maxFrequency,
                 dbLevel, reset, a, b);
    if (a.size() + 1 > svgCap || b.size() + 1 > holdCap) return 0;
    memcpy(svg, a.c_str(), a.size() + 1);
    memcpy(hold, b.c_str(), b.size() + 1);
    return 1;
}

} // extern "C"
