import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Optional

from jose import JWTError, jwt as jose_jwt
from jose.exceptions import ExpiredSignatureError

from app.config import settings

logger = logging.getLogger(__name__)

ACCESS_TOKEN_TYPE = "access"
REFRESH_TOKEN_TYPE = "refresh"

# Claims that must always be present in a verified access token.
REQUIRED_CLAIMS = ("sub", "iat", "exp", "jti", "type", "iss", "aud")

# Only symmetric HS256 is supported for now; reject "none" and asymmetric algos.
SUPPORTED_ALGORITHMS = ("HS256",)


class InvalidTokenError(Exception):
    """Raised when a token fails validation (bad signature, expired, wrong type, missing claims)."""


class JWTConfigurationError(RuntimeError):
    """Raised when the signing configuration is missing or unsafe."""


def get_jwt_secret() -> str:
    """
    Returns the configured signing secret. Fails closed if not configured or
    too short. The secret is never hardcoded; it must come from environment
    configuration and is never included in error messages or logs.
    """
    secret = settings.jwt_secret
    if not secret:
        raise JWTConfigurationError(
            "JWT secret is not configured. Set the JWT_SECRET environment variable."
        )
    if len(secret) < settings.jwt_secret_min_length:
        raise JWTConfigurationError(
            "JWT secret is too short. Use a randomly generated secret of at least "
            f"{settings.jwt_secret_min_length} characters."
        )
    return secret


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def create_access_token(
    subject,
    token_type: str = ACCESS_TOKEN_TYPE,
    extra_claims: Optional[dict] = None,
) -> str:
    """
    Creates a signed HS256 access token.

    Claims:
      - sub: subject (user id as string)
      - type: token type ("access" or "refresh")
      - iat: issued-at (UTC)
      - exp: expiry (UTC), from settings.jwt_access_token_expiry seconds
      - jti: unique token id (UUID)
      - iss / aud: token trust-boundary claims
    """
    if token_type not in (ACCESS_TOKEN_TYPE, REFRESH_TOKEN_TYPE):
        raise ValueError(f"Unsupported token type: {token_type}")

    now = _utcnow()
    expires_at = now + timedelta(seconds=settings.jwt_access_token_expiry)
    claims = {
        "sub": str(subject),
        "type": token_type,
        "iat": now,
        "exp": expires_at,
        "jti": str(uuid.uuid4()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    if extra_claims:
        claims.update(extra_claims)

    secret = get_jwt_secret()
    token = jose_jwt.encode(claims, secret, algorithm="HS256")
    logger.debug("Access token created for subject %s (type=%s).", subject, token_type)
    return token


def verify_token_signature(
    token: str,
    expected_type: str = ACCESS_TOKEN_TYPE,
    secret: Optional[str] = None,
) -> dict:
    """
    Cryptographic-only verification (signature, expiry, claims, type, iss/aud).

    This function intentionally does NOT check the access-token revocation
    registry. It is only safe for internal token minting/registration,
    idempotent logout, and unit tests. Authenticated request paths must call
    ``verify_access_token`` with a database session.
    """
    if secret is None:
        secret = get_jwt_secret()
    elif not isinstance(secret, str) or not secret.strip():
        raise JWTConfigurationError(
            "JWT secret is not configured. Set the JWT_SECRET environment variable."
        )

    if not isinstance(token, str) or not token.strip():
        raise InvalidTokenError("Invalid token: token must be a non-empty string.")

    # 1. Check the unverified header to pin the algorithm (reject "none", RS*, etc.)
    try:
        header = jose_jwt.get_unverified_header(token)
    except JWTError:
        raise InvalidTokenError("Invalid token: unable to read token header.")
    if header.get("alg") not in SUPPORTED_ALGORITHMS:
        raise InvalidTokenError(f"Invalid token: unsupported algorithm {header.get('alg')!r}.")

    # 2. Decode and verify signature, expiry, issuer and audience.
    try:
        claims = jose_jwt.decode(
            token,
            secret,
            algorithms=list(SUPPORTED_ALGORITHMS),
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": list(REQUIRED_CLAIMS)},
        )
    except ExpiredSignatureError:
        raise InvalidTokenError("Invalid token: token has expired.")
    except JWTError:
        raise InvalidTokenError("Invalid token: signature or claims verification failed.")

    # 3. Validate required claims explicitly.
    for claim in REQUIRED_CLAIMS:
        if claim not in claims or claims[claim] is None:
            raise InvalidTokenError(f"Invalid token: missing required claim '{claim}'.")

    # 4. Validate token type.
    if claims["type"] != expected_type:
        raise InvalidTokenError(
            f"Invalid token: expected token type '{expected_type}', got {claims['type']!r}."
        )

    # 5. Validate subject and jti are usable values.
    if not isinstance(claims["sub"], str) or not claims["sub"]:
        raise InvalidTokenError("Invalid token: 'sub' claim must be a non-empty string.")
    if not isinstance(claims["jti"], str) or not claims["jti"]:
        raise InvalidTokenError("Invalid token: 'jti' claim must be a non-empty string.")

    # 6. iat must not be in the future (clock skew guard).
    iat = claims["iat"]
    if isinstance(iat, datetime):
        iat_dt = iat
    elif isinstance(iat, (int, float)):
        iat_dt = datetime.fromtimestamp(iat, tz=timezone.utc)
    else:
        try:
            iat_dt = datetime.fromisoformat(str(iat).replace("Z", "+00:00"))
        except (TypeError, ValueError):
            raise InvalidTokenError("Invalid token: 'iat' claim is not a valid datetime.")
    if iat_dt.tzinfo is None:
        iat_dt = iat_dt.replace(tzinfo=timezone.utc)
    if iat_dt > _utcnow():
        raise InvalidTokenError("Invalid token: 'iat' is in the future.")

    return claims


def verify_access_token(
    token: str,
    db,
    expected_type: str = ACCESS_TOKEN_TYPE,
    secret: Optional[str] = None,
) -> dict:
    """
    Full authentication verification for an access token.

    Requires a database session and fails closed:
      - signature/expiry/claims/issuer/audience are verified;
      - the token's jti MUST exist in the access-token registry;
      - the registry row MUST NOT be revoked;
      - any database error is treated as an authentication failure.
    """
    if db is None:
        raise InvalidTokenError(
            "Invalid token: a database session is required for revocation checks."
        )

    claims = verify_token_signature(token, expected_type=expected_type, secret=secret)

    try:
        from app.models import AccessTokenRecord

        record = db.query(AccessTokenRecord).filter(
            AccessTokenRecord.token_id == claims["jti"]
        ).first()
    except Exception as exc:  # pragma: no cover - exercised via fault injection
        logger.error(
            "Access-token registry lookup failed; failing closed (%s).",
            type(exc).__name__,
        )
        raise InvalidTokenError("Invalid token: revocation state unavailable.") from exc

    if record is None:
        raise InvalidTokenError("Invalid token: token is not registered.")
    if record.revoked:
        raise InvalidTokenError("Invalid token: token has been revoked.")

    return claims
