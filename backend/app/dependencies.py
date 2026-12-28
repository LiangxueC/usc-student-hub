import base64
import json
from fastapi import Depends, Header, HTTPException
from supabase import AuthApiError

from app.supabase_client import get_supabase


async def get_token(authorization: str = Header(...)) -> str:
    if not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing or invalid Authorization header")
    return authorization.removeprefix("Bearer ")


def get_verified_token(token: str = Depends(get_token)) -> str:
    """Ask Supabase whether the token is real before doing paid work with it.

    Database routes don't need this, because Supabase checks the token on every
    query. Routes that call Gemini first do.
    """
    expired = HTTPException(status_code=401, detail="Your session is invalid or expired. Please sign in again.")
    unavailable = HTTPException(status_code=503, detail="Could not check your sign-in. Please try again.")
    try:
        user = get_supabase(token).auth.get_user(token)
    except AuthApiError as e:
        raise expired if e.status in (400, 401, 403) else unavailable
    except Exception:
        raise unavailable
    if not user:
        raise expired
    return token


def _token_claims(token: str) -> dict:
    payload = token.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    # JWTs use the URL-safe base64 alphabet ("-" and "_" instead of "+" and "/")
    return json.loads(base64.urlsafe_b64decode(payload))


def get_user_id(token: str) -> str:
    return _token_claims(token)["sub"]


def get_user_email(token: str) -> str:
    return _token_claims(token).get("email", "")
