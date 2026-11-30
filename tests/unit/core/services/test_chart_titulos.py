"""Song name vs performers, with titles taken from the real chart."""

from __future__ import annotations

import pytest

from core.services.chart_titulos import separar_cancion


@pytest.mark.parametrize(
    ("titulo", "artista", "cancion", "interpretes"),
    [
        (
            "Samuel Morales x Jaime Luis Campillo - POR UN BESO DE TU BOCA (LIVE)",
            "Samuel Morales",
            "Por Un Beso De Tu Boca",
            "Samuel Morales x Jaime Luis Campillo",
        ),
        (
            "Todo Es Para Ti - Rafael Santos Díaz X @AlejoPalacioOficial (Video Oficial)",
            "Rafael Santos",
            "Todo Es Para Ti",
            "Rafael Santos Díaz X Alejo Palacio",
        ),
        (
            "Yo Soy Feliz, Peter Manjarres & Luis José Villa (Video Oficial)",
            "Peter Manjarrés",
            "Yo Soy Feliz",
            "Peter Manjarres & Luis José Villa",
        ),
        (
            "Ábrete, El Gran Martín Elías & Rolando Ochoa - Video Oficial",
            "Martín Elías",
            "Ábrete",
            "El Gran Martín Elías & Rolando Ochoa",
        ),
        (
            "Iván Ballesteros & Jaime Mesa – Como Te Quise, Te Olvido (Cover En Vivo)",
            "Iván Ballesteros",
            "Como Te Quise, Te Olvido",
            "Iván Ballesteros & Jaime Mesa",
        ),
        (
            "Felipe Peláez - Vivo Pensando En Ti (Video Oficial) ft. Maluma",
            "Felipe Peláez",
            "Vivo Pensando En Ti",
            "Felipe Peláez ft. Maluma",
        ),
        (
            "Iván Villazón & Iván Zuleta - 7. Me Quedo Con Tus Besos - Pa' Que Te Enamores",
            "Iván Villazón",
            "Me Quedo Con Tus Besos",
            "Iván Villazón & Iván Zuleta",
        ),
        (
            "@HaffitDavid - Ahora Es Cuando (Video Concept)",
            "Hafit David",
            "Ahora Es Cuando",
            "Haffit David",
        ),
        (
            "DESPERTAR CONTIGO - LOS K MORALES (FUNDINGUE)",
            "Los K Morales",
            "Despertar Contigo",
            "Los K Morales",
        ),
        (
            "El Chacho De Tus Pretendientes (Visualizer) - Mono Zabaleta, Daniel Maestre",
            "Mono Zabaleta",
            "El Chacho De Tus Pretendientes",
            "Mono Zabaleta, Daniel Maestre",
        ),
        ("Por Tu Primer Beso", "Jorge Celedón", "Por Tu Primer Beso", "Jorge Celedón"),
        (
            "Nelson Velásquez en Maracaibo “Mi dulce amor”",
            "Nelson Velásquez",
            "Mi dulce amor",
            "Nelson Velásquez",
        ),
    ],
)
def test_splits_real_titles(titulo: str, artista: str, cancion: str, interpretes: str) -> None:
    assert separar_cancion(titulo, artista) == (cancion, interpretes)


def test_a_title_that_never_names_the_artist_is_not_cut() -> None:
    titulo = "Carlos Calero | Parrandas con Jakobo | Entrevista Completa"
    assert separar_cancion(titulo, "Jakobo Fonseca") == (
        "Carlos Calero - Parrandas con Jakobo - Entrevista Completa",
        "Jakobo Fonseca",
    )


def test_without_artist_or_without_words_nothing_is_lost() -> None:
    assert separar_cancion("La Casa en el Aire (Audio)") == ("La Casa en el Aire", "")
    assert separar_cancion("#vallenato", "Alguien") == ("#vallenato", "Alguien")


def test_accents_typed_as_separate_marks_do_not_break_words() -> None:
    titulo = "CO\u0301MO ADORARTE MENOS - Elder Daya\u0301n"
    assert separar_cancion(titulo, "Elder Day\u00e1n")[0] == "C\u00f3mo Adorarte Menos"
