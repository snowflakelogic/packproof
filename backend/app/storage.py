"""Backend-only access to the private artwork bucket."""

import logging
from typing import Annotated

import httpx
from fastapi import Depends, HTTPException
from pydantic import ValidationError
from pydantic_settings import SettingsError

from app.settings import StorageSettings

PREVIEW_SECONDS = 60
logger = logging.getLogger(__name__)


class Storage:
    def __init__(self, settings: StorageSettings):
        self.base = settings.supabase_url.rstrip("/") + "/storage/v1"
        self.bucket = settings.supabase_storage_bucket
        self._key = settings.supabase_secret_key

    def request(self, method, route, **kwargs):
        try:
            with httpx.Client(
                base_url=self.base + "/",
                timeout=25,
                headers={"apikey": self._key.get_secret_value()},
            ) as client:
                return client.request(method, route, **kwargs)
        except httpx.HTTPError:
            raise HTTPException(503, "Storage unavailable") from None

    def download(self, path: str) -> bytes:
        response = self.request("GET", f"object/authenticated/{self.bucket}/{path}")
        if not response.is_success:
            raise HTTPException(502, "Artwork download failed")
        return response.content

    def upload(self, path: str, data: bytes, mime: str):
        response = self.request(
            "POST",
            f"object/{self.bucket}/{path}",
            content=data,
            headers={
                "Content-Type": mime,
                "x-upsert": "false",
                "Cache-Control": "no-store",
            },
        )
        if not response.is_success:
            raise HTTPException(502, "Storage upload failed")

    def discard(self, path: str):
        try:
            response = self.request(
                "DELETE", f"object/{self.bucket}", json={"prefixes": [path]}
            )
            if response.is_success:
                return
        except HTTPException:
            pass
        logger.error("Reconcile uncommitted object %s", path)

    def sign(self, path: str) -> str:
        route = f"object/sign/{self.bucket}/{path}"
        response = self.request("POST", route, json={"expiresIn": PREVIEW_SECONDS})
        if response.status_code == 404 or (
            response.status_code == 400 and "not found" in response.text.lower()
        ):
            raise HTTPException(404, "Image unavailable")
        if response.is_success:
            try:
                signed = response.json()["signedURL"]
                if isinstance(signed, str) and signed.startswith(f"/{route}?token="):
                    return self.base + signed
            except ValueError, KeyError, TypeError:
                pass
        raise HTTPException(502, "Preview unavailable")


def get_storage() -> Storage:
    try:
        return Storage(StorageSettings())
    except ValidationError, SettingsError:
        raise HTTPException(503, "Storage unavailable") from None


PrivateStorage = Annotated[Storage, Depends(get_storage)]
