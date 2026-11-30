"""HS256 session token carrying only the session id. The passport number never travels in the token."""
import time

import jwt


def sign_session(sid: str, secret: str, ttl_seconds: int) -> str:
    now = int(time.time())
    return jwt.encode({'sid': sid, 'iat': now, 'exp': now + ttl_seconds}, secret, algorithm='HS256')


def verify_session(token: str, secret: str) -> str | None:
    """The session id, or None for anything tampered, foreign or expired."""
    try:
        payload = jwt.decode(token, secret, algorithms=['HS256'], options={'require': ['exp', 'iat']})
    except jwt.PyJWTError:
        return None
    sid = payload.get('sid')
    return sid if isinstance(sid, str) else None
