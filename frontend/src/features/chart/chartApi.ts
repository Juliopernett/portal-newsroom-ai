import { api } from '@/api/client'

export interface FilaChart {
  posicion: number
  video_id: string
  titulo: string
  artista: string | null
  miniatura_url: string | null
  url: string
  vistas_semana: number
  vistas_totales: number
  tendencia: 'sube' | 'baja' | 'igual' | 'nuevo' | null
  posicion_anterior: number | null
  fijado: boolean
  parcial: boolean
}

export interface VideoSeguido {
  video_id: string
  titulo: string
  artista: string | null
  url: string
  manual: boolean
  excluido: boolean
  es_short: boolean
  duracion_segundos: number | null
  fijado_posicion: number | null
  vistas_semana: number | null
}

export interface ChartAdmin {
  actualizado: string | null
  youtube_configurado: boolean
  filas: FilaChart[]
  videos: VideoSeguido[]
}

export interface CanalChart {
  canal_id: string
  nombre: string
  artista: string | null
  activo: boolean
}

export interface Recoleccion {
  canales_ok: number
  canales_con_error: string[]
  videos_nuevos: number
  videos_seguidos: number
  snapshots: number
  error_estadisticas: string | null
}

export interface FilaEdicion {
  posicion: number
  video_id: string
  titulo: string
  artista: string | null
  miniatura_url: string | null
  url: string
  vistas_semana: number
  vistas_totales: number
  tendencia: 'sube' | 'baja' | 'igual' | 'nuevo' | null
  posicion_anterior: number | null
  fijado: boolean
}

export interface EdicionResumen {
  semana_fin: string
  estado: 'borrador' | 'publicada'
  filas: number
  sin_base: number
  generada_en: string | null
  publicada_en: string | null
}

export interface Edicion extends EdicionResumen {
  filas_detalle: FilaEdicion[]
}

export interface Clasicos {
  semana_fin: string | null
  filas_detalle: FilaEdicion[]
}

export interface EstadoSemanal {
  semana_fin: string
  nivel: 'ok' | 'info' | 'atencion' | 'error'
  mensaje: string
}

export interface AlertaReaccion {
  motivo: string
  me_gusta_pct: number | null
  comentarios_pct: number | null
  base: 'semana' | 'total'
}

const BASE = '/chart-vallenato'

// Baja la imagen desde la app (con la cookie) y devuelve el Blob PNG. Un enlace directo
// con `download` falla en el teléfono: el gestor de descargas no lleva la sesión y guarda
// la página HTML de login en vez de la imagen.
async function bajarPng(url: string): Promise<Blob> {
  const res = await fetch(url, { credentials: 'include' })
  const tipo = res.headers.get('content-type') ?? ''
  if (!res.ok || !tipo.startsWith('image/')) {
    throw new Error(res.ok ? 'La sesión venció: vuelve a entrar e inténtalo de nuevo' : `Error ${res.status}`)
  }
  return new Blob([await res.blob()], { type: 'image/png' })
}

export type LaminaChart = 'portada' | 'lista'
export type FormatoChart = 'feed' | 'historia'

export const chartApi = {
  obtener: () => api.get<ChartAdmin>(BASE),
  recolectar: () => api.post<Recoleccion>(`${BASE}/recolectar`),
  canales: () => api.get<CanalChart[]>(`${BASE}/canales`),
  agregarCanal: (referencia: string, artista: string | null) =>
    api.post<CanalChart>(`${BASE}/canales`, { referencia, artista }),
  quitarCanal: (canalId: string) => api.delete<void>(`${BASE}/canales/${canalId}`),
  agregarVideo: (referencia: string, artista: string | null) =>
    api.post<VideoSeguido>(`${BASE}/videos`, { referencia, artista }),
  estadoSemanal: () => api.get<EstadoSemanal>(`${BASE}/estado-semanal`),
  ediciones: () => api.get<EdicionResumen[]>(`${BASE}/ediciones`),
  edicion: (semana: string) => api.get<Edicion>(`${BASE}/ediciones/${semana}`),
  // Imagen PNG para redes (la sesión viaja por cookie, así que un enlace de descarga basta).
  urlImagen: (semana: string, lamina: LaminaChart, formato: FormatoChart) =>
    `${BASE}/ediciones/${semana}/imagen?lamina=${lamina}&formato=${formato}`,
  descargarImagen: (semana: string, lamina: LaminaChart, formato: FormatoChart) =>
    bajarPng(`${BASE}/ediciones/${semana}/imagen?lamina=${lamina}&formato=${formato}`),
  // Clásicos que siguen sonando (videos de más de 12 meses; se calculan al pedirlos).
  clasicos: () => api.get<Clasicos>(`${BASE}/clasicos`),
  textoClasicos: () => api.get<{ texto: string }>(`${BASE}/clasicos/texto`),
  urlImagenClasicos: (lamina: LaminaChart, formato: FormatoChart, version = 0) =>
    `${BASE}/clasicos/imagen?lamina=${lamina}&formato=${formato}&v=${version}`,
  descargarImagenClasicos: (lamina: LaminaChart, formato: FormatoChart) =>
    bajarPng(`${BASE}/clasicos/imagen?lamina=${lamina}&formato=${formato}`),
  // Vista previa del Top 10 en vivo (marca de agua, solo se ve; nunca se descarga).
  urlImagenEnVivo: (lamina: LaminaChart, formato: FormatoChart, version = 0) =>
    `${BASE}/en-vivo/imagen?lamina=${lamina}&formato=${formato}&v=${version}`,
  // Popularidad en Spotify / ranking en Deezer por canción (solo apoyo; no cambia el puesto).
  apoyo: (semana: string) =>
    api.get<Record<string, Record<string, { valor: number; url: string; manual?: boolean }>>>(
      `${BASE}/apoyo?semana=${semana}`,
    ),
  // Canciones del Top cuyas reacciones (me gusta / comentarios) no guardan proporción con las vistas.
  alertas: (semana: string) => api.get<Record<string, AlertaReaccion>>(`${BASE}/alertas?semana=${semana}`),
  buscarDeezer: (q: string) =>
    api.get<{ id: string; titulo: string; artista: string; rank: number; url: string }[]>(
      `${BASE}/deezer/buscar?q=${encodeURIComponent(q)}`,
    ),
  elegirDeezer: (videoId: string, cambio: { track_id?: string | null; ninguna?: boolean }) =>
    api.put<unknown>(`${BASE}/videos/${videoId}/deezer`, cambio),
  textoRedes: (semana: string) => api.get<{ texto: string }>(`${BASE}/ediciones/${semana}/texto`),
  regenerarEdicion: (semana: string) => api.post<Edicion>(`${BASE}/ediciones/${semana}/regenerar`),
  publicarEdicion: (semana: string) => api.post<Edicion>(`${BASE}/ediciones/${semana}/publicar`),
  decidir: (
    videoId: string,
    cambio: { excluido?: boolean; fijar_en?: number; quitar_fijo?: boolean },
  ) => api.patch<VideoSeguido>(`${BASE}/videos/${videoId}`, cambio),
}
