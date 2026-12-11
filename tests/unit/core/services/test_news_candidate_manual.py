"""Unit tests: a news note the editor pastes becomes a Radar candidate."""

from __future__ import annotations

import pytest

from core.entities.news_candidate import EstadoNewsCandidate, EstadoResolucionFuente
from core.services.candidate_draft_service import _pie_de_fuente
from core.services.news_candidate_service import (
    FUENTE_MANUAL_POR_DEFECTO,
    crear_candidato_manual,
    es_manual,
    hash_noticia_manual,
)

TEXTO = "La Fundación Cocha Molina y la UNAD firmaron un convenio académico. " * 6


def test_a_pasted_note_is_born_ready_to_be_written_up() -> None:
    candidato = crear_candidato_manual("Convenio con la UNAD", TEXTO)

    assert candidato.estado is EstadoNewsCandidate.NUEVO
    assert candidato.estado_resolucion is EstadoResolucionFuente.RESUELTA
    assert candidato.extracted_content is not None
    assert candidato.extracted_content.body == TEXTO.strip()
    assert candidato.source == FUENTE_MANUAL_POR_DEFECTO
    assert es_manual(candidato)


def test_the_sender_name_is_kept_as_the_source() -> None:
    candidato = crear_candidato_manual("Convenio", TEXTO, "  Fundación   Cocha Molina ")

    assert candidato.source == "Fundación Cocha Molina"
    assert candidato.extracted_content is not None
    assert candidato.extracted_content.site_name == "Fundación Cocha Molina"


def test_a_short_text_is_rejected() -> None:
    with pytest.raises(ValueError, match="muy corto"):
        crear_candidato_manual("Convenio", "Texto corto")


def test_an_empty_title_is_rejected() -> None:
    with pytest.raises(ValueError, match="título"):
        crear_candidato_manual("   ", TEXTO)


def test_the_same_note_always_has_the_same_hash_even_if_spaced_differently() -> None:
    assert hash_noticia_manual("Convenio  UNAD", TEXTO) == hash_noticia_manual(
        "convenio unad", "  " + TEXTO + "\n"
    )
    assert hash_noticia_manual("Convenio UNAD", TEXTO) != hash_noticia_manual("Otro", TEXTO)


def test_the_summary_is_a_short_preview() -> None:
    candidato = crear_candidato_manual("Convenio", TEXTO)

    assert 0 < len(candidato.summary) <= 300


def test_the_credit_line_names_the_sender_and_has_no_link() -> None:
    candidato = crear_candidato_manual("Convenio", TEXTO, "Fundación Cocha Molina")

    assert _pie_de_fuente(candidato) == "<p>Fuente: Fundación Cocha Molina</p>"
