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
admin_suite = sys.argv[1:] == ['--admin-control']
filming_suite = sys.argv[1:] == ['--filming']
debug_suite = sys.argv[1:] == ['--debug']
if sys.argv[1:] and not (admin_suite or filming_suite or debug_suite):
    sys.exit('Usage: run_host_tests.py [--admin-control|--filming|--debug]')
test_name = 'test_debug' if debug_suite else 'test_filming' if filming_suite else 'test_admin_control' if admin_suite else 'test_central'
log_path = out / (test_name + '.log')
exe = out / (test_name + ('.exe' if os.name == 'nt' else ''))
command = [compiler, "-std=c++17", "-Wall", "-Wextra", "-Werror",
           "-I" + str(project / "include"), "-I" + str(json_headers),
           str(project / "src/protocol.cpp"), str(project / "src/central.cpp"),
           str(project / 'test' / (test_name + '.cpp')), "-o", str(exe)]
compiled = subprocess.run(command, capture_output=True, text=True)
if compiled.returncode:
    log_path.write_text(compiled.stdout + compiled.stderr, encoding="utf-8")
    print(compiled.stdout + compiled.stderr)
    sys.exit(compiled.returncode)
result = subprocess.run([str(exe)], capture_output=True, text=True)
log_path.write_text(result.stdout + result.stderr, encoding="utf-8")
print(result.stdout + result.stderr, end="")
sys.exit(result.returncode)
