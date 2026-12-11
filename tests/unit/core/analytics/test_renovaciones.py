"""Unit tests for core.analytics.renovaciones."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from core.analytics.renovaciones import renovaciones_pendientes
from core.entities.client import Client, ClientType
from core.entities.pauta import Pauta

HOY = date(2026, 12, 11)


def _cliente(nombre: str) -> Client:
    return Client(nombre=nombre, tipo=ClientType.ARTISTA, telefono="+573001112233")


def _pauta(cliente: Client, *, fin: date, dias: int = 90, valor: str = "900000") -> Pauta:
    return Pauta(
        client_id=cliente.id,
        fecha_inicio=fin - timedelta(days=dias),
        fecha_fin=fin,
        publicaciones_contratadas=10,
        valor_pagado=Decimal(valor),
        fecha_pago=fin - timedelta(days=dias),
    )


def test_lists_packages_ending_within_30_days_soonest_first() -> None:
    ana, beto, cata = _cliente("Ana"), _cliente("Beto"), _cliente("Cata")
    pautas = [
        _pauta(ana, fin=HOY + timedelta(days=20)),
        _pauta(beto, fin=HOY + timedelta(days=3)),
        _pauta(cata, fin=HOY + timedelta(days=31)),  # too far ahead
    ]

    resumen = renovaciones_pendientes([ana, beto, cata], pautas, HOY)

    assert [i.cliente.nombre for i in resumen.proximas] == ["Beto", "Ana"]
    assert [i.dias for i in resumen.proximas] == [3, 20]
    assert resumen.vencidas == ()


def test_a_package_ending_today_is_still_about_to_lapse() -> None:
    ana = _cliente("Ana")

    resumen = renovaciones_pendientes([ana], [_pauta(ana, fin=HOY)], HOY)

    assert [i.dias for i in resumen.proximas] == [0]


def test_lists_packages_that_lapsed_in_the_last_60_days_most_recent_first() -> None:
    ana, beto, cata = _cliente("Ana"), _cliente("Beto"), _cliente("Cata")
    pautas = [
        _pauta(ana, fin=HOY - timedelta(days=40)),
        _pauta(beto, fin=HOY - timedelta(days=2)),
        _pauta(cata, fin=HOY - timedelta(days=61)),  # lapsed too long ago
    ]

    resumen = renovaciones_pendientes([ana, beto, cata], pautas, HOY)

    assert [i.cliente.nombre for i in resumen.vencidas] == ["Beto", "Ana"]
    assert [i.dias for i in resumen.vencidas] == [-2, -40]
    assert resumen.proximas == ()


def test_a_client_who_already_renewed_is_not_listed() -> None:
    ana = _cliente("Ana")
    pautas = [
        _pauta(ana, fin=HOY - timedelta(days=5)),  # lapsed, but...
        _pauta(ana, fin=HOY + timedelta(days=80)),  # ...bought the next package
    ]

    resumen = renovaciones_pendientes([ana], pautas, HOY)

    assert resumen.proximas == ()
    assert resumen.vencidas == ()


def test_the_value_is_what_the_expiring_pauta_was_worth() -> None:
    ana = _cliente("Ana")
    pauta = _pauta(ana, fin=HOY + timedelta(days=10), valor="1250000")

    resumen = renovaciones_pendientes([ana], [pauta], HOY)

    assert resumen.proximas[0].valor == Decimal("1250000")
    assert resumen.proximas[0].pauta_id == pauta.id


def test_individual_purchases_are_never_renewals() -> None:
    ana = _cliente("Ana")
    individual = _pauta(ana, fin=HOY + timedelta(days=5), dias=7)

    resumen = renovaciones_pendientes([ana], [individual], HOY)

    assert resumen.proximas == ()


def test_pautas_of_a_deleted_client_are_ignored() -> None:
    fantasma = _cliente("Fantasma")

    resumen = renovaciones_pendientes([], [_pauta(fantasma, fin=HOY + timedelta(days=5))], HOY)

    assert resumen.proximas == ()
