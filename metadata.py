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
ttl = """@prefix lv2: <http://lv2plug.in/ns/lv2core#> .
@prefix doap: <http://usefulinc.com/ns/doap#> .
"""
header = ""
for index, (name, controls) in enumerate(effects.items()):
    uri = f"https://github.com/jardous/ToobAmp-blood#{name}"
    header += f'#define URI{index} "{uri}"\n'
    ports = []
    for i, direction in enumerate(["Input", "Output"]):
        ports.append(f'[ a lv2:AudioPort, lv2:{direction}Port ; lv2:index {i} ; '
                     f'lv2:symbol "{direction.lower()}" ; lv2:name "{direction}" ]')
    for i, (symbol, low, high, value) in enumerate(controls, 2):
        ports.append(f'[ a lv2:ControlPort, lv2:InputPort ; lv2:index {i} ; '
                     f'lv2:symbol "{symbol}" ; lv2:name "{symbol.replace("_", " ").title()}" ; '
                     f'lv2:minimum {low} ; lv2:maximum {high} ; lv2:default {value} ]')
    ttl += (f'<{uri}> a lv2:Plugin ; lv2:binary <toob.so> ; '
            f'doap:name "TooB Blood {name}" ; lv2:port ' + ",\n".join(ports) + " .\n")
header += "static const double limits[3][13][3] = {\n"
for controls in effects.values():
    header += "{" + ",".join(f"{{{lo},{hi},{d}}}" for _, lo, hi, d in controls) + "},\n"
Path("build/ports.h").write_text(header + "};\n")
(bundle / "manifest.ttl").write_text(ttl)
