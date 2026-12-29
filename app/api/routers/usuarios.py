"""Routes for managing who can log in (Configuración → Usuarios).

Admin only: these paths aren't in `app.api.permisos_editor`, so editors get
403. Nobody can change their own account here, which also guarantees there is
always at least one active admin (the one making the request).
"""

from __future__ import annotations

from dataclasses import replace

from fastapi import APIRouter, Depends, HTTPException

from app.api.dependencies import get_current_user, get_password_hasher, get_unit_of_work
from app.api.schemas.usuario import UsuarioCreate, UsuarioOut, UsuarioUpdate
from core.entities.user import User
from core.ports.password_hasher import PasswordHasher
from core.ports.unit_of_work import UnitOfWork

router = APIRouter(
    prefix="/usuarios", tags=["usuarios"], dependencies=[Depends(get_current_user)]
)


@router.get("", response_model=list[UsuarioOut])
def list_usuarios(uow: UnitOfWork = Depends(get_unit_of_work)) -> list[User]:
    return uow.users.list_all()


@router.post("", response_model=UsuarioOut, status_code=201)
def create_usuario(
    payload: UsuarioCreate,
    uow: UnitOfWork = Depends(get_unit_of_work),
    hasher: PasswordHasher = Depends(get_password_hasher),
) -> User:
    email = payload.email.strip().lower()
    if any(u.email.lower() == email for u in uow.users.list_all()):
        raise HTTPException(status_code=409, detail="Ya existe un usuario con ese correo")
    nombre = payload.nombre.strip()
    if not nombre:
        raise HTTPException(status_code=422, detail="Escribe el nombre")
    user = User(
        email=email, nombre=nombre, rol=payload.rol, password_hash=hasher.hash(payload.password)
    )
    uow.users.save(user)
    uow.commit()
    return user


@router.patch("/{user_id}", response_model=UsuarioOut)
def update_usuario(
    user_id: str,
    payload: UsuarioUpdate,
    actual: User = Depends(get_current_user),
    uow: UnitOfWork = Depends(get_unit_of_work),
    hasher: PasswordHasher = Depends(get_password_hasher),
) -> User:
    if user_id == actual.id:
        raise HTTPException(
            status_code=409,
            detail="Tu propia cuenta no se cambia aquí; la contraseña está en «Cuenta»",
        )
    user = uow.users.get_by_id(user_id)
    if user is None:
        raise HTTPException(status_code=404, detail="Usuario no encontrado")
    cambios: dict[str, object] = {}
    if payload.rol is not None:
        cambios["rol"] = payload.rol
    if payload.activo is not None:
        cambios["activo"] = payload.activo
    if payload.password is not None:
        cambios["password_hash"] = hasher.hash(payload.password)
    editado = replace(user, **cambios)
    uow.users.save(editado)
    # A new password or a removed access must not leave open sessions behind.
    if payload.password is not None or payload.activo is False:
        uow.sessions.delete_by_user_id(user.id)
    uow.commit()
    return editado
