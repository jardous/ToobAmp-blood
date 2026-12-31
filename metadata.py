"""Generate matching LV2 metadata and C control limits from a single table."""

from pathlib import Path

bundle = Path("build/ToobAmp-blood.lv2")
bundle.mkdir(parents=True, exist_ok=True)
effects = {
    "Tremolo": [("rate", 0.1, 15, 4), ("depth", 0, 1, 0.5), ("shape", 0, 1, 0),
                ("harmonic", 0, 1, 0)],
    "Gate": [("threshold", -120, 0, -90), ("hysteresis", -30, 0, -6),
             ("reduction", -60, -6, -60), ("attack", 1, 500, 1),
             ("hold", 1, 100, 100), ("release", 10, 1000, 330)],
    "EQ": [(f"{name}_{band}", low, high, value)
           for band, hz in [(1, 400), (2, 3000)]
           for name, low, high, value in [("frequency", 20, 20000, hz),
                                          ("gain", -24, 24, 0), ("q", 0.1, 20, 1)]] + [
               ("low_shelf_hz", 30, 450, 120), ("low_shelf_db", -15, 15, 0),
               ("high_shelf_hz", 1000, 16000, 2000), ("high_shelf_db", -15, 15, 0),
               ("low_cut_hz", 20, 350, 20), ("high_cut_hz", 3000, 21000, 21000),
               ("output_db", -40, 30, 0)],
}
effects.update({
    "Volume": [("volume", -60, 30, 0)],
    "Delay": [("delay_ms", 5, 3000, 340), ("level", 0, 100, 27), ("feedback", 0, 100, 39)],
    "Phaser": [("rate", 0.1, 6, 1.4), ("wet", 0, 1, 1)],
    "Tone": [("tone", -1, 1, 0), ("gain", -40, 30, 0)],
    "Mix": [("trim_l", -60, 30, 0), ("pan_l", -1, 1, -1), ("trim_r", -60, 30, 0),
            ("pan_r", -1, 1, 1), ("phase_l", 0, 1, 1), ("phase_r", 0, 1, 1)],
})
for base in ("Tremolo", "EQ", "Tone"):
    effects[base + "Stereo"] = effects[base]
effects["Chorus"] = [("rate", 0, 1, 0.4), ("depth", 0, 1, 0.5), ("wet", 0, 1, 1)]
effects["Flanger"] = [("manual", 0, 1, 0.5), ("depth", 0, 1, 0.5), ("rate", 0, 1, 0.4),
                      ("resonance", -0.9, 0.9, 0.3), ("wet", 0, 1, 0.5)]
effects["FlangerStereo"] = effects["Flanger"]
effects["Freeverb"] = [("bypass", 0, 1, 0), ("wet", 0, 1, 0.35), ("room", 0, 1, 0.75),
                       ("damping", 0, 1, 0.25), ("tails", 0, 1, 1)]
effects["ThreeBand"] = [(s, 0, 10, 5) for s in ("bass", "mid", "treble")] + [("gain", -40, 30, 0)]
effects["ThreeBandStereo"] = effects["ThreeBand"]
effects["GraphicEQ"] = [(f"gain_{100 << j}hz", -15, 15, 0) for j in range(7)] + [("level", -30, 30, 0)]
front = [("low_cut", 30, 300, 60), ("bright", 0, 20, 0), ("bright_hz", 1000, 5000, 1300),
         ("high_cut", 2000, 13000, 13000), ("trim", -30, 30, 0)]
effects["InputStage"] = front + [("threshold", -120, 0, -120)]
effects["CabSim"] = front + [("comb", 0, 1, 0.32), ("comb_hz", 1000, 10000, 8000)]
effects["ToneStack"] = [("bass", 0, 1, 0.5), ("mid", 0, 1, 0.5),
                        ("treble", 0, 1, 0.5), ("ampmodel", 0, 2, 0),
                        ("gain", -40, 30, 0)]

effects["PowerStage2"] = [
    ("trim1", -20, 20, 0), ("locut1", 30, 300, 30), ("hicut1", 1000, 19000, 19000),
    ("shape1", 0, 1, 0), ("gain1", 0, 1, 0), ("bias1", -2, 2, 0),
    ("trim2", -20, 20, 0), ("locut2", 30, 300, 30), ("hicut2", 1000, 19000, 19000),
    ("shape2", 0, 1, 0), ("gain2", 0, 1, 0), ("bias2", -2, 2, 0),
    ("gain2_enable", 0, 1, 1),
    ("trim3", -20, 20, 0), ("locut3", 30, 300, 30), ("hicut3", 1000, 19000, 19000),
    ("shape3", 0, 1, 0), ("gain3", 0, 1, 0), ("bias3", -2, 2, 0),
    ("gain3_enable", 0, 1, 1),
    ("sag", 0, 1, 0), ("sagd", 0, 1, 0), ("master", -60, 30, 0),
    ("sagf", 5, 25, 13),
]

ttl = """@prefix lv2: <http://lv2plug.in/ns/lv2core#> .
@prefix doap: <http://usefulinc.com/ns/doap#> .
@prefix ui: <http://lv2plug.in/ns/extensions/ui#> .
<https://github.com/jardous/ToobAmp-blood#Editor> a ui:X11UI ;
    ui:binary <editor.so> ; lv2:requiredFeature ui:parent, ui:idleInterface ;
    lv2:extensionData ui:idleInterface .
"""
max_controls = max(len(v) for v in effects.values())
header = f"#define PLUGINS {len(effects)}\n#define MAX_CONTROLS {max_controls}\n"
entries = []
audio_counts = []
for index, (name, controls) in enumerate(effects.items()):
    uri = f"https://github.com/jardous/ToobAmp-blood#{name}"
    header += f'#define URI{index} "{uri}"\n'
    stereo = name.endswith("Stereo") or name in ("Mix", "Freeverb")
    entries.append(f"ENTRY(URI{index})")
    ports = []
    for i, direction in enumerate(["Input", "Output"]):
        ports.append(f'[ a lv2:AudioPort, lv2:{direction}Port ; lv2:index {i} ; '
                     f'lv2:symbol "{direction.lower()}" ; lv2:name "{direction}" ]')
    if name in ("Chorus", "FlangerStereo"):
        ports.append('[ a lv2:AudioPort, lv2:OutputPort ; lv2:index 2 ; lv2:symbol "output_r" ; lv2:name "Output Right" ]')
    elif stereo:
        for i, direction in enumerate(["Input", "Output"], 2):
            ports.append(f'[ a lv2:AudioPort, lv2:{direction}Port ; lv2:index {i} ; '
                         f'lv2:symbol "{direction.lower()}_r" ; lv2:name "{direction} Right" ]')
    audio_counts.append(str(len(ports)))
    for i, (symbol, low, high, value) in enumerate(controls, len(ports)):
        ports.append(f'[ a lv2:ControlPort, lv2:InputPort ; lv2:index {i} ; '
                     f'lv2:symbol "{symbol}" ; lv2:name "{symbol.replace("_", " ").title()}" ; '
                     f'lv2:minimum {low} ; lv2:maximum {high} ; lv2:default {value} ]')
    ttl += (f'<{uri}> a lv2:Plugin ; lv2:binary <toob.so> ; '
            'ui:ui <https://github.com/jardous/ToobAmp-blood#Editor> ; '
            f'doap:name "TooB Blood {name}" ; lv2:port ' + ",\n".join(ports) + " .\n")
header += "#define ENTRIES " + ", ".join(entries) + "\n"
header += "static const unsigned audio[] = {" + ",".join(audio_counts) + "};\n"
header += "static const char *const titles[] = {" + ",".join(f'"{n}"' for n in effects) + "};\n"
header += f"static const char *const labels[PLUGINS][MAX_CONTROLS] = {{\n"
for controls in effects.values():
    header += "{" + ",".join(f'"{symbol.replace("_", " ").title()}"' for symbol, *_ in controls) + "},\n"
header += "};\n"
header += "static const unsigned count[] = {" + ",".join(str(len(v)) for v in effects.values()) + "};\n"
header += f"static const double limits[PLUGINS][MAX_CONTROLS][3] = {{\n"
for controls in effects.values():
    header += "{" + ",".join(f"{{{lo},{hi},{d}}}" for _, lo, hi, d in controls) + "},\n"
Path("build/ports.h").write_text(header + "};\n")
(bundle / "manifest.ttl").write_text(ttl)
