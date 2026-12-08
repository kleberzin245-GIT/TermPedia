"""Testes da camada visual e da detecção de cor."""

from __future__ import annotations

import os
import unittest
from io import StringIO
from unittest.mock import patch

from termpedia_core.interactive import Navigator
from termpedia_core.ui import (
    Console,
    display_width,
    strip_ansi,
    truncate,
    wrap_text,
)
from tests.helpers import FakeTTY


class UiHelpersTests(unittest.TestCase):
    def test_display_width_ignores_ansi(self) -> None:
        self.assertEqual(display_width("\x1b[31mGato\x1b[0m"), 4)
        self.assertEqual(display_width("猫"), 2)

    def test_truncate(self) -> None:
        self.assertEqual(truncate("abcdef", 10), "abcdef")
        self.assertEqual(truncate("abcdef", 4), "abc…")
        self.assertEqual(truncate("abcdef", 0), "")

    def test_wrap_preserves_paragraphs(self) -> None:
        lines = wrap_text("uma frase longa aqui\n\noutra frase", 12)
        self.assertIn("", lines)
        self.assertTrue(all(len(line) <= 12 for line in lines))


class ConsoleColorTests(unittest.TestCase):
    def _console(self, env: dict[str, str], **kwargs: object) -> Console:
        return Console(
            stream=FakeTTY(),
            stdin=FakeTTY(),
            env=env,
            width=100,
            **kwargs,
        )

    def test_truecolor(self) -> None:
        console = self._console({"TERM": "xterm-256color", "COLORTERM": "truecolor"})
        self.assertTrue(console.color)
        self.assertEqual(console.color_mode, "truecolor")

    def test_256_color(self) -> None:
        console = self._console({"TERM": "xterm-256color"})
        self.assertEqual(console.color_mode, "256")

    def test_16_color(self) -> None:
        console = self._console({"TERM": "xterm"})
        self.assertEqual(console.color_mode, "16")

    def test_no_color_environment(self) -> None:
        console = self._console({"TERM": "xterm", "NO_COLOR": ""})
        self.assertFalse(console.color)
        self.assertEqual(console.color_mode, "none")

    def test_dumb_terminal(self) -> None:
        console = self._console({"TERM": "dumb", "COLORTERM": "truecolor"})
        self.assertFalse(console.color)
        self.assertFalse(console.unicode)
        self.assertEqual(console.symbol("✔", "+"), "+")

    def test_combined_styles_use_semicolons(self) -> None:
        console = self._console({"TERM": "xterm"}, theme="escuro")
        styled = console.style("x", "cyan", "bold")
        self.assertEqual(styled, "\x1b[1;96mx\x1b[0m")

    def test_pipe_has_no_color(self) -> None:
        console = Console(
            stream=StringIO(),
            stdin=StringIO(),
            env={"TERM": "xterm", "COLORTERM": "truecolor"},
            width=80,
        )
        self.assertFalse(console.color)
        self.assertEqual(console.color_mode, "none")
        self.assertFalse(console.unicode)
        self.assertEqual(console.symbol("✔", "+"), "+")


class ConsoleLayoutTests(unittest.TestCase):
    def _console(self, width: int = 100, interactive: bool = False) -> tuple[Console, StringIO, StringIO]:
        output = StringIO()
        stdin = StringIO()
        console = Console(
            stream=output,
            stdin=stdin,
            color=False,
            interactive=interactive,
            env={"TERM": "xterm"},
            width=width,
            height=14,
        )
        return console, output, stdin

    def test_side_by_side_at_100_columns(self) -> None:
        console, output, _ = self._console(100)
        console.article(
            "Gato",
            "Texto do resumo sobre o gato.",
            image_lines=["X" * 20, "Y" * 20],
            image_width=20,
            link="https://pt.wikipedia.org/wiki/Gato",
        )
        rendered = output.getvalue()
        lines = rendered.splitlines()
        self.assertTrue(any("X" * 20 in line and "Texto" in line for line in lines))
        self.assertIn("Fonte: Wikipédia", rendered)
        self.assertIn("https://pt.wikipedia.org/wiki/Gato", rendered)

    def test_stacked_under_100_columns(self) -> None:
        console, output, _ = self._console(90)
        console.article(
            "Gato",
            "Resumo.",
            image_lines=["IMG" * 5],
            image_width=15,
            link="https://pt.wikipedia.org/wiki/Gato",
        )
        lines = output.getvalue().splitlines()
        image_line = next(line for line in lines if "IMGIMG" in line)
        self.assertNotIn("Resumo.", image_line)

    def test_article_without_image(self) -> None:
        console, output, _ = self._console(80)
        console.article(
            "Sem imagem",
            "Apenas texto.",
            warning="Sem imagem disponível.",
            link="https://pt.wikipedia.org/wiki/X",
        )
        self.assertIn("Sem imagem disponível.", output.getvalue())

    def test_paginate_noninteractive_prints_everything(self) -> None:
        console, output, _ = self._console(60)
        text = "\n".join(f"linha {index}" for index in range(80))
        completed = console.paginate("Longo", text, link="https://pt.wikipedia.org/wiki/X")
        self.assertTrue(completed)
        self.assertIn("linha 79", output.getvalue())
        self.assertIn("Fonte: Wikipédia", output.getvalue())

    def test_paginate_interactive_q_stops(self) -> None:
        console, output, stdin = self._console(50, interactive=True)
        stdin.write("q\n")
        stdin.seek(0)
        text = "\n".join(f"linha {index}" for index in range(80))
        completed = console.paginate("Longo", text)
        self.assertFalse(completed)
        self.assertIn("Leitura interrompida.", output.getvalue())

    def test_ask_eof(self) -> None:
        console, _, stdin = self._console(80, interactive=True)
        stdin.seek(0)
        with self.assertRaises(EOFError):
            console.ask()

    def test_panel_and_table_keep_alignment_with_wide_chars(self) -> None:
        console, output, _ = self._console(60)
        console.panel("Resumo", ["ação", "coração"], footer="rodapé")
        console.table(
            ["Nome", "Descrição"],
            [["Gato", "felino doméstico"], ["猫", "gato japonês"]],
        )
        rendered = strip_ansi(output.getvalue())
        self.assertIn("RESUMO", rendered)
        self.assertIn("[_][^][X]", rendered)
        self.assertIn("rodapé", rendered)
        table_rows = [
            line
            for line in rendered.splitlines()
            if "Gato" in line or "猫" in line
        ]
        self.assertEqual(len(table_rows), 2)
        self.assertEqual(
            display_width(table_rows[0]), display_width(table_rows[1])
        )
        self.assertIn("Descrição", rendered)

    def test_theme_can_change_at_runtime(self) -> None:
        console, output, _ = self._console(80)
        console.set_theme("neon")
        self.assertEqual(console.theme, "neon")
        console.set_theme("claro")
        self.assertEqual(console.theme, "claro")
        console.set_theme("xp")
        self.assertEqual(console.theme, "xp")
        console.success("pronto")
        self.assertIn(":)", output.getvalue())

    def test_list_item_long_meta_fits_width(self) -> None:
        console, output, _ = self._console(40)
        console.list_item("1", "Gato", meta="descrição muito longa " * 10)
        lines = output.getvalue().splitlines()
        self.assertTrue(lines)
        self.assertTrue(all(display_width(line) <= 40 for line in lines))
        self.assertIn("...", output.getvalue())

    def test_navigator_truncates_long_labels(self) -> None:
        output = FakeTTY()
        nav = Navigator(
            ["x" * 100],
            title="Títulos",
            render=lambda item, number: f"{number}. {item}",
            stdin=FakeTTY(),
            stdout=output,
            unicode=False,
            footer="rodapé com uma descrição bastante longa para truncar",
        )
        with patch(
            "termpedia_core.interactive.shutil.get_terminal_size",
            return_value=os.terminal_size((40, 24)),
        ):
            nav._draw()
        lines = output.getvalue().splitlines()
        self.assertTrue(lines)
        self.assertTrue(all(display_width(line) <= 40 for line in lines))

    def test_spinner_is_silent_when_piped(self) -> None:
        output = StringIO()
        console = Console(
            stream=output,
            stdin=StringIO(),
            color=False,
            interactive=True,
            env={"TERM": "xterm"},
            width=80,
        )
        with console.spinner("Carregando..."):
            pass
        self.assertEqual(output.getvalue(), "")

    def test_paginate_finds_and_navigates_occurrences(self) -> None:
        console, output, stdin = self._console(60, interactive=True)
        lines = [f"linha {index}" for index in range(40)]
        lines[2] = "o gato dorme"
        lines[25] = "outro gato aparece"
        stdin.write("/gato\nn\nN\nq\n")
        stdin.seek(0)
        completed = console.paginate("Gatos", "\n".join(lines))
        self.assertFalse(completed)
        rendered = output.getvalue()
        self.assertIn("2 ocorrência(s)", rendered)
        self.assertIn("ocorrência 2/2", rendered)
        self.assertIn("ocorrência 1/2", rendered)
        self.assertIn("[gato]", rendered)

    def test_paginate_search_without_results_keeps_reading(self) -> None:
        console, output, stdin = self._console(60, interactive=True)
        stdin.write("/inexistente\nq\n")
        stdin.seek(0)
        console.paginate("Texto", "\n".join(f"linha {i}" for i in range(30)))
        self.assertIn("Nenhuma ocorrência", output.getvalue())
