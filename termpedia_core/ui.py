"""Camada visual: cores, banner, layout, listas e paginação."""

from __future__ import annotations

import os
import shutil
import sys
import textwrap
import unicodedata
from typing import Iterable, Mapping, Optional, Sequence, TextIO

from .constants import APP_NAME, DESCRIPTION, TAGLINE, VERSION
from .data import strip_ansi

_CODES = {
    "bold": "1",
    "dim": "2",
    "red": "31",
    "green": "32",
    "yellow": "33",
    "blue": "34",
    "magenta": "35",
    "cyan": "36",
    "white": "37",
    "bright_cyan": "96",
}
_RESET = "\x1b[0m"

_ART = [
    "████████╗███████╗██████╗ ███╗   ███╗██████╗ ███████╗██████╗ ██╗ █████╗",
    "╚══██╔══╝██╔════╝██╔══██╗████╗ ████║██╔══██╗██╔════╝██╔══██╗██║██╔══██╗",
    "   ██║   █████╗  ██████╔╝██╔████╔██║██████╔╝█████╗  ██║  ██║██║███████║",
    "   ██║   ██╔══╝  ██╔══██╗██║╚██╔╝██║██╔═══╝ ██╔══╝  ██║  ██║██║██╔══██║",
    "   ██║   ███████╗██║  ██║██║ ╚═╝ ██║██║     ███████╗██████╔╝██║██║  ██║",
    "   ╚═╝   ╚══════╝╚═╝  ╚═╝╚═╝     ╚═╝╚═╝     ╚══════╝╚═════╝ ╚═╝╚═╝  ╚═╝",
]
_ART_WIDTH = max(len(line) for line in _ART)
_UNICODE_SAMPLE = "╭─│✔★❯█▀"


def _stream_supports_unicode(stream: TextIO) -> bool:
    encoding = getattr(stream, "encoding", None)
    if not encoding:
        return True
    try:
        _UNICODE_SAMPLE.encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def _is_tty(stream: object) -> bool:
    try:
        return bool(stream.isatty())  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False


def display_width(text: str) -> int:
    """Largura visível, ignorando ANSI e contando caracteres largos."""
    plain = strip_ansi(text)
    width = 0
    for char in plain:
        if unicodedata.combining(char):
            continue
        width += 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
    return width


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    """Corta texto pela largura visível, preservando ANSI já removido."""
    plain = strip_ansi(text)
    if limit <= 0:
        return ""
    if display_width(plain) <= limit:
        return plain
    if display_width(suffix) > limit:
        suffix = ""
    target = limit - display_width(suffix)
    result: list[str] = []
    used = 0
    for char in plain:
        char_width = 0 if unicodedata.combining(char) else (
            2 if unicodedata.east_asian_width(char) in ("F", "W") else 1
        )
        if used + char_width > target:
            break
        result.append(char)
        used += char_width
    return "".join(result).rstrip() + suffix


def wrap_text(text: str, width: int) -> list[str]:
    """Quebra texto em linhas, preservando parágrafos."""
    if width <= 0:
        return []
    lines: list[str] = []
    for paragraph in text.split("\n"):
        if not paragraph.strip():
            if lines and lines[-1] != "":
                lines.append("")
            continue
        wrapped = textwrap.wrap(
            paragraph.strip(),
            width=width,
            break_long_words=True,
            break_on_hyphens=False,
            replace_whitespace=True,
        )
        lines.extend(wrapped or [""])
    while lines and lines[-1] == "":
        lines.pop()
    return lines


class Console:
    """Saída de terminal com degradação segura e componentes reutilizáveis."""

    def __init__(
        self,
        stream: Optional[TextIO] = None,
        stdin: Optional[TextIO] = None,
        *,
        color: Optional[bool] = None,
        interactive: Optional[bool] = None,
        env: Optional[Mapping[str, str]] = None,
        width: Optional[int] = None,
        height: Optional[int] = None,
    ) -> None:
        self.stream = stream or sys.stdout
        self.stdin = stdin or sys.stdin
        self.env = os.environ if env is None else env
        term = self.env.get("TERM", "").strip().casefold()
        self.unicode = term != "dumb" and _stream_supports_unicode(self.stream)
        if interactive is None:
            interactive = _is_tty(self.stdin) and _is_tty(self.stream)
        self.interactive = bool(interactive)
        self._width = width
        self._height = height

        disabled = "NO_COLOR" in self.env or term == "dumb"
        if disabled:
            enabled = False
        elif color is False:
            enabled = False
        elif color is True:
            enabled = True
        else:
            enabled = _is_tty(self.stream)
        self.color = enabled
        if not enabled:
            self.color_mode = "none"
        else:
            colorterm = self.env.get("COLORTERM", "").casefold()
            self.color_mode = (
                "truecolor"
                if "truecolor" in colorterm or "24bit" in colorterm
                else "256"
            )
            self._prepare_windows()

    @property
    def width(self) -> int:
        if self._width is not None:
            return max(20, self._width)
        try:
            columns = shutil.get_terminal_size((80, 24)).columns
        except OSError:
            columns = 80
        return max(20, columns)

    @property
    def height(self) -> int:
        if self._height is not None:
            return max(8, self._height)
        try:
            lines = shutil.get_terminal_size((80, 24)).lines
        except OSError:
            lines = 24
        return max(8, lines)

    def _prepare_windows(self) -> None:
        if os.name != "nt":
            return
        try:
            import colorama  # type: ignore[import-not-found]

            fix = getattr(colorama, "just_fix_windows_console", None)
            if callable(fix):
                fix()
            else:
                colorama.init()
        except ImportError:
            pass

    def symbol(self, unicode_char: str, ascii_char: str) -> str:
        """Escolhe o símbolo adequado ao terminal."""
        return unicode_char if self.unicode else ascii_char

    def style(self, text: str, *names: str) -> str:
        """Aplica estilos ANSI quando as cores estão ativas."""
        if not self.color or not text:
            return text
        codes = ";".join(_CODES[name] for name in names if name in _CODES)
        return f"\033[{codes}m{text}{_RESET}" if codes else text

    def write(self, text: str = "", end: str = "\n") -> None:
        print(text, end=end, file=self.stream)

    def blank(self) -> None:
        self.write()

    def clear(self) -> None:
        if not self.interactive:
            return
        if self.env.get("TERM", "").strip().casefold() == "dumb":
            return
        self.write("\033[2J\033[H", end="")

    def rule(self, width: Optional[int] = None, indent: int = 2) -> None:
        size = max(10, (self.width if width is None else width) - indent)
        char = self.symbol("─", "-")
        self.write(" " * indent + self.style(char * size, "dim"))

    def banner(self) -> None:
        """Banner completo ou compacto conforme espaço e Unicode."""
        self.blank()
        if self.unicode and self.width >= _ART_WIDTH + 2:
            for line in _ART:
                self.write("  " + self.style(line, "cyan"))
            label = f"v{VERSION}"
            tagline = f"{TAGLINE}"
            padding = 2 + max(0, (_ART_WIDTH - display_width(tagline)) // 2)
            self.write(" " * padding + self.style(tagline, "dim"))
            self.write(
                "  "
                + self.style(APP_NAME.upper(), "bold", "white")
                + self.style(f"  ·  {label}", "dim")
            )
        else:
            marker = self.symbol("❯", ">")
            dot = self.symbol("·", "-")
            self.write(
                "  "
                + self.style(marker, "cyan", "bold")
                + "  "
                + self.style(APP_NAME, "bold", "white")
                + self.style(f"  {dot}  v{VERSION}", "dim")
            )
            for line in wrap_text(TAGLINE, max(20, self.width - 6)):
                self.write("     " + self.style(line, "dim"))
        self.rule(min(self.width, 62))

    def compact_header(self) -> None:
        marker = self.symbol("❯", ">")
        dot = self.symbol("·", "-")
        self.write(
            "  "
            + self.style(marker, "cyan", "bold")
            + "  "
            + self.style(APP_NAME, "bold")
            + self.style(f"  {dot}  v{VERSION}", "dim")
        )

    def section(self, title: str, meta: Optional[str] = None) -> None:
        self.blank()
        plain_title = title.upper()
        available = max(10, self.width - 4)
        prefix = self.style(plain_title, "bold", "cyan")
        if meta and display_width(plain_title) + display_width(meta) + 2 <= available:
            gap = available - display_width(plain_title) - display_width(meta)
            self.write("  " + prefix + " " * gap + self.style(meta, "dim"))
        else:
            self.write("  " + prefix)
            if meta:
                self.write("  " + self.style(meta, "dim"))
        self.rule()

    def success(self, message: str) -> None:
        mark = self.symbol("✔", "+")
        self.write(f"  {self.style(mark, 'green', 'bold')} {message}")

    def warning(self, message: str) -> None:
        mark = self.symbol("⚠", "!")
        self.write(f"  {self.style(mark, 'yellow', 'bold')} {message}")

    def error(self, message: str) -> None:
        mark = self.symbol("✖", "x")
        self.write(f"  {self.style(mark, 'red', 'bold')} {message}")

    def info(self, message: str) -> None:
        mark = self.symbol("•", "-")
        self.write(f"  {self.style(mark, 'cyan')} {message}")

    def hint(self, message: str) -> None:
        self.write("    " + self.style(message, "dim"))

    def status_bar(self, items: Sequence[tuple[str, str]]) -> None:
        dot = f" {self.symbol('·', '-')} "
        parts = []
        for label, value in items:
            parts.append(self.style(label, "dim") + " " + self.style(value, "bold"))
        self.write("  " + dot.join(parts))

    def shortcuts_bar(self, items: Sequence[tuple[str, str]]) -> None:
        dot = f"  {self.symbol('·', '-')}  "
        parts = [
            self.style(key, "cyan", "bold") + " " + self.style(label, "dim")
            for key, label in items
        ]
        self.write("  " + dot.join(parts))

    def list_item(
        self,
        number: Optional[str],
        title: str,
        meta: str = "",
        *,
        bullet: bool = False,
        accent: bool = False,
    ) -> None:
        """Item numerado ou com marcador, com metadados alinhados."""
        title = truncate(title, max(8, self.width - 8))
        if bullet:
            prefix = f"  {self.symbol('•', '-')}  "
        elif number is not None:
            prefix = f"  {number:>3}  "
        else:
            prefix = "  "
        title_style = "white" if accent else None
        shown = self.style(title, title_style) if title_style else title
        if not meta:
            self.write(prefix + shown)
            return
        used = display_width(prefix) + display_width(title)
        available = self.width - used - 2
        meta = truncate(meta, max(8, available))
        gap = max(2, self.width - used - display_width(meta) - 2)
        if available < 8:
            self.write(prefix + shown)
            self.write("       " + self.style(meta, "dim"))
        else:
            self.write(prefix + shown + " " * gap + self.style(meta, "dim"))

    def ask(self, prompt: str = "  > ") -> str:
        """Lê uma linha do stdin injetado, sem usar input() global."""
        self.write(prompt, end="")
        try:
            self.stream.flush()
        except (AttributeError, OSError):
            pass
        line = self.stdin.readline()
        if line == "":
            raise EOFError
        return line.rstrip("\r\n")

    def _heading(self, title: str, description: str = "") -> None:
        self.blank()
        marker = self.symbol("▌", "|")
        self.write(
            "  "
            + self.style(marker, "cyan", "bold")
            + " "
            + self.style(truncate(title, max(10, self.width - 4)), "bold", "white")
        )
        if description:
            self.write("    " + self.style(truncate(description, self.width - 6), "dim"))

    def _source(self, link: str, lang: Optional[str] = None) -> None:
        self.blank()
        source = "Fonte: Wikipédia"
        if lang and lang != "pt":
            source += f" ({lang})"
        dot = self.symbol("·", "-")
        full = f"{source} {dot} {link}"
        width = max(20, self.width - 2)
        for line in wrap_text(full, width):
            self.write("  " + self.style(line, "dim"))

    def article(
        self,
        title: str,
        summary: str,
        *,
        description: str = "",
        image_lines: Optional[Sequence[str]] = None,
        image_width: int = 0,
        link: str = "",
        lang: Optional[str] = None,
        warning: Optional[str] = None,
    ) -> None:
        """Mostra título, imagem e resumo, lado a lado quando couber."""
        image_lines = list(image_lines or [])
        self._heading(title, description)
        if warning:
            self.warning(warning)
        self.blank()

        text_width = max(20, self.width - 4)
        side_by_side = (
            self.width >= 100 and bool(image_lines) and image_width >= 12
        )
        if side_by_side:
            text_width = max(24, self.width - image_width - 8)
        summary_lines = wrap_text(summary, text_width)
        if not summary_lines:
            summary_lines = ["Sem resumo disponível."]

        if side_by_side:
            gap = "    "
            rows = max(len(image_lines), len(summary_lines))
            for index in range(rows):
                left = image_lines[index] if index < len(image_lines) else ""
                pad = " " * max(0, image_width - display_width(left))
                right = summary_lines[index] if index < len(summary_lines) else ""
                if left:
                    self.write("  " + left + pad + gap + right)
                elif right:
                    self.write("  " + " " * (image_width + len(gap)) + right)
        else:
            if image_lines:
                for line in image_lines:
                    self.write("  " + line)
                self.blank()
            for line in summary_lines:
                self.write("  " + line)

        if link:
            self._source(link, lang)
        else:
            self.blank()
            self.write("  " + self.style("Fonte: Wikipédia", "dim"))
        self.blank()

    def paginate(
        self,
        title: str,
        text: str,
        *,
        link: str = "",
        lang: Optional[str] = None,
    ) -> bool:
        """Exibe texto paginado; em pipe, imprime tudo sem prompts."""
        self._heading(title)
        self.blank()
        width = max(20, min(self.width - 4, 110))
        lines = wrap_text(text, width)
        if not lines:
            lines = ["Este artigo não tem texto completo disponível."]
        page_size = max(8, self.height - 8)
        pages = [lines[index : index + page_size] for index in range(0, len(lines), page_size)]
        total = len(pages)

        if not self.interactive:
            for line in lines:
                self.write("  " + line)
            if link:
                self._source(link, lang)
            self.blank()
            return True

        for number, page in enumerate(pages, start=1):
            for line in page:
                self.write("  " + line)
            if number == total:
                break
            self.blank()
            dot = self.symbol("·", "-")
            prompt = (
                f"  página {number}/{total}  {dot}  "
                f"[Enter] próxima  {dot}  [q] sair: "
            )
            answer = self.ask(prompt).strip().casefold()
            if answer in {"q", "sair"}:
                self.blank()
                self.info("Leitura interrompida.")
                return False
            self.blank()
        if link:
            self._source(link, lang)
        self.blank()
        return True
