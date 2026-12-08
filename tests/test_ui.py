"""Testes da camada visual e da detecção de cor."""

from __future__ import annotations

import unittest
from io import StringIO

from termpedia_core.ui import Console, display_width, truncate, wrap_text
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
        console = self._console({"TERM": "xterm"})
        styled = console.style("x", "cyan", "bold")
        self.assertEqual(styled, "\x1b[36;1mx\x1b[0m")

    def test_pipe_has_no_color(self) -> None:
        console = Console(
            stream=StringIO(),
            stdin=StringIO(),
            env={"TERM": "xterm", "COLORTERM": "truecolor"},
            width=80,
        )
        self.assertFalse(console.color)
        self.assertEqual(console.color_mode, "none")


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
