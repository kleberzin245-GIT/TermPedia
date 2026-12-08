"""Primitivas visuais compartilhadas: temas, cor, painéis, tabelas e spinner.

Este módulo usa apenas a biblioteca padrão e é compartilhado entre
TermSearch e TermPedia. Nada aqui deve depender de constantes específicas
de um aplicativo.
"""

from __future__ import annotations

import os
import re
import shutil
import sys
import textwrap
import threading
import time
import unicodedata
from dataclasses import dataclass
from typing import Any, Iterable, Mapping, Optional, Sequence, TextIO

_ANSI_RE = re.compile(
    r"\x1b\[[0-?]*[ -/]*[@-~]"
    r"|\x1b\][^\x07]*(?:\x07|\x1b\\)"
    r"|\x1b[@-_]"
)
_RESET = "\x1b[0m"
_SPINNER = "⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏"

# Paletas semânticas. Os tons foram escolhidos para manter contraste tanto
# em fundos escuros quanto claros, com alternativas monocromáticas e neon.
THEMES: dict[str, dict[str, str]] = {
    "escuro": {
        "text": "#E2E8F0",
        "accent": "#22D3EE",
        "accent2": "#818CF8",
        "secondary": "#94A3B8",
        "muted": "#64748B",
        "success": "#4ADE80",
        "error": "#F87171",
        "warning": "#FBBF24",
        "selection": "#1E3A5F",
        "border": "#334155",
        "link": "#60A5FA",
        "highlight": "#FDE68A",
    },
    "claro": {
        "text": "#1F2937",
        "accent": "#0E7490",
        "accent2": "#6D28D9",
        "secondary": "#475569",
        "muted": "#64748B",
        "success": "#15803D",
        "error": "#B91C1C",
        "warning": "#B45309",
        "selection": "#DBEAFE",
        "border": "#94A3B8",
        "link": "#1D4ED8",
        "highlight": "#A16207",
    },
    "mono": {
        "text": "#E5E5E5",
        "accent": "#FFFFFF",
        "accent2": "#D4D4D4",
        "secondary": "#BDBDBD",
        "muted": "#8A8A8A",
        "success": "#E5E5E5",
        "error": "#E5E5E5",
        "warning": "#E5E5E5",
        "selection": "#3F3F3F",
        "border": "#7A7A7A",
        "link": "#E5E5E5",
        "highlight": "#FFFFFF",
    },
    "neon": {
        "text": "#D7FFF9",
        "accent": "#00FFC6",
        "accent2": "#FF4DED",
        "secondary": "#7DD3FC",
        "muted": "#5B7C8F",
        "success": "#39FF88",
        "error": "#FF5C7A",
        "warning": "#FFE066",
        "selection": "#123B4A",
        "border": "#1F6F78",
        "link": "#5EEAD4",
        "highlight": "#FF9EFF",
    },
    "xp": {
        "text": "#EAF6FF",
        "accent": "#4EA3FF",
        "accent2": "#7ED321",
        "secondary": "#9AD7FF",
        "muted": "#7E97B8",
        "success": "#7ED321",
        "error": "#FF6B57",
        "warning": "#FFC94D",
        "selection": "#245EDB",
        "border": "#3B6FE0",
        "link": "#7CC4FF",
        "highlight": "#FFE066",
    },
}

THEME_NAMES = tuple(THEMES)
_THEME_ALIASES = {
    "dark": "escuro",
    "light": "claro",
    "mono": "mono",
    "monocromatico": "mono",
    "monocromático": "mono",
    "neon": "neon",
    "xp": "xp",
    "windows": "xp",
    "winxp": "xp",
    "luna": "xp",
    "frutiger": "xp",
    "aero": "xp",
    "escuro": "escuro",
    "claro": "claro",
}

_ROLE_ALIASES = {
    "red": "error",
    "green": "success",
    "yellow": "warning",
    "blue": "link",
    "magenta": "accent2",
    "cyan": "accent",
    "white": "text",
    "bright_cyan": "highlight",
    "border": "border",
    "selection": "selection",
}

_ATTRS = {
    "bold": "1",
    "dim": "2",
    "italic": "3",
    "underline": "4",
}

_ANSI16 = [
    ((0, 0, 0), 30),
    ((170, 0, 0), 31),
    ((0, 170, 0), 32),
    ((170, 85, 0), 33),
    ((0, 0, 170), 34),
    ((170, 0, 170), 35),
    ((0, 170, 170), 36),
    ((170, 170, 170), 37),
    ((85, 85, 85), 90),
    ((255, 85, 85), 91),
    ((85, 255, 85), 92),
    ((255, 255, 85), 93),
    ((85, 85, 255), 94),
    ((255, 85, 255), 95),
    ((85, 255, 255), 96),
    ((255, 255, 255), 97),
]


def strip_ansi(text: str) -> str:
    """Remove sequências de cor sem alterar o restante do texto."""
    return _ANSI_RE.sub("", text)


def _char_width(char: str) -> int:
    if unicodedata.combining(char):
        return 0
    return 2 if unicodedata.east_asian_width(char) in ("F", "W") else 1


def display_width(text: str) -> int:
    """Largura visível, ignorando ANSI e contando caracteres largos."""
    plain = strip_ansi(text)
    return sum(_char_width(char) for char in plain)


def truncate(text: str, limit: int, suffix: str = "…") -> str:
    """Corta texto pela largura visível; ANSI é removido do resultado."""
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
        width = _char_width(char)
        if used + width > target:
            break
        result.append(char)
        used += width
    return "".join(result).rstrip() + suffix


def pad(text: str, width: int) -> str:
    """Completa com espaços até a largura visível desejada."""
    return text + " " * max(0, width - display_width(text))


class Palette:
    """Converte nomes semânticos em sequências ANSI conforme a capacidade."""

    def __init__(self, theme: str = "xp") -> None:
        self.theme = normalize_theme(theme)
        self.colors = dict(THEMES[self.theme])

    def color(self, role: str) -> str:
        return self.colors.get(role, self.colors["text"])

    def style(self, text: str, *roles: str, mode: str = "none") -> str:
        if not text or mode == "none" or not roles:
            return text
        attributes: list[str] = []
        foreground: Optional[str] = None
        background: Optional[str] = None
        for role in roles:
            if role in _ATTRS:
                attributes.append(_ATTRS[role])
                continue
            if role == "selection":
                foreground = self.color("text")
                background = self.color("selection")
                continue
            if role.startswith("bg:"):
                background = self.color(_ROLE_ALIASES.get(role[3:], role[3:]))
                continue
            foreground = self.color(_ROLE_ALIASES.get(role, role))
        codes = list(attributes)
        if foreground:
            codes.extend(_color_codes(foreground, mode, background=False))
        if background:
            codes.extend(_color_codes(background, mode, background=True))
        if not codes:
            return text
        return f"\x1b[{';'.join(codes)}m{text}{_RESET}"


def normalize_theme(value: Any) -> str:
    if isinstance(value, str):
        key = value.strip().casefold()
        if key in _THEME_ALIASES:
            return _THEME_ALIASES[key]
        if key in THEMES:
            return key
    return "xp"


def _hex_rgb(value: str) -> tuple[int, int, int]:
    text = value.strip().lstrip("#")
    if len(text) == 3:
        text = "".join(char * 2 for char in text)
    try:
        return int(text[0:2], 16), int(text[2:4], 16), int(text[4:6], 16)
    except (ValueError, IndexError):
        return (255, 255, 255)


def _xterm256(rgb: tuple[int, int, int]) -> int:
    best, best_distance = 0, None
    for index, (base, _) in enumerate(_ANSI16):
        distance = sum((component - other) ** 2 for component, other in zip(rgb, base))
        if best_distance is None or distance < best_distance:
            best, best_distance = index, distance
    for red in range(6):
        for green in range(6):
            for blue in range(6):
                base = (0 if red == 0 else 55 + red * 40,
                        0 if green == 0 else 55 + green * 40,
                        0 if blue == 0 else 55 + blue * 40)
                distance = sum(
                    (component - other) ** 2
                    for component, other in zip(rgb, base)
                )
                if distance < best_distance:  # type: ignore[operator]
                    best = 16 + 36 * red + 6 * green + blue
                    best_distance = distance
    for step in range(24):
        level = 8 + step * 10
        base = (level, level, level)
        distance = sum((component - other) ** 2 for component, other in zip(rgb, base))
        if distance < best_distance:  # type: ignore[operator]
            best = 232 + step
            best_distance = distance
    return best


def _color_codes(value: str, mode: str, *, background: bool) -> list[str]:
    rgb = _hex_rgb(value)
    if mode == "truecolor":
        prefix = "48" if background else "38"
        return [f"{prefix};2;{rgb[0]};{rgb[1]};{rgb[2]}"]
    if mode == "256":
        prefix = "48" if background else "38"
        return [f"{prefix};5;{_xterm256(rgb)}"]
    if mode == "16":
        best_code = min(
            _ANSI16,
            key=lambda item: sum(
                (component - other) ** 2
                for component, other in zip(rgb, item[0])
            ),
        )[1]
        if background:
            if 30 <= best_code <= 37:
                return [str(best_code + 10)]
            if 90 <= best_code <= 97:
                return [str(best_code + 10)]
        return [str(best_code)]
    return []


def detect_color_mode(
    stream: TextIO,
    env: Optional[Mapping[str, str]] = None,
    color: Optional[bool] = None,
) -> str:
    """Detecta truecolor, 256, 16 ou nenhuma cor com degradação segura."""
    environment = os.environ if env is None else env
    if color is False:
        return "none"
    term = environment.get("TERM", "").strip().casefold()
    if "NO_COLOR" in environment:
        return "none"
    if term == "dumb" and color is not True:
        return "none"
    if environment.get("CLICOLOR") == "0":
        return "none"
    if color is None and not _is_tty(stream):
        return "none"
    colorterm = environment.get("COLORTERM", "").casefold()
    if "truecolor" in colorterm or "24bit" in colorterm:
        return "truecolor"
    if "256" in term or environment.get("TERM_PROGRAM", "").casefold() in (
        "iterm.app",
        "vscode",
        "wezterm",
    ):
        return "256"
    if "16color" in term:
        return "16"
    # Terminais modernos costumam suportar 256 cores mesmo sem anunciar.
    return "256" if color is True else "16"


def _is_tty(stream: object) -> bool:
    try:
        return bool(stream.isatty())  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False


def supports_unicode(stream: TextIO, env: Optional[Mapping[str, str]] = None) -> bool:
    environment = os.environ if env is None else env
    if environment.get("TERM", "").strip().casefold() == "dumb":
        return False
    if not _is_tty(stream):
        return False
    encoding = getattr(stream, "encoding", None)
    if not encoding:
        return True
    try:
        "╭─│✔★❯█▀⠋".encode(encoding)
    except (UnicodeEncodeError, LookupError):
        return False
    return True


def gradient(start: str, end: str, steps: int) -> list[str]:
    """Interpola duas cores hexadecimais em passos visuais."""
    if steps <= 0:
        return []
    first = _hex_rgb(start)
    last = _hex_rgb(end)
    colors: list[str] = []
    for index in range(steps):
        ratio = index / max(1, steps - 1)
        rgb = tuple(
            round(left + (right - left) * ratio)
            for left, right in zip(first, last)
        )
        colors.append("#%02X%02X%02X" % rgb)
    return colors


def render_panel(
    title: str,
    lines: Sequence[str],
    *,
    width: int,
    mode: str = "none",
    palette: Optional[Palette] = None,
    unicode: bool = True,
    footer: Optional[str] = None,
) -> list[str]:
    """Desenha um painel arredondado com título na borda e largura adaptativa."""
    palette = palette or Palette()
    display_title = title.upper()
    corners = ("╭", "╮", "╰", "╯") if unicode else ("+", "+", "+", "+")
    horizontal, vertical = ("─", "│") if unicode else ("-", "|")
    inner = max(
        12,
        min(
            max(24, width - 2),
            max(
                [display_width(display_title)]
                + [display_width(line) for line in lines]
                + [display_width(footer or "")]
                + [0]
            )
            + 4,
        ),
    )
    if palette.theme == "xp" and display_title:
        needed = display_width(display_title) + 14
        inner = max(inner, min(needed, max(12, width - 2)))
    prefix = f"{corners[0]}{horizontal}"
    xp_buttons = "[_][□][X]" if unicode else "[_][^][X]"
    if display_title and palette.theme == "xp":
        head = f"{corners[0]} {truncate(display_title, max(1, inner - 13))} "
        fill = horizontal * max(
            0, (inner + 1) - display_width(head) - display_width(xp_buttons)
        )
        top = (
            palette.style(head + fill, "text", "bg:accent", "bold", mode=mode)
            + palette.style(xp_buttons[:-3], "text", "bg:accent", "bold", mode=mode)
            + palette.style(xp_buttons[-3:], "text", "bg:error", "bold", mode=mode)
        )
    elif display_title:
        label = f" {truncate(display_title, inner - 6)} "
        top = (
            palette.style(prefix, "border", mode=mode)
            + palette.style(label, "accent", "bold", mode=mode)
            + palette.style(
                f"{horizontal * max(0, inner - display_width(prefix + label))}{corners[1]}",
                "border",
                mode=mode,
            )
        )
    else:
        top = palette.style(prefix + horizontal * (inner - 2) + corners[1], "border", mode=mode)
    result = [top]
    for line in lines:
        content = truncate(line, inner - 4)
        result.append(
            palette.style(vertical, "border", mode=mode)
            + " "
            + pad(content, inner - 2)
            + palette.style(vertical, "border", mode=mode)
        )
    if footer:
        footer_label = f" {truncate(footer, inner - 6)} "
        result.append(
            palette.style(corners[2] + horizontal, "border", mode=mode)
            + palette.style(footer_label, "dim", mode=mode)
            + palette.style(
                horizontal
                * max(0, inner - 2 - display_width(footer_label))
                + corners[3],
                "border",
                mode=mode,
            )
        )
    else:
        result.append(
            palette.style(corners[2] + horizontal * (inner - 2) + corners[3], "border", mode=mode)
        )
    return result


def _smart_widths(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    available: int,
) -> list[int]:
    count = len(headers)
    widths = [display_width(header) for header in headers]
    for row in rows:
        for index in range(min(count, len(row))):
            widths[index] = max(widths[index], display_width(row[index]))
    minimum = [max(3, min(6, display_width(headers[index]))) for index in range(count)]
    total = sum(widths)
    if total > available:
        excess = total - available
        flexible = [index for index in range(count) if widths[index] > minimum[index]]
        while excess > 0 and flexible:
            share = max(1, excess // len(flexible))
            for index in list(flexible):
                reducible = widths[index] - minimum[index]
                cut = min(share, reducible, excess)
                widths[index] -= cut
                excess -= cut
                if excess <= 0:
                    break
                if widths[index] <= minimum[index]:
                    flexible.remove(index)
    return widths


def render_table(
    headers: Sequence[str],
    rows: Sequence[Sequence[str]],
    *,
    width: int,
    mode: str = "none",
    palette: Optional[Palette] = None,
    unicode: bool = True,
    align: Optional[Sequence[str]] = None,
) -> list[str]:
    """Tabela alinhada, com truncamento inteligente e suporte a caracteres largos."""
    palette = palette or Palette()
    if not headers:
        return []
    separator = "  "
    available = max(12, width - 2 - display_width(separator) * (len(headers) - 1))
    widths = _smart_widths(headers, rows, available)
    suffix = "…" if unicode else "..."
    aligns = list(align or ["left"] * len(headers))

    def cell(value: str, index: int) -> str:
        text = truncate(value, widths[index], suffix=suffix)
        missing = max(0, widths[index] - display_width(text))
        if aligns[index] == "right":
            return " " * missing + text
        return text + " " * missing

    header_line = separator.join(
        palette.style(cell(header, index), "accent", "bold", mode=mode)
        for index, header in enumerate(headers)
    )
    rule_char = "─" if unicode else "-"
    result = [header_line, palette.style("  ".join(rule_char * item for item in widths), "border", mode=mode)]
    for row in rows:
        padded = list(row) + [""] * (len(headers) - len(row))
        result.append(
            separator.join(
                cell(str(value), index) for index, value in enumerate(padded[: len(headers)])
            )
        )
    return result


@dataclass
class Spinner:
    """Indicador braille em thread, silencioso fora de um terminal interativo."""

    stream: TextIO
    message: str
    enabled: bool
    unicode: bool = True
    color: Optional[str] = None
    interval: float = 0.09
    _thread: Optional[threading.Thread] = None
    _stop: Optional[threading.Event] = None

    def __enter__(self) -> "Spinner":
        if not self.enabled:
            return self
        self._stop = threading.Event()
        frames = _SPINNER if self.unicode else "|/-\\"
        start = time.monotonic()
        self._thread = threading.Thread(target=self._spin, args=(frames, start), daemon=True)
        self._thread.start()
        return self

    def _spin(self, frames: str, start: float) -> None:
        assert self._stop is not None
        index = 0
        while not self._stop.wait(self.interval):
            elapsed = time.monotonic() - start
            frame = frames[index % len(frames)]
            index += 1
            try:
                self.stream.write(f"\r  {frame} {self.message}  ")
                self.stream.flush()
            except (OSError, ValueError):
                return

    def __exit__(self, *exc: object) -> None:
        if self._stop is not None:
            self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=0.5)
        if self.enabled and self._thread is not None:
            try:
                self.stream.write("\r\033[K")
                self.stream.flush()
            except (OSError, ValueError):
                pass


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


def terminal_width(fallback: int = 80, maximum: Optional[int] = None) -> int:
    try:
        columns = shutil.get_terminal_size((fallback, 24)).columns
    except OSError:
        columns = fallback
    if maximum is not None:
        columns = min(columns, maximum)
    return max(20, columns)


class Console:
    """Camada visual compartilhada, com degradação segura e sem dependências."""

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
        theme: str = "xp",
        animations: Optional[bool] = None,
    ) -> None:
        self.stream = stream or sys.stdout
        self.stdin = stdin or sys.stdin
        self._explicit_stdin = stdin is not None
        self.env = os.environ if env is None else env
        self.unicode = supports_unicode(self.stream, self.env)
        if interactive is None:
            interactive = _is_tty(self.stdin) and _is_tty(self.stream)
        self.interactive = bool(interactive)
        self.color_mode = detect_color_mode(self.stream, self.env, color)
        self.color = self.color_mode != "none"
        self.palette = Palette(theme)
        self.theme = self.palette.theme
        self._width = width
        self._height = height
        term = self.env.get("TERM", "").strip().casefold()
        native = (
            self.interactive
            and _is_tty(self.stream)
            and term != "dumb"
            and "NO_COLOR" not in self.env
            and self.env.get("CLICOLOR") != "0"
        )
        self.animations = native if animations is None else bool(animations) and native
        if self.color:
            self._prepare_windows()

    @property
    def width(self) -> int:
        if self._width is not None:
            return max(20, self._width)
        return terminal_width(80, 100)

    @property
    def height(self) -> int:
        if self._height is not None:
            return max(8, self._height)
        try:
            return max(8, shutil.get_terminal_size((80, 24)).lines)
        except OSError:
            return 24

    @staticmethod
    def _is_tty(stream: object) -> bool:
        return _is_tty(stream)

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

    def set_theme(self, theme: str) -> None:
        self.palette = Palette(theme)
        self.theme = self.palette.theme

    def symbol(self, unicode_char: str, ascii_char: str) -> str:
        return unicode_char if self.unicode else ascii_char

    def style(self, text: str, *names: str) -> str:
        return self.palette.style(text, *names, mode=self.color_mode)

    def paint(self, text: str, color: str, *, bold: bool = False) -> str:
        if self.color_mode == "none" or not text:
            return text
        codes = _color_codes(color, self.color_mode, background=False)
        if bold:
            codes.insert(0, "1")
        return f"\x1b[{';'.join(codes)}m{text}{_RESET}" if codes else text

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

    def _xp_titlebar(self, title: str, width: int) -> str:
        """Barra de título estilo janela do XP, com botões decorativos."""
        buttons = "[_][□][X]" if self.unicode else "[_][^][X]"
        label = truncate(f" {title} ", max(1, width - display_width(buttons)), suffix="")
        fill = " " * max(0, width - display_width(label) - display_width(buttons))
        return (
            self.style(label + fill, "text", "bg:accent", "bold")
            + self.style(buttons[:-3], "text", "bg:accent", "bold")
            + self.style(buttons[-3:], "text", "bg:error", "bold")
        )

    def banner(
        self,
        art: Sequence[str],
        app_name: str,
        tagline: str,
        version: str,
        *,
        subtitle: str = "",
    ) -> None:
        """Banner com degradê vertical e versão compacta em terminais estreitos."""
        self.blank()
        art_width = max((display_width(line) for line in art), default=0)
        if self.palette.theme == "xp":
            bar_width = max(20, min(self.width - 2, max(art_width + 2, 64)))
            self.write(
                "  " + self._xp_titlebar(f"{app_name} — {tagline}", bar_width)
            )
        display_tagline = tagline + " :3" if self.palette.theme == "xp" else tagline
        if self.unicode and art_width and self.width >= art_width + 2:
            colors = gradient(
                self.palette.color("accent"),
                self.palette.color("accent2"),
                len(art),
            )
            for delay, (line, color) in enumerate(zip(art, colors)):
                self.write("  " + self.paint(line, color, bold=True))
                if self.animations and delay < len(art) - 1:
                    time.sleep(0.012)
            if subtitle:
                label = (
                    f"{app_name}   {self.symbol('·', '-')}   {subtitle}   "
                    f"{self.symbol('·', '-')}   v{version}"
                )
                padding = 2 + max(0, (art_width - display_width(label)) // 2)
                self.write(" " * padding + self.style(label, "dim"))
            tagline_padding = 2 + max(0, (art_width - display_width(display_tagline)) // 2)
            self.write(" " * tagline_padding + self.style(display_tagline, "dim"))
        else:
            marker = self.symbol("❯", ">")
            dot = self.symbol("·", "-")
            self.write(
                "  "
                + self.style(marker, "accent", "bold")
                + "  "
                + self.style(app_name, "bold")
                + self.style(f"  {dot}  v{version}", "dim")
            )
            for line in wrap_text(display_tagline, max(20, self.width - 5)):
                self.write("     " + self.style(line, "dim"))
        self.rule(min(self.width, 52))

    def compact_header(self, app_name: str, version: str) -> None:
        marker = self.symbol("❯", ">")
        dot = self.symbol("·", "-")
        self.write(
            "  "
            + self.style(marker, "accent", "bold")
            + "  "
            + self.style(app_name, "bold")
            + self.style(f"  {dot}  v{version}", "dim")
        )

    def panel(
        self,
        title: str,
        lines: Sequence[str],
        *,
        footer: Optional[str] = None,
        width: Optional[int] = None,
    ) -> None:
        rendered = render_panel(
            title,
            lines,
            width=width or self.width - 2,
            mode=self.color_mode,
            palette=self.palette,
            unicode=self.unicode,
            footer=footer,
        )
        for line in rendered:
            self.write("  " + line)

    def table(
        self,
        headers: Sequence[str],
        rows: Sequence[Sequence[str]],
        *,
        align: Optional[Sequence[str]] = None,
        width: Optional[int] = None,
    ) -> None:
        rendered = render_table(
            headers,
            rows,
            width=width or self.width - 2,
            mode=self.color_mode,
            palette=self.palette,
            unicode=self.unicode,
            align=align,
        )
        for line in rendered:
            self.write("  " + line)

    def spinner(self, message: str) -> Spinner:
        return Spinner(
            stream=self.stream,
            message=message,
            enabled=self.interactive and _is_tty(self.stream),
            unicode=self.unicode,
            color=self.palette.color("accent") if self.color else None,
        )

    def section(self, title: str, meta: Optional[str] = None) -> None:
        self.blank()
        plain_title = title.upper()
        available = max(10, self.width - 4)
        meta_text = meta or ""
        prefix = self.style(plain_title, "bold", "accent")
        if (
            meta_text
            and display_width(plain_title) + display_width(meta_text) + 2
            <= available
        ):
            gap = available - display_width(plain_title) - display_width(meta_text)
            self.write("  " + prefix + " " * gap + self.style(meta_text, "dim"))
        else:
            self.write("  " + prefix)
            if meta_text:
                self.write("  " + self.style(meta_text, "dim"))
        self.rule()

    def success(self, message: str) -> None:
        mark = self.symbol("✔", "+")
        self.write(f"  {self.style(mark, 'success', 'bold')} {message} {self.style(':)', 'success')}")

    def warning(self, message: str) -> None:
        mark = self.symbol("!", "!")
        self.write(f"  {self.style(mark, 'warning', 'bold')} {message} {self.style(':/', 'warning')}")

    def error(self, message: str) -> None:
        mark = self.symbol("✘", "x")
        self.write(f"  {self.style(mark, 'error', 'bold')} {message} {self.style('(>_<)', 'error')}")

    def info(self, message: str) -> None:
        mark = self.symbol("•", "-")
        self.write(f"  {self.style(mark, 'accent')} {message} {self.style(':3', 'accent')}")

    def _wrap(self, text: str, width: int) -> list[str]:
        return wrap_text(text, max(10, width)) or [""]

    def hint(self, message: str) -> None:
        for line in self._wrap(message, self.width - 2):
            self.write("  " + self.style(line, "dim"))

    def empty(self, message: str, hint: Optional[str] = None) -> None:
        self.blank()
        for line in self._wrap(message, self.width - 2):
            self.write("  " + self.style(line, "bold"))
        if hint:
            for line in self._wrap(hint, self.width - 2):
                self.write("  " + self.style(line, "dim"))

    def help_row(self, command: str, description: str) -> None:
        column = 34
        if (
            display_width(command) <= column
            and 2 + column + 2 + display_width(description) <= self.width
        ):
            self.write(
                "  "
                + self.style(command.ljust(column), "accent")
                + "  "
                + description
            )
        else:
            for line in self._wrap(command, self.width - 2):
                self.write("  " + self.style(line, "accent"))
            for line in self._wrap(description, self.width - 6):
                self.write("      " + self.style(line, "dim"))

    def _highlight_markup(self, text: str, query: Optional[str]) -> str:
        if not query:
            return self.style(text, "bold")
        tokens = [token for token in query.split() if token]
        if not tokens:
            return self.style(text, "bold")
        pattern = re.compile(
            "(" + "|".join(re.escape(token) for token in tokens) + ")",
            re.IGNORECASE,
        )
        parts = []
        for part in pattern.split(text):
            if not part:
                continue
            if pattern.fullmatch(part):
                parts.append(self.style(part, "bold", "highlight"))
            else:
                parts.append(self.style(part, "bold"))
        return "".join(parts)

    def list_item(
        self,
        number: Optional[Any],
        text: str,
        meta: str = "",
        *,
        starred: bool = False,
        query: Optional[str] = None,
        bullet: bool = False,
        accent: bool = False,
    ) -> None:
        if bullet:
            mark = self.symbol("•", "-")
            prefix_plain = f"  {mark}   "
            prefix = "  " + self.style(mark, "accent") + "   "
        elif number is None:
            prefix_plain = "  "
            prefix = "  "
        else:
            star = self.symbol("★", "*") if starred else " "
            prefix_plain = f"  {number:>3}  {star}  "
            prefix = (
                "  "
                + self.style(f"{number:>3}", "accent")
                + "  "
                + (self.style(star, "warning") if starred else star)
                + "  "
            )
        ellipsis = self.symbol("…", "...")
        meta_text = meta or ""
        meta_space = display_width(meta_text) + 3 if meta_text else 0
        available = max(12, self.width - 2 - display_width(prefix_plain) - meta_space)
        label = truncate(text, available, suffix=ellipsis)
        if meta_text:
            room = (
                self.width
                - 2
                - display_width(prefix_plain)
                - display_width(label)
                - 3
            )
            if room < 8:
                label = truncate(
                    text,
                    max(
                        8,
                        self.width - 2 - display_width(prefix_plain) - 11,
                    ),
                    suffix=ellipsis,
                )
                room = (
                    self.width
                    - 2
                    - display_width(prefix_plain)
                    - display_width(label)
                    - 3
                )
            meta_text = truncate(meta_text, max(0, room), suffix=ellipsis)
        line = prefix + self._highlight_markup(label, query)
        if meta_text:
            missing = self.width - display_width(prefix_plain) - display_width(label)
            missing -= display_width(meta_text) + 2
            line += " " * max(1, missing) + self.style(meta_text, "dim")
        self.write(line)

    def alias_row(self, name: str, target: str) -> None:
        pad_width = max(1, 12 - display_width(name))
        arrow = self.symbol("→", "->")
        available = max(
            8,
            self.width
            - 2
            - display_width(name)
            - pad_width
            - display_width(arrow)
            - 2,
        )
        self.write(
            "  "
            + self.style(name, "warning", "bold")
            + " " * pad_width
            + self.style(arrow, "dim")
            + "  "
            + truncate(target, available, suffix=self.symbol("…", "..."))
        )

    def settings_row(self, label: str, value: str) -> None:
        available = self.width - 14
        if display_width(value) <= available:
            self.write(
                "  "
                + self.style(f"{label:<12}", "dim")
                + self.style(value, "bold")
            )
            return
        self.write("  " + self.style(f"{label:<12}", "dim"))
        for line in self._wrap(value, self.width - 4):
            self.write("    " + self.style(line, "bold"))

    def option_row(
        self,
        number: int,
        text: str,
        *,
        current: bool = False,
        meta: Optional[str] = None,
    ) -> None:
        marker = self.symbol("●", "*") if current else " "
        prefix_plain = f"  {marker} {number:>2}  "
        prefix = (
            "  "
            + self.style(marker, "success" if current else "dim")
            + " "
            + self.style(f"{number:>2}", "accent")
            + "  "
        )
        available = self.width - display_width(prefix_plain)
        suffix = self.symbol("…", "...")
        meta_text = meta or ""
        meta_width = display_width(meta_text)
        if meta_text and display_width(text) + meta_width + 2 <= available:
            self.write(
                prefix
                + truncate(text, available - meta_width - 2, suffix=suffix)
                + "  "
                + self.style(meta_text, "dim")
            )
            return
        self.write(prefix + truncate(text, available, suffix=suffix))
        if meta_text:
            self.write(
                " " * display_width(prefix_plain)
                + self.style(truncate(meta_text, available, suffix=suffix), "dim")
            )

    def status_bar(self, parts: Iterable[tuple[str, str]]) -> None:
        line = "  "
        line_width = 2
        separator_plain = "  " + self.symbol("·", "-") + "  "
        separator_width = display_width(separator_plain)
        suffix = self.symbol("…", "...")
        for key, value in parts:
            value = truncate(
                value,
                max(8, self.width - 2 - display_width(key) - 1),
                suffix=suffix,
            )
            piece_plain = f"{key} {value}"
            piece_width = display_width(piece_plain)
            separator = separator_plain if line_width > 2 else ""
            if (
                line_width > 2
                and line_width + separator_width + piece_width > self.width
            ):
                self.write(line)
                line = "  "
                line_width = 2
                separator = ""
            line += (
                self.style(separator, "dim") if separator else ""
            ) + self.style(key, "dim") + " " + self.style(value, "text")
            line_width += display_width(separator) + piece_width
        if line_width > 2:
            self.write(line)

    def shortcuts_bar(self, items: Iterable[tuple[str, str]]) -> None:
        line = "  "
        line_width = 2
        for key, description in items:
            piece_plain = f"{key} {description}"
            piece_width = display_width(piece_plain)
            separator = "   " if line_width > 2 else ""
            if line_width > 2 and line_width + 3 + piece_width > self.width:
                self.write(line)
                line = "  "
                line_width = 2
                separator = ""
            piece = self.style(key, "accent") + " " + self.style(description, "dim")
            line += separator + piece
            line_width += display_width(separator) + piece_width
        if line_width > 2:
            self.write(line)

    def prompt_text(self, app_name: str = "") -> str:
        arrow = self.symbol("❯", ">")
        prefix = self.style(app_name, "dim") + " " if app_name else ""
        return "  " + prefix + self.style(arrow, "accent", "bold") + " "

    def ask(self, prompt: Optional[str] = None) -> str:
        if prompt is None:
            prompt = self.prompt_text()
        self.write(prompt, end="")
        try:
            self.stream.flush()
        except (AttributeError, OSError):
            pass
        if self._explicit_stdin:
            line = self.stdin.readline()
            if line == "":
                raise EOFError
            return line.rstrip("\r\n")
        return input()

    def confirm(self, question: str, default: bool = True) -> bool:
        if not self.interactive:
            return False
        suffix = "[S/n]" if default else "[s/N]"
        answer = self.ask(f"  {question} {suffix} ").strip().casefold()
        if not answer:
            return default
        return answer in ("s", "sim", "y", "yes")

