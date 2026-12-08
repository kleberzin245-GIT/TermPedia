"""Testes da CLI, parser, códigos de saída e entry points."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from io import StringIO
from pathlib import Path

from termpedia_core.cli import ParseError, parse_args, run
from termpedia_core.constants import EXIT_ERROR, EXIT_OK, EXIT_USAGE
from termpedia_core.data import DataStore
from tests.helpers import FakeAPI


ROOT = Path(__file__).resolve().parents[1]


class ParserTests(unittest.TestCase):
    def test_basic_subject(self) -> None:
        parsed = parse_args(["Albert", "Einstein"])
        self.assertEqual(parsed.tokens, ["Albert", "Einstein"])
        self.assertFalse(parsed.literal)

    def test_global_options(self) -> None:
        parsed = parse_args(
            ["--lang", "en", "--tamanho=48", "--cores", "32", "--dither", "gato"]
        )
        self.assertEqual(parsed.lang, "en")
        self.assertEqual(parsed.width, 48)
        self.assertEqual(parsed.colors, 32)
        self.assertTrue(parsed.dither)
        self.assertEqual(parsed.tokens, ["gato"])

    def test_theme_render_and_animation_options(self) -> None:
        parsed = parse_args(
            ["--tema", "neon", "--render=braille", "--sem-animacoes", "gato"]
        )
        self.assertEqual(parsed.theme, "neon")
        self.assertEqual(parsed.render_mode, "braille")
        self.assertTrue(parsed.no_animations)
        self.assertEqual(parsed.tokens, ["gato"])

    def test_image_overrides_last_wins(self) -> None:
        parsed = parse_args(["--ascii", "--sem-imagem", "gato"])
        self.assertEqual(parsed.image_mode, "desligada")

    def test_literal_after_double_dash(self) -> None:
        parsed = parse_args(["--no-color", "--", "--help", "config"])
        self.assertTrue(parsed.no_color)
        self.assertTrue(parsed.literal)
        self.assertEqual(parsed.tokens, ["--help", "config"])

    def test_invalid_values(self) -> None:
        for argv in (
            ["--lang", "PT"],
            ["--tamanho", "10"],
            ["--cores", "200"],
            ["--lang"],
            ["--tema", "roxo"],
            ["--render", "vaporwave"],
        ):
            with self.assertRaises(ParseError, msg=argv):
                parse_args(argv)


class CliRunTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.store = DataStore(Path(self.temp.name) / "data.json")
        self.api = FakeAPI()
        self.output = StringIO()

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _run(self, argv: list[str], **kwargs: object) -> int:
        return run(
            argv,
            stream=self.output,
            stdin=StringIO(),
            interactive=False,
            color=False,
            store=self.store,
            client=self.api,
            **kwargs,
        )

    def test_version(self) -> None:
        self.assertEqual(self._run(["--version"]), EXIT_OK)
        self.assertIn("TermPedia 1.1.0", self.output.getvalue())

    def test_help(self) -> None:
        self.assertEqual(self._run(["--help"]), EXIT_OK)
        self.assertIn("COMANDOS", self.output.getvalue())
        self.assertNotIn("\x1b", self.output.getvalue())

    def test_invalid_language_exit_code(self) -> None:
        self.assertEqual(self._run(["--lang", "PT", "gato"]), EXIT_USAGE)
        self.assertIn("Idioma inválido", self.output.getvalue())

    def test_double_dash_is_literal(self) -> None:
        from termpedia_core.commands import dispatch
        from tests.test_commands import make_article

        self.api.articles["config"] = make_article("config")
        # Primeiro prova que "config" normalmente é comando.
        self.assertEqual(self._run(["config"]), EXIT_OK)
        self.assertIn("CONFIGURAÇÕES", self.output.getvalue())
        self.output.seek(0)
        self.output.truncate(0)
        # Depois, com --, o mesmo texto vira assunto.
        self.assertEqual(self._run(["--", "config"]), EXIT_OK)
        self.assertIn(("summary", "config"), self.api.calls)

    def test_global_language_override(self) -> None:
        from tests.test_commands import make_article

        self.api.articles["Gato"] = make_article("Gato", lang="en")
        code = self._run(["--lang", "en", "--sem-imagem", "Gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertEqual(self.api.lang, "en")
        self.assertEqual(self.api.calls[0], ("summary", "Gato"))

    def test_noninteractive_no_args_shows_help(self) -> None:
        self.assertEqual(self._run([]), EXIT_OK)
        self.assertIn("COMO USAR", self.output.getvalue())

    def test_offline_without_network(self) -> None:
        # Cliente real, mas em modo offline; não deve abrir sockets.
        from termpedia_core.api import WikipediaClient

        api = WikipediaClient(offline=True)
        code = run(
            ["gato"],
            stream=self.output,
            stdin=StringIO(),
            interactive=False,
            color=False,
            store=self.store,
            client=api,
        )
        self.assertEqual(code, EXIT_ERROR)
        self.assertIn("offline", self.output.getvalue().lower())
        self.assertNotIn("Traceback", self.output.getvalue())

    def test_image_mode_disabled(self) -> None:
        from tests.test_commands import make_article

        self.api.articles["Gato"] = make_article("Gato")
        code = self._run(["--sem-imagem", "Gato"])
        self.assertEqual(code, EXIT_OK)
        self.assertNotIn("Sem imagem disponível", self.output.getvalue())


class EntryPointSubprocessTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.env = os.environ.copy()
        self.env.update(
            {
                "TERM": "dumb",
                "NO_COLOR": "1",
                "TERMPEDIA_DATA_DIR": self.temp.name,
                "PYTHONPATH": str(ROOT),
            }
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def _run(self, args: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, *args],
            cwd=ROOT,
            env=self.env,
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=20,
        )

    def test_script_entry_version(self) -> None:
        result = self._run(["termpedia.py", "--version"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "TermPedia 1.1.0")

    def test_module_entry_version(self) -> None:
        result = self._run(["-m", "termpedia_core", "--version"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), "TermPedia 1.1.0")

    def test_help_has_no_ansi_in_pipe(self) -> None:
        result = self._run(["termpedia.py", "--help"])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("COMANDOS", result.stdout)
        self.assertNotIn("\x1b", result.stdout)

    def test_invalid_option_exit_code(self) -> None:
        result = self._run(["termpedia.py", "--lang", "PT"])
        self.assertEqual(result.returncode, 2)
        self.assertNotIn("Traceback", result.stderr)
        self.assertIn("Idioma inválido", result.stdout)

    def test_offline_is_friendly(self) -> None:
        self.env["TERMPEDIA_OFFLINE"] = "1"
        result = self._run(["termpedia.py", "gato"])
        self.assertEqual(result.returncode, 1)
        self.assertIn("offline", result.stdout.lower())
        self.assertNotIn("Traceback", result.stderr)

    def test_shortcut_creates_local_data(self) -> None:
        result = self._run(["termpedia.py", "atalhos", "add", "br", "Brasil"])
        self.assertEqual(
            result.returncode, 0, (result.stdout or "") + (result.stderr or "")
        )
        data_file = Path(self.temp.name) / "data.json"
        self.assertTrue(data_file.exists())
        self.assertIn("br", data_file.read_text(encoding="utf-8"))

    def test_menu_quits_without_network(self) -> None:
        env = self.env.copy()
        env["TERMPEDIA_OFFLINE"] = "1"
        result = subprocess.run(
            [sys.executable, "termpedia.py"],
            cwd=ROOT,
            env=env,
            input="0\n",
            text=True,
            encoding="utf-8",
            errors="replace",
            capture_output=True,
            timeout=20,
        )
        # Sem TTY, o programa mostra ajuda em vez do menu.
        self.assertEqual(result.returncode, 0)
        self.assertIn("COMO USAR", result.stdout)


if __name__ == "__main__":
    unittest.main()
