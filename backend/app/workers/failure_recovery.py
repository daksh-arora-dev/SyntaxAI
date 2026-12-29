import httpx
from fastapi import HTTPException


def failure(exc):
    # Never persist provider payloads, tokens or customer text in error logs.
    if isinstance(exc, HTTPException):
        return str(exc.detail)[:200]
    if isinstance(exc, httpx.HTTPStatusError):
        return f"Provider HTTP {exc.response.status_code}"
    if isinstance(exc, ImportError):
        return f"Missing worker dependency: {exc.name}"
    return type(exc).__name__
