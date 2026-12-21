import argparse
import getpass
import os

from .app import create_app


def main():
    parser = argparse.ArgumentParser(description='Separate filming demo; no production DB, auth or actuator commands')
    parser.add_argument('--serial-port', help='COM port of Central running central_filming_demo firmware')
    parser.add_argument('--host', default='127.0.0.1', help='Use 0.0.0.0 explicitly for a phone on a trusted demo LAN')
    parser.add_argument('--port', type=int, default=8010)
    parser.add_argument('--allow-origin', action='append', default=[])
    parser.add_argument('--mqtt-demo-device', help='Name of a separate CoreIoT Device; must start DEMO_')
    parser.add_argument('--mqtt-host', default='app.coreiot.io')
    parser.add_argument('--mqtt-port', type=int, default=8883)
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or not 1 <= args.mqtt_port <= 65535:
        parser.error('Invalid port')
    mqtt = None
    if args.mqtt_demo_device:
        if not args.mqtt_demo_device.startswith('DEMO_'):
            parser.error('Create a separate Device named DEMO_... and use its token')
        token = os.getenv('FILMING_COREIOT_ACCESS_TOKEN', '').strip() or getpass.getpass('Separate DEMO Device token (hidden): ').strip()
        if not token or token == os.getenv('COREIOT_ACCESS_TOKEN', ''):
            parser.error('A separate demo Device token is required; do not reuse the live Device token')
        mqtt = dict(token=token, host=args.mqtt_host, port=args.mqtt_port)
    print('FILMING DEMO: all locker/parcel states are scripted; no real authentication or actuation.')
    print('No production database or security configuration is loaded. Scenario resets when stopped.')
    print(f'Console: http://127.0.0.1:{args.port}/ | Serial: {args.serial_port or "not connected"}')
    if mqtt:
        print(f'Cloud target selected by the supplied demo token: {args.mqtt_demo_device}. Verify it is a separate Device.')
    import uvicorn
    uvicorn.run(create_app(serial_port=args.serial_port, mqtt=mqtt, origins=args.allow_origin),
                host=args.host, port=args.port, workers=1, proxy_headers=False)


if __name__ == '__main__':
    main()
