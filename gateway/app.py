"""Optional USB worker inside the existing FastAPI process (one worker only).

Run: python -m uvicorn gateway.app:create_app --factory [existing TLS options].
Requires explicit LOCKER_SERIAL_PORT and LOCKER_GATEWAY_KIOSK_TOKEN; no demo fallback.
"""
from contextlib import asynccontextmanager
import json
import logging
import os
from pathlib import Path
import threading
import time

from backend.db import Database
from backend.main import create_app as backend_app
from backend.state import BusinessError
from .central_bridge import MAX_LINE_BYTES, CentralBridge


logger = logging.getLogger(__name__)
# ESP32-S3 HWCDC defaults to a 256-byte RX queue. A RESPONSE exceeds it,
# while HELLO_ACK/HEARTBEAT fit. Pace 64-byte USB packets so existing firmware
# can drain RX; even a max-size line takes <250ms, below the 500ms framer limit.
USB_TX_CHUNK = 64
USB_TX_GAP_SECONDS = 0.02


def write_serial_frame(wire, data, *, pause=time.sleep):
    frame = (json.dumps(data, separators=(',', ':'), ensure_ascii=True) + '\n').encode('utf-8')
    if len(frame) - 1 > MAX_LINE_BYTES:
        raise ValueError('Outgoing serial frame exceeds protocol limit')
    started = time.monotonic()
    chunks = 0
    for offset in range(0, len(frame), USB_TX_CHUNK):
        if offset:
            pause(USB_TX_GAP_SECONDS)
        chunk = frame[offset:offset + USB_TX_CHUNK]
        if wire.write(chunk) != len(chunk):
            raise OSError('Incomplete serial write')
        chunks += 1
    if data.get('message_type') != 'HEARTBEAT':
        logger.info('Serial TX write bytes=%d chunks=%d elapsed_ms=%d',
                    len(frame), chunks, int((time.monotonic() - started) * 1000))


def serve(db, port, bearer, stop, *, serial_factory=None):
    if serial_factory is None:
        from serial import Serial
        serial_factory = Serial
    while not stop.is_set():
        bridge = None
        try:
            # Configure before open. Some USB drivers still reset the board on open.
            wire = serial_factory(port=None, baudrate=115200, timeout=0.05, write_timeout=0.5)
            wire.dtr = wire.rts = False
            wire.port = port
            wire.open()
            logger.info('Serial opened port=%s baud=115200', port)
            with wire:
                wire.reset_input_buffer()

                def send(data):
                    write_serial_frame(wire, data)

                bridge = CentralBridge(db, bearer, send, device_enabled=os.getenv('LOCKER_ENABLE_ESPNOW')=='1')
                buffer = bytearray()
                line_started = None
                dropping = False
                while not stop.is_set():
                    chunk = wire.read(256)
                    now = time.monotonic()
                    if line_started is not None and now - line_started > 0.5:
                        logger.warning('Serial RX partial line timeout bytes=%d; discard through LF', len(buffer))
                        buffer.clear(); dropping = True; line_started = None
                    for byte in chunk:
                        if byte == 10:
                            if not dropping:
                                bridge.receive(bytes(buffer) + b'\n')
                            buffer.clear(); dropping = False; line_started = None
                        elif not dropping:
                            if line_started is None:
                                line_started = now
                            buffer.append(byte)
                            if len(buffer) > MAX_LINE_BYTES:
                                logger.warning('Serial RX oversized line; discard through LF')
                                buffer.clear(); dropping = True; line_started = None
                    bridge.tick()
        except BusinessError as exc:
            # Only fixed internal reason codes, never serial payloads or bearer values.
            logger.warning('Gateway stopped: %s', exc.code)
            if exc.status == 401:
                return  # Reauthenticate on the PC and restart; no credentials on ESP32.
        except Exception as exc:
            logger.warning('Gateway disconnected; lockers unavailable error_type=%s [details redacted]', type(exc).__name__)
        finally:
            if bridge is not None:
                bridge.close()
        stop.wait(2)


def create_app(database: Database | None = None):
    transport_log = logging.getLogger('gateway')
    transport_log.setLevel(logging.INFO)
    if not transport_log.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter('%(asctime)s %(levelname)s %(name)s %(message)s'))
        transport_log.addHandler(handler)
        transport_log.propagate = False
        log_path = os.getenv('LOCKER_GATEWAY_LOG_PATH')
        if log_path:
            Path(log_path).parent.mkdir(parents=True, exist_ok=True)
            file_handler = logging.FileHandler(log_path, encoding='utf-8')
            file_handler.setFormatter(handler.formatter)
            transport_log.addHandler(file_handler)
    port = os.getenv('LOCKER_SERIAL_PORT')
    bearer = os.getenv('LOCKER_GATEWAY_KIOSK_TOKEN')
    if not port or not bearer:
        raise RuntimeError('Configure LOCKER_SERIAL_PORT and LOCKER_GATEWAY_KIOSK_TOKEN on the PC')
    # An explicit hardware entry point must not pretend it works without pyserial.
    try:
        import serial  # noqa: F401
    except ImportError:
        raise RuntimeError('Install gateway/requirements.txt before enabling USB Gateway') from None
    app = backend_app(database)
    original = app.router.lifespan_context

    @asynccontextmanager
    async def lifespan(app):
        async with original(app):
            stop = threading.Event()
            worker = threading.Thread(target=serve, args=(app.state.db, port, bearer, stop),
                                      name='locker-usb-gateway', daemon=True)
            worker.start()
            try:
                yield
            finally:
                stop.set()
                # Run join outside the event loop so shutdown is not blocked by serial I/O.
                import asyncio
                await asyncio.to_thread(worker.join, 3)

    app.router.lifespan_context = lifespan
    return app
