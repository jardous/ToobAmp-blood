"""Generate matching LV2 metadata, port tables and C control limits from one table."""

from pathlib import Path

bundle = Path("build/ToobAmp-blood.lv2")
bundle.mkdir(parents=True, exist_ok=True)

# Original 22 plugins keep their established port order: audio ports first,
# then input controls in the same order as the Blood kernel parameter array.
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

legacy = []
for name, controls in effects.items():
    stereo = name.endswith("Stereo") or name in ("Mix", "Freeverb")
    audio = []
    if name in ("Chorus", "FlangerStereo"):
        audio = [(0, "in", "in"), (1, "out", "out"), (2, "out", "output_r")]
    elif stereo:
        audio = [(0, "in", "in"), (1, "out", "out"),
                 (2, "in", "in_r"), (3, "out", "out_r")]
    else:
        audio = [(0, "in", "in"), (1, "out", "out")]
    ctrls = [(len(audio) + i, sym, lo, hi, d) for i, (sym, lo, hi, d) in enumerate(controls)]
    legacy.append({"name": name, "audio": audio, "controls": ctrls,
                   "outputs": [], "atom_in": None, "atom_out": None,
                   "state": False, "patch": []})

# Remaining 12 upstream descriptors use their exact upstream port indices.
new = [
    {"name": "SpectrumAnalyzer",
     "audio": [(0, "in", "in"), (1, "out", "out")],
     "controls": [(4, "minF", 10, 400, 60), (5, "maxF", 1000, 22000, 22000),
                  (6, "level", -30, 30, 0)],
     "outputs": [], "atom_in": 2, "atom_out": 3, "state": False,
     "patch": [("http://two-play.com/plugins/toob#spectrumResponse", "atom:Tuple")]},
    {"name": "Tuner",
     "audio": [(4, "in", "in"), (5, "out", "out")],
     "controls": [(1, "MUTE", 0, 1, 0), (2, "REFFREQ", 425, 455, 440),
                  (3, "THRESHOLD", -60, 0, -37)],
     "outputs": [(0, "FREQ", -1, 128, -1)],
     "atom_in": 6, "atom_out": 7, "state": False, "patch": []},
    {"name": "ConvolutionReverb",
     "audio": [(11, "in", "in"), (12, "out", "out")],
     "controls": [(0, "bypass", 0, 1, 1), (1, "time", 0.1, 30, 1.5),
                  (2, "direct_mix", -40, 40, 0), (3, "reverb_mix", -40, 40, -12),
                  (4, "predelay", -1, 1, -1), (5, "predelay_new", 1, 300, 1),
                  (6, "start", 1, 300, 1), (7, "stretch", 0.25, 2, 1),
                  (8, "decay", -1, 1, 0), (9, "tails", 0, 1, 1)],
     "outputs": [(10, "loading_state", 0, 5, 0)],
     "atom_in": 13, "atom_out": 14, "state": True,
     "patch": [("http://two-play.com/plugins/toob-impulse#impulseFile", "atom:Path")]},
    {"name": "ConvolutionReverbStereo",
     "audio": [(13, "in", "inL"), (14, "in", "inR"), (15, "out", "outL"), (16, "out", "outR")],
     "controls": [(0, "bypass", 0, 1, 1), (1, "time", 0.1, 30, 30),
                  (2, "direct_mix", -40, 40, 0), (3, "reverb_mix", -40, 40, -12),
                  (4, "width", 0, 1, 1), (5, "pan", -1, 1, 0),
                  (6, "predelay", -1, 1, -1), (7, "predelay_new", 1, 300, 1),
                  (8, "start", 1, 300, 1), (9, "stretch", 0.25, 2, 1),
                  (10, "decay", -1, 1, 0), (11, "tails", 0, 1, 1)],
     "outputs": [(12, "loading_state", 0, 5, 0)],
     "atom_in": 17, "atom_out": 18, "state": True,
     "patch": [("http://two-play.com/plugins/toob-impulse#impulseFile", "atom:Path")]},
    {"name": "CabIR",
     "audio": [(8, "in", "in"), (9, "out", "out")],
     "controls": [(0, "reverb_mix", -40, 20, -3), (1, "reverb_mix2", -40, 20, -3),
                  (2, "reverb_mix3", -40, 20, -3), (3, "time", 0.1, 10, 1.5),
                  (4, "direct_mix", -40, 20, -40), (5, "predelay", 0, 1, 0),
                  (6, "normalization_type", 0, 1, 0)],
     "outputs": [(7, "loading_state", 0, 5, 0)],
     "atom_in": 10, "atom_out": 11, "state": True,
     "patch": [("http://two-play.com/plugins/toob-cab-ir#impulseFile", "atom:Path"),
               ("http://two-play.com/plugins/toob-cab-ir#impulseFile2", "atom:Path"),
               ("http://two-play.com/plugins/toob-cab-ir#impulseFile3", "atom:Path")]},
    {"name": "NAM",
     "audio": [(14, "in", "in"), (15, "out", "out")],
     "controls": [(0, "inputGain", -40, 40, 0), (2, "outputGain", -40, 40, 0),
                  (3, "gate", -120, 0, -120), (5, "buffer", 0, 1, 0),
                  (6, "toneStack", 0, 3, 3), (7, "bass", 0, 10, 5),
                  (8, "mid", 0, 10, 5), (9, "treble", 0, 10, 5),
                  (10, "inputCalibrationMode", 0, 1, 1), (11, "calibration", -30, 12, -6),
                  (12, "outputCalibration", 0, 2, 0), (13, "version", 0, 1, 1)],
     "outputs": [(1, "inputGainOut", -35, 20, -35), (4, "gateOut", 0, 1, 0)],
     "atom_in": 16, "atom_out": 17, "state": True,
     "patch": [("http://two-play.com/plugins/toob-nam#modelFile", "atom:Path")]},
    {"name": "ML",
     "audio": [(12, "in", "in"), (13, "out", "out")],
     "controls": [(0, "trim", -30, 30, 0), (2, "model", -1, 32, -1),
                  (3, "gain", 0, 10, 3), (4, "master", -30, 30, 0),
                  (5, "bass", 0, 1, 0.5), (6, "mid", 0, 1, 0.5),
                  (7, "treble", 0, 1, 0.5), (8, "sag", 0, 1, 0),
                  (9, "sagd", 0, 1, 0), (10, "sagf", 5, 25, 13)],
     "outputs": [(1, "trimOut", -35, 10, -35), (11, "gainEnable", 0, 1, 0)],
     "atom_in": 14, "atom_out": 15, "state": True,
     "patch": [("http://two-play.com/plugins/toob-ml#modelFile", "atom:Path"),
               ("http://two-play.com/plugins/toob#frequencyResponseVector", "atom:Tuple")]},
    {"name": "Player",
     "audio": [(0, "in", "inl"), (1, "in", "inr"), (2, "out", "outl"), (3, "out", "outr")],
     "controls": [(6, "stop", 0, 1, 0), (7, "pause", 0, 1, 0), (8, "play", 0, 1, 0),
                  (9, "volIn", -40, 30, 0), (10, "panIn", -1, 1, 0),
                  (11, "volFile", -40, 30, 0), (12, "panFile", -1, 1, 0)],
     "outputs": [(13, "state", 0, 10, 0), (14, "position", 0, 1e38, 0),
                 (15, "duration", 0, 1e38, 0)],
     "atom_in": 4, "atom_out": 5, "state": True,
     "patch": [("http://two-play.com/plugins/toob-player#audioFile", "atom:Path"),
               ("http://two-play.com/plugins/toob-player#seek", "atom:Float")]},
    {"name": "RecordMono",
     "audio": [(9, "in", "in"), (10, "out", "out")],
     "controls": [(0, "stop", 0, 1, 0), (1, "record", 0, 1, 0),
                  (3, "play", 0, 1, 0), (6, "fformat", 0, 3, 0),
                  (7, "level", -60, 30, 0)],
     "outputs": [(2, "record_led", 0, 1, 0), (4, "play_led", 0, 1, 0),
                 (5, "record_time", 0, 1000000, 0), (8, "level_vu", -60, 20, -60)],
     "atom_in": 11, "atom_out": 12, "state": True,
     "patch": [("http://two-play.com/plugins/toob-record#audioFile", "atom:Path")]},
    {"name": "RecordStereo",
     "audio": [(9, "in", "in"), (10, "out", "out"),
               (13, "in", "inR"), (14, "out", "outR")],
     "controls": [(0, "stop", 0, 1, 0), (1, "record", 0, 1, 0),
                  (3, "play", 0, 1, 0), (6, "fformat", 0, 3, 0),
                  (7, "level", -60, 30, 0)],
     "outputs": [(2, "record_led", 0, 1, 0), (4, "play_led", 0, 1, 0),
                 (5, "record_time", 0, 1000000, 0), (8, "level_vu", -60, 20, -60)],
     "atom_in": 11, "atom_out": 12, "state": True,
     "patch": [("http://two-play.com/plugins/toob-record#audioFile", "atom:Path")]},
    {"name": "LooperOne",
     "audio": [(16, "in", "in"), (17, "out", "out"),
               (20, "in", "inR"), (21, "out", "outR")],
     "controls": [(0, "control", 0, 1, 0), (7, "tempo", 40, 240, 120),
                  (8, "timesig", 0, 5, 2), (9, "rec_count_in", 0, 2, 1),
                  (10, "trigger_level", -60, 0, -25), (12, "bars", 0, 32, 0),
                  (13, "rec_sync_option", 0, 1, 0), (14, "loop_end_option", 1, 2, 1),
                  (15, "level", -60, 30, 0)],
     "outputs": [(1, "record_led", 0, 1, 0), (2, "play_led", 0, 1, 0),
                 (3, "position", 0, 1, 0), (4, "loop_level", 0, 21, 0),
                 (5, "bar_led", 0, 1, 0), (6, "beat_led", 0, 1, 0),
                 (11, "trigger_led", 0, 1, 0)],
     "atom_in": 18, "atom_out": 19, "state": True, "patch": []},
    {"name": "LooperFour",
     "audio": [(39, "in", "in"), (40, "out", "out"),
               (43, "in", "inR"), (44, "out", "outR")],
     "controls": (
         [(7 * k + j, f"{sym}{k + 1}", lo, hi, d)
          for k in range(4)
          for j, (sym, lo, hi, d) in enumerate(
              [("control", 0, 1, 0), ("stop", 0, 1, 0), ("record", 0, 1, 0),
               ("play", 0, 1, 0)])]
         + [(30, "tempo", 40, 240, 120), (31, "timesig", 0, 5, 2),
            (32, "rec_count_in", 0, 2, 1), (33, "trigger_level", -60, 0, -25),
            (35, "bars", 0, 32, 0), (36, "rec_sync_option", 0, 1, 0),
            (37, "loop_end_option", 1, 2, 1), (38, "level", -60, 30, 0)]),
     "outputs": (
         [(7 * k + j, f"{sym}{k + 1}", 0, 1, 0)
          for k in range(4)
          for j, sym in ((3, "record_led"), (5, "play_led"), (6, "position"))]
         + [(28, "bar_led", 0, 1, 0), (29, "beat_led", 0, 1, 0),
            (34, "trigger_led", 0, 1, 0)]),
     "atom_in": 41, "atom_out": 42, "state": True, "patch": []},
]

plugins = legacy + new

ttl = """@prefix lv2: <http://lv2plug.in/ns/lv2core#> .
@prefix doap: <http://usefulinc.com/ns/doap#> .
@prefix ui: <http://lv2plug.in/ns/extensions/ui#> .
@prefix atom: <http://lv2plug.in/ns/ext/atom#> .
@prefix patch: <http://lv2plug.in/ns/ext/patch#> .
@prefix rdfs: <http://www.w3.org/2000/01/rdf-schema#> .
@prefix state: <http://lv2plug.in/ns/ext/state#> .
@prefix urid: <http://lv2plug.in/ns/ext/urid#> .
<https://github.com/jardous/ToobAmp-blood#Editor> a ui:X11UI ;
    ui:binary <editor.so> ; lv2:requiredFeature ui:parent, ui:idleInterface ;
    lv2:extensionData ui:idleInterface .
"""
seen_patch = set()
for p in plugins:
    for uri, range_type in p["patch"]:
        if uri in seen_patch:
            continue
        seen_patch.add(uri)
        ttl += (f'<{uri}> a lv2:Parameter ; rdfs:label "{uri.rsplit("#", 1)[-1]}" ; '
                f'rdfs:range {range_type} .\n')

max_controls = max(len(p["controls"]) for p in plugins)
max_outputs = max(len(p["outputs"]) for p in plugins)
header = (f"#define PLUGINS {len(plugins)}\n#define MAX_CONTROLS {max_controls}\n"
          f"#define MAX_OUTPUTS {max_outputs}\n")
entries = []
for index, p in enumerate(plugins):
    name = p["name"]
    uri = f"https://github.com/jardous/ToobAmp-blood#{name}"
    header += f'#define URI{index} "{uri}"\n'
    entries.append(f"ENTRY(URI{index})")
    ports_by_index = {}
    for idx, direction, symbol in p["audio"]:
        ports_by_index[idx] = (
            f'[ a lv2:AudioPort, lv2:{"Input" if direction == "in" else "Output"}Port ; '
            f'lv2:index {idx} ; lv2:symbol "{symbol}" ; lv2:name "{symbol}" ]')
    for idx, symbol, low, high, value in p["controls"]:
        ports_by_index[idx] = (
            f'[ a lv2:ControlPort, lv2:InputPort ; lv2:index {idx} ; '
            f'lv2:symbol "{symbol}" ; lv2:name "{symbol.replace("_", " ").title()}" ; '
            f'lv2:minimum {low} ; lv2:maximum {high} ; lv2:default {value} ]')
    for idx, symbol, low, high, value in p["outputs"]:
        ports_by_index[idx] = (
            f'[ a lv2:ControlPort, lv2:OutputPort ; lv2:index {idx} ; '
            f'lv2:symbol "{symbol}" ; lv2:name "{symbol.replace("_", " ").title()}" ; '
            f'lv2:minimum {low} ; lv2:maximum {high} ; lv2:default {value} ]')
    if p["atom_in"] is not None:
        ports_by_index[p["atom_in"]] = (
            f'[ a atom:AtomPort, lv2:InputPort ; lv2:index {p["atom_in"]} ; '
            'lv2:symbol "control" ; lv2:name "Control" ; atom:bufferType atom:Sequence ; '
            'atom:supports patch:Message ; lv2:designation lv2:control ]')
        ports_by_index[p["atom_out"]] = (
            f'[ a atom:AtomPort, lv2:OutputPort ; lv2:index {p["atom_out"]} ; '
            'lv2:symbol "notify" ; lv2:name "Notify" ; atom:bufferType atom:Sequence ; '
            'atom:supports patch:Message ; lv2:designation lv2:control ]')
    ports = [ports_by_index[i] for i in sorted(ports_by_index)]
    features = ""
    if p["atom_in"] is not None:
        features += " lv2:requiredFeature urid:map ;"
    if p["state"]:
        features += " lv2:extensionData state:interface ;"
    ttl += (f'<{uri}> a lv2:Plugin ; lv2:binary <toob.so> ; '
            'ui:ui <https://github.com/jardous/ToobAmp-blood#Editor> ; '
            f'doap:name "TooB Blood {name}" ;{features} lv2:port ' +
            ",\n".join(ports) + " .\n")

header += "#define ENTRIES " + ", ".join(entries) + "\n"
header += "static const char *const titles[] = {" + ",".join(f'"{p["name"]}"' for p in plugins) + "};\n"
header += f"static const char *const labels[PLUGINS][MAX_CONTROLS] = {{\n"
for p in plugins:
    header += "{" + ",".join(f'"{sym.replace("_", " ").title()}"' for _, sym, *_ in p["controls"]) + "},\n"
header += "};\n"
header += "static const unsigned count[] = {" + ",".join(str(len(p["controls"])) for p in plugins) + "};\n"
header += f"static const unsigned control_ports[PLUGINS][MAX_CONTROLS] = {{\n"
for p in plugins:
    header += "{" + ",".join(str(idx) for idx, *_ in p["controls"]) + "},\n"
header += "};\n"
header += f"static const double limits[PLUGINS][MAX_CONTROLS][3] = {{\n"
for p in plugins:
    header += "{" + ",".join(f"{{{lo},{hi},{d}}}" for _, _, lo, hi, d in p["controls"]) + "},\n"
header += "};\n"
header += "static const unsigned output_count[] = {" + ",".join(str(len(p["outputs"])) for p in plugins) + "};\n"
header += f"static const unsigned output_ports[PLUGINS][MAX_OUTPUTS] = {{\n"
for p in plugins:
    header += "{" + ",".join(str(idx) for idx, *_ in p["outputs"]) + "},\n"
header += "};\n"
header += f"static const double output_defaults[PLUGINS][MAX_OUTPUTS] = {{\n"
for p in plugins:
    header += "{" + ",".join(f"{d}" for _, _, _, _, d in p["outputs"]) + "},\n"
header += "};\n"
header += "static const int audio_in_l[] = {" + ",".join(
    str(next(i for i, d, _ in p["audio"] if d == "in")) for p in plugins) + "};\n"
header += "static const int audio_out_l[] = {" + ",".join(
    str(next(i for i, d, _ in p["audio"] if d == "out")) for p in plugins) + "};\n"
header += "static const int audio_in_r[] = {" + ",".join(
    str([i for i, d, _ in p["audio"] if d == "in"][1]
        if len([i for i, d, _ in p["audio"] if d == "in"]) > 1 else -1)
    for p in plugins) + "};\n"
header += "static const int audio_out_r[] = {" + ",".join(
    str([i for i, d, _ in p["audio"] if d == "out"][1]
        if len([i for i, d, _ in p["audio"] if d == "out"]) > 1 else -1)
    for p in plugins) + "};\n"
header += "static const int atom_in[] = {" + ",".join(
    str(p["atom_in"] if p["atom_in"] is not None else -1) for p in plugins) + "};\n"
header += "static const int atom_out[] = {" + ",".join(
    str(p["atom_out"] if p["atom_out"] is not None else -1) for p in plugins) + "};\n"
Path("build/ports.h").write_text(header)
(bundle / "manifest.ttl").write_text(ttl)
