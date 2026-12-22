"""Routes for the Discovery pillar — Radar Editorial (Sprint Discovery 2).

`GET /discovery` lists `NewsCandidate`s persisted by
`core.services.radar_service.descubrir` (run via
`scripts/descubrir_noticias.py` — this API never fetches a source
itself), with optional `estado`/`q` filters, ordered nuevos-primero/
luego-más-recientes (`core.services.news_candidate_service
.ordenar_para_revision`). Filtering happens in Python after
`uow.news_candidates.list_all()`, same convention `completa` already
uses in `app.api.routers.publication_requests` — no filter is pushed
into SQL.

`.../guardar`, `.../descartar` each transition one candidate's `estado`
(see `core.services.news_candidate_service`). `.../crear-noticia`
(Sprint Discovery 5) rewrites the prepared candidate with the editorial AI
and creates a WordPress *draft* (`core.services.candidate_draft_service`),
marking it `PROCESADO`.

`.../preparar` (Sprint Discovery 3, 2026-08-29) is a separate, repeatable
technical action — `core.services.source_resolution_service
.preparar_noticia` resolves the candidate's Google News URL to its real
source and extracts that page's content. Independent of `estado`: a
candidate can be prepared before or after being guardado, and preparing
never marks it `PROCESADO` — that is still only `crear-noticia`'s job, a
deliberate separation between "get the raw material ready" (technical,
repeatable) and "send to the editorial flow" (a human's terminal
decision, see docs/PROJECT_RULES.md rule 11).
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Response, UploadFile
from pydantic import BaseModel, Field

from app.api.dependencies import (
    get_ai_provider,
    get_cms_publisher,
    get_content_extractor,
    get_current_user,
    get_media_storage,
    get_portada_renderer,
    get_source_resolver,
    get_unit_of_work,
)
from app.api.routers.portadas import leer_imagen_subida
from app.api.schemas.news_candidate import NewsCandidateOut
from core.entities.news_candidate import EstadoNewsCandidate, NewsCandidate
from core.ports.ai_provider import AIProvider
from core.ports.cms_publisher import CMSPublisher
from core.ports.content_extractor import ContentExtractor
from core.ports.media_storage import MediaStorage
from core.ports.portada_renderer import (
    MAX_CARACTERES_ANTETITULO,
    ZOOM_MAXIMO,
    PortadaRenderer,
    VariantePortada,
)
from core.ports.source_resolver import SourceResolver
from core.ports.unit_of_work import UnitOfWork
from core.services.candidate_draft_service import (
    BorradorDesdeCandidatoError,
    PortadaParaBorrador,
    crear_borrador_desde_candidato,
    sincronizar_estado_wordpress,
)
from core.services.news_candidate_service import (
    crear_candidato_manual,
    descartar,
    guardar,
    ordenar_para_revision,
)
from core.services.source_resolution_service import cargar_texto_manual, preparar_noticia

router = APIRouter(
    prefix="/discovery",
    tags=["discovery"],
    dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=list[NewsCandidateOut])
def list_candidatos(
    estado: EstadoNewsCandidate | None = None,
    q: str | None = None,
    dias: int = Query(30, ge=0, le=3650),
    uow: UnitOfWork = Depends(get_unit_of_work),
) -> list[NewsCandidate]:
    """Return every discovered candidate, optionally filtered by `estado` and/or `q`.

    `q` matches (case-insensitive) against `title` or `summary`. `dias` limits
    never-reviewed (`nuevo`) candidates to those discovered in the last N days —
    reviewed ones (guardado/descartado/procesado) always show; `dias=0` returns
    everything. Keeps the list small as the Radar's history grows.
    """
    candidatos = (
        uow.news_candidates.list_recientes(datetime.now(UTC) - timedelta(days=dias))
        if dias > 0
        else uow.news_candidates.list_all()
    )
    if estado is not None:
        candidatos = [c for c in candidatos if c.estado == estado]
    if q:
        q_lower = q.lower()
        candidatos = [
            c for c in candidatos if q_lower in c.title.lower() or q_lower in c.summary.lower()
        ]
    return ordenar_para_revision(candidatos)


def _get_or_404(uow: UnitOfWork, candidate_id: str) -> NewsCandidate:
    candidato = uow.news_candidates.get_by_id(candidate_id)
    if candidato is None:
        raise HTTPException(status_code=404, detail="NewsCandidate not found")
    return candidato


# Most recent drafts checked per call — keeps one click from fanning out into
# dozens of WordPress requests (every PUBLICADO one is final and never re-asked).
_MAX_SINCRONIZADAS = 30


@router.post("/sincronizar-wordpress", response_model=list[NewsCandidateOut])
def sincronizar_borradores_wordpress(
    uow: UnitOfWork = Depends(get_unit_of_work),
    cms_publisher: CMSPublisher = Depends(get_cms_publisher),
) -> list[NewsCandidate]:
    """Refresh the WordPress state (borrador/publicado/papelera) of processed candidates.

    One request from the UI; the server asks WordPress about the most recent
    drafts that are not yet known to be published. Returns every processed
    candidate, newest first, so the "Procesadas" tab can render from it.
    """
    procesados = [c for c in uow.news_candidates.list_all() if c.wp_post_id is not None]
    pendientes = [c for c in procesados if c.wp_estado != "publicado"][:_MAX_SINCRONIZADAS]
    ids_pendientes = {c.id for c in pendientes}
    resultado: list[NewsCandidate] = []
    for candidato in procesados:
        if candidato.id in ids_pendientes:
            actualizado = sincronizar_estado_wordpress(candidato, cms_publisher)
            if actualizado != candidato:
                uow.news_candidates.save(actualizado)
            candidato = actualizado
        resultado.append(candidato)
    uow.commit()
    # Last processed first: WordPress post ids grow with every draft created.
    return sorted(
        resultado,
        key=lambda c: int(c.wp_post_id) if (c.wp_post_id or "").isdigit() else 0,
        reverse=True,
    )


@router.get("/{candidate_id}/portada.jpg")
def descargar_portada(
    candidate_id: str,
    uow: UnitOfWork = Depends(get_unit_of_work),
    media_storage: MediaStorage = Depends(get_media_storage),
) -> Response:
    """Download the cover's original JPEG kept by this app (for social networks)."""
    candidato = _get_or_404(uow, candidate_id)
    if candidato.portada_storage_key is None:
        raise HTTPException(
            status_code=404,
            detail="Esta portada no se guardó en la app — usa el enlace de WordPress",
        )
    try:
        contenido = media_storage.leer(candidato.portada_storage_key)
    except FileNotFoundError as exc:
        raise HTTPException(
            status_code=404, detail="El archivo de la portada ya no existe"
        ) from exc
    return Response(
        content=contenido,
        media_type="image/jpeg",
        headers={"Content-Disposition": 'attachment; filename="portada.jpg"'},
    )


@router.post("/{candidate_id}/guardar", response_model=NewsCandidateOut)
def guardar_candidato(
    candidate_id: str, uow: UnitOfWork = Depends(get_unit_of_work)
) -> NewsCandidate:
    """Mark a candidate GUARDADO — worth a closer look later.

    Raises 422 (via `core.services.news_candidate_service.guardar`) if
    the candidate is already `PROCESADO`.
    """
    actualizado = guardar(_get_or_404(uow, candidate_id))
    uow.news_candidates.save(actualizado)
    uow.commit()
    return actualizado


@router.post("/{candidate_id}/descartar", response_model=NewsCandidateOut)
def descartar_candidato(
    candidate_id: str, uow: UnitOfWork = Depends(get_unit_of_work)
) -> NewsCandidate:
    """Mark a candidate DESCARTADO — never deletes the row, keeps the history."""
    actualizado = descartar(_get_or_404(uow, candidate_id))
    uow.news_candidates.save(actualizado)
    uow.commit()
    return actualizado


_MAX_DESCARTE_LOTE = 200


class DescarteLoteIn(BaseModel):
    ids: list[str] = Field(min_length=1, max_length=_MAX_DESCARTE_LOTE)


class DescarteLoteOut(BaseModel):
    descartados: int
    omitidos: int


@router.post("/descartar-lote", response_model=DescarteLoteOut)
def descartar_lote(
    payload: DescarteLoteIn, uow: UnitOfWork = Depends(get_unit_of_work)
) -> DescarteLoteOut:
    """Mark several candidates DESCARTADO in one request (never deletes rows).

    Unknown ids and already-terminal (`PROCESADO`) candidates are skipped, not
    errors — the response says how many were discarded vs. skipped.
    """
    descartados = 0
    for candidate_id in dict.fromkeys(payload.ids):
        candidato = uow.news_candidates.get_by_id(candidate_id)
        if candidato is None or candidato.es_terminal:
            continue
        if candidato.estado != EstadoNewsCandidate.DESCARTADO:
            uow.news_candidates.save(descartar(candidato))
        descartados += 1
    uow.commit()
    return DescarteLoteOut(descartados=descartados, omitidos=len(set(payload.ids)) - descartados)


class NoticiaManualIn(BaseModel):
    titulo: str = Field(min_length=1, max_length=300)
    texto: str = Field(min_length=1, max_length=60_000)
    fuente: str | None = Field(default=None, max_length=36)


@router.post("/manual", response_model=NewsCandidateOut, status_code=201)
def agregar_noticia_manual(
    payload: NoticiaManualIn, uow: UnitOfWork = Depends(get_unit_of_work)
) -> NewsCandidate:
    """Add a note the editor received (press release, tip, email) to the Radar.

    Not a pauta, not a client: just something worth covering. It enters the
    Radar already prepared, so the editor goes straight to "Crear noticia"
    (editorial AI -> WordPress draft, never published). 422 if the text is too
    short; 409 if that same note was already added.
    """
    try:
        candidato = crear_candidato_manual(payload.titulo, payload.texto, payload.fuente)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if uow.news_candidates.existing_hashes([candidato.hash]):
        raise HTTPException(status_code=409, detail="Esa noticia ya fue agregada al Radar")
    uow.news_candidates.save(candidato)
    uow.commit()
    return candidato


@router.post("/{candidate_id}/crear-noticia", response_model=NewsCandidateOut)
def crear_noticia_desde_candidato(
    candidate_id: str,
    uow: UnitOfWork = Depends(get_unit_of_work),
    ai_provider: AIProvider = Depends(get_ai_provider),
    cms_publisher: CMSPublisher = Depends(get_cms_publisher),
    portada_renderer: PortadaRenderer = Depends(get_portada_renderer),
    media_storage: MediaStorage = Depends(get_media_storage),
    imagen_base: UploadFile | None = File(None),
    imagen_circulo: UploadFile | None = File(None),
    variante: VariantePortada = Form(VariantePortada.NOTICIAS),
    titular_portada: str | None = Form(None, max_length=200),
    antetitulo: str | None = Form(None, max_length=MAX_CARACTERES_ANTETITULO),
    enfoque_x: float = Form(0.5, ge=0, le=1),
    enfoque_y: float = Form(0.3, ge=0, le=1),
    zoom: float = Form(1.0, ge=1, le=ZOOM_MAXIMO),
    descripcion_foto: str | None = Form(None, max_length=300),
) -> NewsCandidate:
    """Rewrite the candidate with the editorial AI and create a WordPress draft.

    Optional multipart fields (Sprint Portadas): `imagen_base` (the operator's
    own photo) turns on the branded cover as the draft's featured image;
    `imagen_circulo` selects the two-photo template, `titular_portada` empty
    means "use the AI's headline". Without `imagen_base`, no image is attached.
    `descripcion_foto` becomes the image's alt text (empty = the article's title).

    Sprint Discovery 5. Needs the candidate prepared first (422 otherwise).
    Never publishes — only a draft (docs/PROJECT_RULES.md rule 1); marks the
    candidate PROCESADO and stores the draft's `wp_post_id`/`wp_url`. If the
    AI fails, 502 and nothing is created; if WordPress fails, nothing is
    saved — both safely retriable.
    """
    portada = None
    if imagen_base is not None and imagen_base.filename:
        portada = PortadaParaBorrador(
            imagen_base=leer_imagen_subida(imagen_base, "imagen base"),
            variante=variante,
            titular=(titular_portada or "").strip() or None,
            antetitulo=(antetitulo or "").strip() or None,
            imagen_circulo=(
                leer_imagen_subida(imagen_circulo, "imagen del círculo")
                if imagen_circulo is not None and imagen_circulo.filename
                else None
            ),
            enfoque_x=enfoque_x,
            enfoque_y=enfoque_y,
            zoom=zoom,
        )
    try:
        actualizado = crear_borrador_desde_candidato(
            _get_or_404(uow, candidate_id),
            ai_provider,
            cms_publisher,
            portada=portada,
            portada_renderer=portada_renderer,
            media_storage=media_storage,
            descripcion_foto=descripcion_foto,
        )
    except BorradorDesdeCandidatoError as exc:
        raise HTTPException(
            status_code=502, detail=f"No se pudo redactar la noticia con IA: {exc}"
        ) from exc
    uow.news_candidates.save(actualizado)
    uow.commit()
    return actualizado


@router.post("/{candidate_id}/preparar", response_model=NewsCandidateOut)
def preparar_candidato(
    candidate_id: str,
    uow: UnitOfWork = Depends(get_unit_of_work),
    resolver: SourceResolver = Depends(get_source_resolver),
    extractor: ContentExtractor = Depends(get_content_extractor),
) -> NewsCandidate:
    """Resolve a candidate's real source and extract its content.

    Sprint Discovery 3. Never fails the request — a resolution or
    extraction failure is reflected in the returned candidate's
    `estado_resolucion`/`extracted_content`, never a 4xx/5xx (see
    `core.services.source_resolution_service.preparar_noticia`'s own
    docstring). Repeatable: calling this again on an already-resolved
    candidate re-resolves and re-extracts, useful if the source was
    unreachable the first time.
    """
    actualizado = preparar_noticia(_get_or_404(uow, candidate_id), resolver, extractor)
    uow.news_candidates.save(actualizado)
    uow.commit()
    return actualizado


class TextoManualIn(BaseModel):
    texto: str = Field(min_length=1, max_length=60_000)
    titulo: str | None = Field(default=None, max_length=300)


@router.post("/{candidate_id}/texto-manual", response_model=NewsCandidateOut)
def cargar_texto_manual_candidato(
    candidate_id: str,
    payload: TextoManualIn,
    uow: UnitOfWork = Depends(get_unit_of_work),
) -> NewsCandidate:
    """Use text the editor pasted when the outlet blocks automatic extraction.

    The candidate then behaves as if "Preparar noticia" had extracted it:
    "Crear noticia" rewrites it with the editorial AI and credits the source.
    422 if the text is too short or the candidate is already processed.
    """
    candidato = _get_or_404(uow, candidate_id)
    if candidato.es_terminal:
        raise HTTPException(status_code=422, detail="La noticia ya fue procesada")
    try:
        actualizado = cargar_texto_manual(candidato, payload.texto, payload.titulo)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    uow.news_candidates.save(actualizado)
    uow.commit()
    return actualizado
