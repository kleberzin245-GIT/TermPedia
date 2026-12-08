"""Testes dos comandos, roteamento e integração com dados."""

from __future__ import annotations

import tempfile
import unittest
from io import StringIO
from pathlib import Path
from typing import Any, Optional
from unittest.mock import patch

from termpedia_core.api import Article, SearchResult, WikiTimeoutError
from termpedia_core.app import App
from termpedia_core.commands import _effective_image_width, dispatch
from termpedia_core.constants import EXIT_ERROR, EXIT_OK, EXIT_USAGE
from termpedia_core.data import DataStore, add_favorite, add_history, article_entry, default_data
from termpedia_core.pixel import PixelError
from termpedia_core.ui import Console
from tests.helpers import FakeAPI


def make_article(
    title: str,
    *,
    extract: str = "Resumo do artigo.",
    description: str = "descrição curta",
    page_type: str = "standard",
    lang: str = "pt",
    thumbnail: Optional[str] = None,
) -> Article:
    return Article(
        title=title,
        description=description,
        extract=extract,
        thumbnail=thumbnail,
        originalimage=None,
        url=f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}",
        page_type=page_type,
        lang=lang,
    )


def make_result(
    title: str,
    description: str = "resultado",
    lang: str = "pt",
    snippet: str = "",
) -> SearchResult:
    return SearchResult(
        title=title,
        description=description,
        url=f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}",
        lang=lang,
        snippet=snippet,
    )


class CommandTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = DataStore(Path(self.temp.name) / "data.json")
        self.output = StringIO()
        self.stdin = StringIO()
        self.ui = Console(
            stream=self.output,
            stdin=self.stdin,
            color=False,
            interactive=False,
            env={"TERM": "xterm"},
            width=100,
            height=24,
        )
        self.data = default_data()
        self.api = FakeAPI()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def app(
        self,
        *,
        interactive: bool = False,
        browser: Any = None,
        api: Optional[FakeAPI] = None,
    ) -> App:
        self.ui.interactive = interactive
        return App(
            data=self.data,
            store=self.store,
            ui=self.ui,
            api=api or self.api,
            interactive=interactive,
            browser=browser,
            dither=False,
        )

    def text(self) -> str:
        return self.output.getvalue()


class ArticleResolutionTests(CommandTestCase):
    def test_direct_article_and_history(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        app = self.app()
        code = dispatch(app, ["Gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Gato", self.text())
        self.assertIn("Fonte: Wikipédia", self.text())
        self.assertIn("Sem imagem disponível.", self.text())
        self.assertEqual(app.data["historico"][0]["titulo"], "Gato")
        self.assertTrue((Path(self.temp.name) / "data.json").exists())

    def test_multiword_subject(self) -> None:
        self.api.articles["Albert Einstein"] = make_article("Albert Einstein")
        app = self.app()
        code = dispatch(app, ["Albert", "Einstein"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn(("summary", "Albert Einstein"), self.api.calls)

    def test_404_fallback_single_result_shows_notice(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.results = [make_result("Gato")]
        app = self.app()
        code = dispatch(app, ["gatinho"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Mostrando: Gato", self.text())
        self.assertEqual(app.data["historico"][0]["titulo"], "Gato")

    def test_404_fallback_multiple_results_choose(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.articles["Gato doméstico"] = make_article("Gato doméstico")
        self.api.results = [make_result("Gato"), make_result("Gato doméstico")]
        self.stdin.write("2\n")
        self.stdin.seek(0)
        app = self.app(interactive=True)
        code = dispatch(app, ["gatinho"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Não encontrei esse título exato", self.text())
        self.assertEqual(app.data["historico"][0]["titulo"], "Gato doméstico")

    def test_404_no_results(self) -> None:
        self.api.results = []
        app = self.app()
        code = dispatch(app, ["inexistente"])
        self.assertEqual(code, EXIT_ERROR)
        self.assertIn("Nenhum artigo encontrado", self.text())

    def test_disambiguation_lists_options(self) -> None:
        self.api.articles["Python"] = make_article(
            "Python", page_type="disambiguation", extract=""
        )
        self.api.articles["Python (linguagem)"] = make_article("Python (linguagem)")
        self.api.results = [
            make_result("Python"),
            make_result("Python (linguagem)"),
        ]
        self.stdin.write("1\n")
        self.stdin.seek(0)
        app = self.app(interactive=True)
        code = dispatch(app, ["Python"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("DESAMBIGUAÇÃO", self.text())
        self.assertEqual(app.data["historico"][0]["titulo"], "Python (linguagem)")

    def test_network_error_is_friendly(self) -> None:
        self.api.summary_error = WikiTimeoutError("Tempo esgotado.")
        app = self.app()
        code = dispatch(app, ["Gato"])
        self.assertEqual(code, EXIT_ERROR)
        self.assertIn("Tempo esgotado.", self.text())
        self.assertNotIn("Traceback", self.text())

    def test_shortcut_direct(self) -> None:
        self.data["atalhos"]["sp"] = "São Paulo"
        self.api.articles["São Paulo"] = make_article("São Paulo")
        app = self.app()
        code = dispatch(app, ["sp"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Atalho", self.text())
        self.assertEqual(app.data["historico"][0]["titulo"], "São Paulo")

    def test_random(self) -> None:
        self.api.random_article = make_article("Aleatório")
        app = self.app()
        self.assertEqual(dispatch(app, ["aleatorio"]), EXIT_OK)
        self.assertIn("Aleatório", self.text())

    def test_search_noninteractive_lists(self) -> None:
        self.api.results = [make_result("Gato"), make_result("Gato siamês")]
        app = self.app()
        code = dispatch(app, ["buscar", "gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Gato siamês", self.text())
        self.assertIn("Para escolher", self.text())

    def test_search_interactive_chooses(self) -> None:
        self.api.results = [make_result("Gato")]
        self.api.articles["Gato"] = make_article("Gato")
        self.stdin.write("1\n")
        self.stdin.seek(0)
        app = self.app(interactive=True)
        code = dispatch(app, ["pesquisar", "gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(app.data["historico"][0]["titulo"], "Gato")

    def test_search_empty(self) -> None:
        self.api.results = []
        app = self.app()
        self.assertEqual(dispatch(app, ["buscar", "xyz"]), EXIT_ERROR)

    def test_search_merges_autocomplete_and_highlights_snippet(self) -> None:
        self.api.autocomplete_results = [make_result("Gato de Schrödinger")]
        self.api.results = [
            make_result("Gato", snippet="O <b>gato</b> é um felino.")
        ]
        app = self.app()
        code = dispatch(app, ["buscar", "gato"])
        self.assertEqual(code, EXIT_OK)
        rendered = self.text()
        self.assertIn("Gato de Schrödinger", rendered)
        self.assertIn("[gato]", rendered)
        self.assertIn(("autocomplete", "gato"), self.api.calls)

    def test_search_snippet_equal_to_title_is_not_repeated(self) -> None:
        self.api.results = [make_result("Gato", snippet="Gato")]
        app = self.app()
        code = dispatch(app, ["buscar", "gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertNotIn("[Gato]", self.text())

    def test_search_description_equal_to_title_is_not_repeated(self) -> None:
        self.api.results = [
            make_result("Gato", description="Gato", snippet="Um felino doméstico.")
        ]
        app = self.app()
        code = dispatch(app, ["buscar", "gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(self.text().count("Gato"), 1)

    def test_autocomplete_result_is_enriched_by_search(self) -> None:
        self.api.autocomplete_results = [make_result("Gato", description="")]
        self.api.results = [
            make_result(
                "Gato",
                description="felino doméstico",
                snippet="O <b>gato</b> é um mamífero.",
            )
        ]
        app = self.app()
        code = dispatch(app, ["buscar", "gato"])
        self.assertEqual(code, EXIT_OK)
        rendered = self.text()
        self.assertIn("felino doméstico", rendered)
        self.assertIn("[gato]", rendered)

    def test_search_miss_suggests_api_and_history(self) -> None:
        self.api.results = []
        self.api.suggestion_value = "Gato"
        add_history(
            self.data,
            article_entry(
                "Gato doméstico",
                "felino",
                "https://pt.wikipedia.org/wiki/Gato_dom%C3%A9stico",
                "pt",
            ),
        )
        app = self.app()
        code = dispatch(app, ["buscar", "gatoo"])
        self.assertEqual(code, EXIT_OK)
        rendered = self.text()
        self.assertIn("Você quis dizer: Gato", rendered)
        self.assertIn("Gato doméstico", rendered)

    def test_search_merges_local_history_with_web_results(self) -> None:
        add_history(
            self.data,
            article_entry(
                "Gato doméstico",
                "felino",
                "https://pt.wikipedia.org/wiki/Gato_dom%C3%A9stico",
                "pt",
            ),
        )
        self.api.results = [make_result("Gato siamês")]
        app = self.app()
        code = dispatch(app, ["buscar", "gato"])
        self.assertEqual(code, EXIT_OK)
        rendered = self.text()
        self.assertIn("Gato doméstico", rendered)
        self.assertIn("Gato siamês", rendered)

    def test_reading_time_shown_in_article(self) -> None:
        self.api.articles["Gato"] = make_article("Gato", extract="palavra " * 450)
        app = self.app()
        self.assertEqual(dispatch(app, ["Gato"]), EXIT_OK)
        self.assertIn("~3 min de leitura", self.text())

    def test_article_miss_uses_api_suggestion(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.suggestion_value = "Gato"
        app = self.app()
        code = dispatch(app, ["gat"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Você quis dizer: Gato", self.text())
        self.assertEqual(app.data["historico"][0]["titulo"], "Gato")

    def test_language_prefix_switches_client(self) -> None:
        self.api.articles["cat"] = make_article("Cat", lang="en")
        app = self.app()
        code = dispatch(app, ["en:cat"])
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(self.api.lang, "en")
        self.assertEqual(app.data["historico"][0]["idioma"], "en")

    def test_language_prefix_falls_back_through_langlinks(self) -> None:
        self.api.articles["Cat"] = make_article("Cat", lang="en")
        self.api.langlinks_results = [make_result("Cat", lang="en")]
        app = self.app()
        code = dispatch(app, ["en:gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Não existe em inglês", self.text())
        self.assertEqual(app.data["historico"][0]["titulo"], "Cat")
        self.assertIn(("langlinks", "gato"), self.api.calls)

    def test_interactive_article_lists_related(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.related_results = [
            make_result("Felino", "família dos gatos"),
            make_result("Gato doméstico", "animal de estimação"),
        ]
        app = self.app(interactive=True)
        code = dispatch(app, ["Gato"])
        self.assertEqual(code, EXIT_OK)
        rendered = self.text()
        self.assertIn("RELACIONADOS", rendered)
        self.assertIn("Felino", rendered)
        self.assertIn(("related", "Gato"), self.api.calls)

    def test_related_ranked_by_relevance(self) -> None:
        self.api.articles["Gato"] = make_article(
            "Gato",
            extract="Mamífero carnívoro da família dos felídeos.",
        )
        self.api.related_results = [
            make_result("Agricultura", "atividade agrária"),
            make_result("Felino", "família dos felídeos"),
        ]
        app = self.app(interactive=True)
        code = dispatch(app, ["Gato"])
        self.assertEqual(code, EXIT_OK)
        rendered = self.text()
        self.assertLess(rendered.index("Felino"), rendered.index("Agricultura"))

    def test_image_failure_falls_back_to_text(self) -> None:
        self.api.articles["Gato"] = make_article(
            "Gato", thumbnail="https://upload.wikimedia.org/gato.png"
        )
        app = self.app()
        with patch("termpedia_core.pixel.load_pixel_art", side_effect=PixelError("falhou")):
            code = dispatch(app, ["Gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Sem imagem disponível.", self.text())
        self.assertIn("Resumo do artigo.", self.text())


class HistoryFavoritesTests(CommandTestCase):
    def _seed(self) -> None:
        add_history(
            self.data,
            article_entry(
                "Gato",
                "felino",
                "https://pt.wikipedia.org/wiki/Gato",
                "pt",
            ),
        )
        add_history(
            self.data,
            article_entry(
                "Python",
                "linguagem",
                "https://pt.wikipedia.org/wiki/Python",
                "pt",
            ),
        )

    def test_history_lists_and_filters(self) -> None:
        self._seed()
        app = self.app()
        self.assertEqual(dispatch(app, ["historico"]), EXIT_OK)
        self.assertIn("Python", self.text())
        self.output.seek(0)
        self.output.truncate(0)
        self.assertEqual(dispatch(app, ["hist", "gato"]), EXIT_OK)
        self.assertIn("Gato", self.text())
        self.assertNotIn("Python", self.text())

    def test_history_opens_by_number(self) -> None:
        self._seed()
        self.api.articles["Gato"] = make_article("Gato")
        app = self.app()
        code = dispatch(app, ["historico", "2"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn(("summary", "Gato"), self.api.calls)

    def test_history_empty_and_invalid_number(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["historico"]), EXIT_OK)
        self.assertIn("Nenhum artigo", self.text())
        self._seed()
        self.assertEqual(dispatch(app, ["historico", "99"]), EXIT_USAGE)

    def test_favorite_last_and_list(self) -> None:
        self._seed()
        app = self.app()
        self.assertEqual(dispatch(app, ["favoritar"]), EXIT_OK)
        self.assertEqual(app.data["favoritos"][0]["titulo"], "Python")
        self.output.seek(0)
        self.output.truncate(0)
        self.assertEqual(dispatch(app, ["favoritos"]), EXIT_OK)
        self.assertIn("Python", self.text())
        self.assertIn("favoritos", self.text().lower())

    def test_favorite_subject_and_unfavorite_by_number(self) -> None:
        self.api.articles["Brasil"] = make_article("Brasil")
        app = self.app()
        self.assertEqual(dispatch(app, ["favoritar", "Brasil"]), EXIT_OK)
        self.assertEqual(dispatch(app, ["desfavoritar", "1"]), EXIT_OK)
        self.assertEqual(app.data["favoritos"], [])

    def test_unfavorite_by_title_and_missing(self) -> None:
        self._seed()
        app = self.app()
        dispatch(app, ["favoritar"])
        self.assertEqual(dispatch(app, ["desfavoritar", "python"]), EXIT_OK)
        self.assertEqual(dispatch(app, ["desfavoritar", "Python"]), EXIT_ERROR)

    def test_favorites_filter_and_empty(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["favoritos"]), EXIT_OK)
        self.assertIn("Nenhum favorito", self.text())
        self._seed()
        add_favorite(self.data, article_entry("Gato", "", "https://pt.wikipedia.org/wiki/Gato", "pt"))
        self.output.seek(0)
        self.output.truncate(0)
        self.assertEqual(dispatch(app, ["fav", "gato"]), EXIT_OK)
        self.assertIn("Gato", self.text())


class ShortcutConfigClearTests(CommandTestCase):
    def test_stats_shows_counts_and_top(self) -> None:
        app = self.app()
        for _ in range(3):
            add_history(
                self.data,
                article_entry("Gato", "felino", "https://pt.wikipedia.org/wiki/Gato", "pt"),
            )
        add_history(
            self.data,
            article_entry("Brasil", "", "https://pt.wikipedia.org/wiki/Brasil", "pt"),
        )
        cache_dir = app.store.cache_dir
        cache_dir.mkdir(parents=True, exist_ok=True)
        (cache_dir / "x.png").write_bytes(b"12345")
        self.output.seek(0)
        self.output.truncate(0)
        self.assertEqual(dispatch(app, ["stats"]), EXIT_OK)
        rendered = self.text()
        self.assertIn("ESTATÍSTICAS", rendered)
        self.assertIn("Gato", rendered)
        self.assertIn("3x", rendered)
        self.assertIn("cache", rendered)

    def test_backup_copies_data_file(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["backup"]), EXIT_OK)
        backups = list((app.store.data_dir / "backups").glob("*.json"))
        self.assertEqual(len(backups), 1)
        self.assertIn("historico", backups[0].read_text(encoding="utf-8"))

    def test_shortcut_add_list_remove(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["atalhos", "add", "br", "Brasil"]), EXIT_OK)
        self.assertEqual(app.data["atalhos"]["br"], "Brasil")
        self.output.seek(0)
        self.output.truncate(0)
        self.assertEqual(dispatch(app, ["atalhos", "filtro"]), EXIT_OK)
        self.assertEqual(dispatch(app, ["atalhos", "remover", "br"]), EXIT_OK)
        self.assertNotIn("br", app.data["atalhos"])

    def test_shortcut_reserved_and_invalid(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["atalhos", "add", "config", "Brasil"]), EXIT_USAGE)
        self.assertEqual(dispatch(app, ["atalhos", "add", "-x", "Brasil"]), EXIT_USAGE)
        self.assertNotIn("config", app.data["atalhos"])

    def test_shortcut_remove_missing(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["atalhos", "remover", "nada"]), EXIT_ERROR)

    def test_config_values(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["config", "idioma", "en"]), EXIT_OK)
        self.assertEqual(app.data["config"]["idioma"], "en")
        self.assertEqual(dispatch(app, ["config", "tamanho", "48"]), EXIT_OK)
        self.assertEqual(app.data["config"]["tamanho"], 48)
        self.assertEqual(dispatch(app, ["config", "cores", "32"]), EXIT_OK)
        self.assertEqual(dispatch(app, ["config", "imagem", "ascii"]), EXIT_OK)
        self.assertEqual(dispatch(app, ["config", "resumo", "longo"]), EXIT_OK)
        self.assertEqual(dispatch(app, ["config", "render", "braille"]), EXIT_OK)
        self.assertEqual(app.data["config"]["render"], "braille")
        self.assertEqual(dispatch(app, ["config", "dither", "on"]), EXIT_OK)
        self.assertTrue(app.data["config"]["dither"])
        self.assertEqual(dispatch(app, ["config", "tema", "neon"]), EXIT_OK)
        self.assertEqual(app.data["config"]["tema"], "neon")
        self.assertEqual(app.ui.theme, "neon")
        self.assertEqual(dispatch(app, ["config", "animacoes", "off"]), EXIT_OK)
        self.assertFalse(app.data["config"]["animacoes"])

    def test_config_invalid(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["config", "idioma", "PT"]), EXIT_USAGE)
        self.assertEqual(dispatch(app, ["config", "tamanho", "999"]), EXIT_USAGE)
        self.assertEqual(dispatch(app, ["config", "imagem", "vídeo"]), EXIT_USAGE)
        self.assertEqual(dispatch(app, ["config", "render", "vaporwave"]), EXIT_USAGE)
        self.assertEqual(dispatch(app, ["config", "tema", "roxo"]), EXIT_USAGE)
        self.assertEqual(dispatch(app, ["config", "dither", "talvez"]), EXIT_USAGE)

    def test_config_noninteractive_shows_values(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["config"]), EXIT_OK)
        self.assertIn("CONFIGURAÇÕES", self.text())
        self.assertIn("idioma", self.text())

    def test_clear_requires_confirmation_when_pipe(self) -> None:
        self.data["historico"].append(
            article_entry("Gato", "", "https://pt.wikipedia.org/wiki/Gato", "pt")
        )
        app = self.app()
        self.assertEqual(dispatch(app, ["limpar"]), EXIT_USAGE)
        self.assertEqual(len(app.data["historico"]), 1)

    def test_clear_with_sim_preserves_favorites(self) -> None:
        add_history(
            self.data,
            article_entry("Gato", "", "https://pt.wikipedia.org/wiki/Gato", "pt"),
        )
        add_favorite(
            self.data,
            article_entry("Gato", "", "https://pt.wikipedia.org/wiki/Gato", "pt"),
        )
        self.store.cache_dir.mkdir(parents=True)
        (self.store.cache_dir / "x.png").write_bytes(b"x")
        app = self.app()
        self.assertEqual(dispatch(app, ["limpar", "sim"]), EXIT_OK)
        self.assertEqual(app.data["historico"], [])
        self.assertEqual(len(app.data["favoritos"]), 1)
        self.assertEqual(list(self.store.cache_dir.glob("*")), [])

    def test_clear_interactive_confirmation(self) -> None:
        add_history(
            self.data,
            article_entry("Gato", "", "https://pt.wikipedia.org/wiki/Gato", "pt"),
        )
        self.stdin.write("s\n")
        self.stdin.seek(0)
        app = self.app(interactive=True)
        self.assertEqual(dispatch(app, ["limpar"]), EXIT_OK)
        self.assertEqual(app.data["historico"], [])


class ReadingWebTests(CommandTestCase):
    def _seed(self) -> None:
        add_history(
            self.data,
            article_entry(
                "Gato",
                "felino",
                "https://pt.wikipedia.org/wiki/Gato",
                "pt",
            ),
        )

    def test_read_last_article(self) -> None:
        self._seed()
        self.api.full_text_value = "Primeiro parágrafo.\n\nSegundo parágrafo."
        app = self.app()
        code = dispatch(app, ["ler"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("Segundo parágrafo.", self.text())
        self.assertIn("Fonte: Wikipédia", self.text())
        self.assertIn(("full_text", "Gato"), self.api.calls)

    def test_read_without_history(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["ler"]), EXIT_ERROR)

    def test_read_subject(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.full_text_value = "Texto completo."
        app = self.app()
        self.assertEqual(dispatch(app, ["ler", "Gato"]), EXIT_OK)
        self.assertIn("Texto completo.", self.text())

    def test_export_markdown_default(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.full_text_value = "Primeiro parágrafo.\n\nSegundo parágrafo."
        app = self.app()
        code = dispatch(app, ["exportar", "Gato"])
        self.assertEqual(code, EXIT_OK)
        rendered = self.text()
        self.assertTrue(rendered.startswith("# Gato"))
        self.assertIn("Segundo parágrafo.", rendered)
        self.assertIn("https://pt.wikipedia.org/wiki/Gato", rendered)
        self.assertEqual(app.data["historico"][0]["titulo"], "Gato")

    def test_export_section_headings(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.full_text_value = "Intro.\n\n== História ==\nTexto da história."
        app = self.app()
        code = dispatch(app, ["exportar", "Gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("## História", self.text())
        self.assertNotIn("== História ==", self.text())
        self.output.seek(0)
        self.output.truncate(0)
        code = dispatch(app, ["exportar", "html", "Gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("<h2>História</h2>", self.text())

    def test_export_html_escapes_text(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.full_text_value = "<script>alert(1)</script> texto"
        app = self.app()
        code = dispatch(app, ["exportar", "html", "Gato"])
        self.assertEqual(code, EXIT_OK)
        rendered = self.text()
        self.assertIn("<!DOCTYPE html>", rendered)
        self.assertIn("&lt;script&gt;", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertIn('<html lang="pt">', rendered)

    def test_export_last_viewed(self) -> None:
        self._seed()
        self.api.full_text_value = "Texto completo exportado."
        app = self.app()
        code = dispatch(app, ["exportar"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("# Gato", self.text())
        self.assertIn("Texto completo exportado.", self.text())

    def test_export_copy_only_prints_confirmation(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.full_text_value = "Texto para copiar."
        app = self.app()
        captured: dict[str, str] = {}

        def fake_copy(text: str) -> bool:
            captured["text"] = text
            return True

        with patch("termpedia_core.commands._clipboard_copy", fake_copy):
            code = dispatch(app, ["exportar", "Gato", "--copiar"])
        self.assertEqual(code, EXIT_OK)
        self.assertTrue(captured["text"].startswith("# Gato"))
        self.assertNotIn("# Gato", self.text())
        self.assertIn("copiado", self.text())

    def test_export_copy_failure_prints_document(self) -> None:
        self.api.articles["Gato"] = make_article("Gato")
        self.api.full_text_value = "Texto para copiar."
        app = self.app()
        with patch("termpedia_core.commands._clipboard_copy", return_value=False):
            code = dispatch(app, ["exportar", "Gato", "--copiar"])
        self.assertEqual(code, EXIT_OK)
        self.assertIn("# Gato", self.text())
        self.assertIn("ferramenta de área de transferência", self.text())

    def test_web_opens_browser(self) -> None:
        self._seed()
        opened: list[str] = []
        app = self.app(browser=opened.append)
        code = dispatch(app, ["web"])
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(opened, ["https://pt.wikipedia.org/wiki/Gato"])
        self.assertIn("navegador", self.text())

    def test_web_without_history(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["web"]), EXIT_ERROR)

    def test_help_and_version(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["ajuda"]), EXIT_OK)
        self.assertIn("COMANDOS", self.text())
        self.output.seek(0)
        self.output.truncate(0)
        self.assertEqual(dispatch(app, ["versao"]), EXIT_OK)
        self.assertIn("TermPedia 1.1.0", self.text())

    def test_usage_error_for_empty_search(self) -> None:
        app = self.app()
        self.assertEqual(dispatch(app, ["buscar"]), EXIT_USAGE)


class EffectiveWidthTests(CommandTestCase):
    def test_wide_terminal_reserves_room_for_text(self) -> None:
        self.data["config"]["tamanho"] = 96
        app = self.app()
        self.ui._width = 100
        self.assertEqual(_effective_image_width(app), 50)

    def test_narrow_terminal_shrinks_image(self) -> None:
        self.data["config"]["tamanho"] = 40
        app = self.app()
        self.ui._width = 40
        self.assertEqual(_effective_image_width(app), 34)
