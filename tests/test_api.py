"""Testes do cliente da Wikipédia, sempre com HTTP mockado."""

from __future__ import annotations

import json
import socket
import unittest
from typing import Any
from urllib.error import HTTPError, URLError

from termpedia_core.api import (
    Article,
    InvalidResponseError,
    NetworkError,
    NotFoundError,
    OfflineError,
    RateLimitError,
    ServerError,
    WikiTimeoutError,
    WikipediaClient,
)
from tests.helpers import FakeResponse


def json_response(payload: Any, *, url: str = "https://pt.wikipedia.org/teste") -> FakeResponse:
    return FakeResponse(
        json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        url=url,
    )


class Opener:
    def __init__(self, *responses: Any) -> None:
        self.responses = list(responses)
        self.requests: list[Any] = []
        self.timeouts: list[Any] = []

    def __call__(self, request: Any, *, timeout: Any = None) -> Any:
        self.requests.append(request)
        self.timeouts.append(timeout)
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response


class WikipediaClientTests(unittest.TestCase):
    def _client(self, opener: Any, **kwargs: Any) -> WikipediaClient:
        return WikipediaClient(opener=opener, retry_delay=0, **kwargs)

    def test_summary_ok_and_user_agent(self) -> None:
        payload = {
            "title": "Gato",
            "description": "felino doméstico",
            "extract": "O gato é um felino.",
            "type": "standard",
            "thumbnail": {"source": "https://upload.wikimedia.org/gato.jpg"},
            "originalimage": {"source": "https://upload.wikimedia.org/gato-grande.jpg"},
            "content_urls": {
                "desktop": {"page": "https://pt.wikipedia.org/wiki/Gato"}
            },
        }
        opener = Opener(json_response(payload))
        client = self._client(opener)
        article = client.summary("Gato")
        self.assertIsInstance(article, Article)
        self.assertEqual(article.title, "Gato")
        self.assertEqual(article.description, "felino doméstico")
        self.assertEqual(article.extract, "O gato é um felino.")
        self.assertEqual(article.thumbnail, "https://upload.wikimedia.org/gato.jpg")
        self.assertEqual(article.originalimage, "https://upload.wikimedia.org/gato-grande.jpg")
        self.assertEqual(article.url, "https://pt.wikipedia.org/wiki/Gato")
        self.assertEqual(article.lang, "pt")
        request = opener.requests[0]
        self.assertIn("TermPedia/1.0", request.get_header("User-agent"))
        self.assertEqual(opener.timeouts[0], 10)

    def test_summary_encodes_title(self) -> None:
        payload = {"title": "Albert Einstein", "extract": "Físico."}
        opener = Opener(json_response(payload))
        client = self._client(opener)
        client.summary("Albert Einstein")
        self.assertIn("Albert%20Einstein", opener.requests[0].full_url)

    def test_summary_404_raises_not_found(self) -> None:
        error = HTTPError(
            "https://pt.wikipedia.org/api", 404, "Not Found", hdrs={}, fp=None
        )
        client = self._client(Opener(error))
        with self.assertRaises(NotFoundError):
            client.summary("Inexistente")

    def test_disambiguation_type_is_preserved(self) -> None:
        payload = {"title": "Python", "extract": "", "type": "disambiguation"}
        client = self._client(Opener(json_response(payload)))
        self.assertEqual(client.summary("Python").page_type, "disambiguation")

    def test_thumbnail_requires_safe_https_host(self) -> None:
        payload = {
            "title": "X",
            "extract": "Y",
            "thumbnail": {"source": "http://evil.example/x.png"},
            "originalimage": {"source": "https://upload.wikimedia.org/ok.png"},
        }
        client = self._client(Opener(json_response(payload)))
        article = client.summary("X")
        self.assertIsNone(article.thumbnail)
        self.assertEqual(article.originalimage, "https://upload.wikimedia.org/ok.png")

    def test_search_parses_and_sanitizes(self) -> None:
        payload = {
            "pages": [
                {
                    "title": "Gato",
                    "description": "felino <b>doméstico</b>",
                    "key": "Gato",
                },
                {"title": "Gato", "description": "duplicado", "key": "Gato"},
                {"title": "", "description": "sem título"},
            ]
        }
        opener = Opener(json_response(payload))
        client = self._client(opener)
        results = client.search("gato", limit=5)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0].title, "Gato")
        self.assertEqual(results[0].description, "felino doméstico")
        self.assertTrue(results[0].url.startswith("https://pt.wikipedia.org/wiki/"))

    def test_search_url_encodes_query(self) -> None:
        opener = Opener(json_response({"pages": []}))
        client = self._client(opener)
        self.assertEqual(client.search("café com leite"), [])
        self.assertIn("q=caf%C3%A9+com+leite", opener.requests[0].full_url)

    def test_random_summary(self) -> None:
        payload = {
            "title": "Aleatório",
            "extract": "Texto.",
            "type": "standard",
            "content_urls": {
                "desktop": {"page": "https://pt.wikipedia.org/wiki/Aleat%C3%B3rio"}
            },
        }
        client = self._client(Opener(json_response(payload)))
        article = client.random()
        self.assertEqual(article.title, "Aleatório")
        self.assertIn("random", client._opener.requests[0].full_url)

    def test_full_text(self) -> None:
        payload = {
            "query": {
                "pages": [
                    {"title": "Gato", "extract": "Primeiro parágrafo.\n\nSegundo."}
                ]
            }
        }
        opener = Opener(json_response(payload))
        client = self._client(opener)
        text = client.full_text("Gato")
        self.assertIn("Segundo.", text)
        self.assertIn("action=query", opener.requests[0].full_url)
        self.assertIn("explaintext=1", opener.requests[0].full_url)

    def test_full_text_missing(self) -> None:
        payload = {"query": {"pages": [{"title": "X", "missing": True}]}}
        client = self._client(Opener(json_response(payload)))
        with self.assertRaises(NotFoundError):
            client.full_text("X")

    def test_invalid_json(self) -> None:
        response = FakeResponse(b"{nope", headers={"Content-Type": "application/json"})
        client = self._client(Opener(response))
        with self.assertRaises(InvalidResponseError):
            client.summary("Gato")

    def test_timeout_retries_once_then_succeeds(self) -> None:
        payload = {"title": "Gato", "extract": "ok"}
        opener = Opener(socket.timeout(), json_response(payload))
        client = self._client(opener)
        article = client.summary("Gato")
        self.assertEqual(article.title, "Gato")
        self.assertEqual(len(opener.requests), 2)

    def test_timeout_twice_raises(self) -> None:
        opener = Opener(socket.timeout(), socket.timeout())
        client = self._client(opener)
        with self.assertRaises(WikiTimeoutError):
            client.summary("Gato")
        self.assertEqual(len(opener.requests), 2)

    def test_rate_limit_has_friendly_message(self) -> None:
        error = HTTPError(
            "https://pt.wikipedia.org/api", 429, "Too Many Requests", hdrs={}, fp=None
        )
        client = self._client(Opener(error))
        with self.assertRaises(RateLimitError) as caught:
            client.summary("Gato")
        self.assertIn("Muitas requisições", str(caught.exception))
        self.assertEqual(len(client._opener.requests), 1)

    def test_server_error_retries_and_reports_5xx(self) -> None:
        errors = [
            HTTPError("https://pt.wikipedia.org/api", 503, "Unavailable", hdrs={}, fp=None),
            HTTPError("https://pt.wikipedia.org/api", 503, "Unavailable", hdrs={}, fp=None),
        ]
        opener = Opener(*errors)
        client = self._client(opener)
        with self.assertRaises(ServerError) as caught:
            client.summary("Gato")
        self.assertIn("HTTP 503", str(caught.exception))
        self.assertEqual(len(opener.requests), 2)

    def test_no_internet(self) -> None:
        opener = Opener(URLError("offline"), URLError("offline"))
        client = self._client(opener)
        with self.assertRaises(NetworkError) as caught:
            client.summary("Gato")
        self.assertIn("Sem conexão", str(caught.exception))

    def test_offline_makes_no_request(self) -> None:
        opener = Opener()
        client = self._client(opener, offline=True)
        with self.assertRaises(OfflineError):
            client.summary("Gato")
        self.assertEqual(opener.requests, [])

    def test_invalid_languages(self) -> None:
        for code in ("PT", "x", "portugues", "pt_BR"):
            with self.assertRaises(ValueError, msg=code):
                WikipediaClient(lang=code, opener=Opener())

    def test_invalid_payload_shape(self) -> None:
        client = self._client(Opener(json_response(["não", "é", "objeto"])))
        with self.assertRaises(InvalidResponseError):
            client.summary("Gato")


if __name__ == "__main__":
    unittest.main()
