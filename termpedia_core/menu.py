"""Menu interativo principal do TermPedia."""

from __future__ import annotations

import os
import shlex
import traceback
from typing import Any

from .app import App
from .commands import dispatch
from .constants import DEBUG_ENV, MENU_CLEAR, MENU_QUIT
from .data import format_relative_date, sanitize_text


def _dashboard(app: App) -> None:
    history = app.data.get("historico", [])
    if not isinstance(history, list):
        history = []
    first_run = not history and not app.data.get("favoritos")
    if first_run:
        app.ui.section("Primeiros passos")
        app.ui.write("  Digite um assunto e pressione Enter.")
        dot = app.ui.symbol("·", "-")
        app.ui.hint(f"Exemplos: gato  {dot}  Brasil  {dot}  Albert Einstein")
        app.ui.hint("Atalhos prontos: sp, py, ia")
        app.ui.hint("Ajuda completa: ?")
    else:
        recent = [item for item in history[:5] if isinstance(item, dict)]
        total = len(history)
        label = "artigo" if total == 1 else "artigos"
        app.ui.section("Recentes", f"{total} {label}")
        if not recent:
            app.ui.info("Nenhum artigo recente ainda.")
        else:
            for entry in recent:
                app.ui.list_item(
                    None,
                    str(entry.get("titulo", "")),
                    meta=format_relative_date(entry.get("visto_em")),
                    bullet=True,
                )
    app.ui.blank()
    app.ui.status_bar(
        [
            ("idioma", app.lang),
            ("histórico", str(len(history))),
            ("favoritos", str(len(app.data.get("favoritos", [])))),
            ("atalhos", str(len(app.data.get("atalhos", {})))),
        ]
    )
    app.ui.shortcuts_bar(
        [
            ("hist", "histórico"),
            ("fav", "favoritos"),
            ("atalhos", "atalhos"),
            ("config", "config"),
            ("?", "ajuda"),
            ("0/q", "sair"),
        ]
    )
    app.ui.blank()


def _article_actions(app: App) -> None:
    while app.last_article is not None:
        dot = app.ui.symbol("·", "-")
        prompt = (
            f"  [f] favoritar  {dot}  [l] ler completo  {dot}  "
            f"[w] abrir no navegador  {dot}  [Enter] voltar: "
        )
        try:
            answer = app.ui.ask(prompt).strip().casefold()
        except (EOFError, KeyboardInterrupt):
            return
        if not answer:
            app.article_displayed = False
            return
        if answer in {"f", "favoritar"}:
            dispatch(app, ["favoritar"])
        elif answer in {"l", "ler"}:
            dispatch(app, ["ler"])
        elif answer in {"w", "web"}:
            dispatch(app, ["web"])
        else:
            app.ui.warning("Use f, l, w ou Enter.")
        app.ui.blank()


def run_menu(app: App) -> int:
    """Loop do menu; devolve o código de saída do processo."""
    app.ui.banner()
    _dashboard(app)
    while True:
        try:
            line = app.ui.ask()
        except EOFError:
            app.ui.blank()
            app.ui.write("  " + app.ui.style("Até logo.", "cyan"))
            return 0
        except KeyboardInterrupt:
            app.ui.blank()
            app.ui.write("  " + app.ui.style("Até logo.", "cyan"))
            return 0

        text = line.strip()
        if not text:
            continue
        command = sanitize_text(text, single_line=True).casefold()
        if command in MENU_QUIT:
            app.ui.write("  " + app.ui.style("Até logo.", "cyan"))
            return 0
        if command in MENU_CLEAR:
            app.ui.clear()
            app.ui.banner()
            _dashboard(app)
            continue
        try:
            argv = shlex.split(text)
        except ValueError as exc:
            app.ui.error(f"Não consegui entender a linha: {sanitize_text(str(exc))}")
            continue
        if not argv:
            continue
        try:
            dispatch(app, argv)
        except (EOFError, KeyboardInterrupt):
            app.ui.blank()
            app.ui.write("  " + app.ui.style("Até logo.", "cyan"))
            return 0
        except Exception as exc:
            if os.environ.get(DEBUG_ENV):
                traceback.print_exc()
            else:
                app.ui.error(
                    f"Algo inesperado aconteceu: {sanitize_text(str(exc))}"
                )
                app.ui.hint("A sessão continua. Use q ou 0 para sair.")
        app.ui.blank()
        if app.article_displayed and app.last_article is not None:
            _article_actions(app)
