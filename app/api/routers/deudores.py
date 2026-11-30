"""Route for the Deudores section: who owes money, how much and since when.

The debt is computed on every request from the contracts (`Pauta`) — the
balance itself is still edited where it always was (the Pauta form). The only
thing written here is the log of reminders the editor sent.
"""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException, Response, status

from app.api.dependencies import get_current_user, get_unit_of_work
from app.api.schemas.client import ClientOut
from app.api.schemas.deudores import DeudoresOut, DeudorOut, RecordatorioOut, SaldoPautaOut
from core.clock import now_local
from core.entities.recordatorio_cobro import RecordatorioCobro
from core.ports.unit_of_work import UnitOfWork
from core.services.deudores_service import ResumenDeudores, agrupar_deudores, dia_local

router = APIRouter(prefix="/deudores", tags=["deudores"], dependencies=[Depends(get_current_user)])


def _resumen(uow: UnitOfWork) -> ResumenDeudores:
    return agrupar_deudores(
        uow.clients.list_all(),
        uow.pautas.list_all(),
        now_local().date(),
        uow.recordatorios_cobro.list_all(),
    )


@router.get("", response_model=DeudoresOut)
def listar_deudores(uow: UnitOfWork = Depends(get_unit_of_work)) -> DeudoresOut:
    """Clients with an unpaid balance, the biggest debt first, with the total to collect."""
    resumen = _resumen(uow)
    return DeudoresOut(
        total_por_cobrar=resumen.total_por_cobrar,
        cantidad=len(resumen.deudores),
        deudores=[
            DeudorOut(
                cliente=ClientOut.model_validate(d.cliente),
                total_pendiente=d.total_pendiente,
                dias_mas_antiguo=d.dias_mas_antiguo,
                saldos=[
                    SaldoPautaOut(
                        pauta_id=s.pauta_id,
                        tipo=s.tipo,
                        saldo_pendiente=s.saldo_pendiente,
                        fecha_pago=s.fecha_pago,
                        fecha_fin=s.fecha_fin,
                        dias_desde_pago=s.dias_desde_pago,
                        vencida=s.vencida,
                    )
                    for s in d.saldos
                ],
                recordatorios=len(d.recordatorios),
                ultimo_recordatorio_id=d.recordatorios[-1].id if d.recordatorios else None,
                ultimo_recordatorio=dia_local(d.recordatorios[-1]) if d.recordatorios else None,
                por_recordar=d.por_recordar,
            )
            for d in resumen.deudores
        ],
    )


@router.post(
    "/{client_id}/recordatorios",
    response_model=RecordatorioOut,
    status_code=status.HTTP_201_CREATED,
)
def anotar_recordatorio(
    client_id: str, uow: UnitOfWork = Depends(get_unit_of_work)
) -> RecordatorioOut:
    """Note that this debtor was reminded today (once per day, however many clicks)."""
    deudor = next((d for d in _resumen(uow).deudores if d.cliente.id == client_id), None)
    if deudor is None:
        raise HTTPException(status_code=404, detail="Este cliente no tiene saldo pendiente")
    if deudor.recordatorios and dia_local(deudor.recordatorios[-1]) == now_local().date():
        return RecordatorioOut(id=deudor.recordatorios[-1].id, nuevo=False)
    nuevo = RecordatorioCobro(client_id=client_id, monto=deudor.total_pendiente)
    uow.recordatorios_cobro.save(nuevo)
    uow.commit()
    return RecordatorioOut(id=nuevo.id, nuevo=True)


@router.delete("/recordatorios/{recordatorio_id}", status_code=status.HTTP_204_NO_CONTENT)
def quitar_recordatorio(
    recordatorio_id: str, uow: UnitOfWork = Depends(get_unit_of_work)
) -> Response:
    """Undo a reminder noted by mistake."""
    if not uow.recordatorios_cobro.delete(recordatorio_id):
        raise HTTPException(status_code=404, detail="Recordatorio no encontrado")
    uow.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
