"""An editor reaches only the listed routes; everything else answers 403."""

from __future__ import annotations

from collections.abc import Iterator
from datetime import date
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

import database.models  # noqa: F401  (registers tables on Base.metadata)
from app.api.dependencies import get_unit_of_work
from app.api.main import app
from app.api.permisos_editor import _PERMITIDAS, editor_puede
from core.entities.client import Client, ClientType
from core.entities.pauta import Pauta
from core.entities.rol_usuario import RolUsuario
from core.entities.user import User
from database.base import Base
from database.unit_of_work import SqlAlchemyUnitOfWork
from security.password_hasher import Argon2IdPasswordHasher

_RUTAS = {(m.upper(), ruta) for ruta, ops in app.openapi()["paths"].items() for m in ops}


def test_every_listed_permission_is_a_real_route() -> None:
    assert _PERMITIDAS <= _RUTAS


def test_editor_is_shut_out_of_money_and_settings() -> None:
    cerradas = (
        "/dashboard", "/insights", "/gastos", "/otros-ingresos", "/reportes", "/deudores",
        "/identidad-comercial", "/colores-marca", "/ai-configuracion", "/plan-pauta", "/usuarios",
    )
    for metodo, ruta in _RUTAS:
        if ruta.startswith(cerradas):
            assert not editor_puede(metodo, ruta), (metodo, ruta)


def test_editor_cannot_cancel_relink_or_close_the_chart() -> None:
    assert not editor_puede("POST", "/publication-requests/{request_id}/cancelar")
    assert not editor_puede("POST", "/publication-requests/{request_id}/link-pauta")
    assert not editor_puede("POST", "/chart-vallenato/ediciones/{semana_fin}/publicar")
    assert not editor_puede("PATCH", "/chart-vallenato/videos/{video_id}")
    assert not editor_puede("POST", "/pautas")
    assert not editor_puede("PUT", "/clients/{client_id}")


@pytest.fixture
def entrar() -> Iterator[object]:
    """Log a user of the given role into the real app, on an in-memory database."""
    engine = create_engine(
        "sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool
    )
    Base.metadata.create_all(engine)
    fabrica = sessionmaker(bind=engine, autoflush=False, autocommit=False)

    def _uow() -> Iterator[SqlAlchemyUnitOfWork]:
        with SqlAlchemyUnitOfWork(fabrica) as uow:
            yield uow

    with SqlAlchemyUnitOfWork(fabrica) as uow:
        cliente = Client(nombre="Artista", tipo=list(ClientType)[0], telefono="3001234567")
        uow.clients.save(cliente)
        uow.pautas.save(
            Pauta(
                client_id=cliente.id,
                fecha_inicio=date(2026, 1, 1),
                fecha_fin=date(2026, 1, 31),
                publicaciones_contratadas=4,
                valor_pagado=Decimal("500000"),
                fecha_pago=date(2026, 1, 2),
            )
        )
        for rol in RolUsuario:
            uow.users.save(
                User(
                    email=f"{rol.value}@example.com",
                    password_hash=Argon2IdPasswordHasher().hash("clave-de-prueba"),
                    nombre=rol.value,
                    rol=rol,
                )
            )
        uow.commit()

    def _entrar(rol: str) -> TestClient:
        cliente_http = TestClient(app)
        r = cliente_http.post(
            "/auth/login", json={"email": f"{rol}@example.com", "password": "clave-de-prueba"}
        )
        assert r.status_code == 200
        assert r.json()["rol"] == rol
        return cliente_http

    app.dependency_overrides[get_unit_of_work] = _uow
    yield _entrar
    app.dependency_overrides.clear()


def test_editor_gets_403_and_no_figures(entrar) -> None:
    editor = entrar("editor")

    for ruta in ("/dashboard/resumen", "/gastos", "/deudores", "/identidad-comercial"):
        assert editor.get(ruta).status_code == 403, ruta
    [pauta] = editor.get("/pautas").json()
    assert Decimal(pauta["valor_pagado"]) == 0
    assert Decimal(pauta["peso_comercial"]) == 1
    [cliente] = editor.get("/clients").json()
    assert cliente["nombre"] == "Artista"
    assert cliente["telefono"] == ""
    assert editor.get("/publication-requests").status_code == 200


def test_admin_keeps_everything(entrar) -> None:
    admin = entrar("admin")

    assert admin.get("/gastos").status_code == 200
    [pauta] = admin.get("/pautas").json()
    assert Decimal(pauta["valor_pagado"]) == 500000


def test_admin_creates_resets_and_removes_a_user(entrar) -> None:
    admin = entrar("admin")
    datos = {"email": " Nuevo@Example.com ", "nombre": "Nuevo", "password": "clave-temporal-1"}
    nuevo = admin.post("/usuarios", json=datos).json()
    assert (nuevo["email"], nuevo["rol"], nuevo["activo"]) == ("nuevo@example.com", "editor", True)
    assert admin.post("/usuarios", json=datos).status_code == 409

    otro = TestClient(app)
    credenciales = {"email": "nuevo@example.com", "password": "clave-temporal-1"}
    assert otro.post("/auth/login", json=credenciales).status_code == 200
    assert otro.get("/usuarios").status_code == 403

    assert admin.patch(f"/usuarios/{nuevo['id']}", json={"activo": False}).status_code == 200
    assert otro.get("/auth/me").status_code == 401
    assert otro.post("/auth/login", json=credenciales).status_code == 401

    admin.patch(f"/usuarios/{nuevo['id']}", json={"activo": True, "password": "otra-clave-temporal"})
    assert otro.post("/auth/login", json=credenciales).status_code == 401
    credenciales["password"] = "otra-clave-temporal"
    assert otro.post("/auth/login", json=credenciales).status_code == 200


def test_admin_cannot_lock_themselves_out(entrar) -> None:
    admin = entrar("admin")
    yo = admin.get("/auth/me").json()["id"]

    assert admin.patch(f"/usuarios/{yo}", json={"activo": False}).status_code == 409
    assert admin.patch(f"/usuarios/{yo}", json={"rol": "editor"}).status_code == 409
