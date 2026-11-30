"""Chart Vallenato, weekly editions: "the most-played songs of the week".

Every Friday at midnight (Colombia time) the whole followed catalog is
measured once (a *close*, stored in `chart_cortes`). A week's figure is the
exact difference between two consecutive closes — never scaled, never
estimated. The edition built from it is a **draft** until the editor reviews
(exclude / pin) and publishes it.

Rules:
- A video with a close this week and one the week before ranks by the
  difference. A video published after last week's close and first seen this
  week counts from zero (it was born inside the window). Any other video
  without last week's close has no exact base: it is left out and counted in
  `sin_base`. The very first close only sets the baseline (no edition).
- Only videos uploaded in the 12 months before the close rank, so the same
  classics don't fill the chart every week and don't use up their artist's two
  places. A pinned video ranks whatever its age (the editor's choice).
- Excluded videos never appear; Shorts/clips are skipped unless pinned.
- The older uploads have their own list, "Las que siguen sonando"
  (`calcular_clasicos`): one song per artist, computed on demand from the closes
  of an edition. Nothing about it is stored; the cards and caption show 10 songs
  and the website 20.
- The trend compares with the **previous published** edition.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, time, timedelta

from core.clock import BUSINESS_TZ
from core.entities.chart import (
    ESTADO_BORRADOR,
    ESTADO_PUBLICADA,
    CorteVistas,
    EdicionChart,
    FilaEdicion,
    VideoChart,
)
from core.ports.unit_of_work import UnitOfWork
from core.ports.youtube_reader import YouTubeError, YouTubeReader
from core.services.chart_service import (
    aplicar_fijados,
    deduplicar_canciones,
    limitar_por_artista,
    retirar_no_disponibles,
)

EDICION_TOP = 20
MAX_VIDEOS_POR_CANAL = 500
ANTIGUEDAD_MAXIMA = timedelta(days=365)  # older uploads don't compete in the weekly chart
CLASICOS_TOP = 10
CLASICOS_POR_ARTISTA = 1
_LOTE_ESTADISTICAS = 50
_VIERNES = 4


class EdicionPublicadaError(RuntimeError):
    """The edition is already published and can't be regenerated."""


def semana_fin_de(ahora: datetime) -> date:
    """Colombian date of the most recent Friday whose midnight close has passed."""
    local = ahora.astimezone(BUSINESS_TZ).date()
    atras = (local.weekday() - _VIERNES) % 7 or 7
    return local - timedelta(days=atras)


def momento_corte(semana_fin: date) -> datetime:
    """The close instant of that week: Friday 24:00 Colombia = Saturday 00:00 local."""
    return datetime.combine(semana_fin + timedelta(days=1), time.min, tzinfo=BUSINESS_TZ)


def _ranking_semanal(
    videos: list[VideoChart],
    actual: dict[str, int],
    previo: dict[str, int],
    semana_fin: date,
) -> tuple[list[tuple[VideoChart, int, int, bool]], int]:
    """Return (rankable rows sorted best-first, videos left out for lack of a base)."""
    inicio_ventana = momento_corte(semana_fin - timedelta(days=7))
    mas_antiguo = momento_corte(semana_fin).astimezone(UTC) - ANTIGUEDAD_MAXIMA
    filas: list[tuple[VideoChart, int, int, bool]] = []
    sin_base = 0
    for v in videos:
        fijado = v.fijado_posicion is not None
        if v.excluido or (v.es_short and not fijado):
            continue
        if v.publicado_en.astimezone(UTC) < mas_antiguo and not fijado:
            continue
        total = actual.get(v.video_id)
        if total is None:
            continue
        if v.video_id in previo:
            ganadas = max(0, total - previo[v.video_id])
        elif v.publicado_en.astimezone(UTC) >= inicio_ventana.astimezone(UTC):
            ganadas = total  # born inside the window: the total is the week's figure
        else:
            sin_base += 1
            continue
        filas.append((v, ganadas, total, False))
    filas.sort(key=lambda f: (-f[1], -f[2], f[0].titulo.lower()))
    return limitar_por_artista(deduplicar_canciones(filas)), sin_base


def _tendencia(
    anterior: dict[str, int] | None, video_id: str, posicion: int
) -> tuple[str | None, int | None]:
    if anterior is None:
        return None, None
    previa = anterior.get(video_id)
    if previa is None:
        return "nuevo", None
    if previa > posicion:
        return "sube", previa
    if previa < posicion:
        return "baja", previa
    return "igual", previa


def generar_edicion(
    uow: UnitOfWork, semana_fin: date, ahora: datetime | None = None
) -> EdicionChart | None:
    """Build (or rebuild) the draft of that week from the stored closes.

    Returns None when there is no previous close at all (first measurement: it
    only sets the baseline). Raises `EdicionPublicadaError` if already published.
    """
    ahora = ahora or datetime.now(UTC)
    existente = uow.chart.get_edicion(semana_fin)
    if existente is not None and existente.estado == ESTADO_PUBLICADA:
        raise EdicionPublicadaError("Esa edición ya está publicada.")
    previo = uow.chart.list_cortes(semana_fin - timedelta(days=7))
    actual = uow.chart.list_cortes(semana_fin)
    if not previo or not actual:
        return None

    videos = uow.chart.list_videos()
    filas, sin_base = _ranking_semanal(videos, actual, previo, semana_fin)
    ordenados = aplicar_fijados(filas, videos, EDICION_TOP)

    publicada = uow.chart.ultima_publicada_antes(semana_fin)
    posiciones_previas = {f.video_id: f.posicion for f in publicada.filas} if publicada else None

    resultado = []
    for i, (v, ganadas, total, _parcial, fijado) in enumerate(ordenados, start=1):
        tendencia, previa = _tendencia(posiciones_previas, v.video_id, i)
        resultado.append(
            FilaEdicion(
                posicion=i,
                video_id=v.video_id,
                titulo=v.titulo,
                artista=v.artista,
                miniatura_url=v.miniatura_url,
                url=v.url,
                vistas_semana=ganadas,
                vistas_totales=total,
                tendencia=tendencia,
                posicion_anterior=previa,
                fijado=fijado,
            )
        )
    edicion = EdicionChart(
        semana_fin=semana_fin,
        estado=ESTADO_BORRADOR,
        filas=tuple(resultado),
        sin_base=sin_base,
        generada_en=ahora,
    )
    uow.chart.save_edicion(edicion)
    return edicion


@dataclass(frozen=True, slots=True)
class Clasicos:
    semana_fin: date
    filas: tuple[FilaEdicion, ...]


def calcular_clasicos(
    uow: UnitOfWork, semana_fin: date | None = None, top: int = CLASICOS_TOP
) -> Clasicos | None:
    """The older songs people played most in the week of an edition (default: the newest).

    Anchored to an edition because one only exists when that week's close was
    complete. Returns None while there is no edition yet. Pins belong to the
    weekly chart, so they don't move anything here; excluded videos stay out.
    """
    if semana_fin is None:
        ediciones = uow.chart.list_ediciones()
        if not ediciones:
            return None
        semana_fin = ediciones[0].semana_fin
    previo = uow.chart.list_cortes(semana_fin - timedelta(days=7))
    actual = uow.chart.list_cortes(semana_fin)
    limite = momento_corte(semana_fin).astimezone(UTC) - ANTIGUEDAD_MAXIMA

    candidatas: list[tuple[VideoChart, int, int, bool]] = []
    for v in uow.chart.list_videos():
        if v.excluido or v.es_short or v.publicado_en.astimezone(UTC) >= limite:
            continue
        if v.video_id not in actual or v.video_id not in previo:
            continue
        total = actual[v.video_id]
        ganadas = max(0, total - previo[v.video_id])
        candidatas.append((replace(v, fijado_posicion=None), ganadas, total, False))
    candidatas.sort(key=lambda f: (-f[1], -f[2], f[0].titulo.lower()))
    elegidas = limitar_por_artista(deduplicar_canciones(candidatas), CLASICOS_POR_ARTISTA)

    filas = tuple(
        FilaEdicion(
            posicion=i,
            video_id=v.video_id,
            titulo=v.titulo,
            artista=v.artista,
            miniatura_url=v.miniatura_url,
            url=v.url,
            vistas_semana=ganadas,
            vistas_totales=total,
            tendencia=None,
            posicion_anterior=None,
            fijado=False,
        )
        for i, (v, ganadas, total, _parcial) in enumerate(elegidas[:top], start=1)
    )
    return Clasicos(semana_fin, filas)


def publicar_edicion(
    uow: UnitOfWork, semana_fin: date, ahora: datetime | None = None
) -> EdicionChart:
    """Publish a draft (idempotent for an already published one)."""
    edicion = uow.chart.get_edicion(semana_fin)
    if edicion is None:
        raise LookupError("No existe esa edición.")
    if edicion.estado == ESTADO_PUBLICADA:
        return edicion
    publicada = replace(edicion, estado=ESTADO_PUBLICADA, publicada_en=ahora or datetime.now(UTC))
    uow.chart.save_edicion(publicada)
    return publicada


@dataclass(slots=True)
class ResultadoCierre:
    semana_fin: date
    canales_ok: int = 0
    canales_con_error: list[str] = field(default_factory=list)
    videos_nuevos: int = 0
    videos_medidos: int = 0
    error_estadisticas: str | None = None
    edicion_generada: bool = False
    edicion_filas: int = 0
    sin_base: int = 0
    nota: str | None = None
    videos_retirados: int = 0

    @property
    def hubo_errores(self) -> bool:
        return bool(self.canales_con_error or self.error_estadisticas)


def cerrar_semana(
    uow: UnitOfWork,
    reader: YouTubeReader,
    ahora: datetime | None = None,
    *,
    maximo_por_canal: int = MAX_VIDEOS_POR_CANAL,
) -> ResultadoCierre:
    """Weekly close: discover the whole catalog, measure it, build the draft.

    A failing channel is reported and skipped (its already-known videos are
    still measured). If the statistics call fails midway, no edition is built:
    a half-measured close would rank wrongly. Idempotent: re-running within the
    same week overwrites that week's close and draft (never a published one).
    """
    ahora = ahora or datetime.now(UTC)
    semana_fin = semana_fin_de(ahora)
    res = ResultadoCierre(semana_fin=semana_fin)

    canales = uow.chart.list_canales(solo_activos=True)
    for canal in canales:
        try:
            encontrados = reader.catalogo_canal(canal.canal_id, maximo=maximo_por_canal)
        except YouTubeError as exc:
            res.canales_con_error.append(f"{canal.nombre}: {exc}")
            continue
        res.canales_ok += 1
        for yt in encontrados:
            existente = uow.chart.get_video(yt.video_id)
            nuevo = VideoChart(
                video_id=yt.video_id,
                canal_id=yt.canal_id,
                titulo=yt.titulo,
                artista=canal.artista,
                publicado_en=yt.publicado_en,
                miniatura_url=yt.miniatura_url,
            )
            if existente is None:
                res.videos_nuevos += 1
                uow.chart.save_video(nuevo)
            else:
                uow.chart.save_video(
                    replace(
                        nuevo,
                        artista=existente.artista or canal.artista,
                        excluido=existente.excluido,
                        fijado_posicion=existente.fijado_posicion,
                        manual=existente.manual,
                        duracion_segundos=existente.duracion_segundos,
                        deezer_track_id=existente.deezer_track_id,
                    )
                )

    activos = {c.canal_id for c in canales}
    por_id = {v.video_id: v for v in uow.chart.list_videos() if v.manual or v.canal_id in activos}
    ids = list(por_id)
    devueltos: set[str] = set()
    try:
        for i in range(0, len(ids), _LOTE_ESTADISTICAS):
            for vid, d in reader.detalles(ids[i : i + _LOTE_ESTADISTICAS]).items():
                devueltos.add(vid)
                uow.chart.save_corte(
                    CorteVistas(video_id=vid, semana_fin=semana_fin, vistas=d.vistas)
                )
                res.videos_medidos += 1
                video = por_id[vid]
                if d.duracion_segundos != video.duracion_segundos:
                    uow.chart.save_video(replace(video, duracion_segundos=d.duracion_segundos))
    except YouTubeError as exc:
        res.error_estadisticas = str(exc)
        return res
    res.videos_retirados = retirar_no_disponibles(uow, reader, ids, devueltos)

    try:
        edicion = generar_edicion(uow, semana_fin, ahora)
    except EdicionPublicadaError:
        res.nota = "La edición de esta semana ya estaba publicada; no se tocó."
        return res
    if edicion is None:
        res.nota = (
            "Primer cierre: queda como línea base. La primera edición sale el próximo cierre."
        )
        return res
    res.edicion_generada = True
    res.edicion_filas = len(edicion.filas)
    res.sin_base = edicion.sin_base
    return res


_GRACIA_CIERRE = timedelta(hours=2)  # time the Saturday cron gets before it is "late"


@dataclass(frozen=True, slots=True)
class EstadoSemanal:
    """What the editor should know about this week's close, for a panel banner."""

    semana_fin: date
    nivel: str  # "ok" | "info" | "atencion" | "error"
    mensaje: str


def estado_semanal(uow: UnitOfWork, ahora: datetime | None = None) -> EstadoSemanal:
    """Say whether the weekly close ran and what is waiting for the editor.

    Pure reading of the database: a missed cron shows up here even if Railway's
    own failure e-mail never arrives.
    """
    ahora = ahora or datetime.now(UTC)
    semana = semana_fin_de(ahora)
    corte = momento_corte(semana)
    edicion = uow.chart.get_edicion(semana)
    hay_cierre = bool(uow.chart.list_cortes(semana))
    hay_base = bool(uow.chart.list_cortes(semana - timedelta(days=7)))
    fecha = semana.isoformat()

    if edicion is not None and edicion.estado == ESTADO_PUBLICADA:
        return EstadoSemanal(semana, "ok", f"La edición del {fecha} está publicada.")
    if edicion is not None:
        return EstadoSemanal(
            semana,
            "atencion",
            f"La edición del {fecha} está lista como borrador: revísala y publícala.",
        )
    if not hay_cierre:
        if ahora >= corte + _GRACIA_CIERRE:
            return EstadoSemanal(
                semana,
                "error",
                f"El cierre semanal del {fecha} no se ha hecho. Revisa el servicio "
                "chart-vallenato-cierre-semanal en Railway.",
            )
        return EstadoSemanal(semana, "info", "Esperando el cierre semanal.")
    if not hay_base:
        return EstadoSemanal(
            semana,
            "info",
            f"El cierre del {fecha} quedó como línea base; "
            "la primera edición sale en el cierre siguiente.",
        )
    return EstadoSemanal(
        semana,
        "error",
        f"El cierre del {fecha} se hizo pero no generó edición. Revisa los registros del servicio.",
    )
