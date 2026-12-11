import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Banknote, RefreshCw } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { PAUTA_TIPO_LABELS } from '@/features/contratos/api'
import type { Deudores } from '@/features/deudores/api'
import { formatMoneda } from '@/lib/format'
import type { Renovacion, Renovaciones } from './api'

const FILAS_VISIBLES = 5

function textoDias(dias: number): string {
  if (dias === 0) return 'vence hoy'
  if (dias === 1) return 'vence mañana'
  if (dias > 0) return `vence en ${dias} días`
  if (dias === -1) return 'venció ayer'
  return `venció hace ${-dias} días`
}

function FilaRenovacion({ item, onClick }: { item: Renovacion; onClick: () => void }) {
  const urgente = item.dias >= 0 && item.dias <= 7
  return (
    <button
      type="button"
      onClick={onClick}
      className="flex w-full items-center gap-3 py-2.5 text-left text-sm transition-colors hover:bg-accent"
    >
      <div className="min-w-0 flex-1">
        <p className="truncate font-medium">{item.cliente.nombre}</p>
        <p className={urgente ? 'text-xs text-danger' : 'text-xs text-muted-foreground'}>
          {PAUTA_TIPO_LABELS[item.tipo]} · {textoDias(item.dias)}
        </p>
      </div>
      <span className="shrink-0 font-medium">{formatMoneda(item.valor)}</span>
    </button>
  )
}

/** Renovaciones: quién vence pronto y quién venció sin renovar. */
function RenovacionesCard({
  data,
  loading,
  onClienteClick,
}: {
  data: Renovaciones | undefined
  loading: boolean
  onClienteClick: (clienteId: string) => void
}) {
  const [tab, setTab] = useState<'proximas' | 'vencidas'>('proximas')
  const [verTodas, setVerTodas] = useState(false)
  const lista = tab === 'proximas' ? (data?.proximas ?? []) : (data?.vencidas ?? [])
  const valor = tab === 'proximas' ? data?.valor_proximas : data?.valor_vencidas
  const vacio =
    tab === 'proximas'
      ? 'Ninguna pauta vence en los próximos 30 días.'
      : 'Ninguna pauta venció sin renovar en los últimos 60 días.'

  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-border bg-card p-3">
      <div className="flex items-center gap-2">
        <RefreshCw className="size-4 text-muted-foreground" />
        <h3 className="text-sm font-semibold">Renovaciones</h3>
      </div>
      <div className="inline-flex w-fit rounded-lg border border-border p-1" role="tablist">
        {(['proximas', 'vencidas'] as const).map((key) => (
          <button
            key={key}
            type="button"
            role="tab"
            aria-selected={tab === key}
            onClick={() => {
              setTab(key)
              setVerTodas(false)
            }}
            className={`rounded-md px-2.5 py-1 text-xs font-medium transition-colors ${
              tab === key ? 'bg-brand text-brand-foreground' : 'text-muted-foreground hover:bg-accent'
            }`}
          >
            {key === 'proximas' ? 'Vencen en 30 días' : 'Vencidas sin renovar'} (
            {key === 'proximas' ? (data?.proximas.length ?? 0) : (data?.vencidas.length ?? 0)})
          </button>
        ))}
      </div>
      {loading ? (
        <p className="text-sm text-muted-foreground">Cargando…</p>
      ) : lista.length === 0 ? (
        <p className="text-sm text-muted-foreground">{vacio}</p>
      ) : (
        <>
          <p className="text-xs text-muted-foreground">
            En juego: <span className="font-medium text-foreground">{formatMoneda(valor ?? 0)}</span> (lo que pagó cada
            uno por su última pauta)
          </p>
          <div className="flex flex-col divide-y divide-border">
            {(verTodas ? lista : lista.slice(0, FILAS_VISIBLES)).map((item) => (
              <FilaRenovacion key={item.pauta_id} item={item} onClick={() => onClienteClick(item.cliente.id)} />
            ))}
          </div>
          {lista.length > FILAS_VISIBLES && (
            <Button variant="outline" size="sm" className="w-fit" onClick={() => setVerTodas((v) => !v)}>
              {verTodas ? 'Ver menos' : `Ver todas (${lista.length})`}
            </Button>
          )}
        </>
      )}
    </div>
  )
}

/** Por cobrar: cuánto dinero está pendiente y de quién. */
function PorCobrarCard({ data, loading }: { data: Deudores | undefined; loading: boolean }) {
  const navigate = useNavigate()
  const deudores = data?.deudores ?? []
  const porRecordar = deudores.filter((d) => d.por_recordar).length

  return (
    <div className="flex min-w-0 flex-col gap-2 rounded-lg border border-border bg-card p-3">
      <div className="flex items-center gap-2">
        <Banknote className="size-4 text-muted-foreground" />
        <h3 className="text-sm font-semibold">Por cobrar</h3>
        <Button variant="outline" size="sm" className="ml-auto" onClick={() => navigate('/deudores')}>
          Ver todos
        </Button>
      </div>
      {loading ? (
        <p className="text-sm text-muted-foreground">Cargando…</p>
      ) : deudores.length === 0 ? (
        <p className="text-sm text-muted-foreground">Nadie tiene saldo pendiente.</p>
      ) : (
        <>
          <p className="text-xs text-muted-foreground">
            <span className="text-lg font-semibold text-foreground">{formatMoneda(data!.total_por_cobrar)}</span> de{' '}
            {data!.cantidad} cliente{data!.cantidad === 1 ? '' : 's'}
            {porRecordar > 0 && (
              <span className="text-danger">
                {' '}
                · {porRecordar} sin recordar esta semana
              </span>
            )}
          </p>
          <div className="flex flex-col divide-y divide-border">
            {deudores.slice(0, FILAS_VISIBLES).map((d) => (
              <button
                key={d.cliente.id}
                type="button"
                onClick={() => navigate('/deudores')}
                className="flex w-full items-center gap-3 py-2.5 text-left text-sm transition-colors hover:bg-accent"
              >
                <div className="min-w-0 flex-1">
                  <p className="truncate font-medium">{d.cliente.nombre}</p>
                  <p className="text-xs text-muted-foreground">
                    Debe hace {d.dias_mas_antiguo} día{d.dias_mas_antiguo === 1 ? '' : 's'}
                    {d.por_recordar ? ' · por recordar' : ''}
                  </p>
                </div>
                <span className="shrink-0 font-medium">{formatMoneda(d.total_pendiente)}</span>
              </button>
            ))}
          </div>
          {deudores.length > FILAS_VISIBLES && (
            <p className="text-xs text-muted-foreground">y {deudores.length - FILAS_VISIBLES} más</p>
          )}
        </>
      )}
    </div>
  )
}

export function AccionesSection({
  renovaciones,
  renovacionesLoading,
  deudores,
  deudoresLoading,
  onClienteClick,
}: {
  renovaciones: Renovaciones | undefined
  renovacionesLoading: boolean
  deudores: Deudores | undefined
  deudoresLoading: boolean
  onClienteClick: (clienteId: string) => void
}) {
  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-base font-semibold">Para actuar</h2>
      <div className="grid gap-3 md:grid-cols-2">
        <RenovacionesCard data={renovaciones} loading={renovacionesLoading} onClienteClick={onClienteClick} />
        <PorCobrarCard data={deudores} loading={deudoresLoading} />
      </div>
    </section>
  )
}
