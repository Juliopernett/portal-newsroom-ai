import { api } from '@/api/client'
import type { DashboardAlertas, RankingComercialItem } from '@/features/alertas/api'
import type { Client } from '@/features/clientes/api'
import type { PautaTipo } from '@/features/contratos/api'

export interface DashboardResumen {
  clientes_activos: number
  pautas_activas: number
  pautas_vencidas: number
  solicitudes_pendientes: number
  publicaciones_este_mes: number
  ingreso_contratado_activo: string
  ingreso_historico: string
  peso_comercial_promedio: string
  valor_promedio_por_cliente: string
}

export interface RentabilidadMensual {
  anio: number
  mes: number
  ingresos: string
  gastos: string
  rentabilidad: string
}

export interface Renovacion {
  cliente: Client
  pauta_id: string
  tipo: PautaTipo
  fecha_fin: string
  /** Días hasta que vence (0 = hoy); negativo = venció hace tantos días. */
  dias: number
  /** Lo que pagó por esa pauta: lo que valdría renovarla. */
  valor: string
}

export interface Renovaciones {
  proximas: Renovacion[]
  vencidas: Renovacion[]
  valor_proximas: string
  valor_vencidas: string
}

export const dashboardApi = {
  resumen: () => api.get<DashboardResumen>('/dashboard/resumen'),
  renovaciones: () => api.get<Renovaciones>('/dashboard/renovaciones'),
  alertas: () => api.get<DashboardAlertas>('/dashboard/alertas'),
  ranking: () => api.get<RankingComercialItem[]>('/dashboard/ranking'),
  // desde/hasta default to the last 12 calendar months on the backend
  // when omitted — same endpoint/default logic Reportes' CSV export uses.
  rentabilidad: (desde?: string, hasta?: string) => {
    const params = new URLSearchParams()
    if (desde) params.set('desde', desde)
    if (hasta) params.set('hasta', hasta)
    const query = params.toString()
    return api.get<RentabilidadMensual[]>(`/dashboard/rentabilidad${query ? `?${query}` : ''}`)
  },
}
