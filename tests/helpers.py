"""Apoio aos testes: respostas HTTP, console e API falsos."""

from __future__ import annotations

import io
from typing import Any, Optional


class FakeResponse:
    """Resposta HTTP mínima, sem abrir sockets."""

    def __init__(
        self,
        body: bytes = b"",
        *,
        headers: Optional[dict[str, str]] = None,
        url: str = "https://pt.wikipedia.org/teste",
        status: int = 200,
    ) -> None:
        self.body = body
        self.headers = headers or {"Content-Type": "application/json"}
        self.url = url
        self.status = status
        self.closed = False
        self._position = 0

    def read(self, size: int = -1) -> bytes:
        if size is None or size < 0:
            chunk = self.body[self._position :]
            self._position = len(self.body)
            return chunk
        chunk = self.body[self._position : self._position + size]
        self._position += len(chunk)
        return chunk

    def geturl(self) -> str:
        return self.url

    def close(self) -> None:
        self.closed = True

    def __enter__(self) -> "FakeResponse":
        return self

    def __exit__(self, *args: Any) -> None:
        self.close()


class FakeTTY(io.StringIO):
    """StringIO que se apresenta como terminal interativo."""

    encoding = "utf-8"

    def isatty(self) -> bool:
        return True


class FakeAPI:
    """Cliente da Wikipédia controlável para os testes de comandos."""

    def __init__(
        self,
        *,
        lang: str = "pt",
        articles: Optional[dict[str, Any]] = None,
        results: Optional[list[Any]] = None,
        random_article: Any = None,
        full_text: str = "",
        search_error: Optional[Exception] = None,
        summary_error: Optional[Exception] = None,
        full_text_error: Optional[Exception] = None,
        suggestion: Optional[str] = None,
        autocomplete: Optional[list[Any]] = None,
        related: Optional[list[Any]] = None,
        langlinks: Optional[list[Any]] = None,
    ) -> None:
        self.lang = lang
        self.articles = dict(articles or {})
        self.results = list(results or [])
        self.random_article = random_article
        self.full_text_value = full_text
        self.search_error = search_error
        self.summary_error = summary_error
        self.full_text_error = full_text_error
        self.suggestion_value = suggestion
        self.autocomplete_results = list(autocomplete or [])
        self.related_results = list(related or [])
        self.langlinks_results = list(langlinks or [])
        self.calls: list[tuple[str, str]] = []

    def summary(self, title: str) -> Any:
        self.calls.append(("summary", title))
        if self.summary_error is not None:
            raise self.summary_error
        if title in self.articles:
            return self.articles[title]
        from termpedia_core.api import NotFoundError

        raise NotFoundError(f"Artigo não encontrado: {title}")

    def search(self, query: str, limit: int = 5) -> list[Any]:
        self.calls.append(("search", query))
        if self.search_error is not None:
            raise self.search_error
        return self.results[:limit]

    def random(self) -> Any:
        self.calls.append(("random", ""))
        return self.random_article

    def full_text(self, title: str) -> str:
        self.calls.append(("full_text", title))
        if self.full_text_error is not None:
            raise self.full_text_error
        return self.full_text_value

    def autocomplete(self, query: str, limit: int = 6) -> list[Any]:
        self.calls.append(("autocomplete", query))
        return self.autocomplete_results[:limit]

    def suggestion(self, query: str) -> Optional[str]:
        self.calls.append(("suggestion", query))
        return self.suggestion_value

    def related(self, title: str, limit: int = 5) -> list[Any]:
        self.calls.append(("related", title))
        return self.related_results[:limit]

    def langlinks(self, title: str, limit: int = 20) -> list[Any]:
        self.calls.append(("langlinks", title))
        return self.langlinks_results[:limit]
