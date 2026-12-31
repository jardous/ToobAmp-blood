"""Exercise the actual shared library through the LV2 ABI without a DAW."""

import ctypes as c
import math
import statistics
import time
import unittest

P, U, F = c.c_void_p, c.c_uint32, c.c_float


class Descriptor(c.Structure):
    """LV2 core callback table, in ABI order."""

    _fields_ = [
        ("uri", c.c_char_p),
        ("create", c.CFUNCTYPE(P, P, c.c_double, P, P)),
        ("connect", c.CFUNCTYPE(None, P, U, P)),
        ("activate", c.CFUNCTYPE(None, P)),
        ("run", c.CFUNCTYPE(None, P, U)),
        ("deactivate", P),
        ("cleanup", c.CFUNCTYPE(None, P)),
        ("extension", P),
    ]


plugin = c.CDLL("build/ToobAmp-blood.lv2/toob.so")
plugin.lv2_descriptor.restype = c.POINTER(Descriptor)


def render(kind, controls, signal, block=64, inplace=False, fs=48000, bench=False):
    """Process a stream with fixed host buffers and fresh instance state."""
    d = plugin.lv2_descriptor(kind).contents
    h = d.create(c.byref(d), fs, None, None)
    if not h:
        raise ValueError(fs)
    try:
        src = (F * block)()
        dst = src if inplace else (F * block)()
        ports = [src, dst] + [F(v) for v in controls]
        for i, port in enumerate(ports):
            d.connect(h, i, c.byref(port))
        d.activate(h)
        run = d.run
        run(h, 0)
        out = []
        times = []
        for i in range(0, len(signal), block):
            chunk = signal[i:i + block]
            src[:len(chunk)] = chunk
            start = time.perf_counter_ns()
            run(h, len(chunk))
            times.append(time.perf_counter_ns() - start)
            out.extend(dst[:len(chunk)])
        if bench:
            print(f"kind={kind} frames={block} blocks={len(times)} "
                  f"median_ns={statistics.median(times)} max_ns={max(times)}")
        return out
    finally:
        d.cleanup(h)


class Effects(unittest.TestCase):
    """Check reference responses, continuity, aliasing and control boundaries."""

    def test_descriptors(self):
        """Validate enumeration and unsupported rates."""
        self.assertFalse(plugin.lv2_descriptor(22))
        with self.assertRaises(ValueError):
            render(0, [], [], fs=0)

    def test_utilities(self):
        """Verify mute, delay feedback, dry phaser and the neutral tone shelf."""
        self.assertEqual(render(3, [-60], [1] * 64), [0] * 64)
        self.assertAlmostEqual(render(3, [6], [1])[0], 10 ** 0.3, places=5)
        out = render(4, [5, 100, 50], [1] + [0] * 720)
        self.assertEqual([out[i] for i in (0, 240, 480, 720)], [1, 1, 0.25, 0.0625])
        signal = [1] + [0] * 1023
        self.assertEqual(render(5, [1, 0], signal), signal)
        self.assertNotEqual(render(5, [1, 1], signal), signal)
        self.assertEqual(render(6, [0, 0], signal), signal)

    def test_filters(self):
        """Neutral EQ and input controls pass audio, active filters change it."""
        signal = [1] + [0] * 511
        for kind, settings in [(15, [8, 4, 5]), (17, [10]), (18, [90, 3, 1200, 6000])]:
            neutral = [30, 0, 1300, 13000] if kind == 18 else []
            self.assertEqual(render(kind, neutral, signal), signal)
            self.assertNotEqual(render(kind, settings, signal), signal)
        self.assertEqual(render(18, [30, 0, 1300, 13000, 0, -80], [1e-6] * 512), [0] * 512)
        cab = render(19, [30, 0, 1300, 13000, 0, 1, 8000], signal)
        self.assertEqual(cab[:4], [0.5, 0, 0, 0.5])

    def test_ambience(self):
        """Check delayed energy, stereo spread and silence after clearing tails."""
        for kind in (11, 12, 13, 14):
            d = plugin.lv2_descriptor(kind).contents
            h = d.create(c.byref(d), 48000, None, None)
            self.assertTrue(h)
            try:
                n = 8192
                src, l, r, zero = [(F * n)() for _ in range(4)]
                src[0] = 1
                ports = [src, l] if kind == 12 else [src, l, zero, r] if kind == 14 else [src, l, r]
                for i, port in enumerate(ports):
                    d.connect(h, i, c.byref(port))
                d.activate(h)
                d.run(h, n)
                self.assertGreater(max(map(abs, l[1:])), 0.0001)
                if kind != 12:
                    self.assertGreater(max(map(abs, r[1:])), 0.0001)
                    self.assertNotEqual(l[1:], r[1:])
                src[0] = 0
                d.activate(h)
                d.run(h, n)
                self.assertEqual(list(l), list(zero))
            finally:
                d.cleanup(h)

    def test_stereo(self):
        """Keep right-channel history independent, including in-place and after reset."""
        for kind, params in [(7, [0, -1, 0, 1, 1, 1]), (8, [2, 1, 0, 1]),
                             (9, [500, 12, 1, 2000, 6, 1]), (10, [-0.5, 0]), (16, [6, 5, 4, 0])]:
            d = plugin.lv2_descriptor(kind).contents
            h = d.create(c.byref(d), 48000, None, None)
            self.assertTrue(h)
            try:
                left = (F * 512)(1)
                right = (F * 512)()
                ports = [left, left, right, right] + [F(v) for v in params]
                for i, port in enumerate(ports):
                    d.connect(h, i, c.byref(port))
                d.activate(h)
                d.run(h, 512)
                self.assertGreater(max(map(abs, left)), 0)
                self.assertEqual(list(right), [0] * 512)
                d.activate(h)
                left[:] = [0] * 512
                right[0] = 1
                d.run(h, 512)
                self.assertEqual(list(left), [0] * 512)
                self.assertGreater(max(map(abs, right)), 0)
            finally:
                d.cleanup(h)

    def test_gate(self):
        """A negative peak between thresholds refreshes hold without retriggering."""
        controls = [-12, -12, -60, 1, 1, 10]
        for sign in (-1, 1):
            data = [sign] * 48 + [sign * 0.125] * 200 + [0.01] * 600
            out = render(1, controls, data)
            self.assertEqual(out[0], 0)
            self.assertEqual(out[48:248], data[48:248])
            self.assertAlmostEqual(out[295], 0.01)
            self.assertLess(out[296], 0.01 * 0.999)
            self.assertEqual(out[-1], 0)

    def test_tremolo(self):
        """Compare a full LFO cycle with the arctangent shape formula."""
        out = render(0, [4, 1, 0.5], [1] * 12000)
        scale = math.tau * 10 ** -0.75
        bottom = math.atan(-scale / 2)
        for i, sample in enumerate(out):
            lfo = 0.25 + 0.75 * math.sin(math.tau * i / 12000)
            ref = (math.atan(scale * lfo) - bottom) / (math.atan(scale) - bottom)
            self.assertAlmostEqual(sample, ref, delta=1e-6)

    def test_bell(self):
        """Measure settled gain at the center frequency."""
        data = [math.sin(math.tau * i / 48) for i in range(4800)]
        for gain in (-12, 0, 12):
            out = render(2, [1000, gain, 1, 3000, 0, 1], data)
            self.assertAlmostEqual(max(out[-480:]), 10 ** (gain / 20), delta=1e-5)

    def test_shelves_and_cuts(self):
        """Check DC, Nyquist, and the bypass endpoints for both filter pairs."""
        bells = [400, 0, 1, 2000, 0, 1]
        dc = [1] * 9600
        alternating = [-1, 1] * 4800
        shelves = bells + [120, 6, 2000, -6]
        self.assertAlmostEqual(render(2, shelves, dc)[-1], 10 ** 0.3, places=5)
        self.assertAlmostEqual(render(2, shelves, alternating)[-1], 10 ** -0.3, places=5)
        cuts = bells + [120, 0, 2000, 0, 80, 12000]
        for signal in (dc, alternating):
            self.assertAlmostEqual(render(2, cuts, signal)[-1], 0, places=5)
            self.assertEqual(render(2, [], signal), signal)
        gain = bells + [120, 0, 2000, 0, 20, 21000, 6]
        self.assertAlmostEqual(render(2, gain, dc)[-1], 10 ** 0.3, places=5)

    def test_harmonic(self):
        """Low and high bands must peak a half cycle apart."""
        controls = [4, 1, 0, 1]
        bass = render(0, controls, [1] * 12000)
        treble = render(0, controls, [-1, 1] * 6000)
        self.assertGreater(bass[3000], 0.9)
        self.assertAlmostEqual(bass[9000], 0, places=5)
        self.assertGreater(abs(treble[9000]), 0.9)
        self.assertAlmostEqual(treble[3000], 0, places=5)

    def test_tonestack(self):
        """Check passive, Baxandall and gain behavior of the tone stack kernel."""
        impulse = [1] + [0] * 255
        neutral = render(20, [0.5, 0.5, 0.5, 0, 0], impulse)
        quiet = render(20, [0.5, 0.5, 0.5, 0, -40], impulse)
        for a, b in zip(neutral, quiet):
            self.assertAlmostEqual(b, a * 0.01, delta=1e-5)
        active = render(20, [0.5, 0.5, 0.5, 2, 0], impulse)
        self.assertAlmostEqual(active[0], 0.99017, places=4)
        self.assertNotEqual(neutral[1:], active[1:])
        bass = render(20, [1, 0.5, 0.5, 0, 0], impulse)
        self.assertNotEqual(neutral[:8], bass[:8])
        self.assertEqual(render(20, [0.5, 0.5, 0.5, 0, 0], impulse, 17, True),
                         neutral)

    def test_powerstage(self):
        """Check PowerStage2 gain, filters, sag, master and chunk invariance."""
        neutral = [0, 30, 19000, 0, 0, 0, 0, 30, 19000, 0, 0, 0, 1,
                   0, 30, 19000, 0, 0, 0, 1, 0, 0, 0, 13]
        signal = [0.2 * math.sin(i / 7) for i in range(6000)]
        out = render(21, neutral, signal)
        self.assertTrue(all(math.isfinite(v) for v in out))
        self.assertGreater(max(map(abs, out[5000:])), 0.01)
        for controls in (
                neutral[:4] + [0.7] + neutral[5:],
                neutral[:3] + [1] + neutral[4:],
                neutral[:1] + [120, 4000] + neutral[3:],
                neutral[:12] + [0] + neutral[13:],
                neutral[:19] + [0] + neutral[20:],
                neutral[:20] + [0.8, 0.7] + neutral[22:],
                neutral[:22] + [-6] + neutral[23:]):
            changed = render(21, controls, signal)
            self.assertNotEqual(out[5000:], changed[5000:])
        a = render(21, neutral, signal, 32, False, 32000)
        b = render(21, neutral, signal, 127, True, 32000)
        self.assertEqual(a, b)
        self.assertLess(max(map(abs, a)), 10)

    def test_blocks(self):
        """Chunk boundaries and port aliasing must leave results unchanged."""
        data = [math.sin(i / 10) for i in range(2049)]
        for kind, controls in enumerate(([2, 0.7, 1], [-10, -6, -60, 5, 1, 20],
                                         [900, 12, 0.5, 20000, -6, 2])):
            a = render(kind, controls, data, 32, False, 32000)
            b = render(kind, controls, data, 127, True, 32000)
            self.assertEqual(a, b)
            self.assertLess(max(map(abs, a)), 10)


if __name__ == "__main__":
    result = unittest.main(exit=False)
    if not result.result.wasSuccessful():
        raise SystemExit(1)
    for k in range(3):
        render(k, [], [0.25] * (4096 * 64), bench=True)
    render(2, [400, 3, 1, 2000, -4, 2, 120, 3, 3000, -2, 80, 12000, 1],
           [0.25] * (4096 * 64), bench=True)
    render(21, [0, 30, 19000, 0, 0, 0, 0, 30, 19000, 0, 0, 0, 1,
                0, 30, 19000, 0, 0, 0, 1, 0, 0, 0, 13],
           [0.25] * (4096 * 64), bench=True)
