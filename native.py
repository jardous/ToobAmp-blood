"""Stage the pinned upstream sources for native DSP and UI comparisons."""
from pathlib import Path
import shutil
import subprocess
import sys
import hashlib

ref = "7cc3bd89b6ec7b652288421f86d135f0192c1d75"
source = Path(sys.argv[1]).resolve()
stage = Path("build/native-src")
dest = Path("build/native")


def run(*args):
    """Log build steps and preserve the first failed command."""
    print("level=info command=", *args, flush=True)
    subprocess.run(args, check=True)


if not stage.exists():
    stage.mkdir(parents=True)
    run("git", "-C", source, "archive", "--format=tar", "-o",
        stage.resolve() / "src.tar", ref)
    run("tar", "-C", stage, "-xf", stage.resolve() / "src.tar")
    (stage / "src.tar").unlink()
    for name in ("lv2cairo", "NeuralAudio", "libsamplerate"):
        dep = Path("modules") / name
        actual = subprocess.check_output(["git", "-C", source / dep, "rev-parse", "HEAD"])
        pinned = subprocess.check_output(["git", "-C", source, "rev-parse", f"{ref}:{dep}"])
        if actual != pinned:
            raise ValueError(f"Unexpected revision for {dep}")
        shutil.copytree(source / dep, stage / dep, dirs_exist_ok=True,
                        ignore=shutil.ignore_patterns(".git", "build"))
    # Only the optional lv2cairo demo tests require Catch2.
    cairo = stage / "modules/lv2cairo/src/CMakeLists.txt"
    cairo.write_text(cairo.read_text().replace("add_subdirectory(test)", ""))
for patch in sorted(Path("upstream").glob("*.patch")):
    marker = stage / (patch.stem + ".applied")
    if not marker.exists():
        run("patch", "--batch", "--binary", "-p1", "-d", stage, "-i", patch.resolve())
        marker.touch()

model = stage / "modules/NeuralAudio"
if not (model / ".git").exists():
    model.rename(stage / "original-neural")
    run("git", "clone", "--no-checkout", "https://github.com/rerdavies/NeuralAudio.git", model)
    # Last upstream pin implementing the calibration API used by master.
    run("git", "-C", model, "checkout", "9209567567f0c8b31ffda1c0960d9e4b1debd5ae")
    run("git", "-C", model, "submodule", "update", "--init", "--recursive", "--depth", "1")
for neural in model.glob("*/CMakeLists.txt"):
    neural.write_text(neural.read_text().replace(" ${CMAKE_CURRENT_SOURCE_DIR} FILES", " FILES"))
cmake = stage / "src/CMakeLists.txt"
cmake.write_text(cmake.read_text().replace('include("${PROJECT_SOURCE_DIR}/CMakeUtil/OsVersion.cmake")', '')
                 .replace("Boost_USE_STATIC_LIBS ON", "Boost_USE_STATIC_LIBS OFF")
                 .replace("FLAC++.a FLAC.a ogg.a", "FLAC++ FLAC ogg")
                 .replace("-flto=auto", "-flto=2"))
if not Path("/usr/include/boost").exists():
    # Use the headers matching the system libraries without installing packages.
    url, digest = subprocess.check_output(["pacman", "-Sp", "--print-format", "%l %h", "boost"], text=True).split()
    archive = Path("build/boost.pkg.tar.zst")
    if not archive.exists():
        run("curl", "-fLsS", url, "-o", archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != digest:
        raise ValueError("Boost package checksum mismatch")
    if not Path("build/usr/include/boost").exists():
        run("tar", "-C", "build", "-xf", archive.resolve(), "usr/include")
    text = cmake.read_text()
    if "find_package(Boost CONFIG" in text:
        text = text[:text.index("if(CMAKE_VERSION VERSION_GREATER 3.30)")] + (
            'include_directories("${PROJECT_SOURCE_DIR}/../usr/include")\nset(Boost_LIBRARIES boost_iostreams)\n'
        ) + text[text.index("set(CMAKE_CXX_STANDARD 20)"):]
        cmake.write_text(text)
run("cmake", "-S", stage, "-B", dest, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
    "-DWARNINGS_ARE_ERRORS=OFF", "-DCMAKE_CXX_FLAGS=-include cstdint -include cstring -include algorithm -include limits -include cmath")
run("cmake", "--build", dest, "-j", "3", "--target", "ToobAmpArch", "ToobAmpUI", "NoiseGateTest")
