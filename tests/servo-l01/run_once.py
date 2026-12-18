"""Run one unloaded servo test and verify the firmware command log."""

import argparse
import time

import serial


def expect(port, expected, timeout=3):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        line = port.readline().decode("ascii", errors="replace").strip()
        if not line:
            continue
        print(line, flush=True)
        if line == expected:
            return
        if line.startswith(("ERROR", "REJECTED", "COMMAND", "DONE", "SERVO_")):
            raise RuntimeError(f"Expected {expected!r}, got {line!r}")
    raise TimeoutError(f"No reply matching {expected!r}")


def run(port, dual=False):
    outputs = [("L01", 7)]
    if dual:
        outputs.append(("L02", 9))

    def check_idle():
        port.write(b"STATUS\n")
        for name, pin in outputs:
            expect(port, f"SERVO_{name} GPIO={pin} IDLE")

    port.reset_input_buffer()
    check_idle()
    # Verify the number of channels before requesting any motion.
    port.write(b"BUTTON\n")
    for name, _ in outputs:
        expect(port, f"TARGETS {name} A_duty=800 B_duty=1619 mode=HOLD")
    try:
        port.write(b"TEST\n")
        for us in (1500, 1350, 1500, 1650, 1500):
            duty = round(us * (1 << 14) / 20000)
            for name, _ in outputs:
                expect(port, f"COMMAND {name} us={us} duty={duty}")
        for name, _ in outputs:
            expect(port, f"DONE {name} PWM_OFF")
    finally:
        if port.is_open:
            port.write(b"STOP\n")
    for name, _ in outputs:
        expect(port, f"STOPPED {name} PWM_OFF")
    check_idle()
    print("Command sequence verified. Check shaft movement visually.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--dual", action="store_true", help="Test L01 and L02 together")
    args = parser.parse_args()
    device = serial.Serial(port=None, baudrate=115200, timeout=0.25, write_timeout=1)
    device.dtr = device.rts = False
    device.port = args.port
    with device:
        run(device, args.dual)
