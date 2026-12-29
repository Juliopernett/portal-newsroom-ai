"""FastAPI dependency injection for the internal API.

The only place in `app/api/` that touches `database.engine`/
`database.unit_of_work`/`security.password_hasher` directly — every route
handler depends on the `core.ports` abstractions, never the concrete
adapters, so tests can override these to point at a throwaway database
instead.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable, Iterator
from datetime import UTC, datetime, timedelta
from functools import lru_cache

from fastapi import Cookie, Depends, HTTPException, Request, status

from agents.ai.anthropic_provider import MODELO_POR_DEFECTO, AnthropicAIProvider
from agents.ai.openrouter_provider import OpenRouterAIProvider
from agents.extractor.html_content_extractor import HtmlContentExtractor
from agents.images.pillow_portada_renderer import PillowPortadaRenderer
from agents.meta_social.client import MetaGraphSocialMediaReader
from agents.musica.deezer import DeezerBuscador
from agents.musica.spotify import SpotifyBuscador
from agents.radar.fabrica import crear_adaptador
from agents.radar.feed_detector import HttpFeedDetector
from agents.radar.google_news_source_resolver import GoogleNewsSourceResolver
from agents.radar.http_redirect_source_resolver import HttpRedirectSourceResolver
from agents.storage.local_disk import LocalDiskMediaStorage
from agents.wordpress.client import WordPressCMSPublisher
from agents.youtube.client import YouTubeDataApiReader
from app.api.permisos_editor import editor_puede
from config.settings import Settings, get_settings
from core.entities.ai_configuracion import ProveedorIA
from core.entities.session import Session as SessionEntity
from core.entities.source import Source
from core.entities.rol_usuario import RolUsuario
from core.entities.user import User
from core.ports.ai_provider import AIProvider
from core.ports.cms_publisher import CMSPublisher
from core.ports.content_extractor import ContentExtractor
from core.ports.content_source import ContentSource
from core.ports.feed_detector import FeedDetector
from core.ports.media_storage import MediaStorage
from core.ports.password_hasher import PasswordHasher
from core.ports.portada_renderer import PortadaRenderer
from core.ports.social_media_reader import SocialMediaReader
from core.ports.source_resolver import SourceResolver
from core.ports.unit_of_work import UnitOfWork
from core.ports.youtube_reader import YouTubeReader
from database.engine import get_session_factory
from database.unit_of_work import SqlAlchemyUnitOfWork
from security.login_rate_limiter import LoginRateLimiter
from security.password_hasher import Argon2IdPasswordHasher
from security.request_rate_limiter import RequestRateLimiter

SESSION_COOKIE_NAME = "session_token"


def get_unit_of_work() -> Iterator[UnitOfWork]:
    """Yield a `UnitOfWork` scoped to a single request.

    Commit is never implicit — a route handler that doesn't call
    `uow.commit()` gets a clean rollback when the request ends, the same
    "no commit means nothing happened" discipline `SqlAlchemyUnitOfWork`
    already guarantees.
    """
    with SqlAlchemyUnitOfWork(get_session_factory()) as uow:
        yield uow


def get_password_hasher() -> PasswordHasher:
    """Return the password hasher used to check credentials at login."""
    return Argon2IdPasswordHasher()


@lru_cache
def get_login_rate_limiter() -> LoginRateLimiter:
    """Return the process-wide login rate limiter (security audit
    2026-08-20, M1) — a singleton via `lru_cache`, the same pattern
    `config.settings.get_settings` already uses, so its state persists
    across requests within this process without needing a database table.
    """
    return LoginRateLimiter()


@lru_cache
def get_login_ip_limiter() -> RequestRateLimiter:
    """Failed logins per IP (any email) — complements the per-email limiter."""
    return RequestRateLimiter(max_eventos=20, ventana=timedelta(minutes=15))


@lru_cache
def _public_download_limiter() -> RequestRateLimiter:
    return RequestRateLimiter(max_eventos=30, ventana=timedelta(minutes=1))


def client_ip(request: Request) -> str:
    return request.client.host if request.client else "unknown"


def limit_public_downloads(request: Request) -> None:
    """Dependency for the unauthenticated token-gated routes: 429 past 30/min per IP."""
    if not _public_download_limiter().permitir(client_ip(request)):
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="Demasiadas solicitudes"
        )


def get_cms_publisher() -> CMSPublisher:
    """Return the CMS publisher used to create WordPress drafts.

    Raises `agents.wordpress.client.WordPressConfigurationError` (handled
    in `app.api.errors`, translated to a 503) when
    `WORDPRESS_SITE_URL`/`WORDPRESS_USERNAME`/`WORDPRESS_APP_PASSWORD`
    are not set in `.env` — Sprint 4A, Increment 3.
    """
    return WordPressCMSPublisher(get_settings())


def get_ai_provider(uow: UnitOfWork = Depends(get_unit_of_work)) -> AIProvider:
    """Return the AI provider used to prepare a solicitud's editorial content.

    Sprint 2026-08-21; provider/model made operator-configurable (Sprint
    2026-08-24, Configuración → IA — see `core.entities.ai_configuracion`).
    Reads the singleton `AIConfiguracion` row fresh on every request (via
    `uow`, never cached like `get_settings()` is) so a change saved in the
    UI takes effect on the very next "Crear borrador" click, no redeploy
    needed. Falls back to Anthropic + `MODELO_POR_DEFECTO` when no row has
    been saved yet.

    Unlike `get_cms_publisher`/`get_social_media_reader`, a missing API key
    for whichever provider is selected does NOT raise here — both adapters
    check it lazily inside `generate_structured`, and
    `core.services.editorial_ai_service` catches that failure and degrades
    gracefully (the WordPress draft still gets created from raw text). See
    `core.ports.ai_provider.AIProviderError`'s docstring for why this is
    deliberately asymmetric with the other two providers.
    """
    configuracion = uow.ai_configuracion.get()
    settings = get_settings()
    if configuracion is not None and configuracion.proveedor == ProveedorIA.OPENROUTER:
        return OpenRouterAIProvider(settings, modelo=configuracion.modelo)
    modelo = configuracion.modelo if configuracion is not None else MODELO_POR_DEFECTO
    return AnthropicAIProvider(settings, modelo=modelo)


def get_social_media_reader() -> SocialMediaReader:
    """Return the reader behind "elegir de posts recientes".

    Raises `agents.meta_social.client.MetaGraphConfigurationError` (handled
    in `app.api.errors`, translated to a 503) when
    `META_ACCESS_TOKEN`/`META_PAGE_ID`/`META_INSTAGRAM_BUSINESS_ACCOUNT_ID`
    aren't set in `.env` — same convention `get_cms_publisher` already
    uses for `WordPressCMSPublisher`.
    """
    return MetaGraphSocialMediaReader(get_settings())


def get_settings_dep() -> Settings:
    """Expose the settings to routes that only need to read a flag from them."""
    return get_settings()


def get_youtube_reader() -> YouTubeReader:
    """Return the YouTube reader for the Chart Vallenato.

    Raises `agents.youtube.client.YouTubeConfigurationError` (a 503 via
    `app.api.errors`) when `YOUTUBE_API_KEY` is not set — same convention as
    `get_social_media_reader`.
    """
    return YouTubeDataApiReader(get_settings())


_SPOTIFY: dict = {}


_DEEZER = DeezerBuscador()


def get_deezer() -> DeezerBuscador:
    return _DEEZER


def get_buscadores_musica() -> list:
    """Deezer (always) plus Spotify when its credentials are set (Radar support column)."""
    s = get_settings()
    buscadores: list = [_DEEZER]
    if s.spotify_client_id and s.spotify_client_secret:
        # One instance so the access token is reused between requests.
        if "b" not in _SPOTIFY:
            _SPOTIFY["b"] = SpotifyBuscador(s.spotify_client_id, s.spotify_client_secret)
        buscadores.append(_SPOTIFY["b"])
    return buscadores


def get_source_resolver() -> SourceResolver:
    """Return the resolver used to follow a candidate's Google News URL to its real source.

    Sprint Discovery 3 (2026-08-29). No configuration error possible here
    (unlike `get_cms_publisher`) — resolving is plain HTTP, nothing to set
    up in `.env` beyond the optional timeout.
    """
    timeout = get_settings().radar_source_resolver_timeout_seconds
    return GoogleNewsSourceResolver(
        fallback=HttpRedirectSourceResolver(timeout=timeout), timeout=timeout
    )


def get_content_extractor() -> ContentExtractor:
    """Return the extractor used to pull structured content from a resolved source URL.

    Sprint Discovery 3 (2026-08-29).
    """
    return HtmlContentExtractor(timeout=get_settings().radar_content_extractor_timeout_seconds)


def get_fabrica_adaptadores() -> Callable[[Source], ContentSource]:
    """Return the factory that builds the adapter for each Radar source (Sprint Fuentes)."""
    return crear_adaptador


def get_detector_feed() -> FeedDetector:
    """Return the detector that finds the RSS feed behind a website address."""
    return HttpFeedDetector()


def get_portada_renderer(uow: UnitOfWork = Depends(get_unit_of_work)) -> PortadaRenderer:
    """Return the renderer that builds branded news covers (Sprint Portadas, 2026-10-29),
    with the colours saved in Configuración."""
    return PillowPortadaRenderer(uow.colores_marca.get())


def get_media_storage() -> MediaStorage:
    """Return the storage backend used to save/read/delete MediaAsset files.

    Sprint 4A, Increment 7 (see docs/adr/ADR-007-media-assets.md). A
    Railway Volume in production, a plain local directory otherwise — see
    `agents.storage.local_disk.LocalDiskMediaStorage`.
    """
    return LocalDiskMediaStorage(get_settings().media_storage_dir)


def hash_session_token(token: str) -> str:
    """Return the SHA-256 hex digest of a raw session token.

    Session tokens are already high-entropy random values
    (`secrets.token_urlsafe`), unlike passwords — a fast hash is enough
    here; Argon2's deliberate slowness would only cost CPU, not add real
    protection, for a value nobody is trying to brute-force guess.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def get_current_session(
    session_token: str | None = Cookie(default=None, alias=SESSION_COOKIE_NAME),
    uow: UnitOfWork = Depends(get_unit_of_work),
) -> SessionEntity:
    """Resolve the current request's `Session` from its cookie, or reject it."""
    if session_token is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No autenticado")
    session = uow.sessions.get_by_token_hash(hash_session_token(session_token))
    if session is None or session.expires_at < datetime.now(UTC):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No autenticado")
    return session


def get_current_user(
    session: SessionEntity = Depends(get_current_session),
    uow: UnitOfWork = Depends(get_unit_of_work),
    request: Request = None,  # type: ignore[assignment]  # None only in direct calls (tests)
) -> User:
    """Resolve the current request's authenticated `User`.

    The dependency every protected route declares — even where the route
    itself never reads the returned `User`, requiring this dependency is
    what rejects unauthenticated requests with a 401 before the route body
    runs at all.
    """
    user = uow.users.get_by_id(session.user_id)
    if user is None or not user.activo:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="No autenticado")
    if user.rol != RolUsuario.ADMIN and request is not None:
        ruta = request.scope["route"].path
        if not editor_puede(request.method, ruta):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN, detail="Tu usuario no tiene acceso a esto"
            )
    return user
