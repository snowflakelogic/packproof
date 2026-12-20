from typing import Literal

from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="PackProof API", version="0.1.0")


class HealthResponse(BaseModel):
    status: Literal["ok"]


@app.get("/health")
async def health() -> HealthResponse:
    """Report process liveness without contacting external services."""
    return HealthResponse(status="ok")
