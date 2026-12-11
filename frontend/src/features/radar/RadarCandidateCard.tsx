import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import {
  Bookmark,
  ChevronDown,
  ChevronUp,
  ClipboardPaste,
  Download,
  ExternalLink,
  Loader2,
  Newspaper,
  Sparkles,
  Trash2,
} from 'lucide-react'
import { toast } from 'sonner'

import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from '@/components/ui/alert-dialog'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Textarea } from '@/components/ui/textarea'
import { SelectNative } from '@/components/ui/select-native'
import { errorMessage } from '@/api/client'
import { descargarArchivo } from '@/lib/descargar'
import { formatFechaHoraNegocio } from '@/lib/format'
import { formatHoras, horasEnEspera } from '@/features/solicitudes/utils'
import { radarApi, type NewsCandidate, type OpcionesPortada } from './api'
import { CampoDescripcionFoto } from './CampoDescripcionFoto'
import { PanelPublicacion } from './PanelPublicacion'
import { ENCUADRE_INICIAL, VARIANTES_PORTADA } from '@/features/portadas/api'
import { CampoGancho } from '@/features/portadas/CampoGancho'
import { EncuadrePortada } from '@/features/portadas/EncuadrePortada'

const ESTADO_LABELS: Record<NewsCandidate['estado'], string> = {
  nuevo: 'Nuevo',
  guardado: 'Guardado',
  descartado: 'Descartado',
  procesado: 'Procesado',
}

const ESTADO_BADGE: Record<NewsCandidate['estado'], string> = {
  nuevo: 'bg-brand/10 text-brand',
  guardado: 'bg-success-bg text-success',
  descartado: 'bg-muted text-muted-foreground',
  procesado: 'bg-warning-bg text-warning',
}

const RADAR_KEY = ['radar-candidatos']

export function RadarCandidateCard({
  candidato,
  nombreFuente,
  seleccionado,
  onToggleSeleccion,
}: {
  candidato: NewsCandidate
  nombreFuente?: string
  seleccionado?: boolean
  // Solo se pasa en candidatos que se pueden descartar (no procesados).
  onToggleSeleccion?: () => void
}) {
  const queryClient = useQueryClient()
  const [mostrarContenido, setMostrarContenido] = useState(false)
  // «Pegar texto»: para medios que bloquean la extracción automática.
  const [pegarAbierto, setPegarAbierto] = useState(false)
  const [textoPegado, setTextoPegado] = useState('')
  const [tituloPegado, setTituloPegado] = useState('')
  // El diálogo "Crear noticia" queda abierto mientras trabaja la IA: así se ve
  // el avance y, si falla, el error se queda a la vista (un toast se pierde).
  const [dialogoCrearAbierto, setDialogoCrearAbierto] = useState(false)
  // Opciones de portada del diálogo "Crear noticia" (todas opcionales).
  const [imagenPortada, setImagenPortada] = useState<File | null>(null)
  const [imagenCirculo, setImagenCirculo] = useState<File | null>(null)
  const [variantePortada, setVariantePortada] = useState<OpcionesPortada['variante']>('noticias')
  const [titularPortada, setTitularPortada] = useState('')
  const [antetituloPortada, setAntetituloPortada] = useState('')
  const [descripcionFoto, setDescripcionFoto] = useState('')
  const [encuadre, setEncuadre] = useState(ENCUADRE_INICIAL)

  function onExito(mensaje: string) {
    queryClient.invalidateQueries({ queryKey: RADAR_KEY })
    toast.success(mensaje)
  }

  const guardarMutation = useMutation({
    mutationFn: () => radarApi.guardar(candidato.id),
    onSuccess: () => onExito('Candidato guardado.'),
    onError: (err) => toast.error(errorMessage(err)),
  })
  const descartarMutation = useMutation({
    mutationFn: () => radarApi.descartar(candidato.id),
    onSuccess: () => onExito('Candidato descartado.'),
    onError: (err) => toast.error(errorMessage(err)),
  })
  const crearNoticiaMutation = useMutation({
    mutationFn: () =>
      radarApi.crearNoticia(
        candidato.id,
        imagenPortada
          ? {
              imagenBase: imagenPortada,
              imagenCirculo,
              variante: variantePortada,
              titular: titularPortada,
              antetitulo: antetituloPortada,
              descripcionFoto,
              ...encuadre,
            }
          : null,
      ),
    onSuccess: () => {
      setDialogoCrearAbierto(false)
      onExito(
        imagenPortada
          ? 'Borrador creado en WordPress con su portada.'
          : 'Borrador creado en WordPress.',
      )
    },
    onError: (err) => toast.error(errorMessage(err)),
  })
  const prepararMutation = useMutation({
    mutationFn: () => radarApi.preparar(candidato.id),
    onSuccess: (actualizado) => {
      queryClient.invalidateQueries({ queryKey: RADAR_KEY })
      if (actualizado.estado_resolucion === 'resuelta') {
        toast.success(
          actualizado.extracted_content
            ? 'Fuente resuelta y contenido extraído.'
            : 'Fuente resuelta, pero no se pudo extraer el contenido todavía.',
        )
      } else {
        toast.error('No se pudo resolver la fuente original — puedes volver a intentar más tarde.')
      }
    },
    onError: (err) => toast.error(errorMessage(err)),
  })

  const textoManualMutation = useMutation({
    mutationFn: () => radarApi.textoManual(candidato.id, textoPegado, tituloPegado),
    onSuccess: () => {
      setPegarAbierto(false)
      setTextoPegado('')
      setTituloPegado('')
      onExito('Texto guardado. Ya puedes pulsar «Crear noticia».')
    },
    onError: (err) => toast.error(errorMessage(err)),
  })

  const isActing =
    guardarMutation.isPending ||
    descartarMutation.isPending ||
    crearNoticiaMutation.isPending ||
    prepararMutation.isPending ||
    textoManualMutation.isPending
  const esTerminal = candidato.estado === 'procesado'
  // Una noticia agregada a mano (comunicado, correo): no hay enlace que abrir ni fuente que resolver.
  const esManual = candidato.url.startsWith('manual:')

  return (
    <div className="flex flex-col gap-2 rounded-lg border border-border p-3">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div className="flex items-start gap-2">
          {onToggleSeleccion && (
            <input
              type="checkbox"
              className="mt-1 size-4"
              aria-label="Seleccionar para descartar"
              checked={!!seleccionado}
              onChange={onToggleSeleccion}
            />
          )}
          <p className="font-medium">{candidato.title}</p>
        </div>
        <span className={`shrink-0 rounded-full px-2 py-0.5 text-xs ${ESTADO_BADGE[candidato.estado]}`}>
          {ESTADO_LABELS[candidato.estado]}
        </span>
      </div>

      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <span className="rounded-full bg-muted px-2 py-0.5">{nombreFuente ?? candidato.source}</span>
        <span>
          Publicado:{' '}
          {candidato.published_at ? formatFechaHoraNegocio(candidato.published_at) : 'Sin fecha'}
        </span>
        <span>Descubierto {formatHoras(horasEnEspera(candidato.discovered_at))}</span>
      </div>

      <p className="text-sm text-muted-foreground">
        {candidato.summary || 'Sin resumen disponible.'}
      </p>

      <div className="flex flex-wrap items-center gap-2">
        {esManual ? (
          <span className="text-xs text-muted-foreground">Agregada por ti — sin enlace de fuente</span>
        ) : candidato.estado_resolucion === 'resuelta' && candidato.url_fuente_original ? (
          <a
            href={candidato.url_fuente_original}
            target="_blank"
            rel="noopener"
            title="URL real del medio, resuelta a partir del enlace de Google Noticias"
            className="inline-flex items-center gap-1 text-xs font-medium text-brand underline"
          >
            <ExternalLink className="size-3.5" /> Fuente original
          </a>
        ) : candidato.estado_resolucion === 'fallida' ? (
          <span className="text-xs text-destructive">No se pudo resolver la fuente</span>
        ) : (
          <span className="text-xs text-muted-foreground">Fuente pendiente de resolver</span>
        )}

        {!esManual && (
          <a
            href={candidato.url}
            target="_blank"
            rel="noopener"
            title="Enlace de Google Noticias — puede no ser la URL del medio original"
            className="inline-flex items-center gap-1 text-xs text-muted-foreground underline"
          >
            <ExternalLink className="size-3.5" /> Ver descubrimiento
          </a>
        )}

        {candidato.wp_url && (
          <a
            href={candidato.wp_url}
            target="_blank"
            rel="noopener"
            className="inline-flex items-center gap-1 text-xs font-medium text-brand underline"
          >
            <ExternalLink className="size-3.5" /> Ver borrador en WordPress
          </a>
        )}

        {candidato.tiene_portada_guardada ? (
          <button
            type="button"
            onClick={() => void descargarArchivo(`/discovery/${candidato.id}/portada.jpg`, `portada-${candidato.id}.jpg`)}
            title="JPEG original, listo para subir a Instagram y Facebook"
            className="inline-flex items-center gap-1 text-xs font-medium text-brand underline"
          >
            <Download className="size-3.5" /> Descargar portada (JPG)
          </button>
        ) : (
          candidato.portada_url && (
            <a
              href={candidato.portada_url}
              target="_blank"
              rel="noopener"
              title="Portada en WordPress (puede estar en WebP, que Instagram no acepta)"
              className="inline-flex items-center gap-1 text-xs font-medium text-brand underline"
            >
              <ExternalLink className="size-3.5" /> Ver portada en WordPress
            </a>
          )
        )}

        {!esTerminal && (
          <>
            {!esManual && (
              <Button
                size="sm"
                variant="outline"
                disabled={isActing}
                onClick={() => prepararMutation.mutate()}
              >
                {prepararMutation.isPending ? <Loader2 className="animate-spin" /> : <Sparkles />}
                {prepararMutation.isPending ? 'Preparando…' : 'Preparar noticia'}
              </Button>
            )}

            {!candidato.extracted_content && (
              <Button
                size="sm"
                variant="outline"
                disabled={isActing}
                title="Para medios que bloquean la lectura automática: copia el texto de la nota y pégalo aquí"
                onClick={() => setPegarAbierto((v) => !v)}
              >
                <ClipboardPaste /> Pegar texto de la nota
              </Button>
            )}

            {candidato.estado !== 'guardado' && (
              <Button
                size="sm"
                variant="secondary"
                disabled={isActing}
                onClick={() => guardarMutation.mutate()}
              >
                <Bookmark /> Guardar
              </Button>
            )}

            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button size="sm" variant="secondary" disabled={isActing}>
                  <Trash2 /> Descartar
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>¿Descartar este candidato?</AlertDialogTitle>
                  <AlertDialogDescription>
                    No se elimina de la base de datos — solo deja de mostrarse como pendiente.
                    Puedes guardarlo más tarde si cambias de opinión.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Volver</AlertDialogCancel>
                  <AlertDialogAction onClick={() => descartarMutation.mutate()}>
                    Sí, descartar
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>

            <AlertDialog
              open={dialogoCrearAbierto}
              onOpenChange={(abrir) => {
                if (crearNoticiaMutation.isPending) return
                if (abrir) crearNoticiaMutation.reset()
                setDialogoCrearAbierto(abrir)
              }}
            >
              <AlertDialogTrigger asChild>
                <Button
                  size="sm"
                  disabled={isActing || !candidato.extracted_content}
                  title={
                    candidato.extracted_content
                      ? undefined
                      : 'Primero pulsa «Preparar noticia», o «Pegar texto de la nota» si el medio bloquea la lectura'
                  }
                >
                  {crearNoticiaMutation.isPending ? (
                    <Loader2 className="animate-spin" />
                  ) : (
                    <Newspaper />
                  )}
                  {crearNoticiaMutation.isPending ? 'Creando…' : 'Crear noticia'}
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent className="max-h-[90vh] overflow-y-auto">
                <AlertDialogHeader>
                  <AlertDialogTitle>¿Crear noticia a partir de este candidato?</AlertDialogTitle>
                  <AlertDialogDescription>
                    La IA reescribirá la nota con redacción propia, citará la fuente al final y
                    dejará un BORRADOR en WordPress — no se publica nada hasta que lo revises y lo
                    publiques allá. Puede tardar unos segundos. Es una acción terminal: no podrás
                    volver a guardarlo/descartarlo después.
                  </AlertDialogDescription>
                </AlertDialogHeader>

                <div className="flex flex-col gap-3 rounded-md border border-border p-3">
                  <p className="text-sm font-medium">Portada (opcional)</p>
                  <p className="text-xs text-muted-foreground">
                    Sube tu propia foto y se arma la portada con la plantilla de Portal Vallenato:
                    queda como imagen destacada del borrador y la puedes bajar para redes. Sin foto,
                    el borrador se crea sin imagen.
                  </p>
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor={`portada-foto-${candidato.id}`}>Foto base</Label>
                    <Input
                      id={`portada-foto-${candidato.id}`}
                      type="file"
                      accept="image/jpeg,image/png,image/webp"
                      onChange={(e) => {
                        setImagenPortada(e.target.files?.[0] ?? null)
                        setEncuadre(ENCUADRE_INICIAL)
                      }}
                    />
                  </div>
                  {imagenPortada && (
                    <>
                      <CampoDescripcionFoto
                        id={`portada-descripcion-${candidato.id}`}
                        value={descripcionFoto}
                        onChange={setDescripcionFoto}
                      />
                      <div className="grid grid-cols-2 gap-3">
                        <div className="flex flex-col gap-1.5">
                          <Label htmlFor={`portada-plantilla-${candidato.id}`}>Categoría</Label>
                          <SelectNative
                            id={`portada-plantilla-${candidato.id}`}
                            value={variantePortada}
                            onChange={(e) =>
                              setVariantePortada(e.target.value as OpcionesPortada['variante'])
                            }
                          >
                            {VARIANTES_PORTADA.map((v) => (
                              <option key={v.value} value={v.value}>
                                {v.label}
                              </option>
                            ))}
                          </SelectNative>
                        </div>
                        <div className="flex flex-col gap-1.5">
                          <Label htmlFor={`portada-circulo-${candidato.id}`}>Foto en círculo</Label>
                          <Input
                            id={`portada-circulo-${candidato.id}`}
                            type="file"
                            accept="image/jpeg,image/png,image/webp"
                            onChange={(e) => setImagenCirculo(e.target.files?.[0] ?? null)}
                          />
                        </div>
                      </div>
                      <CampoGancho
                        id={`portada-antetitulo-${candidato.id}`}
                        value={antetituloPortada}
                        onChange={setAntetituloPortada}
                      />
                      <div className="flex flex-col gap-1.5">
                        <Label htmlFor={`portada-titular-${candidato.id}`}>Titular de la portada</Label>
                        <Input
                          id={`portada-titular-${candidato.id}`}
                          placeholder="Vacío = el titular que redacte la IA"
                          maxLength={200}
                          value={titularPortada}
                          onChange={(e) => setTitularPortada(e.target.value)}
                        />
                      </div>
                      <EncuadrePortada
                        key={`${imagenPortada.name}-${imagenPortada.lastModified}`}
                        idBase={candidato.id}
                        portada={{
                          imagenBase: imagenPortada,
                          imagenCirculo,
                          variante: variantePortada,
                          titular: titularPortada,
                          antetitulo: antetituloPortada,
                          ...encuadre,
                        }}
                        onChange={setEncuadre}
                      />
                    </>
                  )}
                </div>
                {crearNoticiaMutation.isPending && (
                  <p
                    role="status"
                    className="flex items-center gap-2 rounded-md bg-muted p-3 text-sm"
                  >
                    <Loader2 className="size-4 shrink-0 animate-spin" />
                    Redactando con IA y creando el borrador en WordPress… puede tardar hasta un
                    minuto. No cierres esta ventana.
                  </p>
                )}
                {crearNoticiaMutation.isError && (
                  <p
                    role="alert"
                    className="rounded-md border border-destructive/40 bg-destructive/10 p-3 text-sm text-destructive"
                  >
                    No se pudo crear la noticia: {errorMessage(crearNoticiaMutation.error)}
                  </p>
                )}
                <AlertDialogFooter>
                  <AlertDialogCancel disabled={crearNoticiaMutation.isPending}>
                    Volver
                  </AlertDialogCancel>
                  <AlertDialogAction
                    disabled={crearNoticiaMutation.isPending}
                    onClick={(e) => {
                      // No cerrar: el diálogo se cierra solo al terminar bien.
                      e.preventDefault()
                      crearNoticiaMutation.mutate()
                    }}
                  >
                    {crearNoticiaMutation.isError ? 'Reintentar' : 'Sí, crear borrador'}
                  </AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </>
        )}
      </div>

      {candidato.wp_post_id && <PanelPublicacion candidato={candidato} />}

      {pegarAbierto && !esTerminal && !candidato.extracted_content && (
        <div className="space-y-2 rounded-md border border-border bg-muted/40 p-3">
          <p className="text-xs text-muted-foreground">
            Abre la nota en el medio, copia el texto y pégalo aquí. La IA la reescribe con tus
            reglas y el borrador cita al medio como fuente. Mínimo 200 caracteres.
          </p>
          <Input
            placeholder="Título (opcional; si lo dejas vacío se usa el del Radar)"
            value={tituloPegado}
            maxLength={300}
            onChange={(e) => setTituloPegado(e.target.value)}
          />
          <Textarea
            rows={8}
            placeholder="Pega aquí el texto de la nota…"
            value={textoPegado}
            onChange={(e) => setTextoPegado(e.target.value)}
          />
          <div className="flex items-center gap-2">
            <Button
              size="sm"
              disabled={textoPegado.trim().length < 200 || textoManualMutation.isPending}
              onClick={() => textoManualMutation.mutate()}
            >
              {textoManualMutation.isPending ? <Loader2 className="animate-spin" /> : <ClipboardPaste />}
              Usar este texto
            </Button>
            <span className="text-xs text-muted-foreground">{textoPegado.trim().length} caracteres</span>
          </div>
        </div>
      )}

      {candidato.extracted_content && (
        <div className="rounded-md border border-border bg-muted/40 p-2 text-xs">
          <button
            type="button"
            onClick={() => setMostrarContenido((v) => !v)}
            className="flex w-full items-center justify-between gap-2 font-medium text-foreground"
          >
            <span>
              Contenido extraído
              {candidato.extracted_content.site_name ? ` — ${candidato.extracted_content.site_name}` : ''}
            </span>
            {mostrarContenido ? <ChevronUp className="size-3.5" /> : <ChevronDown className="size-3.5" />}
          </button>
          {mostrarContenido && (
            <div className="mt-2 space-y-1 text-muted-foreground">
              <p className="font-medium text-foreground">{candidato.extracted_content.title}</p>
              {candidato.extracted_content.author && <p>Autor: {candidato.extracted_content.author}</p>}
              <p className="whitespace-pre-line">{candidato.extracted_content.body}</p>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
