"""Contexto compartilhado entre CLI, menu e comandos."""

from __future__ import annotations

import webbrowser
from dataclasses import dataclass, field
from typing import Any, Callable, Optional, TYPE_CHECKING

from .constants import DEFAULT_LANG
from .data import DataStore, article_entry, last_viewed
from .settings import (
    current_language,
    normalize_image_mode,
    normalize_render_mode,
    sanitize_config,
    summary_chars,
    validate_colors,
    validate_width,
)
from .ui import Console

if TYPE_CHECKING:  # pragma: no cover
    from .api import Article


@dataclass
class App:
    """Estado e serviços usados por todos os comandos."""

    data: dict[str, Any]
    store: DataStore
    ui: Console
    api: Any
    interactive: bool
    browser: Optional[Callable[[str], bool]] = None
    lang_override: Optional[str] = None
    width_override: Optional[int] = None
    colors_override: Optional[int] = None
    image_mode_override: Optional[str] = None
    render_mode_override: Optional[str] = None
    dither: bool = False
    last_article: Optional["Article"] = None
    article_displayed: bool = False
    pillow_warned: bool = False
    in_menu: bool = False
    pending_results: list[Any] = field(default_factory=list)
    related: list[Any] = field(default_factory=list)

    @property
    def config(self) -> dict[str, Any]:
        config = sanitize_config(self.data.get("config"))
        self.data["config"] = config
        return config

    @property
    def lang(self) -> str:
        return self.lang_override or current_language(self.config)

    @property
    def image_width(self) -> int:
        if self.width_override is not None:
            return self.width_override
        try:
            return validate_width(self.config.get("tamanho"))
        except ValueError:
            return 40

    @property
    def image_colors(self) -> int:
        if self.colors_override is not None:
            return self.colors_override
        try:
            return validate_colors(self.config.get("cores"))
        except ValueError:
            return 24

    @property
    def image_mode(self) -> str:
        if self.image_mode_override:
            return self.image_mode_override
        try:
            return normalize_image_mode(self.config.get("imagem"))
        except ValueError:
            return "auto"

    @property
    def render_mode(self) -> str:
        if self.render_mode_override:
            return self.render_mode_override
        try:
            return normalize_render_mode(self.config.get("render"))
        except ValueError:
            return "auto"

    @property
    def summary_limit(self) -> int:
        return summary_chars(str(self.config.get("resumo", "medio")))

    @property
    def language(self) -> str:
        return self.lang or DEFAULT_LANG

    def save(self) -> None:
        """Persiste o estado atual; erros sobem como DataError."""
        self.store.save(self.data)

    def record_view(self, article: "Article", *, now: Any = None) -> None:
        """Adiciona um artigo ao histórico sem gravar em disco."""
        from .data import add_history

        entry = article_entry(
            article.title,
            article.description,
            article.url,
            article.lang or self.lang,
            now=now,
        )
        add_history(self.data, entry, now=now)

    def last_viewed(self) -> Optional[dict[str, Any]]:
        entry = last_viewed(self.data)
        return entry if isinstance(entry, dict) else None

    def article_from_entry(self, entry: dict[str, Any]) -> "Article":
        """Reconstrói o mínimo de um artigo a partir do histórico."""
        from .api import Article

        return Article(
            title=str(entry.get("titulo", "")),
            description=str(entry.get("descricao", "")),
            extract="",
            thumbnail=None,
            originalimage=None,
            url=str(entry.get("url", "")),
            page_type="standard",
            lang=str(entry.get("idioma") or self.lang),
        )

    def open_url(self, url: str) -> bool:
        """Abre uma URL no navegador, com função injetável nos testes."""
        try:
            if self.browser is not None:
                return self.browser(url) is not False
            return bool(webbrowser.open(url, new=2))
        except (OSError, webbrowser.Error):
            return False
