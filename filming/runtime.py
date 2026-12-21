"""Presentation-only Serial/status and optional MQTT telemetry transports."""
import logging
import threading
import time
import uuid

from gateway.protocol import Lines, encode
from .scenario import ScenarioError

logger = logging.getLogger(__name__)
TOPIC = 'v1/devices/me/telemetry'


class Runtime:
    def __init__(self, scenario, serial_port=None, mqtt=None):
        self.scenario, self.serial_port, self.mqtt = scenario, serial_port, mqtt
        self.stop_event = threading.Event()
        self.thread = None
        self.client = None
        self.mqtt_connected = False

    def start(self):
        if self.mqtt:
            import paho.mqtt.client as mqtt
            self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2,
                                     client_id='filming-' + uuid.uuid4().hex[:12])
            self.client.username_pw_set(self.mqtt['token'])
            self.client.tls_set()
            self.client.max_queued_messages_set(8)
            self.client.reconnect_delay_set(1, 10)
            self.client.on_connect = lambda client, userdata, flags, reason, properties: setattr(self, 'mqtt_connected', not reason.is_failure)
            self.client.on_disconnect = lambda *args: setattr(self, 'mqtt_connected', False)
            self.client.will_set(TOPIC, '{"demo_mode":true,"simulated":true,"gateway_online":false,"central_online":false,"node_online":false,"node2_online":false,"l01_online":false,"l02_online":false}', qos=1)
            self.client.connect_async(self.mqtt['host'], self.mqtt['port'], keepalive=15)
            self.client.loop_start()
        self.thread = threading.Thread(target=self.run, daemon=True, name='filming-scenario')
        self.thread.start()

    def run(self):
        port = None
        lines = Lines()
        retry_at = heartbeat_at = publish_at = 0.0

        def write(packet):
            # Match the conservative ESP32 USB receive pacing of the real transport.
            wire = encode(packet)
            for offset in range(0, len(wire), 64):
                if offset:
                    self.stop_event.wait(.015)
                chunk = wire[offset:offset + 64]
                if port.write(chunk) != len(chunk):
                    raise OSError('partial serial write')

        try:
            while not self.stop_event.is_set():
                now = time.monotonic()
                try:
                    if self.serial_port and port is None and now >= retry_at:
                        import serial
                        retry_at = now + 2
                        port = serial.Serial(self.serial_port, 115200, timeout=.02, write_timeout=.5)
                        port.reset_input_buffer()
                        lines = Lines()
                    if port:
                        for packet in lines.feed(port.read(256), now):
                            try:
                                replies = self.scenario.handle(packet)
                            except ScenarioError as exc:
                                # Only our constant scenario messages, never raw inputs.
                                logger.warning('%s', str(exc))
                                continue
                            for reply in replies:
                                write(reply)
                    for packet in self.scenario.advance():
                        if port:
                            write(packet)
                    if port and self.scenario.boot and now - heartbeat_at >= 1:
                        write(self.scenario.envelope('HEARTBEAT', {'filming_demo': True}))
                        heartbeat_at = now
                    if self.client and self.mqtt_connected and now - publish_at >= 1:
                        import json
                        self.client.publish(TOPIC, json.dumps(self.scenario.telemetry()), qos=1, retain=False)
                        publish_at = now
                except (OSError, ValueError):
                    if port:
                        port.close()
                    port = None
                    logger.warning('Filming Serial unavailable; no actuator commands were sent')
                self.stop_event.wait(.02)
        finally:
            if port:
                port.close()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=3)
        if self.client:
            if self.mqtt_connected:
                self.client.publish(TOPIC, '{"demo_mode":true,"simulated":true,"gateway_online":false,"central_online":false,"node_online":false,"node2_online":false,"l01_online":false,"l02_online":false}', qos=1).wait_for_publish(timeout=1)
            self.client.disconnect()
            self.client.loop_stop()
