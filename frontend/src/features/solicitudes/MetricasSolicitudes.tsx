import { AlertTriangle, CheckCircle2, Clock, DollarSign, Inbox, Target } from 'lucide-react'

import type { Pauta } from '@/features/contratos/api'
import { formatMoneda, fechaNegocioISO, sumarDiasFecha } from '@/lib/format'
import { useEsEditor } from '@/features/auth/AuthProvider'
import type { Solicitud } from './api'
import { formatHoras, horasEnEspera, scoreSolicitud } from './utils'

function esClientePremium(clientId: string, pautas: Pauta[]): boolean {
  return pautas.some(
    (p) => p.client_id === clientId && p.vigente && (p.tipo === 'semestral' || p.tipo === 'anual'),
  )
}

function StatTile({ icon: Icon, valor, label }: { icon: typeof Inbox; valor: string | number; label: string }) {
  return (
    <div className="flex flex-col gap-1 rounded-lg border border-border bg-card p-3">
      <Icon className="size-4 text-muted-foreground" />
      <span className="text-lg font-semibold">{valor}</span>
      <span className="text-xs text-muted-foreground">{label}</span>
    </div>
  )
}

export function MetricasSolicitudes({
  pendientes,
  publicadas,
  pautasById,
  pautas,
}: {
  pendientes: Solicitud[]
  publicadas: Solicitud[]
  pautasById: Map<string, Pauta>
  pautas: Pauta[]
}) {
  const esEditor = useEsEditor()
  const pautaDe = (s: Solicitud) => (s.pauta_id ? (pautasById.get(s.pauta_id) ?? null) : null)

  const premiumPendientes = pendientes.filter((s) => {
    const pauta = pautaDe(s)
    return pauta && esClientePremium(pauta.client_id, pautas)
  }).length

  const valorPendiente = pendientes.reduce((acc, s) => {
    const pauta = pautaDe(s)
    return acc + (pauta ? Number(pauta.peso_comercial) : 0)
  }, 0)

  const hoyStr = fechaNegocioISO()
  const ayerStr = sumarDiasFecha(hoyStr, -1)
  // "Hoy"/"ayer" se miden por la hora real en que salió la última publicación
  // (fecha_publicacion_real) y, en las solicitudes cerradas antes de que
  // existiera ese campo, por fecha_cierre — no por fecha_recepcion: una
  // solicitud recibida ayer y publicada hoy cuenta hoy.
  const fechaPublicada = (s: Solicitud) => s.fecha_publicacion_real ?? s.fecha_cierre
  const publicadasEn = (dia: string) =>
    publicadas.filter((s) => {
      const f = fechaPublicada(s)
      return f && fechaNegocioISO(f) === dia
    })
  const valorDe = (lista: Solicitud[]) =>
    lista.reduce((acc, s) => {
      const pauta = pautaDe(s)
      return acc + (pauta ? Number(pauta.peso_comercial) : 0)
    }, 0)
  const publicadasHoyList = publicadasEn(hoyStr)
  const publicadasHoy = publicadasHoyList.length
  const valorPublicadoHoy = valorDe(publicadasHoyList)
  const valorPublicadoAyer = valorDe(publicadasEn(ayerStr))

  const horasPendientes = pendientes.map((s) => horasEnEspera(s.fecha_recepcion))
  const tiempoPromedio =
    horasPendientes.length > 0 ? horasPendientes.reduce((acc, h) => acc + h, 0) / horasPendientes.length : null

  const criticas = pendientes.filter((s) => scoreSolicitud(s, pautaDe(s), horasEnEspera(s.fecha_recepcion)).emoji === '🔥').length

  return (
    <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-8">
      <StatTile icon={Inbox} valor={pendientes.length} label="Pendientes" />
      {!esEditor && <StatTile icon={Target} valor={premiumPendientes} label="Premium pendientes" />}
      <StatTile icon={CheckCircle2} valor={publicadasHoy} label="Publicadas hoy" />
      {!esEditor && (
        <>
          <StatTile icon={DollarSign} valor={formatMoneda(valorPublicadoHoy)} label="Valor publicado hoy" />
          <StatTile icon={DollarSign} valor={formatMoneda(valorPublicadoAyer)} label="Valor publicado ayer" />
          <StatTile icon={DollarSign} valor={formatMoneda(valorPendiente)} label="Valor pendiente por publicar" />
        </>
      )}
      <StatTile
        icon={Clock}
        valor={tiempoPromedio === null ? '—' : formatHoras(tiempoPromedio).replace('hace ', '')}
        label="Espera promedio"
      />
      <StatTile icon={AlertTriangle} valor={criticas} label="Críticas" />
    </div>
  )
}
