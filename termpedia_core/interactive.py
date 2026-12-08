"""Navegação interativa por teclado, com fallback seguro e sem dependências.

Mantido idêntico em TermSearch e TermPedia. Usa termios/msvcrt quando
disponíveis e nunca deixa o terminal em modo bruto após uma exceção.
"""

from __future__ import annotations

import os
import shutil
import sys
import unicodedata
from typing import Callable, Generic, Iterable, Optional, Sequence, TextIO, TypeVar

T = TypeVar("T")

from .visual import truncate

_UP = {"\x1b[A", "\x1bOA"}
_DOWN = {"\x1b[B", "\x1bOB"}
_LEFT = {"\x1b[D", "\x1bOD"}
_RIGHT = {"\x1b[C", "\x1bOC"}
_HOME = {"\x1b[H", "\x1bOH", "\x1b[1~"}
_END = {"\x1b[F", "\x1bOF", "\x1b[4~"}
_PAGE_UP = {"\x1b[5~"}
_PAGE_DOWN = {"\x1b[6~"}


def is_tty(stream: object) -> bool:
    try:
        return bool(stream.isatty())  # type: ignore[attr-defined]
    except (AttributeError, OSError):
        return False


def fold(text: str) -> str:
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(
        char for char in decomposed if not unicodedata.combining(char)
    ).casefold()


def _read_posix(stream: TextIO) -> str:
    import termios
    import tty

    try:
        fd = stream.fileno()
    except (AttributeError, OSError, ValueError):
        return ""
    old = termios.tcgetattr(fd)
    try:
        tty.setcbreak(fd)
        char = os.read(fd, 1)
        if not char:
            return "ctrl-d"
        if char in (b"\x03",):
            return "ctrl-c"
        if char in (b"\r", b"\n"):
            return "enter"
        if char in (b"\x7f", b"\x08"):
            return "backspace"
        if char == b"\x1b":
            extra = b""
            # Sequências de seta chegam quase juntas; lê o restante disponível.
            import select

            while len(extra) < 5 and select.select([fd], [], [], 0.01)[0]:
                extra += os.read(fd, 1)
            sequence = (char + extra).decode("utf-8", "ignore")
            if sequence in _UP:
                return "up"
            if sequence in _DOWN:
                return "down"
            if sequence in _LEFT:
                return "left"
            if sequence in _RIGHT:
                return "right"
            if sequence in _HOME:
                return "home"
            if sequence in _END:
                return "end"
            if sequence in _PAGE_UP:
                return "page-up"
            if sequence in _PAGE_DOWN:
                return "page-down"
            return "escape"
        if char in (b"\t",):
            return "tab"
        return char.decode("utf-8", "ignore")
    finally:
        termios.tcsetattr(fd, termios.TCSADRAIN, old)


def _read_windows(stream: TextIO) -> str:
    try:
        import msvcrt
    except ImportError:  # pragma: no cover - apenas fora do Windows
        return ""
    char = msvcrt.getwch()
    if char in ("\x00", "\xe0"):
        code = msvcrt.getwch()
        return {
            "H": "up",
            "P": "down",
            "K": "left",
            "M": "right",
            "G": "home",
            "O": "end",
            "I": "page-up",
            "Q": "page-down",
        }.get(code, "")
    if char == "\r":
        return "enter"
    if char == "\x08":
        return "backspace"
    if char == "\x03":
        return "ctrl-c"
    if char == "\x04":
        return "ctrl-d"
    if char == "\t":
        return "tab"
    return char


def read_key(stream: TextIO) -> str:
    """Lê uma tecla sem Enter, quando o stream é um terminal real."""
    if not is_tty(stream):
        return ""
    if os.name == "nt":
        return _read_windows(stream)
    return _read_posix(stream)


class Navigator(Generic[T]):
    """Lista navegável com filtro incremental, setas, Enter e q."""

    def __init__(
        self,
        items: Iterable[T],
        *,
        title: str,
        render: Callable[[T, int], str],
        stdin: Optional[TextIO] = None,
        stdout: Optional[TextIO] = None,
        unicode: bool = True,
        page_size: Optional[int] = None,
        match: Optional[Callable[[T, str], bool]] = None,
        footer: str = "",
    ) -> None:
        self.items = list(items)
        self.title = title
        self.render = render
        self.stdin = stdin or sys.stdin
        self.stdout = stdout or sys.stdout
        self.unicode = unicode
        self.page_size = page_size or 10
        self.match = match or (
            lambda item, query: query in fold(str(item))
        )
        self.footer = footer
        self.query = ""
        self.index = 0
        self.offset = 0
        self._lines = 0

    @property
    def visible(self) -> list[T]:
        if not self.query:
            return list(self.items)
        return [item for item in self.items if self.match(item, self.query)]

    def _clear(self) -> None:
        if self._lines:
            self.stdout.write(f"\x1b[{self._lines}A")
        self.stdout.write("\x1b[J")

    def _draw(self) -> None:
        self._clear()
        try:
            width = shutil.get_terminal_size((80, 24)).columns
        except OSError:
            width = 80
        width = max(20, width)
        mark = "❯" if self.unicode else ">"
        dot = "·" if self.unicode else "-"
        up = "↑↓" if self.unicode else "up/down"
        lines = [f"  {self.title}"]
        visible = self.visible
        if self.query:
            lines.append(f"  filtro: {self.query}")
        if self.index < self.offset:
            self.offset = self.index
        if self.index >= self.offset + self.page_size:
            self.offset = self.index - self.page_size + 1
        for position in range(self.offset, min(len(visible), self.offset + self.page_size)):
            label = truncate(
                self.render(visible[position], position + 1),
                max(10, width - 4),
                suffix="…" if self.unicode else "...",
            )
            marker = mark if position == self.index else " "
            lines.append(f"  {marker} {label}")
        if not visible:
            lines.append("  Nada encontrado com esse filtro.")
        lines.append(
            f"  {up} navegar  {dot}  Enter abrir  {dot}  / filtrar  "
            f"{dot}  q voltar"
        )
        if self.footer:
            lines.append(f"  {self.footer}")
        suffix = "…" if self.unicode else "..."
        lines = [truncate(line, width, suffix=suffix) for line in lines]
        payload = "\n".join(lines) + "\n"
        self.stdout.write(payload)
        self.stdout.flush()
        self._lines = len(lines)

    def _edit_filter(self) -> None:
        while True:
            self._draw()
            key = read_key(self.stdin)
            if key == "enter":
                self.index = 0
                self.offset = 0
                return
            if key in ("escape", "ctrl-c"):
                self.query = ""
                self.index = 0
                return
            if key == "backspace":
                self.query = self.query[:-1]
            elif len(key) == 1 and key.isprintable():
                self.query += key
            self.index = min(self.index, max(0, len(self.visible) - 1))

    def run(self) -> Optional[int]:
        if not (is_tty(self.stdin) and is_tty(self.stdout)):
            return None
        try:
            while True:
                self._draw()
                key = read_key(self.stdin)
                visible = self.visible
                if key in ("ctrl-c", "ctrl-d", "q", "escape"):
                    self._clear()
                    self.stdout.flush()
                    return None
                if key == "up":
                    self.index = max(0, self.index - 1)
                elif key == "down":
                    self.index = min(max(0, len(visible) - 1), self.index + 1)
                elif key == "home":
                    self.index = 0
                elif key == "end":
                    self.index = max(0, len(visible) - 1)
                elif key == "page-up":
                    self.index = max(0, self.index - self.page_size)
                elif key == "page-down":
                    self.index = min(
                        max(0, len(visible) - 1), self.index + self.page_size
                    )
                elif key == "/":
                    self._edit_filter()
                elif key == "enter":
                    if visible:
                        item = visible[self.index]
                        self._clear()
                        self.stdout.flush()
                        return self.items.index(item)
        finally:
            try:
                self.stdout.flush()
            except (AttributeError, OSError, ValueError):
                pass


def configure_readline(
    history_path: Optional[str] = None,
    completer: Optional[Callable[[str, int], Optional[str]]] = None,
) -> bool:
    """Ativa histórico, edição de linha e TAB quando readline existir."""
    try:
        import readline
    except ImportError:
        return False
    try:
        readline.parse_and_bind("set editing-mode emacs")
        readline.set_history_length(500)
        if completer is not None:
            readline.set_completer(completer)
            readline.set_completer_delims(" \t\n")
            readline.parse_and_bind("tab: complete")
        if history_path:
            try:
                readline.read_history_file(history_path)
            except (OSError, ValueError):
                pass
        return True
    except (AttributeError, OSError, ValueError):
        return False


def save_readline(history_path: Optional[str] = None) -> None:
    if not history_path:
        return
    try:
        import readline

        readline.write_history_file(history_path)
    except (ImportError, OSError, AttributeError, ValueError):
        pass
