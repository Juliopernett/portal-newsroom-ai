import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { Copy } from 'lucide-react'
import { toast } from 'sonner'

import { errorMessage } from '@/api/client'
import { Button } from '@/components/ui/button'
import { Card } from '@/components/ui/card'
import { ContactarButton, VerClienteButton } from '@/features/alertas/components'
import { CLIENT_TYPE_LABELS } from '@/features/clientes/api'
import { PAUTA_TIPO_LABELS } from '@/features/contratos/api'
import { formatFecha, formatMoneda } from '@/lib/format'
import { deudoresApi, type Deudor } from './api'

// Mismo tono que el mensaje de cobro de Alertas; solo agrega el detalle por plan cuando
// el cliente debe en más de uno. Nunca se envía solo: se copia o se abre en WhatsApp.
function mensajeCobro(d: Deudor): string {
  const total = formatMoneda(d.total_pendiente)
  const detalle =
    d.saldos.length === 1
      ? ` de tu plan ${PAUTA_TIPO_LABELS[d.saldos[0].tipo]}`
      : ` (${d.saldos.map((s) => `${PAUTA_TIPO_LABELS[s.tipo]}: ${formatMoneda(s.saldo_pendiente)}`).join(', ')})`
  // Segundo aviso en adelante: se reconoce que ya se le había escrito.
  const yaAvisado = d.recordatorios > (d.ultimo_recordatorio === hoyColombia() ? 1 : 0)
  const saludo = yaAvisado
    ? `Hola ${d.cliente.nombre}, te escribimos de nuevo de Portal Vallenato — sigue pendiente un saldo de ${total}${detalle}.`
    : `Hola ${d.cliente.nombre}, te escribimos de Portal Vallenato — tienes un saldo pendiente de ${total}${detalle}.`
  return `${saludo} ¿Puedes completar el pago? ¡Gracias!`
}

// AAAA-MM-DD del día en Colombia, igual que las fechas que manda el servidor.
function hoyColombia(): string {
  return new Intl.DateTimeFormat('en-CA', { timeZone: 'America/Bogota' }).format(new Date())
}

async function copiarMensaje(d: Deudor): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(mensajeCobro(d))
    toast.success(`Mensaje de cobro para ${d.cliente.nombre} copiado.`)
    return true
  } catch {
    toast.error('No se pudo copiar — abre WhatsApp con el botón Contactar.')
    return false
  }
}

function UltimoRecordatorio({ d, onQuitar }: { d: Deudor; onQuitar: (id: string) => void }) {
  const id = d.ultimo_recordatorio_id
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      {d.por_recordar && (
        <span className="rounded-md bg-warning-bg px-2 py-0.5 text-xs font-medium text-warning">
          Por recordar
        </span>
      )}
      {id && d.ultimo_recordatorio ? (
        <span className="text-muted-foreground">
          Último recordatorio: {formatFecha(d.ultimo_recordatorio)}
          {d.recordatorios > 1 ? ` (van ${d.recordatorios})` : ''} ·{' '}
          <button type="button" className="underline" onClick={() => onQuitar(id)}>
            Quitar
          </button>
        </span>
      ) : (
        <span className="text-muted-foreground">Sin recordatorios todavía</span>
      )}
    </div>
  )
}

function Antiguedad({ dias }: { dias: number }) {
  const estilo =
    dias > 60
      ? 'bg-danger-bg text-danger'
      : dias > 30
        ? 'bg-warning-bg text-warning'
        : 'bg-muted text-muted-foreground'
  return (
    <span className={`rounded-md px-2 py-0.5 text-xs font-medium ${estilo}`}>
      {dias === 0 ? 'Pagó hoy' : `Sin completar hace ${dias} días`}
    </span>
  )
}

export function DeudoresPage() {
  const query = useQuery({ queryKey: ['deudores'], queryFn: deudoresApi.list })
  const data = query.data
  const queryClient = useQueryClient()
  const refrescar = () => queryClient.invalidateQueries({ queryKey: ['deudores'] })
  const quitar = useMutation({
    mutationFn: deudoresApi.quitarRecordatorio,
    onSuccess: refrescar,
    onError: (e) => toast.error(errorMessage(e)),
  })
  const recordar = useMutation({
    mutationFn: deudoresApi.recordar,
    onSuccess: (r) => {
      refrescar()
      if (r.nuevo) {
        toast.success('Recordatorio anotado.', {
          action: { label: 'Deshacer', onClick: () => quitar.mutate(r.id) },
        })
      }
    },
    onError: (e) => toast.error(errorMessage(e)),
  })

  return (
    <div className="flex flex-col gap-4">
      <div>
        <h1 className="text-lg font-semibold">Deudores</h1>
        <p className="text-sm text-muted-foreground">
          Clientes que pagaron una parte y todavía te deben el resto. Se arma solo con el saldo
          pendiente de cada contrato; para registrar un pago, edita el saldo en Contratos.
        </p>
      </div>

      {query.isLoading ? (
        <p className="text-sm text-muted-foreground">Cargando…</p>
      ) : query.isError ? (
        <p role="alert" className="rounded-md bg-danger-bg px-3 py-2 text-sm text-danger">
          No se pudo cargar la lista de deudores.{' '}
          <button type="button" className="underline" onClick={() => query.refetch()}>
            Reintentar
          </button>
        </p>
      ) : !data || data.deudores.length === 0 ? (
        <p className="rounded-lg border border-border bg-card px-4 py-6 text-center text-sm text-muted-foreground">
          ✅ Nadie te debe por ahora: no hay saldos pendientes.
        </p>
      ) : (
        <>
          <div className="grid max-w-3xl grid-cols-2 gap-3 sm:grid-cols-3">
            <Card className="gap-1 px-4 py-3">
              <p className="text-xs text-muted-foreground">Total por cobrar</p>
              <p className="text-xl font-semibold">{formatMoneda(data.total_por_cobrar)}</p>
            </Card>
            <Card className="gap-1 px-4 py-3">
              <p className="text-xs text-muted-foreground">Clientes con deuda</p>
              <p className="text-xl font-semibold">{data.cantidad}</p>
            </Card>
            <Card className="gap-1 px-4 py-3">
              <p className="text-xs text-muted-foreground">Por recordar (más de 7 días o nunca)</p>
              <p className="text-xl font-semibold">
                {data.deudores.filter((d) => d.por_recordar).length}
              </p>
            </Card>
          </div>

          <ul className="flex flex-col gap-3">
            {data.deudores.map((d) => (
              <li key={d.cliente.id}>
                <Card className="gap-3 px-4 py-4">
                  <div className="flex flex-wrap items-start justify-between gap-3">
                    <div className="min-w-0">
                      <p className="font-medium">{d.cliente.nombre}</p>
                      <p className="text-xs text-muted-foreground">
                        {CLIENT_TYPE_LABELS[d.cliente.tipo]} · {d.cliente.telefono}
                      </p>
                    </div>
                    <div className="flex flex-col items-end gap-1">
                      <p className="text-lg font-semibold">{formatMoneda(d.total_pendiente)}</p>
                      <Antiguedad dias={d.dias_mas_antiguo} />
                    </div>
                  </div>

                  <ul className="flex flex-col gap-1 text-sm text-muted-foreground">
                    {d.saldos.map((s) => (
                      <li key={s.pauta_id}>
                        Plan {PAUTA_TIPO_LABELS[s.tipo]} · pagó el {formatFecha(s.fecha_pago)} · termina el{' '}
                        {formatFecha(s.fecha_fin)}
                        {s.vencida ? ' (ya venció)' : ''} ·{' '}
                        <span className="font-medium text-foreground">
                          debe {formatMoneda(s.saldo_pendiente)}
                        </span>
                      </li>
                    ))}
                  </ul>

                  <UltimoRecordatorio d={d} onQuitar={(id) => quitar.mutate(id)} />

                  <div className="flex flex-wrap gap-2">
                    <ContactarButton
                      telefono={d.cliente.telefono}
                      mensaje={mensajeCobro(d)}
                      onClick={() => recordar.mutate(d.cliente.id)}
                    />
                    <Button
                      size="sm"
                      variant="secondary"
                      onClick={async () => {
                        if (await copiarMensaje(d)) recordar.mutate(d.cliente.id)
                      }}
                    >
                      <Copy /> Copiar mensaje
                    </Button>
                    <VerClienteButton clienteId={d.cliente.id} />
                  </div>
                </Card>
              </li>
            ))}
          </ul>
        </>
      )}
    </div>
  )
}
