"""Routes for the Chart Vallenato.

The backend prefix is `/chart-vallenato` (not `/chart`) so it never collides
with a React Router path. Every route requires a session except
`GET /chart-vallenato/publico.json` (see `router_publico`): the website's
sidebar widget reads it from the browser of any visitor, and it carries only
public data (titles, positions, public view counts).
"""

from __future__ import annotations

import html
from dataclasses import asdict, replace
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response
from fastapi.responses import HTMLResponse

from agents.images.descarga_imagenes import descargar_imagenes
from agents.images.pillow_chart_renderer import (
    TITULOS_CLASICOS,
    TITULOS_SEMANA,
    FilaImagen,
    PillowChartRenderer,
    Titulos,
)
from agents.musica.deezer import DeezerBuscador
from agents.portal.catalogo_artistas import CatalogoArtistas, get_catalogo_artistas
from app.api.dependencies import (
    get_buscadores_musica,
    get_current_user,
    get_deezer,
    get_settings_dep,
    get_unit_of_work,
    get_youtube_reader,
)
from app.api.schemas.chart import (
    AlertaReaccionOut,
    ApoyoPlataformaOut,
    CanalIn,
    CanalOut,
    ChartOut,
    ChartPublicoOut,
    ClasicosOut,
    DeezerElegirIn,
    DeezerPistaOut,
    EdicionOut,
    EdicionResumenOut,
    EstadoSemanalOut,
    FilaChartOut,
    FilaEdicionOut,
    FilaPublicaOut,
    RecoleccionOut,
    SiguenSonandoFilaOut,
    SiguenSonandoPublicoOut,
    VideoManualIn,
    VideoPatch,
    VideoSeguidoOut,
)
from config.settings import Settings
from core.entities.chart import DEEZER_NINGUNA, CanalChart, EdicionChart, FilaEdicion, VideoChart
from core.entities.colores_marca import ColoresMarca
from core.ports.unit_of_work import UnitOfWork
from core.ports.youtube_reader import YouTubeError, YouTubeReader
from core.services.chart_alertas import evaluar_reacciones
from core.services.chart_apoyo import buscar_apoyo
from core.services.chart_enlaces import pagina_del_artista
from core.services.chart_semanal_service import (
    EDICION_TOP,
    Clasicos,
    EdicionPublicadaError,
    calcular_clasicos,
    estado_semanal,
    generar_edicion,
    publicar_edicion,
)
from core.services.chart_service import (
    DIAS_VENTANA,
    TOP_POR_DEFECTO,
    PosicionChart,
    _vistas_ganadas,
    calcular_chart,
    recolectar_chart,
)
from core.services.chart_texto_redes import texto_clasicos, texto_redes
from core.services.chart_titulos import separar_cancion

router = APIRouter(
    prefix="/chart-vallenato", tags=["chart"], dependencies=[Depends(get_current_user)]
)
router_publico = APIRouter(prefix="/chart-vallenato", tags=["chart"])

_ORIGENES_PUBLICOS = ("https://portalvallenato.com", "https://www.portalvallenato.com")
_HISTORIAL_DIAS = 30
# Max videos listed for the editor's exclude/pin screen. The chart itself always
# ranks every tracked video; this only bounds the size of that response.
_MAX_VIDEOS_LISTADOS = 3000


def _hoy() -> date:
    return datetime.now(UTC).date()


def _fila(p: PosicionChart) -> FilaChartOut:
    return FilaChartOut(
        posicion=p.posicion,
        video_id=p.video.video_id,
        titulo=p.video.titulo,
        artista=p.video.artista,
        miniatura_url=p.video.miniatura_url,
        url=p.video.url,
        vistas_semana=p.vistas_semana,
        vistas_totales=p.vistas_totales,
        tendencia=p.tendencia.value if p.tendencia else None,
        posicion_anterior=p.posicion_anterior,
        fijado=p.fijado,
        parcial=p.parcial,
    )


def _fila_edicion(f: FilaEdicion) -> FilaChartOut:
    return FilaChartOut(**asdict(f), parcial=False)


def _fila_publica(f: FilaEdicion, catalogo: dict[str, str]) -> FilaPublicaOut:
    cancion, interpretes = separar_cancion(f.titulo, f.artista)
    return FilaPublicaOut(
        **_fila_edicion(f).model_dump(),
        artista_url=pagina_del_artista(f.artista, catalogo),
        cancion=cancion,
        interpretes=interpretes,
    )


def _ultima_publicada(uow: UnitOfWork) -> EdicionChart | None:
    """The newest published weekly edition — the only thing the public ever sees."""
    return uow.chart.ultima_publicada_antes(date.max)


def _calcular(uow: UnitOfWork) -> tuple[list[VideoChart], list[PosicionChart], date | None, dict]:
    hoy = _hoy()
    videos = uow.chart.list_videos()
    snaps = uow.chart.list_snapshots(
        [v.video_id for v in videos], desde=hoy - timedelta(days=_HISTORIAL_DIAS)
    )
    ultimo = max((s.fecha for lista in snaps.values() for s in lista), default=None)
    return videos, calcular_chart(videos, snaps, hoy, top=TOP_POR_DEFECTO), ultimo, snaps


@router.get("", response_model=ChartOut)
def obtener_chart(
    uow: UnitOfWork = Depends(get_unit_of_work),
    settings: Settings = Depends(get_settings_dep),
) -> ChartOut:
    """The computed top 10 plus every tracked video (for the exclude/pin controls)."""
    videos, filas, ultimo, snaps = _calcular(uow)
    hoy = _hoy()
    seguidos = []
    # Past the cap, still list what the editor decided on (an excluded classic must
    # be findable to include it again).
    listados = videos[:_MAX_VIDEOS_LISTADOS] + [
        v for v in videos[_MAX_VIDEOS_LISTADOS:] if v.excluido or v.fijado_posicion is not None
    ]
    for v in listados:
        r = _vistas_ganadas(snaps.get(v.video_id, []), hoy, DIAS_VENTANA)
        seguidos.append(
            VideoSeguidoOut(
                video_id=v.video_id,
                titulo=v.titulo,
                artista=v.artista,
                url=v.url,
                manual=v.manual,
                excluido=v.excluido,
                es_short=v.es_short,
                duracion_segundos=v.duracion_segundos,
                fijado_posicion=v.fijado_posicion,
                vistas_semana=r[0] if r else None,
            )
        )
    return ChartOut(
        actualizado=ultimo,
        youtube_configurado=bool(settings.youtube_api_key),
        filas=[_fila(p) for p in filas],
        videos=seguidos,
    )


@router.post("/recolectar", response_model=RecoleccionOut)
def recolectar_ahora(
    uow: UnitOfWork = Depends(get_unit_of_work),
    reader: YouTubeReader = Depends(get_youtube_reader),
) -> RecoleccionOut:
    """Run the daily collection now (the cron does the same every day)."""
    res = recolectar_chart(uow, reader)
    uow.commit()
    return RecoleccionOut(
        canales_ok=res.canales_ok,
        canales_con_error=res.canales_con_error,
        videos_nuevos=res.videos_nuevos,
        videos_seguidos=res.videos_seguidos,
        snapshots=res.snapshots,
        error_estadisticas=res.error_estadisticas,
    )


def _edicion_out(e: EdicionChart) -> EdicionOut:
    return EdicionOut(
        semana_fin=e.semana_fin,
        estado=e.estado,
        filas=len(e.filas),
        sin_base=e.sin_base,
        generada_en=e.generada_en,
        publicada_en=e.publicada_en,
        filas_detalle=[FilaEdicionOut(**asdict(f)) for f in e.filas],
    )


@router.get("/estado-semanal", response_model=EstadoSemanalOut)
def obtener_estado_semanal(uow: UnitOfWork = Depends(get_unit_of_work)) -> EstadoSemanalOut:
    """Did this week's close run, and is an edition waiting for review?"""
    e = estado_semanal(uow)
    return EstadoSemanalOut(semana_fin=e.semana_fin, nivel=e.nivel, mensaje=e.mensaje)


@router.get("/ediciones", response_model=list[EdicionResumenOut])
def listar_ediciones(uow: UnitOfWork = Depends(get_unit_of_work)) -> list[EdicionResumenOut]:
    """Weekly editions, newest first. A draft waits here for the editor's review."""
    return [
        EdicionResumenOut(
            semana_fin=e.semana_fin,
            estado=e.estado,
            filas=len(e.filas),
            sin_base=e.sin_base,
            generada_en=e.generada_en,
            publicada_en=e.publicada_en,
        )
        for e in uow.chart.list_ediciones()
    ]


@router.get("/ediciones/{semana_fin}", response_model=EdicionOut)
def obtener_edicion(semana_fin: date, uow: UnitOfWork = Depends(get_unit_of_work)) -> EdicionOut:
    edicion = uow.chart.get_edicion(semana_fin)
    if edicion is None:
        raise HTTPException(status_code=404, detail="Edition not found")
    return _edicion_out(edicion)


def _png_tarjeta(
    filas: list[FilaEdicion] | list[FilaChartOut],
    semana_fin: date,
    lamina: Literal["portada", "lista"],
    formato: Literal["feed", "historia"],
    catalogo: CatalogoArtistas,
    colores: ColoresMarca | None,
    marca_agua: str | None = None,
    titulos: Titulos = TITULOS_SEMANA,
) -> bytes:
    """Draw a social card from ranking rows (edition or live), downloading only what it needs."""
    fotos = catalogo.obtener_fotos()
    filas = filas[:10]
    foto_de = {f.video_id: pagina_del_artista(f.artista, fotos) for f in filas}
    urls = [u for u in foto_de.values() if u]
    urls += [f.miniatura_url for f in filas if f.miniatura_url]  # every row shows its video
    # The cover shows the #1 big: ask YouTube for the HD thumbnail (not every video has one;
    # a missing one simply isn't downloaded and the stored thumbnail is used instead).
    hd_primero = (
        f"https://i.ytimg.com/vi/{filas[0].video_id}/maxresdefault.jpg"
        if lamina == "portada"
        else None
    )
    if hd_primero:
        urls.append(hd_primero)
    imagenes = descargar_imagenes(urls)
    nombres = {f.video_id: separar_cancion(f.titulo, f.artista) for f in filas}
    return PillowChartRenderer(colores, titulos).renderizar(
        semana_fin,
        [
            FilaImagen(
                posicion=f.posicion,
                titulo=nombres[f.video_id][0],
                artista=nombres[f.video_id][1] or None,
                vistas_semana=f.vistas_semana,
                tendencia=f.tendencia,
                foto_artista=imagenes.get(foto_de[f.video_id] or ""),
                miniatura=(imagenes.get(hd_primero or "") if hd_primero and f is filas[0] else None)
                or imagenes.get(f.miniatura_url or ""),
            )
            for f in filas
        ],
        lamina=lamina,
        formato=formato,
        marca_agua=marca_agua,
    )


@router.get("/en-vivo/imagen")
def imagen_en_vivo(
    lamina: Literal["portada", "lista"] = Query(description="portada (el #1) o lista (Top 10)"),
    formato: Literal["feed", "historia"] = Query(default="feed", description="4:5 o 9:16"),
    uow: UnitOfWork = Depends(get_unit_of_work),
    catalogo: CatalogoArtistas = Depends(get_catalogo_artistas),
) -> Response:
    """Preview of the card from today's live Top 10 — for the editor's eyes only.

    Carries a "VISTA PREVIA EN VIVO" banner and is served inline (never as a
    download), so it cannot be posted by mistake: the real card comes from a
    weekly edition (`/ediciones/{semana}/imagen`).
    """
    _, posiciones, _, _ = _calcular(uow)
    if not posiciones:
        raise HTTPException(status_code=404, detail="Aún no hay ranking en vivo")
    png = _png_tarjeta(
        [_fila(p) for p in posiciones],
        _hoy(),
        lamina,
        formato,
        catalogo,
        uow.colores_marca.get(),
        marca_agua="VISTA PREVIA EN VIVO",
    )
    return Response(content=png, media_type="image/png", headers={"Cache-Control": "no-store"})


@router.get("/ediciones/{semana_fin}/imagen")
def imagen_edicion(
    semana_fin: date,
    lamina: Literal["portada", "lista"] = Query(description="portada (el #1) o lista (Top 10)"),
    formato: Literal["feed", "historia"] = Query(default="feed", description="4:5 o 9:16"),
    uow: UnitOfWork = Depends(get_unit_of_work),
    catalogo: CatalogoArtistas = Depends(get_catalogo_artistas),
) -> Response:
    """PNG card of the edition for social media (cover or Top 10; feed 4:5 or story 9:16).

    Works for drafts too, so the editor can see the card before publishing.
    Artist photos come from their pages on the website; a missing one shows initials.
    """
    edicion = uow.chart.get_edicion(semana_fin)
    if edicion is None or not edicion.filas:
        raise HTTPException(status_code=404, detail="Edition not found")
    png = _png_tarjeta(
        list(edicion.filas),
        edicion.semana_fin,
        lamina,
        formato,
        catalogo,
        uow.colores_marca.get(),
    )
    nombre = f"chart-vallenato-{edicion.semana_fin.isoformat()}-{lamina}-{formato}.png"
    return Response(
        content=png,
        media_type="image/png",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre}"',
            "Cache-Control": "no-store",
        },
    )


def _clasicos_o_404(uow: UnitOfWork) -> Clasicos:
    clasicos = calcular_clasicos(uow)
    if clasicos is None or not clasicos.filas:
        raise HTTPException(status_code=404, detail="Aún no hay canciones que mostrar")
    return clasicos


@router.get("/clasicos", response_model=ClasicosOut)
def obtener_clasicos(uow: UnitOfWork = Depends(get_unit_of_work)) -> ClasicosOut:
    """Older songs still being played, from the week of the newest edition.

    Lists as many as the website shows, so the editor can review them all; the
    cards and the caption use the first 10.
    """
    clasicos = calcular_clasicos(uow, top=EDICION_TOP)
    if clasicos is None:
        return ClasicosOut(semana_fin=None, filas_detalle=[])
    return ClasicosOut(
        semana_fin=clasicos.semana_fin,
        filas_detalle=[FilaEdicionOut(**asdict(f)) for f in clasicos.filas],
    )


@router.get("/clasicos/imagen")
def imagen_clasicos(
    lamina: Literal["portada", "lista"] = Query(description="portada (el #1) o lista (Top 10)"),
    formato: Literal["feed", "historia"] = Query(default="feed", description="4:5 o 9:16"),
    uow: UnitOfWork = Depends(get_unit_of_work),
    catalogo: CatalogoArtistas = Depends(get_catalogo_artistas),
) -> Response:
    """PNG card of the classics for social media."""
    clasicos = _clasicos_o_404(uow)
    png = _png_tarjeta(
        list(clasicos.filas),
        clasicos.semana_fin,
        lamina,
        formato,
        catalogo,
        uow.colores_marca.get(),
        titulos=TITULOS_CLASICOS,
    )
    nombre = f"siguen-sonando-{clasicos.semana_fin.isoformat()}-{lamina}-{formato}.png"
    return Response(
        content=png,
        media_type="image/png",
        headers={
            "Content-Disposition": f'attachment; filename="{nombre}"',
            "Cache-Control": "no-store",
        },
    )


@router.get("/clasicos/texto")
def texto_de_clasicos(uow: UnitOfWork = Depends(get_unit_of_work)) -> dict[str, str]:
    """Ready-to-paste caption for the classics' posts."""
    clasicos = _clasicos_o_404(uow)
    return {"texto": texto_clasicos(list(clasicos.filas), clasicos.semana_fin)}


_CACHE_APOYO: dict = {}
_CACHE_DEEZER_ID: dict = {}


@router.get("/apoyo")
def apoyo_otras_plataformas(
    semana: str = Query(description="Fecha de la edición (AAAA-MM-DD) o «vivo» (Top 10 de hoy)"),
    uow: UnitOfWork = Depends(get_unit_of_work),
    buscadores: list = Depends(get_buscadores_musica),
    deezer: DeezerBuscador = Depends(get_deezer),
) -> dict[str, dict[str, ApoyoPlataformaOut]]:
    """Spotify popularity / Deezer rank per song of the Top 10 — supporting info only.

    Never changes the chart position. Songs without a confident match are simply absent.
    """
    if semana == "vivo":
        _, posiciones, _, _ = _calcular(uow)
        canciones = [(p.video.video_id, p.video.artista, p.video.titulo) for p in posiciones[:10]]
    else:
        try:
            fecha = date.fromisoformat(semana)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Fecha inválida") from exc
        edicion = uow.chart.get_edicion(fecha)
        if edicion is None:
            raise HTTPException(status_code=404, detail="Edition not found")
        canciones = [(f.video_id, f.artista, f.titulo) for f in edicion.filas[:10]]
    datos = buscar_apoyo(canciones, buscadores, _CACHE_APOYO, ahora=datetime.now(UTC).timestamp())
    salida = {
        vid: {pl: ApoyoPlataformaOut(valor=v, url=u) for pl, (v, u) in por.items()}
        for vid, por in datos.items()
    }
    # The editor's own Deezer pick wins over the automatic match.
    ahora = datetime.now(UTC).timestamp()
    for vid, _artista, _titulo in canciones:
        video = uow.chart.get_video(vid)
        elegido = video.deezer_track_id if video else None
        if not elegido:
            continue
        salida.get(vid, {}).pop("deezer", None)
        if elegido == DEEZER_NINGUNA:
            continue
        hit = _CACHE_DEEZER_ID.get(elegido)
        if hit is None or ahora - hit[0] > 6 * 3600:
            hit = (ahora, deezer.por_id(elegido))
            if hit[1] is not None:
                _CACHE_DEEZER_ID[elegido] = hit
        if hit[1] is not None:
            salida.setdefault(vid, {})["deezer"] = ApoyoPlataformaOut(
                valor=hit[1].valor, url=hit[1].url, manual=True
            )
    return salida


@router.get("/alertas", response_model=dict[str, AlertaReaccionOut])
def alertas_de_reacciones(
    semana: str = Query(description="Fecha de la edición (AAAA-MM-DD) o «vivo» (Top 10 de hoy)"),
    uow: UnitOfWork = Depends(get_unit_of_work),
) -> dict[str, AlertaReaccionOut]:
    """Songs of the Top 10 whose likes/comments are far below the chart's norm.

    Only a hint for the editor (never excludes or moves anything). A song with no
    reaction figures yet is absent: the data starts accumulating with each measurement.
    """
    if semana == "vivo":
        _, posiciones, _, snaps = _calcular(uow)
        ids, fin = [p.video.video_id for p in posiciones[:10]], _hoy()
    else:
        try:
            fin = date.fromisoformat(semana)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="Fecha inválida") from exc
        edicion = uow.chart.get_edicion(fin)
        if edicion is None:
            raise HTTPException(status_code=404, detail="Edition not found")
        ids = [f.video_id for f in edicion.filas[:10]]
        snaps = uow.chart.list_snapshots(ids, desde=fin - timedelta(days=_HISTORIAL_DIAS))
    alertas = evaluar_reacciones({i: snaps.get(i, []) for i in ids}, fin)
    return {vid: AlertaReaccionOut(**asdict(a)) for vid, a in alertas.items()}


@router.get("/deezer/buscar", response_model=list[DeezerPistaOut])
def buscar_en_deezer(
    q: str = Query(min_length=2, max_length=200),
    deezer: DeezerBuscador = Depends(get_deezer),
) -> list[DeezerPistaOut]:
    """Search Deezer so the editor can pick the right version of a song."""
    return [DeezerPistaOut(**p) for p in deezer.pistas(q)]


@router.put("/videos/{video_id}/deezer", response_model=ApoyoPlataformaOut | None)
def elegir_deezer(
    video_id: str, datos: DeezerElegirIn, uow: UnitOfWork = Depends(get_unit_of_work)
) -> None:
    """Pick (or clear) the Deezer track shown for a video: a track, none, or automatic."""
    video = uow.chart.get_video(video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found")
    if datos.track_id is not None and not datos.track_id.isdigit():
        raise HTTPException(status_code=422, detail="Identificador de Deezer inválido")
    elegido = DEEZER_NINGUNA if datos.ninguna else datos.track_id
    uow.chart.save_video(replace(video, deezer_track_id=elegido))
    uow.commit()


@router.get("/ediciones/{semana_fin}/texto")
def texto_edicion(semana_fin: date, uow: UnitOfWork = Depends(get_unit_of_work)) -> dict[str, str]:
    """Ready-to-paste caption for the edition's social posts (editable by the editor)."""
    edicion = uow.chart.get_edicion(semana_fin)
    if edicion is None or not edicion.filas:
        raise HTTPException(status_code=404, detail="Edition not found")
    return {"texto": texto_redes(list(edicion.filas), edicion.semana_fin)}


@router.post("/ediciones/{semana_fin}/regenerar", response_model=EdicionOut)
def regenerar_edicion(semana_fin: date, uow: UnitOfWork = Depends(get_unit_of_work)) -> EdicionOut:
    """Rebuild a draft after the editor excluded or pinned videos (never a published one)."""
    try:
        edicion = generar_edicion(uow, semana_fin)
    except EdicionPublicadaError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if edicion is None:
        raise HTTPException(status_code=404, detail="No hay cierres suficientes para esa semana")
    uow.commit()
    return _edicion_out(edicion)


@router.post("/ediciones/{semana_fin}/publicar", response_model=EdicionOut)
def publicar(semana_fin: date, uow: UnitOfWork = Depends(get_unit_of_work)) -> EdicionOut:
    try:
        edicion = publicar_edicion(uow, semana_fin)
    except LookupError as exc:
        raise HTTPException(status_code=404, detail="Edition not found") from exc
    uow.commit()
    return _edicion_out(edicion)


@router.get("/canales", response_model=list[CanalOut])
def listar_canales(uow: UnitOfWork = Depends(get_unit_of_work)) -> list[CanalChart]:
    return uow.chart.list_canales()


@router.post("/canales", response_model=CanalOut, status_code=201)
def agregar_canal(
    payload: CanalIn,
    uow: UnitOfWork = Depends(get_unit_of_work),
    reader: YouTubeReader = Depends(get_youtube_reader),
) -> CanalChart:
    """Follow a channel: paste its address, `@usuario` or `UC…` id."""
    try:
        resuelto = reader.resolver_canal(payload.referencia)
    except YouTubeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    canal = CanalChart(
        canal_id=resuelto.canal_id, nombre=resuelto.nombre, artista=payload.artista or None
    )
    uow.chart.save_canal(canal)
    uow.commit()
    return canal


@router.delete("/canales/{canal_id}", status_code=204)
def quitar_canal(canal_id: str, uow: UnitOfWork = Depends(get_unit_of_work)) -> None:
    if uow.chart.get_canal(canal_id) is None:
        raise HTTPException(status_code=404, detail="Canal not found")
    uow.chart.delete_canal(canal_id)
    uow.commit()


@router.post("/videos", response_model=VideoSeguidoOut, status_code=201)
def agregar_video_manual(
    payload: VideoManualIn,
    uow: UnitOfWork = Depends(get_unit_of_work),
    reader: YouTubeReader = Depends(get_youtube_reader),
) -> VideoSeguidoOut:
    """Track one video by hand (any channel — the list stays open)."""
    try:
        yt = reader.obtener_video(payload.referencia)
    except YouTubeError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    video = VideoChart(
        video_id=yt.video_id,
        canal_id=yt.canal_id,
        titulo=yt.titulo,
        artista=payload.artista or None,
        publicado_en=yt.publicado_en,
        miniatura_url=yt.miniatura_url,
        manual=True,
    )
    uow.chart.save_video(video)
    uow.commit()
    return VideoSeguidoOut(
        video_id=video.video_id,
        titulo=video.titulo,
        artista=video.artista,
        url=video.url,
        manual=True,
        excluido=False,
        es_short=video.es_short,
        duracion_segundos=video.duracion_segundos,
        fijado_posicion=None,
        vistas_semana=None,
    )


@router.patch("/videos/{video_id}", response_model=VideoSeguidoOut)
def decidir_video(
    video_id: str, payload: VideoPatch, uow: UnitOfWork = Depends(get_unit_of_work)
) -> VideoSeguidoOut:
    """Exclude/include a video or pin it to a chart position (the editor's veto)."""
    video = uow.chart.get_video(video_id)
    if video is None:
        raise HTTPException(status_code=404, detail="Video not found")
    cambios: dict[str, object] = {}
    if payload.excluido is not None:
        cambios["excluido"] = payload.excluido
        if payload.excluido:
            cambios["fijado_posicion"] = None  # an excluded video can't stay pinned
    if payload.quitar_fijo:
        cambios["fijado_posicion"] = None
    if payload.fijar_en is not None:
        # Only one video per position: free it if another one holds it.
        for otro in uow.chart.list_videos():
            if otro.fijado_posicion == payload.fijar_en and otro.video_id != video_id:
                uow.chart.save_video(replace(otro, fijado_posicion=None))
        cambios["fijado_posicion"] = payload.fijar_en
        cambios["excluido"] = False
    video = replace(video, **cambios)  # type: ignore[arg-type]
    uow.chart.save_video(video)
    uow.commit()
    return VideoSeguidoOut(
        video_id=video.video_id,
        titulo=video.titulo,
        artista=video.artista,
        url=video.url,
        manual=video.manual,
        excluido=video.excluido,
        es_short=video.es_short,
        duracion_segundos=video.duracion_segundos,
        fijado_posicion=video.fijado_posicion,
        vistas_semana=None,
    )


def _cabeceras_publicas(request: Request, response: Response) -> None:
    """Cacheable for 15 minutes and readable from the website's own pages only."""
    origen = request.headers.get("origin", "")
    response.headers["Cache-Control"] = "public, max-age=900"
    response.headers["Access-Control-Allow-Origin"] = (
        origen if origen in _ORIGENES_PUBLICOS else _ORIGENES_PUBLICOS[0]
    )
    response.headers["Vary"] = "Origin"


@router_publico.get("/siguen-sonando.json", response_model=SiguenSonandoPublicoOut)
def siguen_sonando_publico(
    request: Request,
    response: Response,
    uow: UnitOfWork = Depends(get_unit_of_work),
    catalogo: CatalogoArtistas = Depends(get_catalogo_artistas),
) -> SiguenSonandoPublicoOut:
    """Older songs still being played, in the week of the last published edition.

    Unauthenticated, like `publico.json`: a draft's week is never shown. A video
    the editor excludes drops out here as soon as the cache expires.
    """
    _cabeceras_publicas(request, response)
    edicion = _ultima_publicada(uow)
    lista = calcular_clasicos(uow, edicion.semana_fin, EDICION_TOP) if edicion else None
    if lista is None or not lista.filas:
        return SiguenSonandoPublicoOut(semana_fin=None, filas=[])
    mapa = catalogo.obtener()
    filas = []
    for f in lista.filas:
        cancion, interpretes = separar_cancion(f.titulo, f.artista)
        filas.append(
            SiguenSonandoFilaOut(
                posicion=f.posicion,
                cancion=cancion,
                interpretes=interpretes,
                artista_url=pagina_del_artista(f.artista, mapa),
                miniatura_url=f.miniatura_url,
                url=f.url,
                vistas_semana=f.vistas_semana,
            )
        )
    return SiguenSonandoPublicoOut(semana_fin=lista.semana_fin, filas=filas)


@router_publico.get("/publico.json", response_model=ChartPublicoOut)
def chart_publico(
    request: Request,
    response: Response,
    uow: UnitOfWork = Depends(get_unit_of_work),
    catalogo: CatalogoArtistas = Depends(get_catalogo_artistas),
    n: int = Query(default=10, ge=1, le=20, description="Cuántas posiciones devolver"),
) -> ChartPublicoOut:
    """The last published weekly edition (top `n`) — unauthenticated, cacheable.

    Empty until the editor publishes the first edition; the live ranking is
    never exposed here.
    """
    edicion = _ultima_publicada(uow)
    _cabeceras_publicas(request, response)
    mapa = catalogo.obtener() if edicion else {}
    return ChartPublicoOut(
        actualizado=edicion.semana_fin if edicion else None,
        semana_fin=edicion.semana_fin if edicion else None,
        publicada_en=edicion.publicada_en if edicion else None,
        filas=[_fila_publica(f, mapa) for f in edicion.filas][:n] if edicion else [],
    )


_URL_PAGINA_CHART = "https://portalvallenato.com/chart-vallenato/"
_URL_PRIVACIDAD = "https://portalvallenato.com/politica-de-privacidad/"
_CSP_EMBED = (
    "default-src 'none'; style-src 'unsafe-inline'; img-src https: data:; frame-ancestors *"
)
_FLECHAS = {
    "sube": ("▲", "#1a9d4a"),
    "baja": ("▼", "#d33a2c"),
    "igual": ("=", "#8a97a6"),
    "nuevo": ("NEW", "#e0a100"),
}
_CSS_EMBED = (
    "body{margin:0;font-family:Roboto,Arial,sans-serif;background:#fff;color:#1c2733}"
    ".t{margin:0;padding:10px 12px;background:#3B5998;color:#fff;font-weight:700;text-transform:uppercase;"  # noqa: E501
    "letter-spacing:-.5px;font-size:16px}.t small{display:block;font-weight:400;text-transform:none;"  # noqa: E501
    "letter-spacing:0;font-size:12px;opacity:.85;margin-top:2px}"
    "ol{list-style:none;margin:0;padding:0}"
    "li{border-top:1px solid #e3e8ef;display:flex;align-items:center;gap:8px;padding:8px 10px}"
    "a{color:inherit;text-decoration:none}li:hover{background:#f2f6fb}"
    ".p{display:flex;align-items:center;gap:8px}"
    ".n{flex:0 0 26px;text-align:center;font-weight:700;font-size:18px;color:#3B5998}"
    ".i{flex:0 0 56px;height:42px;object-fit:cover;background:#dde3ec}.x{flex:1;min-width:0}"
    ".s{display:block;font-weight:600;font-size:13px;line-height:1.25}"
    ".a{display:block;font-size:12px;color:#5c6b7a;margin-top:2px}"
    ".l{color:#3B5998;font-weight:600}.l:hover{text-decoration:underline}"
    ".d{flex:0 0 30px;text-align:center;font-size:13px;font-weight:700}"
    ".v{padding:16px 12px;font-size:13px;color:#5c6b7a}"
    ".f{padding:8px 12px;font-size:11px;color:#5c6b7a;border-top:1px solid #e3e8ef;background:#f7f9fc}"  # noqa: E501
    ".f a{color:#3B5998;font-weight:700}"
)


def _html_embed(filas: list[FilaChartOut], actualizado: date | None) -> str:
    e = html.escape
    if filas:
        items = []
        for f in filas:
            flecha = _FLECHAS.get(f.tendencia or "")
            miniatura = (
                f'<img class="i" src="{e(f.miniatura_url, quote=True)}" alt="" loading="lazy">'
                if f.miniatura_url
                else ""
            )
            url_artista = getattr(f, "artista_url", None)
            if f.artista and url_artista:
                artista = (
                    f'<a class="a l" href="{e(url_artista, quote=True)}" target="_top">'
                    f"{e(f.artista)}</a>"
                )
            elif f.artista:
                artista = f'<span class="a">{e(f.artista)}</span>'
            else:
                artista = ""
            dir_ = f'<span class="d" style="color:{flecha[1]}">{flecha[0]}</span>' if flecha else ""
            # The video link and the artist link are siblings (never nested anchors).
            items.append(
                f'<li><a class="p" href="{e(f.url, quote=True)}" target="_blank" '
                f'rel="noopener nofollow"><span class="n">{f.posicion}</span>{miniatura}</a>'
                f'<span class="x"><a class="s" href="{e(f.url, quote=True)}" target="_blank" '
                f'rel="noopener nofollow">{e(f.titulo)}</a>{artista}</span>{dir_}</li>'
            )
        cuerpo = "<ol>" + "".join(items) + "</ol>"
    else:
        cuerpo = '<div class="v">La primera edición del chart se publica pronto.</div>'
    fecha = f" · edición del {actualizado.isoformat()}" if actualizado else ""
    return (
        '<!doctype html><html lang="es"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Radar Vallenato</title>"
        f"<style>{_CSS_EMBED}</style></head><body>"
        '<h1 class="t">Radar Vallenato<small>Lo más escuchado de la semana en YouTube</small></h1>'
        f"{cuerpo}"
        f'<div class="f">Radar Vallenato · un producto de '
        f'<a href="{_URL_PAGINA_CHART}" target="_blank" rel="noopener">www.portalvallenato.com</a>'
        f"{e(fecha)}<br>Datos públicos de YouTube; las posiciones son un cálculo de "
        f'Portal Vallenato. <a href="{_URL_PRIVACIDAD}" target="_blank" rel="noopener">'
        "Política de privacidad</a></div></body></html>"
    )


@router_publico.get("/embed", response_class=HTMLResponse)
def chart_embed(
    uow: UnitOfWork = Depends(get_unit_of_work),
    catalogo: CatalogoArtistas = Depends(get_catalogo_artistas),
    n: int = Query(default=10, ge=3, le=10, description="Cuántas posiciones mostrar"),
) -> HTMLResponse:
    """The chart as a ready-made card other websites can put in an `<iframe>`.

    Shows the last published weekly edition. Server-rendered (no script),
    always carries the credit "un producto de www.portalvallenato.com" with a
    link back, the YouTube-data notice, and is the only route that
    allows being framed (see `app.api.main.add_security_headers`).
    """
    edicion = _ultima_publicada(uow)
    mapa = catalogo.obtener() if edicion else {}
    filas = [_fila_publica(f, mapa) for f in edicion.filas][:n] if edicion else []
    return HTMLResponse(
        _html_embed(filas, edicion.semana_fin if edicion else None),
        headers={
            "Cache-Control": "public, max-age=900",
            "Content-Security-Policy": _CSP_EMBED,
        },
    )
