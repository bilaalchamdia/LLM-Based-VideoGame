import os
from functools import lru_cache

import firebase_admin
from firebase_admin import auth, credentials
from fastapi import Header, HTTPException

# Reuse the Firebase app to avoid repeatedly loading service-account credentials.
@lru_cache(maxsize=1)
def initialise_firebase():
    try:
        return firebase_admin.get_app()
    except ValueError:
        credential_path = os.getenv(
            "GOOGLE_APPLICATION_CREDENTIALS",
            "/app/firebase_credentials.json"
        )

        credential = credentials.Certificate(credential_path)
        return firebase_admin.initialize_app(credential)

# Verify the token, including revocation, and translate authentication errors into HTTP responses.
def verify_firebase_token(id_token: str) -> dict:
    firebase_app = initialise_firebase()

    try:
        return auth.verify_id_token(
            id_token,
            app=firebase_app,
            check_revoked=True
        )

    except auth.CertificateFetchError:
        raise HTTPException(
            status_code=503,
            detail="Authentication service temporarily unavailable"
        )

    except (
        auth.InvalidIdTokenError,
        auth.RevokedIdTokenError,
        auth.UserDisabledError,
        ValueError
    ):
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired authentication token",
            headers={"WWW-Authenticate": "Bearer"}
        )

# Extract the Bearer token and return the verified user's identity to protected endpoints.
def get_current_user(
    authorization: str | None = Header(
        default=None,
        alias="Authorization"
    )
) -> dict:
    if authorization is None:
        raise HTTPException(
            status_code=401,
            detail="Authorization header required",
            headers={"WWW-Authenticate": "Bearer"}
        )

    parts = authorization.split()

    if (
        len(parts) != 2
        or parts[0].lower() != "bearer"
    ):
        raise HTTPException(
            status_code=401,
            detail="Use Authorization: Bearer <ID token>",
            headers={"WWW-Authenticate": "Bearer"}
        )

    return verify_firebase_token(parts[1])