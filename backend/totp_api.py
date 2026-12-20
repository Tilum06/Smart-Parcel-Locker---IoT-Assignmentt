"""HTTPS-only Resident TOTP routes; legacy API behavior is unchanged.

Terminate TLS at the server or a trusted reverse proxy. Configure forwarded-header
trust at the ASGI server; this module never trusts an arbitrary X-Forwarded-Proto.
Request validation/errors are redacted and every handled response is no-store.
"""
import sqlite3
import logging
from ipaddress import ip_address
from typing import Annotated
from collections.abc import Callable
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.routing import APIRoute
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import Field

from . import kiosk_pickup, security, totp_credentials as credentials, totp_enrollment as enrollment
from .auth import digest
from .db import Database
from .schemas import Input
from .state import BusinessError

logger = logging.getLogger('uvicorn.error.https')


def request_is_https(request: Request) -> bool:
    # Only Uvicorn's ASGI scheme is authoritative. Its outer ProxyHeadersMiddleware
    # validates the original socket peer BEFORE rewriting scheme/client. Never
    # accept a raw X-Forwarded-Proto or Forwarded header as an application bypass.
    scheme = request.scope.get('scheme', '')
    secure = scheme == 'https'
    forwarded = request.headers.get('x-forwarded-proto', '').strip()
    forwarded = forwarded if forwarded in ('http', 'https') else ('missing' if not forwarded else 'invalid')
    try:
        peer = 'loopback' if request.client and ip_address(request.client.host).is_loopback else 'non-loopback'
    except ValueError:
        peer = 'unknown'
    # No path, body, query, identity headers, credentials, or client address values.
    logger.log(logging.INFO if secure else logging.WARNING,
               'HTTPS guard scheme=%s forwarded_proto=%s forwarded_for=%s client=%s accepted=%s',
               scheme if scheme in ('http', 'https') else 'other', forwarded,
               'present' if 'x-forwarded-for' in request.headers else 'missing', peer, secure)
    return secure


class PickupIntentInput(Input):
    parcel_id: UUID


class EnrollmentInput(Input):
    password: str = Field(min_length=1, max_length=128, strict=True, repr=False,
                          json_schema_extra={'format': 'password'})


class ActivationInput(Input):
    totp: str = Field(pattern=r'^[0-9]{6}$', min_length=6, max_length=6, strict=True, repr=False)


class RevocationInput(EnrollmentInput):
    totp: str | None = Field(default=None, pattern=r'^[0-9]{6}$', min_length=6,
                             max_length=6, strict=True, repr=False)


class SensitiveRoute(APIRoute):
    def get_route_handler(self):
        handler = super().get_route_handler()

        async def protected(request: Request):
            try:
                if not request_is_https(request):
                    response = JSONResponse({'detail': 'https_required'}, status_code=426)
                else:
                    response = await handler(request)
            except RequestValidationError:
                # FastAPI's default errors include the input values, including passwords/OTPs.
                response = JSONResponse({'detail': 'invalid_request'}, status_code=422)
            except BusinessError as exc:
                response = JSONResponse({'detail': exc.code}, status_code=exc.status)
            except (security.KeyConfigurationError, security.SecretDecryptionError):
                response = JSONResponse({'detail': 'totp_service_unavailable'}, status_code=503)
            except sqlite3.IntegrityError:
                response = JSONResponse({'detail': 'resource_conflict'}, status_code=409)
            except sqlite3.OperationalError:
                response = JSONResponse({'detail': 'database_unavailable'}, status_code=503)
            except Exception:
                response = JSONResponse({'detail': 'internal_error'}, status_code=500)
            response.headers['Cache-Control'] = 'no-store'
            return response

        return protected


def create_router(db: Database, resident_dependency: Callable, bearer: HTTPBearer) -> APIRouter:
    router = APIRouter(prefix='/api/v1/me/totp', route_class=SensitiveRoute)
    Resident = Annotated[dict, Depends(resident_dependency)]
    Bearer = Annotated[HTTPAuthorizationCredentials, Depends(bearer)]
    RequestID = Annotated[UUID, Header(alias='X-Request-ID')]

    def result(value: enrollment.Result) -> JSONResponse:
        return JSONResponse(value.body, status_code=value.status, headers=value.headers)

    @router.get('')
    def status(actor: Resident) -> dict:
        now = enrollment.now_seconds()
        with db.read() as conn:
            return enrollment.configuration(credentials.get_credential_status(conn, actor['id'], now=now), now)

    @router.post('/pickup-intent')
    def pickup_intent(data: PickupIntentInput, actor: Resident, token: Bearer) -> dict:
        return kiosk_pickup.select_intent(db, actor['id'], digest(token.credentials), str(data.parcel_id))

    @router.post('/enrollments', status_code=201)
    def enroll(data: EnrollmentInput, actor: Resident, token: Bearer, request_id: RequestID) -> JSONResponse:
        return result(enrollment.mutate(db, actor['id'], digest(token.credentials), str(request_id),
                                        'enroll', data.model_dump()))

    @router.post('/enrollments/{credential_id}/activate')
    def activate(credential_id: UUID, data: ActivationInput, actor: Resident,
                 token: Bearer, request_id: RequestID) -> JSONResponse:
        return result(enrollment.mutate(db, actor['id'], digest(token.credentials), str(request_id),
                                        'activate', data.model_dump(), str(credential_id)))

    @router.post('/{credential_id}/revoke')
    def revoke(credential_id: UUID, data: RevocationInput, actor: Resident,
               token: Bearer, request_id: RequestID) -> JSONResponse:
        return result(enrollment.mutate(db, actor['id'], digest(token.credentials), str(request_id),
                                        'revoke', data.model_dump(), str(credential_id)))

    return router
