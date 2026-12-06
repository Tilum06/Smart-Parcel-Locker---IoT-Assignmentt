"""Bounded manual HIL recorder. No business commands, PINs or Node injection."""
import argparse
import collections
import json
from pathlib import Path
import time
import uuid


def main():
    import serial
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--seconds", type=int, default=120)
    args = parser.parse_args()
    project = Path(__file__).resolve().parents[1]
    tag = time.strftime("%Y%m%d-%H%M%S")
    log = project / (".pio/central-completion/hil-" + tag + ".jsonl")
    summary_path = log.with_name("hil-summary.json")
    boot = None
    seq = 0
    seen = collections.Counter()
    packets = invalid = reconnects = 0
    started = time.monotonic()
    last_beat = 0.0
    disconnected_test = False
    link_error = None
    buffer = bytearray()
    dropping = False
    line_started = 0.0
    with serial.Serial(args.port, 115200, timeout=0.02, write_timeout=0.2) as port, log.open("w", encoding="utf-8") as output:
        def send(kind, payload):
            nonlocal seq, link_error
            seq += 1
            frame = dict(protocol_version=1, message_type=kind, source_node_id=0,
                         target_node_id=1, request_id=str(uuid.uuid4()), transaction_id="",
                         locker_id="", boot_id=boot, sequence=seq, payload=payload)
            try:
                port.write((json.dumps(frame, separators=(",", ":")) + "\n").encode())
            except (serial.SerialException, OSError) as error:
                link_error = type(error).__name__
        print("HIL READY", args.port, "seconds", args.seconds, flush=True)
        while time.monotonic() - started < args.seconds:
            now = time.monotonic()
            elapsed = now - started
            # One bounded heartbeat pause tests connection timeout at idle only.
            pause = 15 <= elapsed < 22
            if boot and now - last_beat >= 1 and not pause:
                send("HEARTBEAT", {})
                last_beat = now
            if buffer and now - line_started > 0.5:
                buffer.clear()
                dropping = True
            if link_error:
                break
            try:
                chunk = port.read(256)
            except (serial.SerialException, OSError) as error:
                link_error = type(error).__name__
                print("USB LINK LOST; saving partial evidence", flush=True)
                break
            for byte in chunk:
                if byte != 10:
                    if dropping:
                        continue
                    if not buffer:
                        line_started = now
                    buffer.append(byte)
                    if len(buffer) > 768:
                        buffer.clear()
                        dropping = True
                    continue
                if dropping:
                    dropping = False
                    buffer.clear()
                    continue
                try:
                    frame = json.loads(buffer.decode("utf-8"))
                    if not isinstance(frame, dict):
                        invalid += 1
                        continue
                except (ValueError, UnicodeDecodeError):
                    invalid += 1
                    continue
                finally:
                    buffer.clear()
                if frame.get("protocol_version") != 1 or frame.get("target_node_id") != 0:
                    invalid += 1
                    continue
                packets += 1
                kind = frame.get("message_type")
                payload = frame.get("payload", {})
                # Never record business payloads or input digits outside diagnostics.
                safe = {key: value for key, value in frame.items() if key != "payload"}
                safe["payload"] = {key: payload[key] for key in
                    ("firmware", "reconcile_required", "candidate_contract", "component", "status", "state", "key", "node_online") if key in payload}
                safe["elapsed_s"] = round(elapsed, 3)
                output.write(json.dumps(safe, ensure_ascii=False) + "\n")
                output.flush()
                if kind == "HELLO":
                    if boot != frame.get("boot_id"):
                        boot = frame.get("boot_id")
                        seq = 0
                        reconnects += 1
                        print("Central boot/session observed", flush=True)
                    if elapsed >= 20:
                        disconnected_test = True
                    if not pause:
                        send("HELLO_ACK", {"ready": True})
                if kind == "DIAGNOSTIC" and payload.get("state"):
                    seen[(payload.get("key"), payload.get("state"))] += 1
                    print("KEY", payload.get("key"), payload.get("state"), flush=True)
        summary = dict(port=args.port, duration_s=round(time.monotonic()-started, 2),
                       application_packets=packets, invalid_lines=invalid,
                       boot_sessions=reconnects, idle_gateway_timeout_observed=disconnected_test,
                       pressed_keys=sorted(key for key, state in seen if state == "PRESSED"),
                       held_keys=sorted(key for key, state in seen if state == "HELD"),
                       released_keys=sorted(key for key, state in seen if state == "RELEASED"),
                       physical_display_observation="USER_CONFIRMATION_REQUIRED",
                       node_radio="NOT_RUN_NOT_PROVISIONED", link_error=link_error,
                       run_complete=link_error is None)
        summary_path.write_text(json.dumps(summary, indent=2), encoding="utf-8")
        print(json.dumps(summary), flush=True)


if __name__ == "__main__":
    main()
