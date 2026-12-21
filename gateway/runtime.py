"""Optional runtime owned by FastAPI lifespan; one worker owns DB/Serial state."""
from dataclasses import dataclass, field
import json
import logging
import os
import queue
import threading
import time
from .engine import Gateway, RPC_REQUEST, TELEMETRY
from .protocol import Lines

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class Config:
    serial_port: str
    token: str = field(repr=False)
    host: str = 'app.coreiot.io'
    port: int = 8883
    tls: bool = True
    kiosk_id: int | None = None
    auto_dispatch: bool = True
    admin_id: int | None = None

    @classmethod
    def from_env(cls):
        serial_port = os.environ.get('LOCKER_SERIAL_PORT', '').strip()
        token = os.environ.get('COREIOT_ACCESS_TOKEN', '').strip()
        if not serial_port or not token:
            raise ValueError('Gateway requires LOCKER_SERIAL_PORT and COREIOT_ACCESS_TOKEN')
        tls = os.getenv('COREIOT_MQTT_TLS', '1') == '1'
        port = int(os.getenv('COREIOT_MQTT_PORT', '8883' if tls else '1883'))
        if not 1 <= port <= 65535:
            raise ValueError('Invalid MQTT port')
        kiosk = os.getenv('LOCKER_KIOSK_ACCOUNT_ID', '')
        return cls(serial_port, token, os.getenv('COREIOT_MQTT_HOST', 'app.coreiot.io'),
                   port, tls, int(kiosk) if kiosk else None,
                   os.getenv('LOCKER_GATEWAY_AUTO_DISPATCH', '1') == '1',
                   int(os.environ['LOCKER_COREIOT_ADMIN_ACCOUNT_ID'])
                   if os.getenv('LOCKER_COREIOT_ADMIN_ACCOUNT_ID', '').strip() else None)


class Runtime:
    def __init__(self, db, config):
        self.db, self.config = db, config
        self.stop_event = threading.Event()
        self.incoming = queue.Queue(maxsize=64)
        self.mqtt_ready = threading.Event()
        self.thread = None
        self.connection_generation = 0

    def start(self):
        # Import only when enabled; offline Backend use needs no hardware libraries.
        import serial
        import paho.mqtt.client as mqtt
        self.serial_module = serial
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, protocol=mqtt.MQTTv311)
        self.client.username_pw_set(self.config.token)
        if self.config.tls:
            self.client.tls_set()  # system CA validation; no insecure fallback
        self.client.max_queued_messages_set(32)
        self.client.max_inflight_messages_set(8)
        self.client.reconnect_delay_set(min_delay=1, max_delay=30)
        self.client.connect_timeout = 5
        self.client.will_set(TELEMETRY, json.dumps({'gateway_online': False, 'central_online': False,
                                                  'l01_online': False, 'l02_online': False}), qos=1)
        self.client.on_connect = self.on_connect
        self.client.on_subscribe = self.on_subscribe
        self.client.on_disconnect = self.on_disconnect
        self.client.on_message = self.on_message
        self.client.connect_async(self.config.host, self.config.port, keepalive=15)
        self.thread = threading.Thread(target=self.run, name='locker-gateway', daemon=True)
        self.thread.start()
        self.client.loop_start()

    def on_connect(self, client, userdata, flags, reason_code, properties):
        self.mqtt_ready.clear()
        if not reason_code.is_failure:
            self.connection_generation += 1
            client.subscribe(RPC_REQUEST + '+', qos=1)

    def on_subscribe(self, client, userdata, mid, reason_codes, properties):
        if reason_codes and all(not code.is_failure for code in reason_codes):
            self.mqtt_ready.set()

    def on_disconnect(self, client, userdata, flags, reason_code, properties):
        self.mqtt_ready.clear()

    def on_message(self, client, userdata, message):
        # Retained commands must never become fresh actions after reconnect.
        if message.retain or not self.mqtt_ready.is_set() or len(message.payload) > 1024:
            return
        if not message.topic.startswith(RPC_REQUEST):
            return
        try:
            self.incoming.put_nowait((self.connection_generation, message.topic[len(RPC_REQUEST):],
                                     bytes(message.payload), time.monotonic()))
        except queue.Full:
            logger.warning('Gateway RPC queue full; request discarded')

    def publish(self, topic, payload):
        if not self.mqtt_ready.is_set():
            return False
        result = self.client.publish(topic, json.dumps(payload, separators=(',', ':')), qos=1, retain=False)
        return result.rc == 0  # does not claim broker PUBACK or device execution

    def run(self):
        port = None
        engine = None
        next_open = 0.0
        try:
            def write(line):
                # ESP32-S3 USB RX can be only 256 bytes; pace larger JSON frames.
                for offset in range(0, len(line), 64):
                    if offset:
                        time.sleep(.015)
                    chunk = line[offset:offset + 64]
                    if port is None or port.write(chunk) != len(chunk):
                        raise OSError('serial_write_incomplete')

            engine = Gateway(self.db, write, self.publish, self.config.kiosk_id,
                             auto_dispatch=self.config.auto_dispatch, admin_id=self.config.admin_id)
            lines = Lines()
            generation = self.connection_generation
            while not self.stop_event.is_set():
                now = time.monotonic()
                try:
                    if port is None and now >= next_open:
                        next_open = now + 2
                        # Configure modem lines BEFORE opening native USB. Opening
                        # the Gateway must not reboot Central after Node has bound it.
                        port = self.serial_module.Serial(port=None, baudrate=115200,
                                                         timeout=.05, write_timeout=.5)
                        port.dtr = port.rts = False
                        port.port = self.config.serial_port
                        port.open()
                        # Never treat bytes queued before this connection as fresh evidence.
                        port.reset_input_buffer()
                        lines = Lines()
                    if port is not None:
                        for packet in lines.feed(port.read(256), time.monotonic()):
                            engine.receive(packet)
                    # Bound RPC work per tick to keep heartbeat/timeout processing timely.
                    if generation != self.connection_generation:
                        generation = self.connection_generation
                        engine.rpc_cache.clear()
                        engine.rpc_pending.clear()
                    for _ in range(8):
                        try:
                            incoming_generation, rpc_id, raw, received_at = self.incoming.get_nowait()
                        except queue.Empty:
                            break
                        if (self.mqtt_ready.is_set() and incoming_generation == generation
                                and time.monotonic() - received_at <= 3):
                            engine.rpc(rpc_id, raw)
                    engine.tick()
                except (OSError, ValueError):
                    if port is not None:
                        port.close()
                        port = None
                    engine.disconnected()
                    logger.warning('Gateway Serial unavailable; reconnecting, commands will not be replayed')
                if port is None:
                    self.stop_event.wait(.05)
        except Exception as exc:
            # Never include raw packet/request/credentials in error logs.
            logger.error('Gateway worker stopped (%s)', type(exc).__name__)
        finally:
            try:
                if engine is not None:
                    engine.disconnected()
            finally:
                if port is not None:
                    port.close()

    def stop(self):
        self.stop_event.set()
        if self.thread:
            self.thread.join(timeout=5)
        if self.client.is_connected():
            info = self.client.publish(TELEMETRY, json.dumps({'gateway_online': False, 'central_online': False,
                                                             'l01_online': False, 'l02_online': False}), qos=1)
            try:
                info.wait_for_publish(timeout=2)
            except RuntimeError:
                pass
        self.client.disconnect()
        self.client.loop_stop()
