"""Split a YouTube title into the song's name and who performs it (pure logic).

Uploads name things every possible way: "Song - Artists (Video Oficial)",
"Artists - Song", "Song, Artists - Video Oficial"... The cards and the social
caption want the song on its own and the performers apart. The side that names
the chart's artist is the performers; when no side does, the title is only
tidied up, never cut: showing too much is better than showing the wrong thing.
"""

from __future__ import annotations

import re
import unicodedata

from core.services.chart_enlaces import normalizar_nombre

_ENTRE_PARENTESIS = re.compile(r"[\(\[\{][^\)\]\}]*[\)\]\}]")
_HASHTAG = re.compile(r"#\w+")
_ADORNOS = re.compile(
    r"\b(?:official lyric video|official music video|official video|official audio|"
    r"video ?clip oficial|video letra oficial|video letra|video lyrics?|lyric video|"
    r"video oficial|video concept[o]?|video live|audio oficial|letra oficial|"
    r"visualizer|videoclip)\b",
    re.IGNORECASE,
)
_VERSION_AL_FINAL = re.compile(r"[\s,]+(?:en vivo|live)\s*$", re.IGNORECASE)
_SEPARADOR = re.compile(r"\s+[-–—]\s+|\s*\|\s*")
_NUMERO_DE_PISTA = re.compile(r"^\d{1,2}\.\s+")
_INVITADO = re.compile(r"\s+(?:ft|feat)\.?\s+(.+)$", re.IGNORECASE)
_ENTRE_COMILLAS = re.compile(r"[\"“«]([^\"”»]{3,})[\"”»]")
_USUARIO = re.compile(r"@(\w+)")
_BORDES = " -–—|:,·"


def separar_cancion(titulo: str, artista: str | None = None) -> tuple[str, str]:
    """(song name, performers) for a video title and the chart's artist (may be empty)."""
    # Some uploads type accents as separate marks, which would break words apart.
    titulo = unicodedata.normalize("NFC", titulo)
    artista = (artista or "").strip()
    partes = [p for p in (_limpiar_parte(p) for p in _SEPARADOR.split(_sin_adornos(titulo))) if p]
    if not partes:
        return titulo.strip(), artista
    cancion, interpretes = _repartir(partes, artista)

    invitado = _INVITADO.search(cancion)
    if invitado:
        cancion = cancion[: invitado.start()]
        interpretes = f"{interpretes or artista} ft. {invitado.group(1)}".strip()
    cancion = _NUMERO_DE_PISTA.sub("", cancion).strip(_BORDES)
    if not cancion:
        return titulo.strip(), artista
    return _sin_gritar(cancion), _sin_gritar(_arrobas(interpretes or artista))


def _repartir(partes: list[str], artista: str) -> tuple[str, str]:
    """Which part is the song and which names the performers ("" when unknown)."""
    if not artista:
        return " - ".join(partes), ""
    con_artista = [p for p in partes if _nombra(p, artista)]
    sin_artista = [p for p in partes if not _nombra(p, artista)]
    if con_artista and sin_artista:
        # The first other part is the song; anything after it is usually the album.
        return sin_artista[0], con_artista[0]
    if con_artista:
        unica = con_artista[0]
        comillas = _ENTRE_COMILLAS.search(unica)
        if comillas and not _nombra(comillas.group(1), artista):
            return comillas.group(1), ""
        # "Song, Artists": cut at the last comma that leaves the artist on the right.
        for corte in reversed([m.start() for m in re.finditer(",", unica)]):
            izquierda, derecha = unica[:corte].strip(), unica[corte + 1 :].strip()
            if izquierda and _nombra(derecha, artista) and not _nombra(izquierda, artista):
                return izquierda, derecha
    return " - ".join(partes), ""


def _sin_adornos(titulo: str) -> str:
    t = _ENTRE_PARENTESIS.sub(" ", titulo)
    t = _HASHTAG.sub(" ", t)
    return _ADORNOS.sub(" ", t)


def _limpiar_parte(parte: str) -> str:
    parte = re.sub(r"\s+", " ", parte).strip(_BORDES)
    return _VERSION_AL_FINAL.sub("", parte).strip(_BORDES)


def _clave(texto: str) -> str:
    # Without spaces or doubled letters, so "@HaffitDavid" names "Hafit David".
    return re.sub(r"(.)\1+", r"\1", normalizar_nombre(texto).replace(" ", ""))


def _nombra(parte: str, artista: str) -> bool:
    clave = _clave(artista)
    return bool(clave) and clave in _clave(parte)


def _arrobas(texto: str) -> str:
    """ "@AlejoPalacioOficial" reads as "Alejo Palacio"."""

    def nombre(m: re.Match[str]) -> str:
        sin_sufijo = re.sub(r"(?i)(?<=.)(?:oficial|official)$", "", m.group(1))
        return re.sub(r"(?<=[a-záéíóúñ])(?=[A-ZÁÉÍÓÚÑ])", " ", sin_sufijo)

    return _USUARIO.sub(nombre, texto)


def _sin_gritar(texto: str) -> str:
    """Titles typed in capitals are written normally; mixed case is left alone."""
    if not texto.isupper():
        return texto
    return re.sub(r"[^\W\d_]+(?:'[^\W\d_]+)?", lambda m: m.group(0).capitalize(), texto)
