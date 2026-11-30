"""Integration tests: GET /deudores (clients who owe money, grouped)."""

from __future__ import annotations

from datetime import timedelta

from fastapi.testclient import TestClient

from core.clock import now_local


def _cliente(client: TestClient, nombre: str) -> str:
    r = client.post(
        "/clients", json={"nombre": nombre, "tipo": "artista", "telefono": "+573001112233"}
    )
    id_: str = r.json()["id"]
    return id_


def _pauta(client: TestClient, client_id: str, saldo: str, dias_atras: int) -> None:
    hoy = now_local().date()
    r = client.post(
        "/pautas",
        json={
            "client_id": client_id,
            "fecha_inicio": str(hoy - timedelta(days=dias_atras)),
            "fecha_fin": str(hoy + timedelta(days=60)),
            "publicaciones_contratadas": 10,
            "valor_pagado": "500000.00",
            "fecha_pago": str(hoy - timedelta(days=dias_atras)),
            "saldo_pendiente": saldo,
        },
    )
    assert r.status_code == 201, r.text


def test_requires_authentication(unauthenticated_client: TestClient) -> None:
    assert unauthenticated_client.get("/deudores").status_code == 401


def test_empty_when_nobody_owes(client: TestClient) -> None:
    body = client.get("/deudores").json()
    assert body == {"total_por_cobrar": "0", "cantidad": 0, "deudores": []}


def test_lists_debtors_grouped_with_total_and_age(client: TestClient) -> None:
    ana, beto, al_dia = (
        _cliente(client, "Ana"),
        _cliente(client, "Beto"),
        _cliente(client, "Al día"),
    )
    _pauta(client, ana, "100000", 10)
    _pauta(client, ana, "300000", 45)
    _pauta(client, beto, "900000", 5)
    _pauta(client, al_dia, "0", 5)

    body = client.get("/deudores").json()

    assert body["cantidad"] == 2
    assert float(body["total_por_cobrar"]) == 1_300_000
    primero, segundo = body["deudores"]
    assert primero["cliente"]["nombre"] == "Beto" and float(primero["total_pendiente"]) == 900_000
    assert segundo["cliente"]["nombre"] == "Ana"
    assert segundo["dias_mas_antiguo"] == 45
    assert [s["dias_desde_pago"] for s in segundo["saldos"]] == [45, 10]
    assert segundo["cliente"]["telefono"] == "+573001112233"


def test_a_reminder_is_noted_once_a_day_and_can_be_undone(client: TestClient) -> None:
    ana = _cliente(client, "Ana")
    _pauta(client, ana, "100000", 10)
    assert client.get("/deudores").json()["deudores"][0]["por_recordar"] is True

    primero = client.post(f"/deudores/{ana}/recordatorios")
    repetido = client.post(f"/deudores/{ana}/recordatorios")

    assert primero.status_code == 201 and primero.json()["nuevo"] is True
    assert repetido.json() == {"id": primero.json()["id"], "nuevo": False}
    deudor = client.get("/deudores").json()["deudores"][0]
    assert deudor["recordatorios"] == 1 and deudor["por_recordar"] is False
    assert deudor["ultimo_recordatorio"] == str(now_local().date())

    assert client.delete(f"/deudores/recordatorios/{primero.json()['id']}").status_code == 204
    deudor = client.get("/deudores").json()["deudores"][0]
    assert deudor["recordatorios"] == 0 and deudor["ultimo_recordatorio"] is None


def test_reminder_errors(client: TestClient) -> None:
    al_dia = _cliente(client, "Sin deuda")
    assert client.post(f"/deudores/{al_dia}/recordatorios").status_code == 404
    assert client.delete("/deudores/recordatorios/no-existe").status_code == 404


def test_reminders_require_login(unauthenticated_client: TestClient) -> None:
    assert unauthenticated_client.post("/deudores/x/recordatorios").status_code == 401
    assert unauthenticated_client.delete("/deudores/recordatorios/x").status_code == 401
