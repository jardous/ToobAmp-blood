# ToobAmp-blood

Experimental Linux LV2 port of [Robin E. R. Davies' ToobAmp](https://github.com/rerdavies/ToobAmp/tree/7cc3bd89b6ec7b652288421f86d135f0192c1d75).
Blood implements the DSP. A small C adapter exports LV2 descriptors, validates
controls and handles host buffers. Separate URIs let you compare both versions
in the same host. Upstream presets and sessions do not transfer automatically.

## What works

| Mono plugin | Implemented | Remaining |
|---|---|---|
| Tremolo | Normal and harmonic modes, 144/632 Hz split, sine LFO, arctangent shape, 100 ms depth ramp | Stereo, LFO display |
| Gate | Threshold, hysteresis, reduction, attack, hold, release | Level and trigger meters |
| EQ | Two bells, low and high shelves, both cuts, smoothed output gain | Stereo, response display |

Gate levels and EQ gain are in dB, envelope times in ms, frequencies in Hz.
The low and high cuts are off at 20 and 21000 Hz respectively. Set harmonic
to 1 to modulate bass and treble in opposite phases.
Gate attack and release use geometric gain ramps with explicit sample counts.
The tremolo uses double precision phase. EQ limits each center frequency to
49% of the sample rate and flushes very small filter tails. Expect numerical
differences from upstream. Use host controls. No custom UI is bundled.

## Build and test

Use Blood 0.0.28, a compatible Clang, GNU Make 4.3+, a C11 compiler, Python 3,
LV2 headers and `lv2_validate` with its validator dependencies.
Blood warns of a loop-vectorization miscompile with local Clang 23.1.5.
Prefer Clang 23.1.8+ or another unaffected supported compiler via `BLOOD_CC`.

```sh
make check
```

The bundle is `build/ToobAmp-blood.lv2`. To try it locally, copy that directory
into `~/.lv2/` and rescan your host for `TooB Blood`. No PiPedal files are required.

`make check` builds the library, runs Blood check, lint and native tests, validates
the manifest, and loads the compiled plugin via Python ctypes. Tests cover
negative peaks, release timing, a full tremolo cycle, EQ gain, block boundaries,
in-place processing, and invalid rates. A Blood budget test requires zero heap
allocations and buffer copies in the exercised kernels. That test excludes the
host and ABI. Separate audio ports require a copy into the output buffer.

## Upstream findings

Three independent patches are in `upstream/`. To reproduce the isolated tests
with Git and GCC, from the project root:

```sh
git clone https://github.com/rerdavies/ToobAmp.git build/reference
git -C build/reference switch -c fix/gate-polarity 7cc3bd8
git -C build/reference apply < upstream/0001-Keep*.patch
git -C build/reference commit -am 'Test gate fix'
git -C build/reference switch -c perf/tremolo 7cc3bd8
git -C build/reference apply < upstream/0001-Allow*.patch
git -C build/reference commit -am 'Test tremolo fix'
python3 compare.py build/reference
```

* [PR 95](https://github.com/rerdavies/ToobAmp/pull/95): `ToobNoiseGate::Mix` checked signed samples during hold. After an opening
  pulse, a steady -0.125 signal above the closing threshold decayed to -0.12034
  by frame 64. Checking magnitude kept the output at -0.125.
* [PR 94](https://github.com/rerdavies/ToobAmp/pull/94): `ToobTremolo.cpp` forced GCC `O0` even in release builds. With GCC `-O3`
  and constant depth, removing that override reduced mean time from 1,338 to
  728 ns per 64 frames in one 100,000-block run. The sampled checksum matched.
* [PR 96](https://github.com/rerdavies/ToobAmp/pull/96): Both EQ templates
  defaulted low cut to 0 Hz outside the logarithmic range. The patch uses
  20 Hz, matching the minimum and the OFF scale point.

`compare.py` compiles the original processing functions with stub ports.
The full upstream build stopped at the missing Catch2 dependency in lv2cairo.
These results cover isolated routines only.

## Why Blood, and how to decide whether to continue

The upstream suite has 28 plugins. Native C ABI exports let us port effects
independently. Ownership checks and allocation budgets help catch audio-thread
mistakes. Blood is pre-alpha, so pin the toolchain and repeat numerical and
timing checks when upgrading. Keep specialized FFT and neural inference code
native until a comparison supports replacing it.

At 48 kHz, the **whole chain** has 0.67, 1.33, 2.67 or 5.33 ms for 32, 64,
128 or 256 frames respectively. In a local 4,096-block smoke test at 64 frames,
median callback times including Python dispatch were 1.57, 0.76 and 0.89 µs
for tremolo, gate and EQ at defaults. Enabling all six EQ sections raised
the EQ median to 1.73 µs. These figures cannot be compared directly to the
isolated C++ loop. They do not establish worst-case latency.

Next measure matching optimized builds on x86-64 and Raspberry Pi ARM64 with
identical inputs, automation and block sizes. Check numerical error, time
spent calculating coefficients per block, denormals, SIMD, callback overhead,
allocations, locks, tail latency and sustained dropouts. Proposed targets:
within 10% of optimized C++ CPU usage, effect-specific numerical tolerances,
and no additional dropouts at 48 kHz / 64 frames. These targets remain open.

Finish the three effects before moving to delay, chorus, flanger, tone stack
and reverb. Convolution, loopers, neural models and the GUI remain outside
this first milestone.

## License

MIT. See [LICENSE.md](LICENSE.md). DSP adapted from code copyright Robin E. R.
Davies, including the 2025 parametric EQ. The upstream project and this port
are independently maintained.
