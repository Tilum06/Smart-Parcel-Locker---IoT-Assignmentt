"""Optional USB worker inside the existing FastAPI process (one worker only).

Run: python -m uvicorn gateway.app:create_app --factory [existing TLS options].
Requires explicit LOCKER_SERIAL_PORT and LOCKER_GATEWAY_KIOSK_TOKEN; no demo fallback.
"""
from contextlib import asynccontextmanager
import json
import logging
import os
import threading
import time

from backend.db import Database
from backend.main import create_app as backend_app
from backend.state import BusinessError
from .central_bridge import MAX_LINE_BYTES, CentralBridge


logger = logging.getLogger(__name__)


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
            with wire:
                wire.reset_input_buffer()

                def send(data):
                    frame = (json.dumps(data, separators=(',', ':')) + '\n').encode('utf-8')
                    if wire.write(frame) != len(frame):
                        raise OSError('Incomplete serial write')

                bridge = CentralBridge(db, bearer, send)
                buffer = bytearray()
                line_started = None
                dropping = False
                while not stop.is_set():
                    chunk = wire.read(256)
                    now = time.monotonic()
                    if line_started is not None and now - line_started > 0.5:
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
                                buffer.clear(); dropping = True; line_started = None
                    bridge.tick()
        except BusinessError as exc:
            # Only fixed internal reason codes, never serial payloads or bearer values.
            logger.warning('Gateway stopped: %s', exc.code)
            if exc.status == 401:
                return  # Reauthenticate on the PC and restart; no credentials on ESP32.
        except Exception:
            logger.warning('Gateway disconnected; lockers unavailable')
        finally:
            if bridge is not None:
                bridge.close()
        stop.wait(2)


def create_app(database: Database | None = None):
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
