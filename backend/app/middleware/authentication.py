import logging
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.schemas.authentication import AuthContext
from app.services.authentication_service import authentication_service

bearer_scheme = HTTPBearer(auto_error=False, description="JWT access token returned by /auth/login")


def require_authenticated_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer_scheme)],
) -> AuthContext:
    if credentials is None or credentials.scheme.lower() != "bearer":
        from app.services.authentication_service import AuthenticationError

        raise AuthenticationError(
            401, "AUTHENTICATION_REQUIRED", "Bearer access token is required."
        )
    claims = authentication_service.authenticate_access_token(credentials.credentials)
    context = AuthContext(
        user_id=claims.user_id,
        role=claims.role,
        company_id=claims.company_id,
        user_type=claims.user_type,
        session_id=claims.session_id,
        issued_at=claims.issued_at,
        expires_at=claims.expires_at,
    )
    request.state.auth = context
    _check_access(request, context)
    return context


def _check_access(request: Request, context: AuthContext) -> None:
    """Access Control (owner request 2026-12-03): pages the Admin hid and writes a level does
    not allow answer 403 for managers, employees and clients. Fails open if the settings cannot
    be read, so a database hiccup never locks everyone out."""
    from app.core.settings import settings
    from app.services.access_control_service import access_control_service
    from app.services.authentication_service import AuthenticationError

    path = request.url.path
    prefix = settings.api_prefix
    if prefix and path.startswith(prefix):
        path = path[len(prefix) :] or "/"
    try:
        access_control_service.check(context, request.method, path)
    except AuthenticationError:
        raise
    except Exception:  # noqa: BLE001
        logging.getLogger(__name__).warning("Access Control check failed", exc_info=True)


AuthenticatedContext = Annotated[AuthContext, Depends(require_authenticated_user)]
