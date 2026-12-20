"""Local contract-candidate Gateway for manual Central tests, not a Backend adapter.
No fabricated Node evidence is injected. No PIN, phone, key value or raw packet is logged.
"""
import argparse
import json
import time
import uuid


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="Explicit Central USB port; no default")
    parser.add_argument("--pickup-result", choices=["reject", "expired", "authorize"], default="reject")
    parser.add_argument("--simulate-backend", action="store_true",
                        help="Use fake transactions only; never connect to production Backend")
    args = parser.parse_args()
    try:
        import serial
    except ImportError:
        parser.error("pyserial is required (available in the PlatformIO Python environment)")
    boot = None
    sequence = 0
    node_boot = None
    active = None
    heartbeat = 0.0
    buffer = bytearray()
    dropping = False
    started = 0.0

    with serial.Serial(args.port, 115200, timeout=0.02, write_timeout=0.2) as port:
        def send(kind, payload, request=None, transaction="", locker=""):
            nonlocal sequence
            sequence += 1
            packet = dict(protocol_version=1, message_type=kind, source_node_id=0,
                          target_node_id=1, request_id=request or str(uuid.uuid4()),
                          transaction_id=transaction, locker_id=locker, boot_id=boot,
                          sequence=sequence, payload=payload)
            port.write((json.dumps(packet, ensure_ascii=True, separators=(",", ":")) + "\n").encode())

        print("MOCK ONLY: handshake/heartbeat; no real authentication or automatic completion.")
        print("Press Ctrl+C to disconnect. Hardware Node must use the candidate contract and keys.")
        while True:
            now = time.monotonic()
            if boot and now - heartbeat >= 1:
                send("HEARTBEAT", {})
                heartbeat = now
            if buffer and now - started > 0.5:
                buffer.clear()
                dropping = True
            chunk = port.read(256)
            for byte in chunk:
                if byte != 10:
                    if dropping:
                        continue
                    if not buffer:
                        started = now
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
                    packet = json.loads(buffer.decode("utf-8"))
                    if not isinstance(packet, dict):
                        continue
                except (UnicodeDecodeError, json.JSONDecodeError):
                    continue
                finally:
                    buffer.clear()
                kind = packet.get("message_type")
                if packet.get("protocol_version") != 1 or packet.get("target_node_id") != 0:
                    continue
                if kind == "HELLO" and packet.get("source_node_id") == 1:
                    new_boot = packet.get("boot_id")
                    if boot != new_boot:
                        boot = new_boot
                        sequence = 0
                        active = None
                        node_boot = None
                        print("New Central boot: transaction recovery required; no replay.")
                    send("HELLO_ACK", {"ready": True})
                    continue
                if not boot:
                    continue
                if packet.get("source_node_id") == 2:
                    node_boot = packet.get("boot_id")
                    print("NODE", kind, packet.get("locker_id"), packet.get("payload", {}).get("door", ""), packet.get("payload", {}).get("result", packet.get("payload", {}).get("code", "")))
                    continue
                if kind == "DIAGNOSTIC":
                    print("DIAGNOSTIC", packet.get("payload", {}).get("state", "status"))
                    continue
                if kind != "REQUEST" or not args.simulate_backend:
                    continue
                payload = packet.get("payload", {})
                operation = payload.get("operation")
                request = packet.get("request_id")
                print("REQUEST", operation, "(sensitive input omitted)")
                if operation in ("DEPOSIT", "PICKUP_VERIFY"):
                    if operation == "PICKUP_VERIFY" and args.pickup_result != "authorize":
                        send("RESPONSE", {"status": "REJECTED", "code":
                             "EXPIRED_CODE" if args.pickup_result == "expired" else "INVALID_CODE"}, request)
                        continue
                    if not node_boot:
                        send("RESPONSE", {"status": "REJECTED", "code": "OFFLINE"}, request)
                        continue
                    locker = "L02" if payload.get("parcel_size") == "M" else "L01"
                    transaction = str(uuid.uuid4())
                    active = (transaction, locker)
                    send("RESPONSE", {"status": "AUTHORIZED" if operation == "PICKUP_VERIFY" else "ALLOCATED", "app_selected": operation == "PICKUP_VERIFY"},
                         request, transaction, locker)
                    send("COMMAND", {"action": "UNLOCK", "node_boot_id": node_boot},
                         transaction=transaction, locker=locker)
                elif operation in ("DEPOSIT_CONFIRM", "PICKUP_CONFIRM") and active:
                    transaction, locker = active
                    send("COMMAND", {"action": "LOCK", "node_boot_id": node_boot},
                         transaction=transaction, locker=locker)
                    print("Confirm/LOCK requested; completion intentionally remains manual/NOT VERIFIED.")


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("Mock Gateway disconnected.")
