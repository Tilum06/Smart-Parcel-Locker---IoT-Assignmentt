"""Strict central-v1 JSON Lines codec. No physical evidence from debug text."""
import json
import re

FIELDS = {'protocol_version', 'message_type', 'source_node_id', 'target_node_id',
          'request_id', 'transaction_id', 'locker_id', 'boot_id', 'sequence', 'payload'}
TYPES = {'HELLO', 'HELLO_ACK', 'HEARTBEAT', 'REQUEST', 'RESPONSE', 'COMMAND',
         'ACK', 'COMMAND_RESULT', 'DOOR_EVENT', 'STATUS', 'ERROR', 'DIAGNOSTIC'}


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('duplicate_key')
        result[key] = value
    return result


def identifier(value, maximum=36, empty=False):
    return (isinstance(value, str) and len(value) <= maximum
            and (bool(re.fullmatch(r'[A-Za-z0-9_-]+', value)) or (empty and value == '')))


def decode(line: bytes) -> dict:
    if not 0 < len(line) <= 768:
        raise ValueError('line_length')
    try:
        packet = json.loads(line.decode('utf-8'), object_pairs_hook=unique_object)
    except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
        raise ValueError('invalid_json') from exc
    if not isinstance(packet, dict) or set(packet) != FIELDS:
        raise ValueError('invalid_envelope')
    for key, maximum in [('request_id', 36), ('transaction_id', 36), ('boot_id', 16)]:
        if not identifier(packet[key], maximum, key == 'transaction_id'):
            raise ValueError('invalid_identifier')
    if (type(packet['protocol_version']) is not int or packet['protocol_version'] != 1
            or type(packet['sequence']) is not int or not 0 < packet['sequence'] <= 0xffffffff
            or packet['message_type'] not in TYPES
            or any(type(packet[key]) is not int or packet[key] not in (0, 1, 2)
                   for key in ('source_node_id', 'target_node_id'))
            or packet['source_node_id'] == packet['target_node_id']
            or packet['locker_id'] not in ('', 'L01', 'L02')):
        raise ValueError('invalid_header')
    payload = packet['payload']
    if not isinstance(payload, dict) or len(json.dumps(payload, separators=(',', ':')).encode()) > 384:
        raise ValueError('invalid_payload')
    for value in payload.values():
        if not (isinstance(value, str) or type(value) is bool
                or (type(value) is int and 0 <= value <= 0xffffffff)):
            raise ValueError('invalid_payload_value')
    return packet


def encode(packet: dict) -> bytes:
    line = json.dumps(packet, separators=(',', ':'), ensure_ascii=True).encode()
    decode(line)
    return line + b'\n'


class Lines:
    """Bounded framing; discard bad/partial lines until LF, matching Central."""
    def __init__(self):
        self.buffer = bytearray()
        self.started = 0.0
        self.dropping = False

    def feed(self, chunk: bytes, now: float) -> list[dict]:
        if self.buffer and now - self.started >= .5:
            self.buffer.clear()
            self.dropping = True
        packets = []
        for byte in chunk:
            if byte == 10:
                if not self.dropping:
                    try:
                        packets.append(decode(bytes(self.buffer).rstrip(b'\r')))
                    except (ValueError, TypeError):
                        pass
                self.buffer.clear()
                self.dropping = False
            elif not self.dropping:
                if not self.buffer:
                    self.started = now
                self.buffer.append(byte)
                if len(self.buffer) > 768:
                    self.buffer.clear()
                    self.dropping = True
        return packets
