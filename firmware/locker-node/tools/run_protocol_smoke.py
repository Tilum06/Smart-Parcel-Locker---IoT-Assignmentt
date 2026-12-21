"""Only the integration smoke; no full regression or board access."""
from pathlib import Path
import subprocess
import os
p = Path(__file__).resolve().parents[1]
c = p.parent / "central-controller"
out = p / ".pio/protocol-smoke"
out.mkdir(parents=True, exist_ok=True)
exe = out / ("smoke.exe" if os.name == "nt" else "smoke")
subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
    "-I" + str(p / "include"), "-I" + str(c / "include"),
    "-I" + str(c / ".pio/libdeps/central_yolo_uno_s3/ArduinoJson/src"),
    str(p.parent / "common/protocol.cpp"), str(c / "src/central.cpp"),
    str(p / "src/locker.cpp"), str(p / "test/espnow_smoke.cpp"), "-o", str(exe)], check=True)
subprocess.run([str(exe)], check=True)
