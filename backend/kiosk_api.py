"""HTTPS-only kiosk endpoints. A RESIDENT bearer can never authorize an unlock."""
from collections.abc import Callable
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Header
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field

from . import kiosk_pickup
from .auth import digest
from .db import Database
from .schemas import Input
from .totp_api import SensitiveRoute


class KioskTotpInput(Input):
    room_code: str = Field(pattern=r'^[0-9]+$', min_length=1, max_length=20, strict=True, repr=False)
    totp: str = Field(pattern=r'^[0-9]{6}$', min_length=6, max_length=6, strict=True, repr=False)


class AuthorizationInput(Input):
    authorization_id: UUID
    authorization_token: str = Field(pattern=r'^[0-9a-f]{64}$', strict=True, repr=False)


class KioskPickupInput(AuthorizationInput):
    parcel_id: UUID


def create_router(db: Database, kiosk_dependency: Callable, bearer: HTTPBearer) -> APIRouter:
    router = APIRouter(prefix='/api/v1/kiosk', route_class=SensitiveRoute)
    Kiosk = Annotated[dict, Depends(kiosk_dependency)]
    Bearer = Annotated[HTTPAuthorizationCredentials, Depends(bearer)]
    RequestID = Annotated[UUID, Header(alias='X-Request-ID')]

    def mutate(actor: dict, token: HTTPAuthorizationCredentials, request_id: UUID, operation: str, data: dict):
        result = kiosk_pickup.mutate(db, actor['id'], digest(token.credentials), str(request_id), operation, data)
        return JSONResponse(result.body, status_code=result.status, headers=result.headers)

    @router.post('/totp/verify', status_code=201)
    def verify(data: KioskTotpInput, actor: Kiosk, token: Bearer, request_id: RequestID):
        return mutate(actor, token, request_id, 'kiosk_totp_verify', data.model_dump(mode='json'))

    @router.post('/pickups')
    def pickup(data: KioskPickupInput, actor: Kiosk, token: Bearer, request_id: RequestID):
        return mutate(actor, token, request_id, 'kiosk_pickup', data.model_dump(mode='json'))

    @router.post('/pickups/{transaction_id}/confirm')
    def confirm(transaction_id: UUID, data: AuthorizationInput, actor: Kiosk, token: Bearer, request_id: RequestID):
        return mutate(actor, token, request_id, 'kiosk_confirm',
                      data.model_dump(mode='json') | {'transaction_id': str(transaction_id)})

    @router.get('/pickups/{transaction_id}')
    def status(transaction_id: UUID, actor: Kiosk, token: Bearer,
               authorization_token: Annotated[str, Header(alias='X-Pickup-Token', pattern=r'^[0-9a-f]{64}$')]):
        return kiosk_pickup.pickup_status(db, actor['id'], digest(token.credentials), str(transaction_id), authorization_token)

    return router
