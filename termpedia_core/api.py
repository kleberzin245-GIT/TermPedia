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
    LANGUAGES,
    MAX_TITLE_LENGTH,
    OFFLINE_ENV,
    USER_AGENT,
)
from .data import (
    API_CACHE_TTL,
    is_allowed_image_url,
    is_wikipedia_article_url,
    read_api_cache,
    sanitize_text,
    sanitize_title,
    html_to_text,
    write_api_cache,
    ValidationError,
)
from .settings import language_name, validate_language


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
    snippet: str = ""


def _offline_from_env(environ: Optional[Any] = None) -> bool:
    env = os.environ if environ is None else environ
    return OFFLINE_ENV in env


def _article_url(lang: str, title: str) -> str:
    slug = quote(title.replace(" ", "_"), safe="")
    return f"https://{lang}.wikipedia.org/wiki/{slug}"


def split_language_prefix(text: str) -> tuple[Optional[str], str]:
    """Separa ``en:cat`` em (``en``, ``cat``) quando o prefixo é conhecido.

    Títulos com dois-pontos que não começam com um código de idioma conhecido
    continuam intactos, evitando falsos positivos.
    """
    cleaned = text.strip()
    if ":" not in cleaned:
        return None, cleaned
    prefix, _, rest = cleaned.partition(":")
    code = prefix.strip().casefold()
    remainder = rest.strip()
    if code in LANGUAGES and remainder:
        return code, remainder
    return None, cleaned


def _search_result(
    lang: str, title: str, description: str = "", snippet: str = ""
) -> SearchResult:
    """Monta um resultado com URL segura e textos já sanitizados."""
    return SearchResult(
        title=title,
        description=description,
        url=_article_url(lang, title),
        lang=lang,
        snippet=snippet,
    )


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
        cache_dir: Optional[Any] = None,
    ) -> None:
        self.lang = validate_language(lang)
        self.timeout = timeout
        self.offline = _offline_from_env() if offline is None else bool(offline)
        self.user_agent = user_agent
        self._opener = opener or urlopen
        self.retry_delay = retry_delay
        self.cache_dir = cache_dir

    def _base(self) -> str:
        return f"https://{self.lang}.wikipedia.org"

    def _get_json(self, url: str, *, cache: bool = True) -> Any:
        # Respostas frescas evitam rede; respostas vencidas servem de reserva
        # quando a Wikipédia está fora do ar ou o modo offline está ativo.
        cached_payload: Any = None
        if cache and self.cache_dir is not None:
            cached = read_api_cache(self.cache_dir, url, ttl=API_CACHE_TTL)
            if cached is not None:
                cached_payload, fresh = cached
                if fresh:
                    return cached_payload
        if self.offline:
            if cached_payload is not None:
                return cached_payload
            raise OfflineError(
                "Você está no modo offline. Histórico, favoritos e cache continuam "
                "disponíveis.",
                hint="Desative TERMPEDIA_OFFLINE para buscar novos artigos.",
            )

        network_attempts = 0
        rate_attempts = 0
        last_network_error: Optional[Exception] = None
        while True:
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
                    rate_attempts += 1
                    if rate_attempts < 3:
                        self._pause(rate_attempts - 1, self._retry_after(exc))
                        continue
                    if cached_payload is not None:
                        return cached_payload
                    raise RateLimitError(
                        "Muitas requisições à Wikipédia. Aguarde alguns instantes "
                        "e tente novamente."
                    ) from exc
                if 500 <= status < 600:
                    network_attempts += 1
                    if network_attempts < 2:
                        self._pause(network_attempts - 1)
                        continue
                    if cached_payload is not None:
                        return cached_payload
                    raise ServerError(
                        f"A Wikipédia está indisponível no momento (HTTP {status}). "
                        "Tente novamente em instantes."
                    ) from exc
                raise WikipediaError(
                    f"A Wikipédia respondeu com erro HTTP {status}."
                ) from exc
            except (socket.timeout, TimeoutError) as exc:
                last_network_error = exc
                network_attempts += 1
                if network_attempts < 2:
                    self._pause(network_attempts - 1)
                    continue
                if cached_payload is not None:
                    return cached_payload
                raise WikiTimeoutError(
                    "A Wikipédia demorou demais para responder. Verifique sua "
                    "conexão e tente novamente."
                ) from exc
            except URLError as exc:
                reason = getattr(exc, "reason", exc)
                if isinstance(reason, (socket.timeout, TimeoutError)):
                    last_network_error = exc
                    network_attempts += 1
                    if network_attempts < 2:
                        self._pause(network_attempts - 1)
                        continue
                    if cached_payload is not None:
                        return cached_payload
                    raise WikiTimeoutError(
                        "A Wikipédia demorou demais para responder. Verifique sua "
                        "conexão e tente novamente."
                    ) from exc
                last_network_error = exc
                network_attempts += 1
                if network_attempts < 2:
                    self._pause(network_attempts - 1)
                    continue
                if cached_payload is not None:
                    return cached_payload
                raise NetworkError(
                    "Sem conexão com a internet. Verifique sua rede e tente novamente."
                ) from exc
            except (OSError, ValueError) as exc:
                last_network_error = exc
                network_attempts += 1
                if network_attempts < 2:
                    self._pause(network_attempts - 1)
                    continue
                if cached_payload is not None:
                    return cached_payload
                raise NetworkError(
                    "Não consegui falar com a Wikipédia. Verifique sua conexão."
                ) from exc

            try:
                payload = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError, RecursionError) as exc:
                raise InvalidResponseError(
                    "A Wikipédia retornou uma resposta inesperada. Tente novamente."
                ) from exc
            if cache and self.cache_dir is not None:
                write_api_cache(self.cache_dir, url, payload)
            return payload

    @staticmethod
    def _retry_after(exc: HTTPError) -> Optional[float]:
        headers = getattr(exc, "headers", None)
        if headers is None or not hasattr(headers, "get"):
            return None
        raw = headers.get("Retry-After")
        if raw is None:
            return None
        try:
            return max(0.0, float(str(raw).strip()))
        except (TypeError, ValueError):
            return None

    def _pause(self, attempt: int = 0, retry_after: Optional[float] = None) -> None:
        """Espera com recuo exponencial, respeitando Retry-After limitado."""
        delay = self.retry_delay * (2 ** max(0, int(attempt)))
        if retry_after is not None:
            delay = max(delay, retry_after)
        delay = min(delay, 10.0)
        if delay > 0:
            time.sleep(delay)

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

    def _parse_search_payload(
        self, payload: Any, limit: int
    ) -> list[SearchResult]:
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
            description = html_to_text(page.get("description") or "")
            snippet = html_to_text(page.get("excerpt") or "")
            if not description:
                description = snippet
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
                    snippet=snippet,
                )
            )
        return results[:limit]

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
        return self._parse_search_payload(self._get_json(url), safe_limit)

    def autocomplete(self, query: str, limit: int = 6) -> list[SearchResult]:
        """Sugere títulos enquanto o usuário digita (endpoint leve)."""
        safe_query = sanitize_text(query, single_line=True).strip()
        if len(safe_query) < 2:
            return []
        try:
            safe_limit = max(1, min(int(limit), 10))
        except (TypeError, ValueError):
            safe_limit = 6
        params = urlencode({"q": safe_query, "limit": safe_limit})
        url = f"{self._base()}/w/rest.php/v1/search/title?{params}"
        return self._parse_search_payload(self._get_json(url), safe_limit)

    def suggestion(self, query: str) -> Optional[str]:
        """Consulta o "você quis dizer?" da Wikipédia (opensearch)."""
        safe_query = sanitize_text(query, single_line=True).strip()
        if not safe_query:
            return None
        params = urlencode(
            {
                "action": "opensearch",
                "search": safe_query,
                "limit": 1,
                "namespace": 0,
                "format": "json",
                "redirects": "resolve",
            }
        )
        url = f"{self._base()}/w/api.php?{params}"
        payload = self._get_json(url)
        if (
            not isinstance(payload, list)
            or len(payload) < 2
            or not isinstance(payload[1], list)
            or not payload[1]
        ):
            return None
        title = sanitize_text(payload[1][0], single_line=True)
        if not title or title == safe_query:
            return None
        return title[:MAX_TITLE_LENGTH]

    def langlinks(self, title: str, limit: int = 20) -> list[SearchResult]:
        """Lista versões do artigo em outros idiomas."""
        safe_title = self._validate_title(title)
        try:
            safe_limit = max(1, min(int(limit), 50))
        except (TypeError, ValueError):
            safe_limit = 20
        params = urlencode(
            {
                "action": "query",
                "prop": "langlinks",
                "titles": safe_title,
                "lllimit": safe_limit,
                "format": "json",
                "formatversion": "2",
                "redirects": "1",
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
        if not isinstance(pages, list):
            return []
        links: list[SearchResult] = []
        seen: set[tuple[str, str]] = set()
        for page in pages:
            if not isinstance(page, dict):
                continue
            raw_links = page.get("langlinks")
            if not isinstance(raw_links, list):
                continue
            for item in raw_links:
                if not isinstance(item, dict):
                    continue
                code = sanitize_text(item.get("lang"), single_line=True).casefold()
                try:
                    code = validate_language(code)
                except ValueError:
                    continue
                link_title = sanitize_text(item.get("title"), single_line=True)
                if not link_title or len(link_title) > MAX_TITLE_LENGTH:
                    continue
                key = (code, fold_title(link_title))
                if key in seen:
                    continue
                seen.add(key)
                links.append(
                    _search_result(
                        code, link_title, description=language_name(code)
                    )
                )
        return links[:safe_limit]

    def related(self, title: str, limit: int = 5) -> list[SearchResult]:
        """Sugere artigos ligados ao atual para continuar a leitura."""
        safe_title = self._validate_title(title)
        try:
            safe_limit = max(1, min(int(limit), 8))
        except (TypeError, ValueError):
            safe_limit = 5
        params = urlencode(
            {
                "action": "query",
                "generator": "links",
                "titles": safe_title,
                "gpllimit": max(20, safe_limit * 4),
                "gpnamespace": "0",
                "prop": "description",
                "format": "json",
                "formatversion": "2",
                "redirects": "1",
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
        if isinstance(pages, dict):
            pages = list(pages.values())
        if not isinstance(pages, list):
            return []
        current = fold_title(safe_title)
        results: list[SearchResult] = []
        seen: set[str] = {current}
        for page in pages:
            if not isinstance(page, dict) or page.get("missing"):
                continue
            linked = sanitize_text(page.get("title"), single_line=True)
            if not linked or len(linked) > MAX_TITLE_LENGTH:
                continue
            key = fold_title(linked)
            if key in seen:
                continue
            seen.add(key)
            description = sanitize_text(
                page.get("description") or "", single_line=True, limit=300
            )
            results.append(_search_result(self.lang, linked, description))
            if len(results) >= safe_limit:
                break
        return results

    def random(self) -> Article:
        """Obtém um artigo aleatório."""
        url = f"{self._base()}/api/rest_v1/page/random/summary"
        payload = self._get_json(url, cache=False)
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
