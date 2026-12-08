"""Cliente da API da Wikipédia: resumo, busca, aleatório e texto completo."""

from __future__ import annotations

import json
import os
import socket
import time
from contextlib import closing
from dataclasses import dataclass
from typing import Any, Callable, Optional
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

from .constants import (
    DEFAULT_LANG,
    HTTP_TIMEOUT,
    MAX_TITLE_LENGTH,
    OFFLINE_ENV,
    USER_AGENT,
)
from .data import (
    is_allowed_image_url,
    is_wikipedia_article_url,
    sanitize_text,
    sanitize_title,
    html_to_text,
    ValidationError,
)
from .settings import validate_language


class WikipediaError(Exception):
    """Erro amigável ao conversar com a Wikipédia."""

    def __init__(self, message: str, *, hint: Optional[str] = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint


class OfflineError(WikipediaError):
    """O modo offline impede requisições."""


class NotFoundError(WikipediaError):
    """O título ou texto não foi encontrado."""


class NetworkError(WikipediaError):
    """Falha de conexão."""


class WikiTimeoutError(WikipediaError):
    """A requisição excedeu o tempo limite."""


class RateLimitError(WikipediaError):
    """A Wikipédia limitou a taxa de requisições."""


class ServerError(WikipediaError):
    """Erro 5xx da Wikipédia."""


class InvalidResponseError(WikipediaError):
    """Resposta que não é um JSON válido ou esperado."""


class InvalidTitleError(WikipediaError):
    """Título inválido antes de qualquer requisição."""


@dataclass
class Article:
    """Dados essenciais de um artigo da Wikipédia."""

    title: str
    description: str
    extract: str
    thumbnail: Optional[str]
    originalimage: Optional[str]
    url: str
    page_type: str
    lang: str

    @property
    def image_url(self) -> Optional[str]:
        return self.thumbnail or self.originalimage


@dataclass
class SearchResult:
    """Resultado da busca da Wikipédia."""

    title: str
    description: str
    url: str
    lang: str


def _offline_from_env(environ: Optional[Any] = None) -> bool:
    env = os.environ if environ is None else environ
    return OFFLINE_ENV in env


def _article_url(lang: str, title: str) -> str:
    slug = quote(title.replace(" ", "_"), safe="")
    return f"https://{lang}.wikipedia.org/wiki/{slug}"


class WikipediaClient:
    """Cliente HTTP enxuto, com duas tentativas em falhas de rede."""

    def __init__(
        self,
        lang: str = DEFAULT_LANG,
        *,
        timeout: int = HTTP_TIMEOUT,
        offline: Optional[bool] = None,
        user_agent: str = USER_AGENT,
        opener: Optional[Callable[..., Any]] = None,
        retry_delay: float = 0.35,
    ) -> None:
        self.lang = validate_language(lang)
        self.timeout = timeout
        self.offline = _offline_from_env() if offline is None else bool(offline)
        self.user_agent = user_agent
        self._opener = opener or urlopen
        self.retry_delay = retry_delay

    def _base(self) -> str:
        return f"https://{self.lang}.wikipedia.org"

    def _get_json(self, url: str) -> Any:
        if self.offline:
            raise OfflineError(
                "Você está no modo offline. Histórico, favoritos e cache continuam "
                "disponíveis.",
                hint="Desative TERMPEDIA_OFFLINE para buscar novos artigos.",
            )
        last_network_error: Optional[Exception] = None
        for attempt in range(2):
            request = Request(
                url,
                headers={
                    "User-Agent": self.user_agent,
                    "Accept": "application/json",
                },
            )
            try:
                with closing(self._opener(request, timeout=self.timeout)) as response:
                    raw = response.read()
            except HTTPError as exc:
                status = int(getattr(exc, "code", 0) or 0)
                try:
                    exc.close()
                except OSError:
                    pass
                if status == 404:
                    raise NotFoundError("Artigo não encontrado na Wikipédia.") from exc
                if status == 429:
                    raise RateLimitError(
                        "Muitas requisições à Wikipédia. Aguarde alguns instantes "
                        "e tente novamente."
                    ) from exc
                if 500 <= status < 600:
                    if attempt == 0:
                        self._pause()
                        continue
                    raise ServerError(
                        f"A Wikipédia está indisponível no momento (HTTP {status}). "
                        "Tente novamente em instantes."
                    ) from exc
                raise WikipediaError(
                    f"A Wikipédia respondeu com erro HTTP {status}."
                ) from exc
            except (socket.timeout, TimeoutError) as exc:
                last_network_error = exc
                if attempt == 0:
                    self._pause()
                    continue
                raise WikiTimeoutError(
                    "A Wikipédia demorou demais para responder. Verifique sua "
                    "conexão e tente novamente."
                ) from exc
            except URLError as exc:
                reason = getattr(exc, "reason", exc)
                if isinstance(reason, (socket.timeout, TimeoutError)):
                    last_network_error = exc
                    if attempt == 0:
                        self._pause()
                        continue
                    raise WikiTimeoutError(
                        "A Wikipédia demorou demais para responder. Verifique sua "
                        "conexão e tente novamente."
                    ) from exc
                last_network_error = exc
                if attempt == 0:
                    self._pause()
                    continue
                raise NetworkError(
                    "Sem conexão com a internet. Verifique sua rede e tente novamente."
                ) from exc
            except (OSError, ValueError) as exc:
                last_network_error = exc
                if attempt == 0:
                    self._pause()
                    continue
                raise NetworkError(
                    "Não consegui falar com a Wikipédia. Verifique sua conexão."
                ) from exc

            try:
                return json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
                raise InvalidResponseError(
                    "A Wikipédia retornou uma resposta inesperada. Tente novamente."
                ) from exc

        raise NetworkError(
            "Não consegui falar com a Wikipédia. Verifique sua conexão."
        ) from last_network_error

    def _pause(self) -> None:
        if self.retry_delay > 0:
            time.sleep(self.retry_delay)

    def _validate_title(self, title: Any) -> str:
        try:
            return sanitize_title(title)
        except ValidationError as exc:
            raise InvalidTitleError(str(exc)) from exc

    def summary(self, title: str) -> Article:
        """Obtém o resumo de um título exato."""
        safe_title = self._validate_title(title)
        url = f"{self._base()}/api/rest_v1/page/summary/{quote(safe_title, safe='')}"
        payload = self._get_json(url)
        if not isinstance(payload, dict):
            raise InvalidResponseError(
                "A Wikipédia retornou uma resposta inesperada. Tente novamente."
            )
        output_title = sanitize_text(payload.get("title") or safe_title, single_line=True)
        if not output_title:
            output_title = safe_title
        description = sanitize_text(
            payload.get("description") or "", single_line=True, limit=500
        )
        extract = sanitize_text(payload.get("extract") or "")
        page_type = sanitize_text(
            payload.get("type") or "standard", single_line=True
        ) or "standard"
        thumbnail = self._image_url(payload.get("thumbnail"))
        original = self._image_url(payload.get("originalimage"))
        url = self._desktop_url(payload, output_title)
        return Article(
            title=output_title[:MAX_TITLE_LENGTH],
            description=description,
            extract=extract,
            thumbnail=thumbnail,
            originalimage=original,
            url=url,
            page_type=page_type,
            lang=self.lang,
        )

    def _image_url(self, block: Any) -> Optional[str]:
        if not isinstance(block, dict):
            return None
        source = block.get("source")
        if isinstance(source, str) and is_allowed_image_url(source):
            return source
        return None

    def _desktop_url(self, payload: dict[str, Any], title: str) -> str:
        content_urls = payload.get("content_urls")
        if isinstance(content_urls, dict):
            desktop = content_urls.get("desktop")
            if isinstance(desktop, dict):
                candidate = desktop.get("page")
                if isinstance(candidate, str) and is_wikipedia_article_url(candidate):
                    return candidate
        return _article_url(self.lang, title)

    def search(self, query: str, limit: int = 5) -> list[SearchResult]:
        """Busca páginas e devolve resultados sanitizados."""
        safe_query = sanitize_text(query, single_line=True).strip()
        if not safe_query:
            raise InvalidTitleError("Digite um termo para buscar.")
        if len(safe_query) > MAX_TITLE_LENGTH:
            raise InvalidTitleError(
                f"O termo é longo demais (máximo de {MAX_TITLE_LENGTH} caracteres)."
            )
        try:
            safe_limit = max(1, min(int(limit), 10))
        except (TypeError, ValueError):
            safe_limit = 5
        params = urlencode({"q": safe_query, "limit": safe_limit})
        url = f"{self._base()}/w/rest.php/v1/search/page?{params}"
        payload = self._get_json(url)
        if not isinstance(payload, dict):
            raise InvalidResponseError(
                "A Wikipédia retornou uma resposta inesperada. Tente novamente."
            )
        pages = payload.get("pages")
        if not isinstance(pages, list):
            raise InvalidResponseError(
                "A busca da Wikipédia retornou um formato inesperado."
            )
        results: list[SearchResult] = []
        seen: set[str] = set()
        for page in pages:
            if not isinstance(page, dict):
                continue
            title = sanitize_text(page.get("title"), single_line=True)
            if not title or len(title) > MAX_TITLE_LENGTH:
                continue
            key = fold_title(title)
            if key in seen:
                continue
            seen.add(key)
            description = html_to_text(
                page.get("description") or page.get("excerpt") or ""
            )
            page_key = sanitize_text(page.get("key"), single_line=True)
            if page_key:
                result_url = f"{self._base()}/wiki/{quote(page_key, safe='')}"
            else:
                result_url = _article_url(self.lang, title)
            results.append(
                SearchResult(
                    title=title,
                    description=description,
                    url=result_url,
                    lang=self.lang,
                )
            )
        return results[:safe_limit]

    def random(self) -> Article:
        """Obtém um artigo aleatório."""
        url = f"{self._base()}/api/rest_v1/page/random/summary"
        payload = self._get_json(url)
        if not isinstance(payload, dict):
            raise InvalidResponseError(
                "A Wikipédia retornou uma resposta inesperada. Tente novamente."
            )
        title = sanitize_text(payload.get("title"), single_line=True)
        if not title:
            raise InvalidResponseError(
                "A Wikipédia retornou um artigo aleatório sem título."
            )
        description = sanitize_text(
            payload.get("description") or "", single_line=True, limit=500
        )
        return Article(
            title=title[:MAX_TITLE_LENGTH],
            description=description,
            extract=sanitize_text(payload.get("extract") or ""),
            thumbnail=self._image_url(payload.get("thumbnail")),
            originalimage=self._image_url(payload.get("originalimage")),
            url=self._desktop_url(payload, title),
            page_type=sanitize_text(
                payload.get("type") or "standard", single_line=True
            ) or "standard",
            lang=self.lang,
        )

    def full_text(self, title: str) -> str:
        """Obtém o texto completo e plano de um artigo."""
        safe_title = self._validate_title(title)
        params = urlencode(
            {
                "action": "query",
                "prop": "extracts",
                "explaintext": "1",
                "format": "json",
                "formatversion": "2",
                "redirects": "1",
                "titles": safe_title,
            }
        )
        url = f"{self._base()}/w/api.php?{params}"
        payload = self._get_json(url)
        if not isinstance(payload, dict):
            raise InvalidResponseError(
                "A Wikipédia retornou uma resposta inesperada. Tente novamente."
            )
        query = payload.get("query")
        pages = query.get("pages") if isinstance(query, dict) else None
        if not isinstance(pages, list) or not pages:
            raise NotFoundError("Não encontrei o texto completo desse artigo.")
        page = pages[0]
        if not isinstance(page, dict) or page.get("missing"):
            raise NotFoundError("Não encontrei o texto completo desse artigo.")
        extract = sanitize_text(page.get("extract") or "")
        if not extract.strip():
            raise NotFoundError("Este artigo ainda não tem texto completo disponível.")
        return extract


def fold_title(title: str) -> str:
    """Chave simples para deduplicar resultados de busca."""
    return sanitize_text(title, single_line=True).casefold()
