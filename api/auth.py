import os
import secrets

from dotenv import load_dotenv
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

load_dotenv()

ADMIN_TOKEN = os.getenv("ADMIN_SECRET_TOKEN", "")
if len(ADMIN_TOKEN) < 32:
    raise RuntimeError(
        "ADMIN_SECRET_TOKEN manquant ou trop court (32 caractères minimum) dans .env. "
        "Générez-en un avec : python -c \"import secrets; print(secrets.token_urlsafe(32))\""
    )

_security = HTTPBearer()


def verify_admin_token(credentials: HTTPAuthorizationCredentials = Depends(_security)) -> str:
    """Vérifie le token admin (comparaison à temps constant)."""
    if not secrets.compare_digest(credentials.credentials, ADMIN_TOKEN):
        raise HTTPException(status_code=401, detail="Token invalide")
    return credentials.credentials
