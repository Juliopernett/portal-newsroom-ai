"""Role of a team member: what the logged-in `User` may do."""

from __future__ import annotations

from enum import StrEnum


class RolUsuario(StrEnum):
    ADMIN = "admin"
    EDITOR = "editor"
