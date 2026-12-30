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
        self.assertFalse(plugin.lv2_descriptor(3))
        with self.assertRaises(ValueError):
            render(0, [], [], fs=0)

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
