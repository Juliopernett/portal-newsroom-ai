"""Debtors: the clients who still owe money on a Pauta, grouped by client.

Pure logic over the data the system already keeps — `Pauta.saldo_pendiente` is
"what the client has not paid yet" (see `core.entities.pauta`). The debt is
never stored here: the view is always computed, so it can never drift from the
contracts. A client can owe on several Pautas; the section shows one row per
client with the total, how long the oldest debt has been open and when the
client was last reminded.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from core.clock import BUSINESS_TZ
from core.entities.client import Client
from core.entities.pauta import Pauta, PautaTipo
from core.entities.recordatorio_cobro import RecordatorioCobro

DIAS_ENTRE_RECORDATORIOS = 7


@dataclass(frozen=True, slots=True)
class SaldoPauta:
    """What is still owed on one Pauta."""

    pauta_id: str
    tipo: PautaTipo
    saldo_pendiente: Decimal
    fecha_pago: date
    fecha_fin: date
    dias_desde_pago: int  # how long ago the client made the (partial) payment
    vencida: bool  # the plan's end date has already passed


@dataclass(frozen=True, slots=True)
class Deudor:
    """A client with at least one Pauta that has an unpaid balance."""

    cliente: Client
    total_pendiente: Decimal
    saldos: tuple[SaldoPauta, ...]
    dias_mas_antiguo: int
    recordatorios: tuple[RecordatorioCobro, ...] = ()  # about this debt, oldest first
    por_recordar: bool = True  # never reminded, or not in the last week


@dataclass(frozen=True, slots=True)
class ResumenDeudores:
    total_por_cobrar: Decimal
    deudores: tuple[Deudor, ...]


def dia_local(recordatorio: RecordatorioCobro) -> date:
    """The calendar day in Colombia on which the reminder was sent."""
    return recordatorio.enviado_en.astimezone(BUSINESS_TZ).date()


def agrupar_deudores(
    clientes: list[Client],
    pautas: list[Pauta],
    hoy: date,
    recordatorios: list[RecordatorioCobro] | None = None,
) -> ResumenDeudores:
    """Group every Pauta with a balance by client, biggest debtor first.

    Pautas whose client no longer exists are ignored (nobody to charge).
    Within a client, the oldest payment goes first. Reminders sent before the
    oldest open payment belong to an earlier debt and are not counted.
    """
    por_id = {c.id: c for c in clientes}
    saldos: dict[str, list[SaldoPauta]] = {}
    for p in pautas:
        if p.saldo_pendiente <= 0 or p.client_id not in por_id:
            continue
        saldos.setdefault(p.client_id, []).append(
            SaldoPauta(
                pauta_id=p.id,
                tipo=p.tipo,
                saldo_pendiente=p.saldo_pendiente,
                fecha_pago=p.fecha_pago,
                fecha_fin=p.fecha_fin,
                dias_desde_pago=max(0, (hoy - p.fecha_pago).days),
                vencida=p.fecha_fin < hoy,
            )
        )
    deudores = []
    for client_id, lista in saldos.items():
        lista.sort(key=lambda s: s.fecha_pago)
        propios = sorted(
            (
                r
                for r in recordatorios or []
                if r.client_id == client_id and dia_local(r) >= lista[0].fecha_pago
            ),
            key=lambda r: r.enviado_en,
        )
        deudores.append(
            Deudor(
                cliente=por_id[client_id],
                total_pendiente=sum((s.saldo_pendiente for s in lista), Decimal("0")),
                saldos=tuple(lista),
                dias_mas_antiguo=max(s.dias_desde_pago for s in lista),
                recordatorios=tuple(propios),
                por_recordar=not propios
                or (hoy - dia_local(propios[-1])).days >= DIAS_ENTRE_RECORDATORIOS,
            )
        )
    deudores.sort(key=lambda d: (-d.total_pendiente, d.cliente.nombre.lower()))
    return ResumenDeudores(
        total_por_cobrar=sum((d.total_pendiente for d in deudores), Decimal("0")),
        deudores=tuple(deudores),
    )
