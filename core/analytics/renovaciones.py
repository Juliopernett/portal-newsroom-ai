"""Renovaciones: which time-package clients are about to lapse, and which just did.

Pure logic over the data the system already keeps — nothing is stored. Each
client is judged by the Pauta of theirs that ends last (among the time
packages: an Individual purchase is never "renewed", the client just buys
another batch). If that Pauta ends within the next `DIAS_PROXIMAS` days the
client is *about to lapse*; if it ended within the last `DIAS_VENCIDAS` days,
nobody renewed it and the client is *lapsed recently*. A client who already
bought a later package has a later last-ending Pauta, so they never show up
here — "renewed" needs no flag of its own.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from core.entities.client import Client
from core.entities.pauta import Pauta, PautaTipo

DIAS_PROXIMAS = 30
DIAS_VENCIDAS = 60


@dataclass(frozen=True, slots=True)
class RenovacionItem:
    cliente: Client
    pauta_id: str
    tipo: PautaTipo
    fecha_fin: date
    dias: int  # days until it ends (0 = today); negative = ended that many days ago
    valor: Decimal  # what the client paid for that Pauta: what a renewal would be worth


@dataclass(frozen=True, slots=True)
class ResumenRenovaciones:
    proximas: tuple[RenovacionItem, ...]  # ending soonest first
    vencidas: tuple[RenovacionItem, ...]  # lapsed most recently first


def renovaciones_pendientes(
    clientes: list[Client],
    pautas: list[Pauta],
    hoy: date,
) -> ResumenRenovaciones:
    """Clients to chase for a renewal. Pautas whose client no longer exists are ignored."""
    por_id = {c.id: c for c in clientes}
    ultima: dict[str, Pauta] = {}
    for p in pautas:
        if p.client_id not in por_id or p.tipo is PautaTipo.INDIVIDUAL:
            continue
        actual = ultima.get(p.client_id)
        if actual is None or p.fecha_fin > actual.fecha_fin:
            ultima[p.client_id] = p

    proximas: list[RenovacionItem] = []
    vencidas: list[RenovacionItem] = []
    for client_id, p in ultima.items():
        dias = (p.fecha_fin - hoy).days
        item = RenovacionItem(
            cliente=por_id[client_id],
            pauta_id=p.id,
            tipo=p.tipo,
            fecha_fin=p.fecha_fin,
            dias=dias,
            valor=p.valor_pagado,
        )
        if 0 <= dias <= DIAS_PROXIMAS:
            proximas.append(item)
        elif -DIAS_VENCIDAS <= dias < 0:
            vencidas.append(item)

    proximas.sort(key=lambda i: (i.fecha_fin, i.cliente.nombre.lower()))
    vencidas.sort(key=lambda i: (-i.fecha_fin.toordinal(), i.cliente.nombre.lower()))
    return ResumenRenovaciones(proximas=tuple(proximas), vencidas=tuple(vencidas))
