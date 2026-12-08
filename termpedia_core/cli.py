"""Ponto de entrada da linha de comando e códigos de saída."""

from __future__ import annotations

import os
import sys
import traceback
from dataclasses import dataclass, field
from typing import Optional, TextIO

from .app import App
from .api import WikipediaClient
from .commands import dispatch, print_help
from .constants import (
    APP_NAME,
    DEBUG_ENV,
    EXIT_USAGE,
    OFFLINE_ENV,
    VERSION,
)
from .data import DataStore, sanitize_text
from .menu import run_menu
from .settings import (
    current_language,
    normalize_toggle,
    theme_name,
    validate_colors,
    validate_language,
    validate_width,
)
from .ui import Console


class ParseError(ValueError):
    """Argumentos globais inválidos."""


@dataclass
class ParsedArgs:
    """Resultado do parser de opções globais."""

    tokens: list[str] = field(default_factory=list)
    literal: bool = False
    no_color: bool = False
    show_help: bool = False
    show_version: bool = False
    lang: Optional[str] = None
    width: Optional[int] = None
    colors: Optional[int] = None
    dither: bool = False
    image_mode: Optional[str] = None
    theme: Optional[str] = None
    no_animations: bool = False
    render_mode: Optional[str] = None


def parse_args(argv: Optional[list[str]] = None) -> ParsedArgs:
    """Separa opções globais do assunto ou comando."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    parsed = ParsedArgs()
    index = 0
    while index < len(arguments):
        token = arguments[index]
        if token == "--":
            parsed.literal = True
            parsed.tokens.extend(arguments[index + 1 :])
            break
        if token in {"-h", "--help", "-?"}:
            parsed.show_help = True
            index += 1
            continue
        if token in {"-v", "-V", "--version"}:
            parsed.show_version = True
            index += 1
            continue
        if token in {"--no-color", "--sem-cor"}:
            parsed.no_color = True
            index += 1
            continue
        if token in {"--sem-animacoes", "--no-animations"}:
            parsed.no_animations = True
            index += 1
            continue
        if token == "--dither":
            parsed.dither = True
            index += 1
            continue
        if token == "--sem-imagem":
            parsed.image_mode = "desligada"
            index += 1
            continue
        if token == "--ascii":
            parsed.image_mode = "ascii"
            index += 1
            continue
        if token.startswith("--lang=") or token.startswith("--tamanho=") or token.startswith("--cores="):
            name, _, value = token.partition("=")
            _set_value(parsed, name, value)
            index += 1
            continue
        if token.startswith("--tema=") or token.startswith("--theme="):
            _, _, value = token.partition("=")
            _set_theme(parsed, value)
            index += 1
            continue
        if token.startswith("--render=") or token.startswith("--renderizador="):
            _, _, value = token.partition("=")
            _set_render(parsed, value)
            index += 1
            continue
        if token in {"--lang", "--tamanho", "--cores"}:
            if index + 1 >= len(arguments):
                raise ParseError(f"A opção {token} precisa de um valor.")
            _set_value(parsed, token, arguments[index + 1])
            index += 2
            continue
        if token in {"--tema", "--theme"}:
            if index + 1 >= len(arguments):
                raise ParseError(f"A opção {token} precisa de um valor.")
            _set_theme(parsed, arguments[index + 1])
            index += 2
            continue
        if token in {"--render", "--renderizador"}:
            if index + 1 >= len(arguments):
                raise ParseError(f"A opção {token} precisa de um valor.")
            _set_render(parsed, arguments[index + 1])
            index += 2
            continue
        parsed.tokens.append(token)
        index += 1
    return parsed


def _set_value(parsed: ParsedArgs, name: str, value: str) -> None:
    try:
        if name == "--lang":
            parsed.lang = validate_language(value)
        elif name == "--tamanho":
            parsed.width = validate_width(value)
        elif name == "--cores":
            parsed.colors = validate_colors(value)
        else:
            raise ParseError(f"Opção desconhecida: {name}")
    except ValueError as exc:
        raise ParseError(str(exc)) from exc


def _set_theme(parsed: ParsedArgs, value: str) -> None:
    try:
        parsed.theme = theme_name(value)
    except ValueError as exc:
        raise ParseError(str(exc)) from exc


def _set_render(parsed: ParsedArgs, value: str) -> None:
    from .settings import normalize_render_mode

    try:
        parsed.render_mode = normalize_render_mode(value)
    except ValueError as exc:
        raise ParseError(str(exc)) from exc


def prepare_streams() -> None:
    """Configura UTF-8 sem quebrar em streams substituídos por testes."""
    for name in ("stdout", "stderr"):
        stream = getattr(sys, name, None)
        reconfigure = getattr(stream, "reconfigure", None)
        if callable(reconfigure):
            try:
                reconfigure(encoding="utf-8", errors="replace")
            except (OSError, ValueError):
                pass


def run(
    argv: Optional[list[str]] = None,
    *,
    stream: Optional[TextIO] = None,
    stdin: Optional[TextIO] = None,
    interactive: Optional[bool] = None,
    color: Optional[bool] = None,
    browser: Optional[object] = None,
    store: Optional[DataStore] = None,
    client: Optional[WikipediaClient] = None,
) -> int:
    """Executa o TermPedia e retorna o código de saída."""
    arguments = list(sys.argv[1:] if argv is None else argv)
    try:
        parsed = parse_args(arguments)
    except ParseError as exc:
        ui = Console(stream=stream, stdin=stdin, color=color, interactive=interactive)
        ui.error(str(exc))
        ui.hint("Use --help para ver as opções.")
        return EXIT_USAGE

    ui = Console(
        stream=stream,
        stdin=stdin,
        color=False if parsed.no_color else color,
        interactive=interactive,
    )
    if parsed.show_version:
        ui.write(f"{APP_NAME} {VERSION}")
        return 0
    if parsed.show_help:
        print_help(ui)
        return 0

    data_store = store or DataStore()
    loaded = data_store.load()
    if loaded.warning:
        ui.warning(loaded.warning)
        ui.blank()

    config = loaded.data.setdefault("config", {})
    theme = parsed.theme
    if theme is None:
        try:
            theme = theme_name(config.get("tema", "escuro"))
        except ValueError:
            theme = "escuro"
    ui.set_theme(theme)
    try:
        animations = normalize_toggle(config.get("animacoes", True))
    except ValueError:
        animations = True
    if parsed.no_animations or not animations:
        ui.animations = False

    if client is not None:
        api = client
    else:
        api = WikipediaClient(
            lang=parsed.lang or current_language(loaded.data.get("config")),
            offline=OFFLINE_ENV in os.environ,
            cache_dir=data_store.cache_dir,
        )
    try:
        dither = parsed.dither or normalize_toggle(config.get("dither", False))
    except ValueError:
        dither = parsed.dither
    app = App(
        data=loaded.data,
        store=data_store,
        ui=ui,
        api=api,
        interactive=bool(ui.interactive),
        browser=browser if callable(browser) else None,
        lang_override=parsed.lang,
        width_override=parsed.width,
        colors_override=parsed.colors,
        image_mode_override=parsed.image_mode,
        render_mode_override=parsed.render_mode,
        dither=dither,
    )

    if not parsed.tokens:
        if ui.interactive:
            return run_menu(app)
        print_help(ui)
        return 0
    return dispatch(app, parsed.tokens, literal=parsed.literal)


def main(argv: Optional[list[str]] = None) -> int:
    """Entrada pública do console script."""
    prepare_streams()
    try:
        return run(argv)
    except (KeyboardInterrupt, EOFError):
        print()
        return 0
    except BrokenPipeError:
        try:
            sys.stdout.close()
        except OSError:
            pass
        return 0
    except Exception as exc:  # última barreira: nunca despejar traceback
        if os.environ.get(DEBUG_ENV):
            traceback.print_exc()
        else:
            dumb = os.environ.get("TERM", "").strip().casefold() == "dumb"
            marker = "x" if dumb else "✖"
            print(
                f"{marker} Algo inesperado aconteceu: {sanitize_text(str(exc))}",
                file=sys.stderr,
            )
            print(
                f"  Para detalhes técnicos, execute com {DEBUG_ENV}=1.",
                file=sys.stderr,
            )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
