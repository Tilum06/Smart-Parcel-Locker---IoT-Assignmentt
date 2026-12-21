from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from .runtime import Runtime
from .scenario import Scenario, ScenarioError


class Deposit(BaseModel):
    model_config = ConfigDict(extra='forbid')
    room_code: str = Field(pattern=r'^[0-9]{1,20}$')
    recipient_phone: str = Field(pattern=r'^[0-9]{8,15}$', repr=False)
    parcel_size: Literal['S', 'M']


class Pickup(BaseModel):
    model_config = ConfigDict(extra='forbid')
    room_code: str = Field(pattern=r'^[0-9]{1,20}$')
    code: str = Field(pattern=r'^[0-9]{6}$')
    parcel_id: str | None = None


def create_app(*, scenario=None, serial_port=None, mqtt=None, origins=(), start_transport=True):
    state = scenario or Scenario()
    runtime = Runtime(state, serial_port, mqtt)

    @asynccontextmanager
    async def lifespan(app):
        if start_transport:
            runtime.start()
        try:
            yield
        finally:
            if start_transport:
                runtime.stop()

    app = FastAPI(title='Smart Parcel — FILMING DEMO ONLY', lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.scenario = state
    app.add_middleware(CORSMiddleware, allow_origins=list(origins),
                       allow_methods=['GET', 'POST'], allow_headers=['Content-Type', 'X-Filming-Control'])

    @app.middleware('http')
    async def demo_guard(request: Request, call_next):
        if request.method not in ('GET', 'HEAD', 'OPTIONS'):
            origin = request.headers.get('origin')
            if request.headers.get('x-filming-control') != '1' or (origin and
                    origin.rstrip('/') != str(request.base_url).rstrip('/') and origin not in origins):
                return JSONResponse({'detail': 'filming_control_header_required'}, status_code=403)
        response = await call_next(request)
        response.headers['Cache-Control'] = 'no-store'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response

    @app.exception_handler(ScenarioError)
    async def scenario_error(request, exc):
        return JSONResponse({'detail': str(exc)}, status_code=409)

    @app.get('/')
    def index():
        return FileResponse(Path(__file__).with_name('console.html'))

    @app.get('/demo/state')
    def snapshot():
        result = state.snapshot()
        result['mqtt_enabled'] = bool(mqtt)
        result['mqtt_connected'] = runtime.mqtt_connected
        return result

    @app.post('/demo/deposit')
    def deposit(data: Deposit):
        return state.deposit(data.room_code, data.recipient_phone, data.parcel_size)

    @app.post('/demo/pickup')
    def pickup(data: Pickup):
        return state.pickup(data.room_code, data.code, parcel_id=data.parcel_id)

    @app.post('/demo/deposits/{parcel_id}/confirm')
    def confirm_deposit(parcel_id: str):
        state.confirm_deposit(parcel_id)
        return state.snapshot()

    @app.post('/demo/reset')
    def reset():
        state.reset()
        return state.snapshot()

    return app
