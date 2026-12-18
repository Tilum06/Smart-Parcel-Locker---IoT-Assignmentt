"""Capture this bench firmware; requires pyserial in the selected Python env."""

import argparse
import json
import re
import time
from pathlib import Path

import serial


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True)
    parser.add_argument('--seconds', type=float, default=60)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error('--seconds must be positive')
    args.output.parent.mkdir(parents=True, exist_ok=True)

    levels = {'L01': set(), 'L02': set()}
    combinations = set()
    states = {'L01': set(), 'L02': set()}
    state_combinations = set()
    snapshots = 0
    # Set control lines before opening; do not reset the board during capture.
    port = serial.Serial(port=None, baudrate=115200, timeout=0.25)
    port.dtr = False
    port.rts = False
    port.port = args.port
    port.open()
    try:
        started = time.monotonic()
        print('CAPTURE START: move L01, L02 independently; hold each combination >=2s', flush=True)
        with args.output.open('w', encoding='utf-8') as log:
            while time.monotonic() - started < args.seconds:
                line = port.readline().decode('utf-8', errors='replace').strip()
                if not line:
                    continue
                log.write(line + '\n')
                log.flush()
                print(line, flush=True)
                match = re.search(r'L01_stable=(LOW|HIGH).*L02_stable=(LOW|HIGH)', line)
                if line.startswith('SNAPSHOT ') and match:
                    snapshots += 1
                    first, second = match.groups()
                    levels['L01'].add(first)
                    levels['L02'].add(second)
                    combinations.add((first, second))
                    state_match = re.search(r'L01_state=(OPEN|CLOSED).*L02_state=(OPEN|CLOSED)', line)
                    if state_match:
                        first_state, second_state = state_match.groups()
                        states['L01'].add(first_state)
                        states['L02'].add(second_state)
                        state_combinations.add((first_state, second_state))
    finally:
        port.close()

    print('CAPTURE_SUMMARY ' + json.dumps({
        'snapshots': snapshots,
        'levels_seen': {name: sorted(values) for name, values in levels.items()},
        'combinations_seen': sorted(combinations),
        'all_four_combinations_observed': len(combinations) == 4,
        'states_seen': {name: sorted(values) for name, values in states.items()},
        'state_combinations_seen': sorted(state_combinations),
        'note': 'Bench labels: near=OPEN, away=CLOSED. Physical magnet position and configured electrical polarity require manual confirmation.',
    }), flush=True)
    return 0 if snapshots else 1


if __name__ == '__main__':
    raise SystemExit(main())
