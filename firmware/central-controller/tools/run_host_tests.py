"""Compile and exercise the production Central core/codec on PC. No board I/O."""
from pathlib import Path
import os
import shutil
import subprocess
import sys

project = Path(__file__).resolve().parents[1]
out = project / ".pio" / "central-completion"
out.mkdir(parents=True, exist_ok=True)
compiler = shutil.which("g++")
if compiler is None:
    sys.exit("g++ not found. Install a C++17 host compiler and add it to PATH.")
json_headers = project / ".pio/libdeps/central_yolo_uno_s3/ArduinoJson/src"
if not json_headers.exists():
    sys.exit("Build the PlatformIO environment first to resolve ArduinoJson 6.21.5.")
exe = out / ("test_central.exe" if os.name == "nt" else "test_central")
command = [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
           "-I" + str(project / "include"), "-I" + str(json_headers),
           str(project / "src/protocol.cpp"), str(project / "src/central.cpp"),
           str(project / "test/test_central.cpp"), "-o", str(exe)]
compiled = subprocess.run(command, capture_output=True, text=True)
if compiled.returncode:
    (out / "host-tests.log").write_text(compiled.stdout + compiled.stderr, encoding="utf-8")
    print(compiled.stdout + compiled.stderr)
    sys.exit(compiled.returncode)
result = subprocess.run([str(exe)], capture_output=True, text=True)
(out / "host-tests.log").write_text(result.stdout + result.stderr, encoding="utf-8")
print(result.stdout + result.stderr, end="")
sys.exit(result.returncode)
