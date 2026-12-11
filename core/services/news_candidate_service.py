"""Domain service: editorial review transitions for a NewsCandidate.

Sprint Discovery 2 (2026-08-26) — Radar Editorial. Same discipline as
`core.services.destino_publicacion_service`: entities in `core/entities/`
are immutable (`frozen=True`), every transition here returns a new
instance via `dataclasses.replace`, never mutates the one passed in.
"""

from __future__ import annotations

import hashlib
from collections.abc import Sequence
from dataclasses import replace
from uuid import uuid4

from core.entities.extracted_content import ExtractedContent
from core.entities.news_candidate import (
    EstadoNewsCandidate,
    EstadoResolucionFuente,
    NewsCandidate,
)

# A note that did not come from a scanned source but from the editor (a press
# release received by email, say). Its `url` is not a web address: it carries
# this prefix so nothing tries to open, resolve or credit it as a link.
PREFIJO_URL_MANUAL = "manual:"
FUENTE_MANUAL_POR_DEFECTO = "Comunicado de prensa"
MIN_CARACTERES_NOTICIA_MANUAL = 200
_MAX_RESUMEN = 300


def es_manual(candidato: NewsCandidate) -> bool:
    """Return whether `candidato` was typed in by the editor rather than discovered."""
    return candidato.url.startswith(PREFIJO_URL_MANUAL)


def hash_noticia_manual(titulo: str, texto: str) -> str:
    """Fingerprint of a pasted note: the same title+text is never added twice."""
    huella = "|".join((" ".join(titulo.lower().split()), " ".join(texto.lower().split())))
    return hashlib.sha256(huella.encode("utf-8")).hexdigest()


def crear_candidato_manual(titulo: str, texto: str, fuente: str | None = None) -> NewsCandidate:
    """Build a candidate from a note the editor pasted (press release, tip, email).

    It is born already "prepared" (`extracted_content` filled), so the usual
    flow applies from there: editorial AI rewrite -> WordPress *draft*. The
    draft's credit line names `fuente` and carries no link (there is none).

    Raises `ValueError` if the title is empty or the text is too short.
    """
    titulo = " ".join(titulo.split())
    cuerpo = texto.strip()
    nombre = " ".join((fuente or "").split()) or FUENTE_MANUAL_POR_DEFECTO
    if not titulo:
        raise ValueError("El título no puede estar vacío")
    if len(cuerpo) < MIN_CARACTERES_NOTICIA_MANUAL:
        raise ValueError(
            f"El texto es muy corto (mínimo {MIN_CARACTERES_NOTICIA_MANUAL} caracteres)"
        )
    id_ = str(uuid4())
    url = f"{PREFIJO_URL_MANUAL}{id_}"
    resumen = " ".join(cuerpo.split())
    if len(resumen) > _MAX_RESUMEN:
        resumen = resumen[: _MAX_RESUMEN - 1].rstrip() + "…"
    return NewsCandidate(
        id=id_,
        source=nombre,
        title=titulo,
        url=url,
        summary=resumen,
        hash=hash_noticia_manual(titulo, cuerpo),
        metadata={"origen": "manual"},
        estado_resolucion=EstadoResolucionFuente.RESUELTA,
        extracted_content=ExtractedContent(
            title=titulo, body=cuerpo, source_url=url, site_name=nombre
        ),
    )


def guardar(candidato: NewsCandidate) -> NewsCandidate:
    """Return a copy of `candidato` marked GUARDADO — worth a closer look later.

    Raises `ValueError` if `candidato` is already terminal (`PROCESADO`).
    """
    if candidato.es_terminal:
        raise ValueError(
            f"cannot mark as guardado a candidato already in a terminal estado "
            f"({candidato.estado.value!r})"
        )
    return replace(candidato, estado=EstadoNewsCandidate.GUARDADO)


def descartar(candidato: NewsCandidate) -> NewsCandidate:
    """Return a copy of `candidato` marked DESCARTADO — not worth covering.

    Never deletes the row — `NewsCandidateRepository` has no delete
    method at all, by design (see docs/PROJECT_RULES.md and the sprint's
    own requirement to keep the historical record for future analytics).
    Raises `ValueError` if `candidato` is already terminal (`PROCESADO`).
    """
    if candidato.es_terminal:
        raise ValueError(
            f"cannot mark as descartado a candidato already in a terminal estado "
            f"({candidato.estado.value!r})"
        )
    return replace(candidato, estado=EstadoNewsCandidate.DESCARTADO)


def crear_noticia(candidato: NewsCandidate) -> NewsCandidate:
    """Return a copy of `candidato` marked PROCESADO — headed into the editorial flow.

    Deliberately only a state transition this sprint — it does **not**
    create an `Article` or `EditorialTask`. Neither has a repository/port
    /`UnitOfWork` entry yet, and building that persistence now would be
    exactly the "gran desarrollo" this sprint's scope explicitly excludes
    (Extractor/Writer are Discovery 3+). `PROCESADO` is the visible,
    queryable signal a future sprint's pipeline starts from. Per
    docs/PROJECT_RULES.md rule 1, nothing about this transition publishes
    or generates content — it only marks a human decision.

    Raises `ValueError` if `candidato` is already terminal (`PROCESADO`)
    — rule 11, no news item is processed twice.
    """
    if candidato.es_terminal:
        raise ValueError(
            f"cannot mark as procesado a candidato already in a terminal estado "
            f"({candidato.estado.value!r})"
        )
    return replace(candidato, estado=EstadoNewsCandidate.PROCESADO)


def ordenar_para_revision(candidatos: Sequence[NewsCandidate]) -> list[NewsCandidate]:
    """Return `candidatos` ordered nuevos-primero, luego más recientes.

    Pure, no I/O — same style as `DiscoveryEngine._order`. `NUEVO`
    candidates sort before everything else (among themselves, most
    recently discovered first); everything already reviewed follows,
    also most-recent-first.
    """
    return sorted(
        candidatos,
        key=lambda c: (c.estado != EstadoNewsCandidate.NUEVO, -c.discovered_at.timestamp()),
    )
