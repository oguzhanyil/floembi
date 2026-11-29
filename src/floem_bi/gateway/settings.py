"""Desktop ve yayın API'sinin ortak Floemway ayarları."""
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints


class GatewayNameIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class GatewayCreateIn(GatewayNameIn):
    workspace_id: int


class GatewaySourceEditIn(BaseModel):
    gateway_id: int
    server: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    database: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
    username: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=254)]
    password: str | None = Field(default=None, min_length=1, max_length=500)


class GatewaySourceIn(GatewaySourceEditIn):
    password: str = Field(min_length=1, max_length=500)
