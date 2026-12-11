"""Routes for the Dashboard Comercial (Sprint 4B).

Every value returned here is read straight from `core.analytics.AnalyticsService`
— this router fetches the three repository lists that service needs and
serializes exactly what it computes. It never recomputes a business rule
and never touches `core.entities`/`core.services` beyond what
`AnalyticsService` already exposes.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends

from app.api.dependencies import get_current_user, get_unit_of_work
from app.api.schemas.client import ClientOut
from app.api.schemas.dashboard import (
    DashboardAlertasOut,
    DashboardResumenOut,
    RankingComercialOut,
    RenovacionesOut,
    RenovacionOut,
    RentabilidadMensualOut,
)
from app.api.schemas.publication_request import PublicationRequestOut
from core.analytics import AnalyticsService, rango_por_defecto, rentabilidad_mensual
from core.analytics.renovaciones import RenovacionItem, renovaciones_pendientes
from core.clock import now_local
from core.ports.unit_of_work import UnitOfWork

router = APIRouter(
    prefix="/dashboard", tags=["dashboard"], dependencies=[Depends(get_current_user)]
)


def _analytics(uow: UnitOfWork) -> AnalyticsService:
    return AnalyticsService(
        clients=uow.clients.list_all(),
        pautas=uow.pautas.list_all(),
        solicitudes=uow.publication_requests.list_all(),
        destinos=uow.destinos_publicacion.list_all(),
        otros_ingresos=uow.otros_ingresos.list_all(),
    )


@router.get("/resumen", response_model=DashboardResumenOut)
def get_resumen(uow: UnitOfWork = Depends(get_unit_of_work)) -> DashboardResumenOut:
    """Return the Resumen General cards — Sección 1."""
    analytics = _analytics(uow)
    return DashboardResumenOut(
        clientes_activos=analytics.cantidad_clientes_activos(),
        pautas_activas=analytics.cantidad_pautas_vigentes(),
        pautas_vencidas=analytics.cantidad_pautas_vencidas(),
        solicitudes_pendientes=analytics.cantidad_publicaciones_pendientes(),
        publicaciones_este_mes=analytics.cantidad_publicaciones_publicadas_este_mes(),
        ingreso_contratado_activo=analytics.ingresos_anio_actual(),
        ingreso_historico=analytics.ingresos_historicos(),
        peso_comercial_promedio=analytics.peso_comercial_promedio(),
        valor_promedio_por_cliente=analytics.valor_promedio_por_cliente(),
    )


@router.get("/alertas", response_model=DashboardAlertasOut)
def get_alertas(uow: UnitOfWork = Depends(get_unit_of_work)) -> DashboardAlertasOut:
    """Return the Alertas lists — Sección 2, ordered by category severity."""
    analytics = _analytics(uow)
    return DashboardAlertasOut(
        clientes_cupo_agotado=[
            ClientOut.model_validate(c) for c in analytics.clientes_con_cupo_agotado()
        ],
        clientes_por_vencer=[
            ClientOut.model_validate(c) for c in analytics.clientes_por_vencer(dias=7)
        ],
        clientes_menos_de_3_restantes=[
            ClientOut.model_validate(c)
            for c in analytics.clientes_con_menos_de_n_publicaciones_restantes(minimo=3)
        ],
        clientes_individuales_pendientes=[
            ClientOut.model_validate(c)
            for c in analytics.clientes_con_publicaciones_individuales_pendientes()
        ],
        clientes_contrato_por_renovar=[
            ClientOut.model_validate(c) for c in analytics.clientes_con_contrato_por_renovar(dias=7)
        ],
        solicitudes_antiguas=[
            PublicationRequestOut.model_validate(s) for s in analytics.solicitudes_antiguas(horas=4)
        ],
        clientes_publicaciones_sin_usar=[
            ClientOut.model_validate(c) for c in analytics.clientes_con_publicaciones_sin_usar()
        ],
        clientes_premium=[ClientOut.model_validate(c) for c in analytics.clientes_premium()],
    )


@router.get("/ranking", response_model=list[RankingComercialOut])
def get_ranking(uow: UnitOfWork = Depends(get_unit_of_work)) -> list[RankingComercialOut]:
    """Return the Ranking Comercial — Sección 3, sorted by peso_comercial desc."""
    analytics = _analytics(uow)
    return [
        RankingComercialOut(
            cliente=ClientOut.model_validate(item.cliente),
            valor_contratado=item.valor_contratado,
            peso_comercial=item.peso_comercial,
            tipo=item.tipo,
            publicaciones_contratadas=item.publicaciones_contratadas,
            publicaciones_restantes=item.publicaciones_restantes,
            fecha_vencimiento=item.fecha_vencimiento,
            vigente=item.vigente,
            estado_comercial=item.estado_comercial,
            pauta_id=item.pauta_id,
        )
        for item in analytics.ranking_comercial()
    ]


@router.get("/renovaciones", response_model=RenovacionesOut)
def get_renovaciones(uow: UnitOfWork = Depends(get_unit_of_work)) -> RenovacionesOut:
    """Time-package clients about to lapse (30 days) and those that lapsed unrenewed (60 days)."""
    resumen = renovaciones_pendientes(
        uow.clients.list_all(), uow.pautas.list_all(), now_local().date()
    )

    def _fila(item: RenovacionItem) -> RenovacionOut:
        return RenovacionOut(
            cliente=ClientOut.model_validate(item.cliente),
            pauta_id=item.pauta_id,
            tipo=item.tipo,
            fecha_fin=item.fecha_fin,
            dias=item.dias,
            valor=item.valor,
        )

    return RenovacionesOut(
        proximas=[_fila(i) for i in resumen.proximas],
        vencidas=[_fila(i) for i in resumen.vencidas],
        valor_proximas=sum((i.valor for i in resumen.proximas), Decimal("0")),
        valor_vencidas=sum((i.valor for i in resumen.vencidas), Decimal("0")),
    )


@router.get("/rentabilidad", response_model=list[RentabilidadMensualOut])
def get_rentabilidad(
    desde: date | None = None,
    hasta: date | None = None,
    uow: UnitOfWork = Depends(get_unit_of_work),
):
    """Return every calendar month in [`desde`, `hasta`], oldest first.

    Ingresos, gastos y rentabilidad por mes.

    `desde`/`hasta` default to the last 12 calendar months ending today —
    the Dashboard's own view and `GET /reportes/rentabilidad.csv` (Reportes,
    2026-08-15) are the same endpoint/default logic, not two code paths.
    Not built through `AnalyticsService`/`_analytics` — see
    `core.analytics.rentabilidad_service`'s module docstring for why
    `gastos` stays out of that class's constructor.
    """
    desde_final, hasta_final = rango_por_defecto(desde, hasta, now_local().date())
    return rentabilidad_mensual(
        uow.pautas.list_all(),
        uow.gastos.list_all(),
        uow.otros_ingresos.list_all(),
        desde=desde_final,
        hasta=hasta_final,
    )
