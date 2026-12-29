"""What an `editor` account may call.

Deny by default: an authenticated route that isn't listed here answers 403
to an editor, so a route added later stays admin-only until someone lists it.
Paths are the route templates, not the requested URLs.
"""

from __future__ import annotations

_SOLICITUD = "/publication-requests/{request_id}"
_DESTINO = _SOLICITUD + "/destinos/{destino_id}"

_PERMITIDAS: frozenset[tuple[str, str]] = frozenset(
    {
        ("GET", "/auth/me"),
        ("POST", "/auth/cambiar-password"),
        # Sin cifras para un editor: ver la redacción en cada router.
        ("GET", "/clients"),
        ("GET", "/pautas"),
        ("GET", "/publication-requests"),
        ("POST", "/publication-requests"),
        ("GET", "/publication-requests/sin-destino-social"),
        ("PATCH", _SOLICITUD),
        ("POST", _SOLICITUD + "/publish"),
        ("GET", _SOLICITUD + "/destinos"),
        ("POST", _SOLICITUD + "/destinos"),
        ("POST", _DESTINO + "/crear-borrador-wordpress"),
        ("POST", _DESTINO + "/confirmar-publicacion"),
        ("POST", _DESTINO + "/sincronizar-wordpress"),
        ("PATCH", _DESTINO + "/corregir-enlace"),
        ("POST", _DESTINO + "/cancelar"),
        ("GET", _SOLICITUD + "/portada.jpg"),
        ("GET", _SOLICITUD + "/reporte"),
        ("GET", _SOLICITUD + "/media"),
        ("POST", _SOLICITUD + "/media"),
        ("GET", _SOLICITUD + "/media/{media_id}/contenido"),
        ("DELETE", _SOLICITUD + "/media/{media_id}"),
        ("GET", "/social/posts-recientes"),
        ("GET", "/radar-fuentes"),
        ("POST", "/radar-fuentes/escanear"),
        ("POST", "/portadas"),
    }
)


def editor_puede(metodo: str, ruta: str) -> bool:
    """Whether an editor may call `metodo` on the route template `ruta`."""
    if ruta == "/discovery" or ruta.startswith("/discovery/"):
        return True
    if metodo == "GET" and (ruta == "/chart-vallenato" or ruta.startswith("/chart-vallenato/")):
        return True
    return (metodo, ruta) in _PERMITIDAS
