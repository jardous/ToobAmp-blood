# ToobAmp-blood

Experimental Linux LV2 port of [Robin E. R. Davies' ToobAmp](https://github.com/rerdavies/ToobAmp/tree/7cc3bd89b6ec7b652288421f86d135f0192c1d75).
Blood implements the audio DSP and a small C adapter exports LV2 descriptors,
validates controls and handles host buffers. Separate URIs let you compare
both versions in the same host. Upstream presets and sessions do not transfer
automatically.

## Implemented plugins

The port currently ships 22 of the 34 LV2 descriptors declared by the upstream
manifest. Each plugin has a shared X11 editor for its controls, with sliders,
accepted host automation and right-click reset.

| Plugin | Implemented | Differences and remaining work |
|---|---|---|
| Tremolo | Normal and harmonic modes, 144/632 Hz split, sine LFO, arctangent shape, 100 ms depth ramp | Mono only in this entry; stereo is separate |
| Gate | Threshold, hysteresis, reduction, attack, hold, release | Level and trigger meters |
| EQ | Two bells, low and high shelves, both cuts, smoothed output gain | Mono only in this entry; stereo is separate |
| Volume | Smoothed dB fader with minimum as mute | Meter |
| Delay | Quadratic wet law, squared feedback, per-instance delay line | Exact dezipper curve |
| Phaser | Four allpass stages, triangular LFO, feedback, smoothed wet | Exact LFO range and response display |
| Tone | Single-knob shelf plus empirical loudness compensation | Mono only in this entry; stereo is separate |
| Mix | Stereo trims, pan law, phase switches, independent smoothers | Null display and exact ramp |
| TremoloStereo | Stereo variant of the Blood tremolo kernel | LFO display |
| EQStereo | Stereo variant of the Blood six-section EQ | Response display |
| ToneStereo | Independent left and right filter histories | Response display |
| Chorus | Variable-clock bucket brigade, complementary wet outputs | Exact CE-2 filter and modulation curves |
| Flanger | Bucket brigade with feedback and resonance | Exact BF-2 filter and LFO curve |
| FlangerStereo | Complementary stereo wet output | Exact BF-2 behavior and stereo input handling |
| Freeverb | Eight damped combs and four allpasses per channel | Exact wet/dry scaling and tail behavior |
| ThreeBand | Bass shelf, mid bell and treble shelf NAM curves | Exact NAM tone stack response |
| ThreeBandStereo | Stereo variant of the three-band kernel | Exact NAM tone stack response |
| GraphicEQ | Seven octave bells and output level | Exact Holters filter bank |
| InputStage | Cuts, bright shelf, trim, and optional envelope gate | Approximate gate and input conditioning |
| CabSim | Input conditioning and fractional comb cabinet filter | Approximate cabinet response |
| ToneStack | Bassman, JCM800 and Baxandall fifth-order tone stacks with 100 ms gain ramp | Control display only |
| PowerStage2 | 4x oversampled three-stage tube power amp with atan/triode shaping, sag and master ramp | No waveform or meter display |

Controls use the same units as upstream: gate levels and EQ gain in dB, envelope
times in ms, frequencies in Hz. The low and high cuts are off at their endpoint
values. Set harmonic to 1 to modulate bass and treble in opposite phases.
Gate attack and release use geometric gain ramps with explicit sample counts.
The tremolo uses double precision phase. EQ limits each center frequency to
49% of the sample rate and flushes very small filter tails. The tone stack and
power stage match the staged upstream binary within float roundoff (maximum
absolute difference below 1e-6 in impulse, signal, control automation and
sample-rate comparisons; the triode table is copied exactly from upstream).
Expect numerical differences from upstream, especially in the approximated
plugins above.

## Remaining upstream descriptors

The other 12 manifest entries are not ported yet:

* SpectrumAnalyzer
* Tuner
* ConvolutionReverb and ConvolutionReverbStereo
* CabIR
* NAM and ML
* Player, RecordMono and RecordStereo
* LooperOne and LooperFour

These effects depend on larger services such as file loading, worker threads,
FFT convolution, neural model loading, and recording engines. A native-only
wrapper without Blood processing is not counted as a port.

## Build and test

Use Blood 0.0.28, a compatible Clang, GNU Make 4.3+, a C11 compiler, Python 3,
LV2 headers, Lua (for `lv2_validate`), and the validator dependencies. Blood
warns of a loop-vectorization miscompile with local Clang 23.1.5. Prefer
Clang 23.1.8+ or another unaffected supported compiler via `BLOOD_CC`.

```sh
make check
```

`make check` builds the library, downloads nothing, and runs:

* `blood check`, `blood lint` and the native Blood tests
* `lv2_validate` on the generated manifest
* Python ctypes tests that load the compiled `toob.so` through the LV2 ABI,
  covering negative peaks, release timing, a full tremolo cycle, EQ gain,
  block boundaries, in-place processing, stereo isolation, invalid rates,
  delay feedback, phaser dry/wet, and the approximated filter families
* a Blood budget test requiring zero heap allocations and buffer copies in the
  exercised kernels (this excludes the host ABI and separate audio-port copies)

The bundle is `build/ToobAmp-blood.lv2`. To try it locally, copy that directory
into `~/.lv2/` and rescan your host for `TooB Blood`. No PiPedal files are
required.

The editor tests need Xvfb:

```sh
make check-ui
```

`make check-ui` embeds every editor under an isolated Xvfb display, verifies
host automation updates, and verifies that a right-click reset writes back to
the first control port. It uses `build/usr/bin/Xvfb` if present, then `PATH`.
No desktop settings are modified.

## Native baseline and regressions

`native.py` builds the upstream C++ plugins in an isolated staging directory
under `build/` using the local source checkout and the patches in `upstream/`.
The stock upstream build fails without extra development packages (notably
Catch2 for the optional lv2cairo demo tests), hits a CMake compatibility issue,
and pins a NeuralAudio revision whose API no longer matches master. The script
works around those locally without installing system packages: it skips the
Catch2 demo tests, extracts matching Boost headers with a checksum check,
switches to the last NeuralAudio revision implementing the calibration API,
and keeps the user's desktop and installed packages untouched.

```sh
python3 native.py ../ToobAmp
python3 regressions.py ../ToobAmp
```

`regressions.py` extracts the original and patched callback bodies from the
local fix branches and compiles them as isolated GTest binaries. It requires
the fix branches in the sibling checkout. The staged native build is for
comparison only; the bundle does not ship those C++ plugins.

Current smoke timings at 48 kHz and 64-frame blocks, measured through Python
ctypes over 4,096 blocks at default controls:

| Kernel | Median callback |
|---|---|
| Tremolo | 1.58 us |
| Gate | 0.77 us |
| EQ at defaults | 0.87 us |
| EQ with all six sections active | 1.78 us |
| PowerStage2 at defaults | 28.7 us |

At 48 kHz the whole chain has 0.67, 1.33, 2.67 or 5.33 ms for 32, 64, 128 or
256 frames respectively. These are smoke tests, not real-time guarantees.
They include Python dispatch and do not establish worst-case latency.

## Upstream findings

Nine independent patches are in `upstream/` and were submitted as pull requests
to `rerdavies/ToobAmp`. No merge has been verified. Each was tested locally
with isolated original-versus-patched excerpts; none has run the full upstream
test suite.

* [PR 94](https://github.com/rerdavies/ToobAmp/pull/94): `ToobTremolo.cpp` forced
  GCC `O0` even in release builds. With GCC `-O3` and constant depth, removing
  that override reduced mean time from 1,338 to 728 ns per 64 frames in one
  100,000-block run. The sampled checksum matched.
* [PR 95](https://github.com/rerdavies/ToobAmp/pull/95): `ToobNoiseGate::Mix`
  checked signed samples during hold. After an opening pulse, a steady -0.125
  signal above the closing threshold decayed to -0.12034 by frame 64. Checking
  magnitude kept the output at -0.125.
* [PR 96](https://github.com/rerdavies/ToobAmp/pull/96): Both EQ templates
  defaulted low cut to 0 Hz outside the logarithmic range. The patch uses
  20 Hz, matching the minimum and the OFF scale point.
* [PR 97](https://github.com/rerdavies/ToobAmp/pull/97): Stereo Tone reused the
  left shelving filter history for the right channel, leaking a left impulse
  into the right output. The patch gives each side independent history.
* [PR 98](https://github.com/rerdavies/ToobAmp/pull/98): Automated delay time
  changes reallocated the delay line in the audio callback. Reserving the
  maximum length in `Activate` keeps allocations out of `Run`.
* [PR 99](https://github.com/rerdavies/ToobAmp/pull/99): Duplicate registrations
  exposed repeated recorders, loopers and tremolo UIs under one descriptor.
  The patch registers each descriptor once.
* [PR 100](https://github.com/rerdavies/ToobAmp/pull/100): Normalizing an
  all-zero impulse response divided by zero and produced NaNs. The patch
  returns early when the normalization value is zero.
* [PR 101](https://github.com/rerdavies/ToobAmp/pull/101): Stereo looper
  overdubbing read the left input into the right channel buffer. The patch
  uses `inR` for the right channel.
* [PR 102](https://github.com/rerdavies/ToobAmp/pull/102): The tuner pitch
  history compared the current pitch with itself, accepting every detection,
  and used `fmod` across the C boundary. The patch compares against the previous
  value with `std::remainder`.

## Why Blood, and how to decide whether to continue

The upstream manifest has 34 plugin descriptors. Native C ABI exports let us
port effects independently. Ownership checks and allocation budgets help catch
audio-thread mistakes. Blood is pre-alpha, so pin the toolchain and repeat
numerical and timing checks when upgrading. Keep specialized FFT and neural
inference code native until a comparison supports replacing it.

Next measure matching optimized builds on x86-64 and Raspberry Pi ARM64 with
identical inputs, automation and block sizes. Check numerical error, time
spent calculating coefficients per block, denormals, SIMD, callback overhead,
allocations, locks, tail latency and sustained dropouts. Proposed targets:
within 10% of optimized C++ CPU usage, effect-specific numerical tolerances,
and no additional dropouts at 48 kHz / 64 frames. These targets remain open.
No ARM64 target has been available locally, and the local Clang version triggers
Blood's loop-vectorization warning.

## License

MIT. See [LICENSE.md](LICENSE.md). DSP adapted from code copyright Robin E. R.
Davies, including the 2025 parametric EQ. The NAM tone stack constants derive
from NeuralAmpModelerPlugin under MIT; see [LICENSE-NAM.txt](LICENSE-NAM.txt).
The upstream project and this port are independently maintained.
