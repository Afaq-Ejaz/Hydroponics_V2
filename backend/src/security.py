import hashlib
import hmac
from uuid import UUID

import httpx
from fastapi import Depends, Header, HTTPException, status
from supabase import AuthApiError, AuthError

from src.database import get_supabase_client


async def authenticate_device(
    x_api_key: str | None = Header(default=None, alias="X-API-Key")
) -> dict:
    """Validate device X-API-Key against stored SHA-256 hash."""
    # 1. Return 401 if header is absent
    if not x_api_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header",
        )

    # 2. Hash raw key
    computed_hash = hashlib.sha256(x_api_key.encode()).hexdigest()

    # 3. Query device table via Supabase client
    supabase = get_supabase_client()
    response = (
        supabase.table("devices")
        .select("*")
        .eq("api_key_hash", computed_hash)
        .execute()
    )

    # 4. Return 401 if device record not found
    if not response or not response.data:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )

    device = response.data[0]

    # 5. Constant-time digest comparison
    db_hash = device.get("api_key_hash", "")
    if not hmac.compare_digest(computed_hash, db_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid API key",
        )

    # 6. Check active flag
    if not device.get("is_active", False):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Device is deactivated",
        )

    return device


# Aliases for cross-module compatibility
get_authenticated_device = authenticate_device
verify_device_api_key = authenticate_device


# ── App users (Supabase login) ──────────────────────────────────────────


async def require_user(authorization: str | None = Header(default=None)) -> str:
    """Validate the Supabase access token and return the user's id."""
    scheme, _, token = (authorization or "").partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )

    try:
        response = get_supabase_client().auth.get_user(token)
    except AuthApiError as exc:
        if exc.status in (400, 401, 403, 404):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid or expired token",
            ) from exc
        raise _auth_unavailable() from exc
    except (AuthError, httpx.HTTPError) as exc:
        raise _auth_unavailable() from exc

    if not response or not response.user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        )
    return str(response.user.id)


def _auth_unavailable() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
        detail="Login service unavailable, try again",
    )


def check_system_access(user_id: str, system_id: str) -> None:
    """Raise 403 unless the user is a member of the system."""
    response = (
        get_supabase_client()
        .table("system_members")
        .select("id")
        .eq("system_id", system_id)
        .eq("user_id", user_id)
        .limit(1)
        .execute()
    )
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You do not have access to this system",
        )


async def require_system_member(
    system_id: UUID, user_id: str = Depends(require_user)
) -> None:
    """Guard routes with a ``system_id`` path or query parameter."""
    check_system_access(user_id, str(system_id))


async def require_device_member(
    device_id: str, user_id: str = Depends(require_user)
) -> None:
    """Guard ``/devices/{device_id}/...`` routes used by the app."""
    response = (
        get_supabase_client()
        .table("devices")
        .select("system_id")
        .eq("id", device_id)
        .execute()
    )
    if not response.data:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Device not found",
        )
    check_system_access(user_id, response.data[0]["system_id"])
