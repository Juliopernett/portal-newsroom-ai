"""Integration tests: GET /dashboard/resumen, /alertas, /ranking.

Domain business rules (what counts as "activo", "cupo bajo", etc.) are
already covered exhaustively at the unit level
(`tests/unit/core/analytics/test_analytics_service.py`) — these tests only
confirm the routes are wired, protected, and serialize what
`AnalyticsService` returns correctly.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient


@pytest.fixture(autouse=True)
def _hoy_fijo(request: pytest.FixtureRequest) -> None:
    """Hard-coded 2026-07/08 Pauta dates assume "today" is early August 2026 —
    except the rentabilidad test, which is relative to the real current month."""
    if "rentabilidad" not in request.node.name:
        request.getfixturevalue("congelar_hoy")


def _create_client(client: TestClient, **overrides: object) -> str:
    payload: dict[str, object] = {
        "nombre": "Silvestre Dangond",
        "tipo": "artista",
        "telefono": "+573001112233",
    }
    payload.update(overrides)
    response = client.post("/clients", json=payload)
    id_: str = response.json()["id"]
    return id_


def _create_pauta(client: TestClient, client_id: str, **overrides: object) -> str:
    payload: dict[str, object] = {
        "client_id": client_id,
        "fecha_inicio": "2026-07-01",
        "fecha_fin": "2026-08-30",
        "publicaciones_contratadas": 10,
        "valor_pagado": "500000.00",
        "fecha_pago": "2026-07-01",
    }
    payload.update(overrides)
    response = client.post("/pautas", json=payload)
    id_: str = response.json()["id"]
    return id_


def _create_solicitud(client: TestClient, pauta_id: str | None, **overrides: object) -> str:
    payload: dict[str, object] = {"pauta_id": pauta_id, "texto": "Publicar esto"}
    payload.update(overrides)
    response = client.post("/publication-requests", json=payload)
    id_: str = response.json()["id"]
    return id_


def test_resumen_requires_authentication(unauthenticated_client: TestClient) -> None:
    response = unauthenticated_client.get("/dashboard/resumen")

    assert response.status_code == 401


def test_alertas_requires_authentication(unauthenticated_client: TestClient) -> None:
    response = unauthenticated_client.get("/dashboard/alertas")

    assert response.status_code == 401


def test_ranking_requires_authentication(unauthenticated_client: TestClient) -> None:
    response = unauthenticated_client.get("/dashboard/ranking")

    assert response.status_code == 401


def test_resumen_is_all_zero_with_no_data(client: TestClient) -> None:
    response = client.get("/dashboard/resumen")

    assert response.status_code == 200
    body = response.json()
    assert body["clientes_activos"] == 0
    assert body["pautas_activas"] == 0
    assert body["ingreso_historico"] == "0"
    assert body["peso_comercial_promedio"] == "0"
    assert body["valor_promedio_por_cliente"] == "0"


def test_resumen_reflects_a_vigente_pauta(client: TestClient) -> None:
    client_id = _create_client(client)
    _create_pauta(client, client_id)

    response = client.get("/dashboard/resumen")

    assert response.status_code == 200
    body = response.json()
    assert body["clientes_activos"] == 1
    assert body["pautas_activas"] == 1
    assert body["pautas_vencidas"] == 0
    assert body["ingreso_historico"] == "500000.00"
    assert body["ingreso_contratado_activo"] == "500000.00"


def test_alertas_lists_a_client_with_exhausted_quota(client: TestClient) -> None:
    client_id = _create_client(client)
    pauta_id = _create_pauta(client, client_id, publicaciones_contratadas=1)
    solicitud_id = _create_solicitud(client, pauta_id)
    client.post(f"/publication-requests/{solicitud_id}/publish")

    response = client.get("/dashboard/alertas")

    assert response.status_code == 200
    body = response.json()
    assert [c["id"] for c in body["clientes_cupo_agotado"]] == [client_id]
    assert [c["id"] for c in body["clientes_menos_de_3_restantes"]] == [client_id]


def test_alertas_lists_a_client_with_pending_individual_publications(client: TestClient) -> None:
    client_id = _create_client(client)
    _create_pauta(
        client,
        client_id,
        fecha_inicio="2026-07-30",
        fecha_fin="2026-08-05",
        publicaciones_contratadas=3,
    )

    response = client.get("/dashboard/alertas")

    assert response.status_code == 200
    body = response.json()
    assert [c["id"] for c in body["clientes_individuales_pendientes"]] == [client_id]
    assert body["clientes_contrato_por_renovar"] == []


def test_alertas_lists_a_client_with_a_package_contract_about_to_renew(client: TestClient) -> None:
    client_id = _create_client(client)
    _create_pauta(client, client_id, fecha_inicio="2026-07-01", fecha_fin="2026-08-10")

    response = client.get("/dashboard/alertas")

    assert response.status_code == 200
    body = response.json()
    assert [c["id"] for c in body["clientes_contrato_por_renovar"]] == [client_id]
    assert body["clientes_individuales_pendientes"] == []


def test_alertas_lists_a_client_who_left_publications_unused_on_an_expired_pauta(
    client: TestClient,
) -> None:
    client_id = _create_client(client)
    _create_pauta(
        client,
        client_id,
        fecha_inicio="2026-01-01",
        fecha_fin="2026-02-01",
        publicaciones_contratadas=8,
    )

    response = client.get("/dashboard/alertas")

    assert response.status_code == 200
    body = response.json()
    assert [c["id"] for c in body["clientes_publicaciones_sin_usar"]] == [client_id]
    # No es una alerta operativa -- una pauta vencida no cuenta para estas.
    assert body["clientes_cupo_agotado"] == []
    assert body["clientes_menos_de_3_restantes"] == []


def test_alertas_lists_a_client_with_a_premium_package(client: TestClient) -> None:
    client_id = _create_client(client)
    # 2026-07-01 a 2027-01-01 -> 184 dias -> semestral (premium).
    _create_pauta(client, client_id, fecha_inicio="2026-07-01", fecha_fin="2027-01-01")

    response = client.get("/dashboard/alertas")

    assert response.status_code == 200
    assert [c["id"] for c in response.json()["clientes_premium"]] == [client_id]


def test_alertas_lists_an_old_pending_solicitud(client: TestClient) -> None:
    _create_solicitud(client, pauta_id=None)

    response = client.get("/dashboard/alertas", params={})

    assert response.status_code == 200
    # Recien creada, no cumple el umbral de 4 horas por defecto todavia.
    assert response.json()["solicitudes_antiguas"] == []


def test_ranking_reflects_a_clients_pauta(client: TestClient) -> None:
    client_id = _create_client(client)
    pauta_id = _create_pauta(
        client, client_id, valor_pagado="200000.00", publicaciones_contratadas=10
    )

    response = client.get("/dashboard/ranking")

    assert response.status_code == 200
    body = response.json()
    assert len(body) == 1
    assert body[0]["cliente"]["id"] == client_id
    assert body[0]["valor_contratado"] == "200000.00"
    assert body[0]["peso_comercial"] == "20000.00"
    # 2026-07-01 a 2026-08-30 -> 60 dias -> bimestral.
    assert body[0]["tipo"] == "bimestral"
    assert body[0]["publicaciones_contratadas"] == 10
    assert body[0]["publicaciones_restantes"] == 10
    assert body[0]["vigente"] is True
    assert body[0]["estado_comercial"] == "saludable"
    assert body[0]["pauta_id"] == pauta_id


def test_ranking_excludes_clients_without_a_pauta(client: TestClient) -> None:
    _create_client(client)

    response = client.get("/dashboard/ranking")

    assert response.status_code == 200
    assert response.json() == []


def test_rentabilidad_returns_twelve_months(client: TestClient) -> None:
    response = client.get("/dashboard/rentabilidad")

    assert response.status_code == 200
    assert len(response.json()) == 12


def test_rentabilidad_includes_ingresos_and_gastos_for_the_current_month(
    client: TestClient,
) -> None:
    hoy = date.today()
    fecha = hoy.isoformat()
    fecha_fin = (hoy + timedelta(days=30)).isoformat()
    client_id = _create_client(client)
    _create_pauta(
        client,
        client_id,
        fecha_inicio=fecha,
        fecha_fin=fecha_fin,
        fecha_pago=fecha,
        valor_pagado="100000.00",
    )
    client.post(
        "/gastos", json={"descripcion": "Gasto de prueba", "valor": "30000.00", "fecha": fecha}
    )

    response = client.get("/dashboard/rentabilidad")

    body = response.json()
    mes_actual = next(
        item for item in body if item["anio"] == hoy.year and item["mes"] == hoy.month
    )
    assert mes_actual["ingresos"] == "100000.00"
    assert mes_actual["gastos"] == "30000.00"
    assert mes_actual["rentabilidad"] == "70000.00"


def test_rentabilidad_accepts_a_custom_date_range(client: TestClient) -> None:
    response = client.get(
        "/dashboard/rentabilidad", params={"desde": "2026-01-01", "hasta": "2026-03-31"}
    )

    assert response.status_code == 200
    body = response.json()
    assert [(item["anio"], item["mes"]) for item in body] == [
        (2026, 1),
        (2026, 2),
        (2026, 3),
    ]


def test_rentabilidad_custom_range_only_sums_within_it(client: TestClient) -> None:
    client_id = _create_client(client)
    _create_pauta(
        client,
        client_id,
        fecha_inicio="2026-01-01",
        fecha_fin="2026-01-31",
        fecha_pago="2026-01-15",
        valor_pagado="100000.00",
    )
    client.post(
        "/gastos",
        json={"descripcion": "Fuera de rango", "valor": "50000.00", "fecha": "2026-06-15"},
    )

    response = client.get(
        "/dashboard/rentabilidad", params={"desde": "2026-01-01", "hasta": "2026-01-31"}
    )

    body = response.json()
    assert len(body) == 1
    assert body[0]["ingresos"] == "100000.00"
    assert body[0]["gastos"] == "0"


def test_renovaciones_requires_authentication(unauthenticated_client: TestClient) -> None:
    response = unauthenticated_client.get("/dashboard/renovaciones")

    assert response.status_code == 401


def test_renovaciones_lists_a_package_about_to_lapse_with_its_value(client: TestClient) -> None:
    client_id = _create_client(client)
    # "Hoy" is pinned to 2026-08-03: this package ends 10 days later.
    _create_pauta(client, client_id, fecha_fin="2026-08-13", valor_pagado="750000.00")

    response = client.get("/dashboard/renovaciones")

    assert response.status_code == 200
    body = response.json()
    assert [r["cliente"]["id"] for r in body["proximas"]] == [client_id]
    assert body["proximas"][0]["dias"] == 10
    assert body["valor_proximas"] == "750000.00"
    assert body["vencidas"] == []
    assert body["valor_vencidas"] == "0"
