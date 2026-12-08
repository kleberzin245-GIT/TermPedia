"""Testes do menu interativo e das ações pós-artigo."""

from __future__ import annotations

import tempfile
import unittest
from io import StringIO
from unittest.mock import patch
from pathlib import Path
from typing import Any, Optional

from termpedia_core.app import App
from termpedia_core.data import DataStore, add_favorite, add_history, article_entry, default_data
from termpedia_core.menu import run_menu
from termpedia_core.ui import Console
from tests.helpers import FakeAPI, FakeTTY
from tests.test_commands import make_article, make_result


class MenuTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = DataStore(Path(self.temp.name) / "data.json")
        self.output = FakeTTY()
        self.stdin = StringIO()
        self.ui = Console(
            stream=self.output,
            stdin=self.stdin,
            color=False,
            interactive=True,
            env={"TERM": "xterm"},
            width=100,
            height=24,
        )
        self.data = default_data()
        self.api = FakeAPI()
        self.browser_calls: list[str] = []

    def tearDown(self) -> None:
        self.temp.cleanup()

    def app(self) -> App:
        return App(
            data=self.data,
            store=self.store,
            ui=self.ui,
            api=self.api,
            interactive=True,
            browser=lambda url: self.browser_calls.append(url) or True,
        )

    def feed(self, *lines: str) -> None:
        self.stdin.write("\n".join(lines) + "\n")
        self.stdin.seek(0)

    def text(self) -> str:
        return self.output.getvalue()

    def seed(self, title: str = "Gato") -> None:
        add_history(
            self.data,
            article_entry(
                title,
                "descrição",
                f"https://pt.wikipedia.org/wiki/{title.replace(' ', '_')}",
                "pt",
            ),
        )

    def test_banner_recent_status_and_quit(self) -> None:
        self.seed("Gato")
        add_favorite(
            self.data,
            article_entry("Gato", "", "https://pt.wikipedia.org/wiki/Gato", "pt"),
        )
        self.feed("0")
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        rendered = self.text()
        self.assertIn("TERMPEDIA", rendered)
        self.assertIn("RECENTES", rendered)
        self.assertIn("idioma", rendered)
        self.assertIn("histórico", rendered)
        self.assertIn("favoritos", rendered)
        self.assertIn("atalhos", rendered)
        self.assertIn("Até logo.", rendered)

    def test_first_run_hints(self) -> None:
        self.feed("q")
        self.assertEqual(run_menu(self.app()), 0)
        self.assertIn("PRIMEIROS PASSOS", self.text())
        self.assertIn("Atalhos prontos", self.text())

    def test_tela_redraws(self) -> None:
        self.feed("tela", "0")
        run_menu(self.app())
        self.assertIn("\x1b[2J", self.text())

    def test_article_then_favorite_action(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.feed("Gato", "f", "", "0")
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertEqual(self.data["favoritos"][0]["titulo"], "Gato")
        self.assertIn("[f] favoritar", self.text())

    def test_article_then_read_action(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.full_text_value = "Conteúdo completo do artigo."
        self.feed("Gato", "l", "", "0")
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertIn("Conteúdo completo do artigo.", self.text())
        self.assertIn(("full_text", "Gato"), self.api.calls)

    def test_article_then_web_action(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.feed("Gato", "w", "", "0")
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertEqual(self.browser_calls, ["https://pt.wikipedia.org/wiki/Gato"])

    def test_article_then_export_copy_action(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.feed("Gato", "e", "", "0")
        with patch("termpedia_core.commands._clipboard_copy", return_value=True):
            code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertIn("[e] exportar", self.text())
        self.assertIn("copiado para a área de transferência", self.text())

    def test_related_article_opens_by_number(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.articles["Felino"] = make_article("Felino")
        self.api.related_results = [make_result("Felino")]
        self.feed("Gato", "1", "", "0")
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertIn("RELACIONADOS", self.text())
        self.assertIn("Digite o número", self.text())
        self.assertEqual(self.data["historico"][0]["titulo"], "Felino")
        self.assertIn(("summary", "Felino"), self.api.calls)

    def test_enter_returns_to_menu(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.feed("Gato", "", "0")
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertIn("Gato", self.text())

    def test_menu_command_history(self) -> None:
        self.seed("Gato")
        self.feed("historico", "0")
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertIn("HISTÓRICO", self.text())
        self.assertIn("Gato", self.text())

    def test_eof_exits_gracefully(self) -> None:
        self.stdin.seek(0)
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertIn("Até logo.", self.text())

    def test_invalid_quote_is_friendly(self) -> None:
        self.feed('buscar "gato', "0")
        code = run_menu(self.app())
        self.assertEqual(code, 0)
        self.assertIn("Não consegui entender a linha", self.text())


if __name__ == "__main__":
    unittest.main()
