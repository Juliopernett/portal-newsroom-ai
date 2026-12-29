"""HTTP schemas for user administration (never exposes `password_hash`)."""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field

from app.api.schemas.auth import MIN_PASSWORD_LENGTH
from core.entities.rol_usuario import RolUsuario


class UsuarioOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    email: str
    nombre: str
    rol: RolUsuario
    activo: bool


class UsuarioCreate(BaseModel):
    """Request body for `POST /usuarios`."""

    email: str = Field(max_length=254, pattern=r"^\s*[^@\s]+@[^@\s]+\s*$")
    nombre: str = Field(min_length=1, max_length=200)
    rol: RolUsuario = RolUsuario.EDITOR
    password: str = Field(min_length=MIN_PASSWORD_LENGTH, max_length=256)


class UsuarioUpdate(BaseModel):
    """Request body for `PATCH /usuarios/{id}`; an unset field keeps its value."""

    rol: RolUsuario | None = None
    activo: bool | None = None
    password: str | None = Field(default=None, min_length=MIN_PASSWORD_LENGTH, max_length=256)
