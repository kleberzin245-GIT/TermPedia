"""Comandos, roteamento e ações compartilhadas entre CLI e menu."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from datetime import datetime
from html import escape as _html_escape
from typing import Any, Iterable, Optional, Sequence
from urllib.parse import quote

from . import pixel
from .app import App
from .api import (
    Article,
    NotFoundError,
    SearchResult,
    WikipediaError,
    split_language_prefix,
)
from .constants import (
    ALIAS_TO_COMMAND,
    APP_NAME,
    COMMANDS,
    DEFAULT_SHORTCUTS,
    EXIT_ERROR,
    EXIT_OK,
    EXIT_USAGE,
    IMAGE_MODES,
    MAX_TITLE_LENGTH,
    PILLOW_HINT,
    TAGLINE,
    VERSION,
)
from .data import (
    DataError,
    ValidationError,
    add_favorite,
    add_history,
    article_entry,
    find_favorite,
    fold,
    format_relative_date,
    remove_favorite,
    sanitize_text,
    sanitize_title,
    validate_shortcut_name,
)
from .interactive import Navigator, is_tty
from .settings import (
    language_name,
    normalize_image_mode,
    normalize_render_mode,
    normalize_summary_size,
    normalize_toggle,
    summary_label,
    theme_name,
    validate_colors,
    validate_language,
    validate_width,
)
from .smart_search import best_suggestion, rank_entries
from .visual import truncate, wrap_text


class UsageError(Exception):
    """Uso incorreto de um comando."""


class UserCancelled(Exception):
    """O usuário cancelou uma escolha interativa."""


def _join(tokens: Sequence[str]) -> str:
    return " ".join(tokens).strip()


def _clean_subject(tokens: Sequence[str], label: str = "assunto") -> str:
    raw = _join(tokens)
    if not raw:
        raise UsageError(f"Informe um {label}.")
    try:
        return sanitize_title(raw)
    except ValidationError as exc:
        raise UsageError(str(exc)) from exc


def _clean_query(tokens: Sequence[str]) -> str:
    raw = sanitize_text(_join(tokens), single_line=True).strip()
    if not raw:
        raise UsageError("Informe um termo para buscar.")
    if len(raw) > MAX_TITLE_LENGTH:
        raise UsageError(
            f"O termo é longo demais (máximo de {MAX_TITLE_LENGTH} caracteres)."
        )
    return raw


def _persist(app: App) -> bool:
    try:
        app.save()
        return True
    except DataError as exc:
        app.ui.error(str(exc))
        return False


def _truncate_summary(text: str, limit: int) -> str:
    text = sanitize_text(text)
    if len(text) <= limit:
        return text
    cut = text[:limit].rstrip()
    boundary = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "), cut.rfind("\n"))
    if boundary >= int(limit * 0.55):
        cut = cut[: boundary + 1]
    else:
        space = cut.rfind(" ")
        if space > 0:
            cut = cut[:space]
    return cut.rstrip(" .") + "…"


def _display_results(
    app: App,
    results: Sequence[SearchResult],
    title: str,
    *,
    query: str = "",
) -> None:
    item_word = "resultado" if len(results) == 1 else "resultados"
    app.ui.section(title, f"{len(results)} {item_word}")
    width = max(24, app.ui.width - 10)
    for index, result in enumerate(results, start=1):
        meta = result.description
        if fold(meta) == fold(result.title):
            meta = ""
        app.ui.list_item(
            str(index), result.title, meta=meta, query=query or None, accent=True
        )
        snippet = (result.snippet or "").strip()
        if (
            snippet
            and fold(snippet) != fold(meta)
            and fold(snippet) != fold(result.title)
        ):
            for line in wrap_text(snippet, width)[:2]:
                app.ui.write("      " + app.ui.highlight(line, query))


def _navigator_available(app: App) -> bool:
    return bool(
        app.interactive
        and is_tty(getattr(app.ui, "stdin", None))
        and is_tty(app.ui.stream)
    )


def _choose_result(
    app: App,
    results: Sequence[SearchResult],
    prompt: str = "  Escolha um número (Enter cancela): ",
) -> Optional[SearchResult]:
    if not results:
        return None
    if _navigator_available(app):
        nav = Navigator(
            results,
            title="Resultados",
            stdin=app.ui.stdin,
            stdout=app.ui.stream,
            unicode=app.ui.unicode,
            match=lambda item, text: fold(text) in fold(
                f"{item.title} {item.description}"
            ),
            render=lambda item, number: (
                f"{number}. {item.title}"
                + (
                    f"  —  {item.description}"
                    if item.description
                    and fold(item.description) != fold(item.title)
                    else ""
                )
            ),
            footer="Enter abrir artigo",
        )
        selected = nav.run()
        return results[selected] if selected is not None else None
    if not app.interactive:
        app.ui.hint(
            "Para escolher, execute em um terminal interativo ou use 'buscar' "
            "com um termo mais específico."
        )
        return None
    while True:
        answer = app.ui.ask(prompt).strip()
        if not answer or answer.casefold() in {"q", "cancelar"}:
            return None
        try:
            index = int(answer)
        except ValueError:
            app.ui.warning("Digite o número de um dos resultados.")
            continue
        if 1 <= index <= len(results):
            return results[index - 1]
        app.ui.warning(f"Escolha um número entre 1 e {len(results)}.")


def _resolve_disambiguation(
    app: App,
    article: Article,
    *,
    depth: int = 0,
) -> Article:
    if depth >= 2:
        raise WikipediaError(
            "Esse título continua ambíguo. Tente um termo mais específico."
        )
    app.ui.warning("Este termo pode se referir a várias coisas.")
    results = app.api.search(article.title, limit=8)
    current = fold(article.title)
    options = [item for item in results if fold(item.title) != current]
    if not options:
        raise WikipediaError(
            "Não encontrei opções de desambiguação para esse termo.",
            hint="Tente buscar por um nome mais específico.",
        )
    _display_results(app, options, "Desambiguação")
    chosen = _choose_result(app, options)
    if chosen is None:
        raise UserCancelled
    app.ui.info(f"Abrindo: {chosen.title}")
    resolved = app.api.summary(chosen.title)
    if resolved.page_type == "disambiguation":
        return _resolve_disambiguation(app, resolved, depth=depth + 1)
    return resolved


def _suggested_title(app: App, query: str) -> Optional[str]:
    """Consulta o "você quis dizer?" sem interromper o fluxo em falhas."""
    fetch = getattr(app.api, "suggestion", None)
    if not callable(fetch):
        return None
    try:
        return fetch(query)
    except WikipediaError:
        return None


def _language_fallback(
    app: App, subject: str, target_lang: str
) -> Optional[Article]:
    """Procura o título em outros idiomas e usa os langlinks como ponte."""
    pivots: list[str] = []
    for code in (app.lang, "en", "pt"):
        if code != target_lang and code not in pivots:
            pivots.append(code)
    fetch = getattr(app.api, "langlinks", None)
    if not callable(fetch):
        return None
    for pivot in pivots:
        app.api.lang = pivot
        try:
            links = fetch(subject, limit=50)
        except WikipediaError:
            continue
        match = next((item for item in links if item.lang == target_lang), None)
        if match is None:
            continue
        app.api.lang = target_lang
        try:
            article = app.api.summary(match.title)
        except WikipediaError:
            continue
        app.ui.info(
            f"Não existe em {language_name(target_lang)}; "
            f"encontrei como “{match.title}”."
        )
        return article
    app.api.lang = target_lang
    return None


def _resolve_topic(
    app: App,
    subject: str,
    *,
    lang: Optional[str] = None,
) -> Article:
    """Resolve título exato, prefixo de idioma, sugestão e desambiguação."""
    prefix_lang, stripped = split_language_prefix(subject)
    if prefix_lang:
        lang = prefix_lang
        subject = stripped
    target_lang = lang or app.lang
    app.api.lang = target_lang
    try:
        article = app.api.summary(subject)
    except NotFoundError:
        results = app.api.search(subject, limit=5)
        if not results:
            suggested = _suggested_title(app, subject)
            if suggested:
                app.ui.info(f"Você quis dizer: {suggested}.")
                article = app.api.summary(suggested)
            else:
                fallback = _language_fallback(app, subject, target_lang)
                if fallback is None:
                    raise WikipediaError(
                        f"Nenhum artigo encontrado para “{subject}”.",
                        hint="Tente outro termo ou use 'buscar <termo>'.",
                    )
                article = fallback
        elif len(results) == 1:
            app.ui.warning(f"Mostrando: {results[0].title}")
            article = app.api.summary(results[0].title)
        else:
            app.ui.warning("Não encontrei esse título exato. Talvez você procure:")
            _display_results(app, results, "Resultados", query=subject)
            chosen = _choose_result(app, results)
            if chosen is None:
                raise UserCancelled
            article = app.api.summary(chosen.title)
    if article.page_type == "disambiguation":
        return _resolve_disambiguation(app, article)
    return article


def _effective_image_width(app: App) -> int:
    configured = app.image_width
    if app.ui.width >= 100:
        # Deixa espaço para o resumo ao lado, mesmo com --tamanho alto.
        available = max(8, app.ui.width - 50)
    else:
        available = max(8, app.ui.width - 6)
    return max(8, min(configured, available))


def _image_render_mode(app: App) -> tuple[str, str]:
    """Combina modo de imagem, renderizador e capacidade de cor."""
    mode = app.image_mode
    if mode == "ascii":
        return "none", "ascii"
    color = app.ui.color_mode
    style = app.render_mode
    if style == "auto":
        style = "ascii" if color == "none" else "blocos"
    return color, style


def _word_tokens(text: str) -> set[str]:
    """Palavras úteis (sem acento/caixa) para ranquear relacionados."""
    return {
        word
        for word in re.findall(r"[^\W_]+", fold(text), flags=re.UNICODE)
        if len(word) >= 4
    }


def _show_related(app: App, article: Article) -> list[SearchResult]:
    """Mostra de 3 a 5 artigos relacionados, abríveis por número no menu."""
    fetch = getattr(app.api, "related", None)
    if not callable(fetch):
        app.related = []
        return []
    try:
        with app.ui.spinner("Buscando artigos relacionados..."):
            results = fetch(article.title, limit=10)
    except WikipediaError:
        app.related = []
        return []
    current = fold(article.title)
    candidates: list[SearchResult] = []
    seen = {current}
    for item in results:
        key = fold(getattr(item, "title", ""))
        if not key or key in seen:
            continue
        seen.add(key)
        candidates.append(item)
    # Os links do artigo nem sempre são os mais relevantes; ranqueia por
    # sobreposição de palavras com título/descrição/resumo (ordem estável).
    haystack = _word_tokens(
        f"{article.title} {article.description} {(article.extract or '')[:2000]}"
    )
    scored = [
        (
            len(
                _word_tokens(f"{item.title} {item.description}") & haystack
            ),
            item,
        )
        for item in candidates
    ]
    scored.sort(key=lambda pair: -pair[0])
    filtered = [item for _, item in scored[:5]]
    app.related = filtered
    if not filtered:
        return filtered
    app.ui.section("Relacionados", f"{len(filtered)} artigos")
    for index, item in enumerate(filtered, start=1):
        app.ui.list_item(
            str(index), item.title, meta=item.description, accent=True
        )
    app.ui.hint("Digite o número para abrir um relacionado.")
    return filtered


def _show_article(app: App, article: Article) -> int:
    image_lines: list[str] = []
    image_width = 0
    warning: Optional[str] = None
    mode = app.image_mode

    if mode != "desligada":
        if not pixel.pillow_available():
            if not app.pillow_warned:
                app.ui.warning(PILLOW_HINT)
                app.pillow_warned = True
        elif not article.image_url:
            warning = "Sem imagem disponível."
        else:
            width = _effective_image_width(app)
            try:
                image = pixel.load_pixel_art(
                    article.image_url,
                    width=width,
                    colors=app.image_colors,
                    dither=app.dither,
                    cache_dir=app.store.cache_dir,
                )
            except pixel.PillowUnavailable:
                if not app.pillow_warned:
                    app.ui.warning(PILLOW_HINT)
                    app.pillow_warned = True
            except pixel.PixelError:
                warning = "Sem imagem disponível."
            else:
                if image is not None:
                    color_mode, render_mode = _image_render_mode(app)
                    image_lines = pixel.render_pixel_art(
                        image, color_mode, render_mode=render_mode
                    )
                    image_width = image.width

    summary = article.extract.strip() or article.description.strip()
    if not summary:
        summary = "Este artigo ainda não tem um resumo em texto."
    minutes = (len(summary.split()) + 199) // 200
    summary = _truncate_summary(summary, app.summary_limit)
    description = article.description
    if minutes:
        suffix = f"~{minutes} min de leitura"
        description = f"{description} · {suffix}" if description else suffix

    app.ui.article(
        article.title,
        summary,
        description=description,
        image_lines=image_lines,
        image_width=image_width,
        link=article.url,
        lang=article.lang,
        warning=warning,
    )

    app.last_article = article
    app.article_displayed = True
    app.record_view(article)
    if not _persist(app):
        app.ui.warning("O artigo foi exibido, mas não consegui salvar o histórico.")
    app.related = []
    if app.interactive:
        _show_related(app, article)
    return EXIT_OK


def _open_search_result(app: App, result: SearchResult) -> int:
    app.api.lang = result.lang
    article = app.api.summary(result.title)
    if article.page_type == "disambiguation":
        article = _resolve_disambiguation(app, article)
    return _show_article(app, article)


def _shortcut_subject(app: App, tokens: Sequence[str]) -> Optional[str]:
    if len(tokens) != 1:
        return None
    name = tokens[0].strip().casefold()
    shortcuts = app.data.get("atalhos", {})
    if isinstance(shortcuts, dict) and name in shortcuts:
        return str(shortcuts[name])
    return None


def cmd_article(app: App, tokens: Sequence[str], *, literal: bool = False) -> int:
    subject = _clean_subject(tokens)
    if not literal:
        shortcut = _shortcut_subject(app, tokens)
        if shortcut is not None:
            app.ui.info(f"Atalho “{tokens[0]}” → {shortcut}")
            subject = shortcut
    article = _resolve_topic(app, subject)
    return _show_article(app, article)


def _merge_results(
    primary: Sequence[SearchResult],
    secondary: Sequence[SearchResult],
    limit: int = 8,
) -> list[SearchResult]:
    merged: list[SearchResult] = []
    index: dict[str, SearchResult] = {}
    for item in list(primary) + list(secondary):
        key = fold(getattr(item, "title", ""))
        if not key:
            continue
        existing = index.get(key)
        if existing is None:
            index[key] = item
            merged.append(item)
            continue
        # O autocomplete costuma vir primeiro, mas sem trecho; completa com a
        # busca normal em vez de descartar dados melhores.
        if not existing.description and item.description:
            existing.description = item.description
        if len(item.snippet) > len(existing.snippet):
            existing.snippet = item.snippet
        if not existing.url and item.url:
            existing.url = item.url
    return merged[:limit]


def _autocomplete_results(
    app: App, query: str, limit: int = 5
) -> list[SearchResult]:
    """Sugestões de título; falhas nunca impedem a busca normal."""
    fetch = getattr(app.api, "autocomplete", None)
    if not callable(fetch):
        return []
    try:
        return list(fetch(query, limit=limit))
    except WikipediaError:
        return []


def _local_entries(app: App) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for key in ("historico", "favoritos"):
        items = app.data.get(key, [])
        if isinstance(items, list):
            entries.extend(item for item in items if isinstance(item, dict))
    return entries


def _local_results(app: App, query: str, limit: int = 3) -> list[SearchResult]:
    results: list[SearchResult] = []
    for entry in rank_entries(query, _local_entries(app), limit=limit):
        results.append(
            SearchResult(
                title=str(entry.get("titulo", "")),
                description=str(entry.get("descricao", "")),
                url=str(entry.get("url", "")),
                lang=str(entry.get("idioma") or app.lang),
            )
        )
    return results


def cmd_search(app: App, tokens: Sequence[str]) -> int:
    if tokens:
        query = _clean_query(tokens)
    elif app.interactive:
        raw = app.ui.ask("  Buscar: ").strip()
        if not raw:
            app.ui.info("Busca cancelada.")
            return EXIT_OK
        query = _clean_query([raw])
    else:
        raise UsageError("Informe um termo para buscar.")

    prefix_lang, query = split_language_prefix(query)
    app.api.lang = prefix_lang or app.lang
    results = app.api.search(query, limit=6)
    autocomplete = _autocomplete_results(app, query, limit=5)
    local = _local_results(app, query, limit=3)
    combined = _merge_results(autocomplete, results + local, limit=8)
    if not results:
        suggested = _suggested_title(app, query)
        if suggested:
            app.ui.info(f"Você quis dizer: {suggested}.")
    if not combined:
        app.ui.warning(f"Nenhum resultado encontrado para “{query}”.")
        local_title = best_suggestion(query, _local_entries(app))
        if local_title:
            app.ui.info(f"No seu histórico ou favoritos: {local_title}.")
        app.ui.hint("Confira a grafia, tente outro termo ou use 'termpedia <assunto>'.")
        return EXIT_ERROR
    _display_results(
        app,
        combined,
        f'Busca por "{query}"',
        query=query,
    )
    if not app.interactive:
        app.ui.hint(
            "Para escolher um resultado, execute em um terminal interativo."
        )
        return EXIT_OK
    chosen = _choose_result(app, combined)
    if chosen is None:
        app.ui.info("Busca cancelada.")
        return EXIT_OK
    return _open_search_result(app, chosen)


def cmd_random(app: App, tokens: Sequence[str]) -> int:
    if tokens:
        raise UsageError("O comando 'aleatorio' não recebe argumentos.")
    app.api.lang = app.lang
    article = app.api.random()
    if article.page_type == "disambiguation":
        article = _resolve_disambiguation(app, article)
    return _show_article(app, article)


def _last_or_subject(app: App, tokens: Sequence[str]) -> tuple[Article, str]:
    if tokens:
        subject = _clean_subject(tokens)
        article = _resolve_topic(app, subject)
        return article, article.lang
    entry = app.last_viewed()
    if entry is None:
        raise WikipediaError(
            "Ainda não há nenhum artigo no histórico.",
            hint="Abra um artigo primeiro ou informe um assunto.",
        )
    article = app.article_from_entry(entry)
    return article, article.lang or app.lang


def cmd_read(app: App, tokens: Sequence[str]) -> int:
    article, lang = _last_or_subject(app, tokens)
    app.api.lang = lang
    try:
        full_text = app.api.full_text(article.title)
    except NotFoundError:
        if not article.extract:
            try:
                article = app.api.summary(article.title)
            except WikipediaError:
                pass
        full_text = article.extract
    if not full_text.strip():
        raise WikipediaError(
            "Este artigo ainda não tem texto completo disponível.",
            hint="Tente outro artigo.",
        )
    app.ui.paginate(article.title, full_text, link=article.url, lang=article.lang)
    app.last_article = article
    app.article_displayed = False
    app.record_view(article)
    if not _persist(app):
        app.ui.warning("Não consegui salvar esta leitura no histórico.")
    if app.interactive and not app.related:
        _show_related(app, article)
    return EXIT_OK


def _clipboard_copy(text: str) -> bool:
    """Copia texto com ferramenta do sistema, sem shell e sem entrada do usuário."""
    if os.name == "nt":
        candidates: list[list[str]] = [["clip"]]
    elif sys.platform == "darwin":
        candidates = [["pbcopy"]]
    else:
        candidates = [
            ["wl-copy"],
            ["xclip", "-selection", "clipboard"],
            ["xsel", "--clipboard", "--input"],
        ]
    for candidate in candidates:
        path = shutil.which(candidate[0])
        if not path:
            continue
        try:
            result = subprocess.run(
                [path] + candidate[1:],
                input=text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=5,
                check=False,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if result.returncode == 0:
            return True
    return False


_SECTION_RE = re.compile(r"^(=+)\s*(.+?)\s*\1\s*$")


def _export_blocks(text: str) -> list[tuple[int, str]]:
    """Quebra o texto plano em (nível, texto); nível 0 é parágrafo.

    Títulos no formato da API (`== Nome ==`) viram cabeçalhos de nível 2+.
    """
    clean = sanitize_text(text or "")
    blocks: list[tuple[int, str]] = []
    current: list[str] = []

    def flush() -> None:
        if current:
            blocks.append((0, " ".join(current)))
            current.clear()

    for line in clean.split("\n"):
        stripped = line.strip()
        match = _SECTION_RE.match(stripped) if stripped.startswith("=") else None
        if match:
            flush()
            level = max(2, min(6, len(match.group(1))))
            blocks.append((level, match.group(2).strip()))
        elif stripped:
            current.append(stripped)
        else:
            flush()
    flush()
    return blocks


def _safe_export_url(article: Article) -> str:
    url = sanitize_text(getattr(article, "url", "") or "", single_line=True)
    if not url.startswith("https://"):
        return ""
    if any(char.isspace() or char in '()<>\\"' for char in url):
        return ""
    return url


def _markdown_escape(text: str) -> str:
    """Escapa os caracteres que virariam marcação em Markdown."""
    escaped = (
        text.replace("\\", "\\\\")
        .replace("<", "\\<")
        .replace(">", "\\>")
        .replace("`", "\\`")
    )
    if escaped[:1] in {"#", "-", "+", ">", "*", "!", "="}:
        escaped = "\\" + escaped
    return escaped


def _build_export(article: Article, text: str, fmt: str, default_lang: str) -> str:
    title = sanitize_text(article.title, single_line=True)[:MAX_TITLE_LENGTH]
    description = sanitize_text(article.description or "", single_line=True)
    url = _safe_export_url(article)
    blocks = _export_blocks(text)
    if fmt == "html":
        lang = _html_escape(
            sanitize_text(article.lang or default_lang or "pt", single_line=True)
        )
        parts = [
            "<!DOCTYPE html>",
            f'<html lang="{lang}">',
            "<head>",
            '<meta charset="utf-8">',
            f"<title>{_html_escape(title)}</title>",
            "</head>",
            "<body>",
            "<article>",
            f"<h1>{_html_escape(title)}</h1>",
        ]
        if description:
            parts.append(f"<p><em>{_html_escape(description)}</em></p>")
        for level, item in blocks:
            if level:
                parts.append(f"<h{level}>{_html_escape(item)}</h{level}>")
            else:
                parts.append(f"<p>{_html_escape(item)}</p>")
        if url:
            parts.append(
                f'<footer>Fonte: <a href="{_html_escape(url)}">Wikipédia</a></footer>'
            )
        else:
            parts.append("<footer>Fonte: Wikipédia</footer>")
        parts.extend(["</article>", "</body>", "</html>", ""])
        return "\n".join(parts)
    lines = [f"# {title}", ""]
    if description:
        lines.extend([f"_{_markdown_escape(description)}_", ""])
    if url:
        lines.extend([f"Fonte: [Wikipédia]({url})", ""])
    else:
        lines.extend(["Fonte: Wikipédia", ""])
    for level, item in blocks:
        if level:
            lines.append("#" * level + " " + _markdown_escape(item))
        else:
            lines.append(_markdown_escape(item))
        lines.append("")
    lines.extend(["---", "", "_Exportado com TermPedia_"])
    return "\n".join(lines) + "\n"


def cmd_export(app: App, tokens: Sequence[str]) -> int:
    """Exporta um artigo em Markdown (padrão) ou HTML, limpo para pipe/arquivo."""
    fmt = "md"
    copy_only = False
    rest: list[str] = []
    for token in tokens:
        lowered = token.strip().casefold()
        if lowered in {"--copiar", "copiar", "--copy", "copy"}:
            copy_only = True
        elif not rest and lowered in {"md", "markdown"}:
            fmt = "md"
        elif not rest and lowered == "html":
            fmt = "html"
        else:
            rest.append(token)

    # Em pipe, avisos de resolução poluíriam o arquivo exportado; eles vão
    # para um rascunho descartado. Em terminal interativo os prompts aparecem.
    real_stream = app.ui.stream
    suppressed = not app.interactive
    if suppressed:
        from io import StringIO

        app.ui.stream = StringIO()  # type: ignore[assignment]
    try:
        article, lang = _last_or_subject(app, rest)
        app.api.lang = lang
        try:
            full_text = app.api.full_text(article.title)
        except WikipediaError:
            full_text = article.extract or ""
        if not full_text.strip():
            if not article.extract:
                try:
                    article = app.api.summary(article.title)
                    full_text = article.extract or ""
                except WikipediaError:
                    full_text = ""
        if not full_text.strip():
            raise WikipediaError(
                "Este artigo ainda não tem texto para exportar.",
                hint="Tente outro artigo.",
            )
        document = _build_export(article, full_text, fmt, lang)
        app.last_article = article
        app.record_view(article)
        saved = _persist(app)
    finally:
        if suppressed:
            app.ui.stream = real_stream
    if not saved and app.interactive:
        app.ui.warning("O artigo foi exportado, mas não consegui salvar o histórico.")
    if copy_only:
        if _clipboard_copy(document):
            app.ui.success("Artigo copiado para a área de transferência.")
            return EXIT_OK
        app.ui.warning(
            "Não encontrei uma ferramenta de área de transferência "
            "(wl-copy, xclip ou pbcopy)."
        )
    app.ui.write(document, end="")
    return EXIT_OK


def _article_for_web(app: App, tokens: Sequence[str]) -> Article:
    if tokens:
        subject = _clean_subject(tokens)
        return _resolve_topic(app, subject)
    if app.last_article is not None:
        return app.last_article
    entry = app.last_viewed()
    if entry is None:
        raise WikipediaError(
            "Ainda não há nenhum artigo para abrir.",
            hint="Informe um assunto ou abra um artigo primeiro.",
        )
    return app.article_from_entry(entry)


def cmd_web(app: App, tokens: Sequence[str]) -> int:
    article = _article_for_web(app, tokens)
    url = article.url.strip()
    if not url:
        slug = quote(article.title.replace(" ", "_"), safe="")
        url = f"https://{article.lang}.wikipedia.org/wiki/{slug}"
    if not app.open_url(url):
        raise WikipediaError(
            "Não consegui abrir o navegador.",
            hint=f"Abra manualmente: {url}",
        )
    app.ui.success(f"Artigo aberto no navegador: {article.title}")
    app.ui.hint(url)
    app.last_article = article
    app.record_view(article)
    if not _persist(app):
        app.ui.warning("Não consegui registrar esta abertura no histórico.")
    return EXIT_OK


def _entry_meta(entry: dict[str, Any], *, favorite: bool = False) -> str:
    stamp = entry.get("favoritado_em") if favorite else entry.get("visto_em")
    date = format_relative_date(stamp)
    lang = language_name(str(entry.get("idioma") or "pt"))
    if date:
        return f"{date}  ·  {lang}"
    return lang


def _open_entry(app: App, entry: dict[str, Any]) -> int:
    lang = str(entry.get("idioma") or app.lang)
    title = str(entry.get("titulo") or "")
    app.ui.info(f"Abrindo: {title}")
    article = _resolve_topic(app, title, lang=lang)
    return _show_article(app, article)


def _parse_index(value: str, length: int) -> int:
    try:
        number = int(value)
    except ValueError as exc:
        raise UsageError("Digite um número válido.") from exc
    if not 1 <= number <= length:
        raise UsageError(f"Escolha um número entre 1 e {length}.")
    return number - 1


def _browse_entries(
    app: App,
    entries: Sequence[tuple[int, dict[str, Any]]],
    title: str,
) -> Optional[dict[str, Any]]:
    """Abre seletor por setas quando há TTY real; senão devolve None."""
    if not entries or not _navigator_available(app):
        return None
    nav = Navigator(
        list(entries),
        title=title,
        stdin=app.ui.stdin,
        stdout=app.ui.stream,
        unicode=app.ui.unicode,
        match=lambda item, text: fold(text) in fold(
            f"{item[1].get('titulo', '')} {item[1].get('descricao', '')}"
        ),
        render=lambda item, number: (
            f"{item[0]:>3}. {item[1].get('titulo', '')}"
            f"  —  {format_relative_date(item[1].get('visto_em'))}"
        ),
        footer="Enter abrir artigo",
    )
    selected = nav.run()
    return entries[selected][1] if selected is not None else None


def cmd_history(app: App, tokens: Sequence[str]) -> int:
    entries = app.data.get("historico", [])
    if not isinstance(entries, list):
        entries = []
    if len(tokens) == 1 and tokens[0].isdigit():
        if not entries:
            raise WikipediaError(
                "Seu histórico está vazio.",
                hint="Abra um artigo para começar.",
            )
        index = _parse_index(tokens[0], len(entries))
        return _open_entry(app, entries[index])

    query = sanitize_text(_join(tokens), single_line=True).strip()
    needle = fold(query)
    shown: list[tuple[int, dict[str, Any]]] = []
    for index, entry in enumerate(entries, start=1):
        if not isinstance(entry, dict):
            continue
        haystack = fold(f"{entry.get('titulo', '')} {entry.get('descricao', '')}")
        if needle and needle not in haystack:
            continue
        shown.append((index, entry))

    meta = f"{len(entries)} artigos"
    if query:
        meta = f"{len(shown)} de {len(entries)}"
    app.ui.section("Histórico", meta)
    if not entries:
        app.ui.info("Nenhum artigo visto ainda.")
        app.ui.hint("Digite um assunto ou use 'aleatorio' para começar.")
        return EXIT_OK
    if not shown:
        app.ui.info(f"Nenhum artigo corresponde a “{query}”.")
        return EXIT_OK
    for index, entry in shown:
        app.ui.list_item(
            str(index),
            str(entry.get("titulo", "")),
            meta=_entry_meta(entry),
        )
    picked = _browse_entries(app, shown, "Histórico")
    if picked is not None:
        return _open_entry(app, picked)
    app.ui.hint("Use 'historico <número>' para reabrir um artigo.")
    return EXIT_OK


def cmd_favorites(app: App, tokens: Sequence[str]) -> int:
    favorites = app.data.get("favoritos", [])
    if not isinstance(favorites, list):
        favorites = []
    if len(tokens) == 1 and tokens[0].isdigit():
        if not favorites:
            raise WikipediaError(
                "Você ainda não tem favoritos.",
                hint="Use 'favoritar' depois de abrir um artigo.",
            )
        index = _parse_index(tokens[0], len(favorites))
        return _open_entry(app, favorites[index])

    query = sanitize_text(_join(tokens), single_line=True).strip()
    needle = fold(query)
    shown: list[tuple[int, dict[str, Any]]] = []
    for index, entry in enumerate(favorites, start=1):
        if not isinstance(entry, dict):
            continue
        haystack = fold(f"{entry.get('titulo', '')} {entry.get('descricao', '')}")
        if needle and needle not in haystack:
            continue
        shown.append((index, entry))

    meta = f"{len(favorites)} artigos"
    if query:
        meta = f"{len(shown)} de {len(favorites)}"
    app.ui.section("Favoritos", meta)
    if not favorites:
        app.ui.info("Nenhum favorito ainda.")
        app.ui.hint("Abra um artigo e use 'favoritar' para guardar aqui.")
        return EXIT_OK
    if not shown:
        app.ui.info(f"Nenhum favorito corresponde a “{query}”.")
        return EXIT_OK
    for index, entry in shown:
        app.ui.list_item(
            str(index),
            str(entry.get("titulo", "")),
            meta=_entry_meta(entry, favorite=True),
        )
    picked = _browse_entries(app, shown, "Favoritos")
    if picked is not None:
        return _open_entry(app, picked)
    app.ui.hint("Use 'favoritos <número>' para abrir ou 'desfavoritar <número>'.")
    return EXIT_OK


def _favorite_article(app: App, tokens: Sequence[str]) -> Article:
    if tokens:
        subject = _clean_subject(tokens)
        return _resolve_topic(app, subject)
    if app.last_article is not None:
        return app.last_article
    entry = app.last_viewed()
    if entry is None:
        raise WikipediaError(
            "Ainda não há um último artigo para favoritar.",
            hint="Informe um assunto ou abra um artigo primeiro.",
        )
    return app.article_from_entry(entry)


def cmd_favorite(app: App, tokens: Sequence[str]) -> int:
    article = _favorite_article(app, tokens)
    favorites = app.data.get("favoritos", [])
    already = any(
        isinstance(item, dict)
        and fold(str(item.get("titulo", ""))) == fold(article.title)
        for item in favorites
    ) if isinstance(favorites, list) else False
    entry = article_entry(
        article.title,
        article.description,
        article.url,
        article.lang or app.lang,
    )
    add_favorite(app.data, entry)
    if not _persist(app):
        return EXIT_ERROR
    if already:
        app.ui.success(f"Favorito atualizado: {article.title}")
    else:
        app.ui.success(f"Favoritado: {article.title}")
    return EXIT_OK


def cmd_unfavorite(app: App, tokens: Sequence[str]) -> int:
    favorites = app.data.get("favoritos", [])
    if not isinstance(favorites, list) or not favorites:
        raise WikipediaError(
            "Você ainda não tem favoritos.",
            hint="Use 'favoritar' para guardar um artigo.",
        )
    index = -1
    label = ""
    if not tokens:
        entry = app.last_viewed()
        if entry is None:
            raise WikipediaError("Não há um último artigo visto.")
        label = str(entry.get("titulo", ""))
        index, _ = find_favorite(app.data, label)
    elif len(tokens) == 1 and tokens[0].isdigit():
        index = _parse_index(tokens[0], len(favorites))
        label = str(favorites[index].get("titulo", ""))
    else:
        label = _clean_subject(tokens)
        index, _ = find_favorite(app.data, label)
    if index < 0 or index >= len(favorites):
        raise WikipediaError(
            f"“{label}” não está nos favoritos.",
            hint="Use 'favoritos' para ver a lista.",
        )
    removed = remove_favorite(app.data, index)
    if not _persist(app):
        return EXIT_ERROR
    title = str(removed.get("titulo", label)) if removed else label
    app.ui.success(f"Removido dos favoritos: {title}")
    return EXIT_OK


def _print_shortcuts(app: App, query: str = "") -> int:
    shortcuts = app.data.get("atalhos", {})
    if not isinstance(shortcuts, dict):
        shortcuts = {}
    needle = fold(query)
    items = [
        (name, str(subject))
        for name, subject in sorted(shortcuts.items())
        if not needle or needle in fold(f"{name} {subject}")
    ]
    meta = f"{len(items)} de {len(shortcuts)}" if query else f"{len(shortcuts)} atalhos"
    app.ui.section("Atalhos", meta)
    if not items:
        if query:
            app.ui.info(f"Nenhum atalho corresponde a “{query}”.")
        else:
            app.ui.info("Nenhum atalho cadastrado.")
        return EXIT_OK
    arrow = app.ui.symbol("→", "->")
    for name, subject in items:
        app.ui.write(
            "  "
            + app.ui.style(name, "cyan", "bold")
            + f"  {arrow}  "
            + subject
        )
    app.ui.hint("Crie com 'atalhos add <nome> <assunto>'.")
    return EXIT_OK


def cmd_shortcuts(app: App, tokens: Sequence[str]) -> int:
    if tokens and tokens[0].casefold() == "add":
        if len(tokens) < 3:
            raise UsageError("Uso: atalhos add <nome> <assunto>")
        try:
            name = validate_shortcut_name(tokens[1])
        except ValidationError as exc:
            raise UsageError(str(exc)) from exc
        try:
            subject = sanitize_title(_join(tokens[2:]))
        except ValidationError as exc:
            raise UsageError(str(exc)) from exc
        shortcuts = app.data.setdefault("atalhos", {})
        if not isinstance(shortcuts, dict):
            shortcuts = {}
            app.data["atalhos"] = shortcuts
        existed = name in shortcuts
        shortcuts[name] = subject
        if not _persist(app):
            return EXIT_ERROR
        action = "Atualizado" if existed else "Criado"
        app.ui.success(f"{action} atalho “{name}” → {subject}")
        return EXIT_OK
    if tokens and tokens[0].casefold() == "remover":
        if len(tokens) < 2:
            raise UsageError("Uso: atalhos remover <nome>")
        name = tokens[1].strip().casefold()
        shortcuts = app.data.get("atalhos", {})
        if not isinstance(shortcuts, dict) or name not in shortcuts:
            raise WikipediaError(f"O atalho “{name}” não existe.")
        del shortcuts[name]
        if not _persist(app):
            return EXIT_ERROR
        app.ui.success(f"Atalho “{name}” removido.")
        return EXIT_OK
    if tokens and tokens[0].casefold() in {"listar", "list"}:
        tokens = tokens[1:]
    query = sanitize_text(_join(tokens), single_line=True).strip()
    return _print_shortcuts(app, query)


_CONFIG_KEYS = {
    "idioma": "idioma",
    "lang": "idioma",
    "language": "idioma",
    "tamanho": "tamanho",
    "tamanho-imagem": "tamanho",
    "cores": "cores",
    "paleta": "cores",
    "imagem": "imagem",
    "modo-imagem": "imagem",
    "render": "render",
    "renderizador": "render",
    "dither": "dither",
    "resumo": "resumo",
    "tamanho-resumo": "resumo",
    "tema": "tema",
    "theme": "tema",
    "animacoes": "animacoes",
    "animações": "animacoes",
    "animations": "animacoes",
}


def _apply_config_value(app: App, key: str, value: str) -> str:
    config = app.config
    if key == "idioma":
        config["idioma"] = validate_language(value)
    elif key == "tamanho":
        config["tamanho"] = validate_width(value)
    elif key == "cores":
        config["cores"] = validate_colors(value)
    elif key == "imagem":
        config["imagem"] = normalize_image_mode(value)
    elif key == "render":
        config["render"] = normalize_render_mode(value)
    elif key == "dither":
        config["dither"] = normalize_toggle(value)
    elif key == "resumo":
        config["resumo"] = normalize_summary_size(value)
    elif key == "tema":
        config["tema"] = theme_name(value)
        app.ui.set_theme(config["tema"])
    elif key == "animacoes":
        config["animacoes"] = normalize_toggle(value)
        if not config["animacoes"]:
            app.ui.animations = False
        elif (
            app.ui.interactive
            and app.ui.env.get("TERM", "").strip().casefold() != "dumb"
            and "NO_COLOR" not in app.ui.env
        ):
            app.ui.animations = True
    else:
        raise UsageError(
            "Configuração desconhecida. Use idioma, tamanho, cores, imagem, "
            "render, dither, resumo, tema ou animacoes."
        )
    app.data["config"] = config
    app.save()
    return str(config[key])


def _print_config(app: App) -> None:
    config = app.config
    app.ui.section("Configurações", "preferências locais")
    app.ui.write(f"  idioma          {config['idioma']} ({language_name(config['idioma'])})")
    app.ui.write(f"  tamanho         {config['tamanho']} colunas")
    app.ui.write(f"  cores           {config['cores']}")
    app.ui.write(f"  imagem          {config['imagem']}")
    app.ui.write(f"  render          {config['render']}")
    app.ui.write(f"  dither          {'on' if config['dither'] else 'off'}")
    app.ui.write(f"  resumo          {summary_label(config['resumo'])}")
    app.ui.write(f"  tema            {config['tema']}")
    app.ui.write(f"  animações       {'on' if config['animacoes'] else 'off'}")
    app.ui.hint(
        "Altere com 'config idioma en', 'config tamanho 48', 'config cores 32', "
        "'config imagem ascii', 'config render braille', 'config dither on' ou "
        "'config tema neon'."
    )


def _config_menu(app: App) -> int:
    if not app.interactive:
        _print_config(app)
        return EXIT_OK
    while True:
        config = app.config
        app.ui.section("Configurações", "preferências locais")
        rows = (
            ("1", "idioma", f"{config['idioma']} ({language_name(config['idioma'])})"),
            ("2", "tamanho", f"{config['tamanho']} colunas"),
            ("3", "cores", str(config["cores"])),
            ("4", "imagem", str(config["imagem"])),
            ("5", "resumo", summary_label(config["resumo"])),
            ("6", "render", str(config["render"])),
            ("7", "dither", "on" if config["dither"] else "off"),
            ("8", "tema", str(config["tema"])),
            ("9", "animações", "on" if config["animacoes"] else "off"),
        )
        for number, label, value in rows:
            app.ui.write(
                f"  {number}  {label:<10} {app.ui.style(value, 'cyan')}"
            )
        app.ui.blank()
        app.ui.hint("Enter/0 volta ao menu.")
        answer = app.ui.ask("  O que deseja alterar? ").strip()
        if not answer or answer in {"0", "q"}:
            return EXIT_OK
        keys = {
            "1": "idioma",
            "2": "tamanho",
            "3": "cores",
            "4": "imagem",
            "5": "resumo",
            "6": "render",
            "7": "dither",
            "8": "tema",
            "9": "animacoes",
        }
        key = keys.get(answer)
        if key is None:
            app.ui.warning("Escolha uma opção de 1 a 9.")
            continue
        hints = {
            "idioma": "Novo idioma (ex.: pt, en, es): ",
            "tamanho": "Novo tamanho (16-96): ",
            "cores": "Nova paleta (4-64): ",
            "imagem": "Modo (auto, cores, ascii, desligada): ",
            "resumo": "Tamanho do resumo (curto, medio, longo): ",
            "render": "Renderizador (auto, blocos, braille, ascii): ",
            "dither": "Dither (on/off): ",
            "tema": "Tema (xp, escuro, claro, mono, neon): ",
            "animacoes": "Animações (on/off): ",
        }
        value = app.ui.ask("  " + hints[key]).strip()
        if not value:
            continue
        try:
            shown = _apply_config_value(app, key, value)
        except (UsageError, ValueError) as exc:
            app.ui.error(str(exc))
            continue
        except DataError as exc:
            app.ui.error(str(exc))
            continue
        app.ui.success(f"Configuração atualizada: {key} = {shown}")
        app.ui.blank()


def cmd_config(app: App, tokens: Sequence[str]) -> int:
    if not tokens:
        return _config_menu(app)
    key = _CONFIG_KEYS.get(tokens[0].strip().casefold())
    if key is None:
        raise UsageError(
            "Uso: config [idioma|tamanho|cores|imagem|resumo] <valor>"
        )
    if len(tokens) < 2:
        raise UsageError(f"Informe um valor para configurar {key}.")
    value = _join(tokens[1:])
    try:
        shown = _apply_config_value(app, key, value)
    except (ValidationError, ValueError) as exc:
        raise UsageError(str(exc)) from exc
    app.ui.success(f"Configuração atualizada: {key} = {shown}")
    return EXIT_OK


def _format_bytes(total: int) -> str:
    if total >= 1024 * 1024:
        return f"{total / (1024 * 1024):.1f} MB"
    if total >= 1024:
        return f"{total / 1024:.0f} KB"
    return f"{total} B"


def cmd_stats(app: App, tokens: Sequence[str]) -> int:
    """Resumo dos dados locais: contagens, cache e artigos mais lidos."""
    if tokens:
        raise UsageError("O comando 'stats' não recebe argumentos.")
    history = app.data.get("historico", []) if isinstance(app.data.get("historico", []), list) else []
    favorites = app.data.get("favoritos", []) if isinstance(app.data.get("favoritos", []), list) else []
    shortcuts = app.data.get("atalhos", {}) if isinstance(app.data.get("atalhos", {}), dict) else {}
    cache_files = 0
    cache_bytes = 0
    try:
        cache_dir = app.store.cache_dir
        if cache_dir.exists():
            for item in cache_dir.rglob("*"):
                if item.is_file():
                    cache_files += 1
                    cache_bytes += item.stat().st_size
    except OSError:
        pass
    top: dict[str, int] = {}
    for entry in history:
        if not isinstance(entry, dict):
            continue
        title = str(entry.get("titulo", "")).strip()
        if not title:
            continue
        try:
            frequency = max(1, int(entry.get("frequencia", 1) or 1))
        except (TypeError, ValueError, OverflowError):
            frequency = 1
        top[title] = max(top.get(title, 0), frequency)
    ranked = sorted(top.items(), key=lambda item: (-item[1], item[0].casefold()))[:3]
    config = app.config
    app.ui.section("Estatísticas", "seus dados locais")
    app.ui.write(f"  artigos lidos    {len(history)}")
    app.ui.write(f"  favoritos        {len(favorites)}")
    app.ui.write(f"  atalhos          {len(shortcuts)}")
    app.ui.write(f"  cache            {cache_files} arquivo(s) · {_format_bytes(cache_bytes)}")
    app.ui.write(f"  idioma / tema    {config.get('idioma', 'pt')} / {config.get('tema', 'xp')}")
    if ranked:
        app.ui.blank()
        app.ui.write("  " + app.ui.style("MAIS LIDOS", "accent", "bold"))
        for title, frequency in ranked:
            app.ui.write(f"    {truncate(title, 44)} — {frequency}x")
    app.ui.hint("Tudo fica só no seu computador :)")
    return EXIT_OK


def cmd_backup(app: App, tokens: Sequence[str]) -> int:
    """Copia o data.json atual para backups/ com carimbo de data/hora."""
    if tokens:
        raise UsageError("O comando 'backup' não recebe argumentos.")
    if not _persist(app):
        return EXIT_ERROR
    backups = app.store.data_dir / "backups"
    try:
        backups.mkdir(parents=True, exist_ok=True)
        target = backups / f"data-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
        shutil.copy2(app.store.path, target)
    except OSError as exc:
        raise DataError(f"Não consegui salvar a cópia: {exc}") from exc
    app.ui.success(f"Cópia dos seus dados salva em {target}")
    return EXIT_OK


def cmd_clear(app: App, tokens: Sequence[str]) -> int:
    if len(tokens) > 1:
        raise UsageError("Uso: limpar [sim]")
    confirmed = bool(tokens and tokens[0].casefold() in {"sim", "s"})
    if tokens and not confirmed:
        raise UsageError("Uso: limpar [sim]")
    if not confirmed:
        if not app.interactive:
            raise UsageError("Para confirmar sem interação, use 'limpar sim'.")
        answer = app.ui.ask(
            "  Isso apagará o histórico e o cache de imagens. Continuar? [s/N] "
        ).strip().casefold()
        if answer not in {"s", "sim", "y", "yes"}:
            app.ui.info("Nada foi apagado.")
            return EXIT_OK
    app.data["historico"] = []
    if not _persist(app):
        return EXIT_ERROR
    try:
        removed = app.store.clear_cache()
    except DataError as exc:
        app.ui.warning(str(exc))
        removed = 0
    app.last_article = None
    app.article_displayed = False
    suffix = f" ({removed} arquivo(s) de cache)" if removed else ""
    app.ui.success(f"Histórico e cache apagados{suffix}.")
    app.ui.hint("Favoritos, atalhos e configurações foram preservados.")
    return EXIT_OK


def print_help(ui: Any) -> None:
    """Ajuda completa, usada pela CLI e pelo comando 'ajuda'."""
    ui.banner()
    ui.section("Como usar")
    ui.write(f"  {APP_NAME} <assunto>")
    ui.write(f"  {TAGLINE}")
    ui.blank()
    ui.section("Comandos")
    for command, aliases, description in COMMANDS:
        left = command
        if aliases:
            left += f"  ({aliases})"
        ui.write(f"  {ui.style(left, 'cyan')}")
        ui.write(f"      {description}")
    ui.section("Opções globais")
    options = (
        ("-h, --help", "mostra esta ajuda"),
        ("-v, -V, --version", "mostra a versão"),
        ("--no-color", "desativa cores"),
        ("--lang <código>", "usa outro idioma nesta execução"),
        ("--tamanho <16-96>", "largura da pixel art"),
        ("--cores <4-64>", "quantidade de cores"),
        ("--dither", "ativar dithering na quantização"),
        ("--sem-imagem", "não mostrar imagem"),
        ("--ascii", "mostrar imagem em ASCII"),
        ("--tema <nome>", "xp, escuro, claro, mono ou neon"),
        ("--render <modo>", "auto, blocos, braille ou ascii"),
        ("--sem-animacoes", "desliga animações nesta execução"),
        ("--", "trata o restante como assunto literal"),
    )
    for option, description in options:
        ui.write(f"  {ui.style(option, 'cyan'):<28} {description}")
    ui.section("Exemplos")
    ui.write("  termpedia gato")
    ui.write('  termpedia "Albert Einstein"')
    ui.write("  termpedia en:cat")
    ui.write("  termpedia buscar gato")
    ui.write("  termpedia exportar gato > artigo.md")
    ui.write("  termpedia --tema neon --render braille gato")
    ui.write("  termpedia historico gato")
    ui.write("  termpedia atalhos add br Brasil")
    ui.write("  termpedia config cores 32")
    ui.blank()
    ui.hint("Dados apenas locais. A única rede usada é a API da Wikipédia.")
    ui.blank()


def cmd_help(app: App, tokens: Sequence[str]) -> int:
    if tokens:
        raise UsageError("O comando 'ajuda' não recebe argumentos.")
    print_help(app.ui)
    return EXIT_OK


def cmd_version(app: App, tokens: Sequence[str]) -> int:
    if tokens:
        raise UsageError("O comando 'versao' não recebe argumentos.")
    app.ui.write(f"{APP_NAME} {VERSION}")
    return EXIT_OK


_HANDLERS = {
    "buscar": cmd_search,
    "aleatorio": cmd_random,
    "ler": cmd_read,
    "exportar": cmd_export,
    "web": cmd_web,
    "historico": cmd_history,
    "favoritos": cmd_favorites,
    "favoritar": cmd_favorite,
    "desfavoritar": cmd_unfavorite,
    "atalhos": cmd_shortcuts,
    "config": cmd_config,
    "stats": cmd_stats,
    "backup": cmd_backup,
    "limpar": cmd_clear,
    "ajuda": cmd_help,
    "versao": cmd_version,
}


def dispatch(app: App, argv: Sequence[str], *, literal: bool = False) -> int:
    """Roteia um comando e converte falhas esperadas em mensagens."""
    app.article_displayed = False
    if not argv:
        raise UsageError("Digite um assunto ou um comando. Use 'ajuda' para ver tudo.")
    if literal:
        return cmd_article(app, argv, literal=True)
    command = ALIAS_TO_COMMAND.get(argv[0].strip().casefold())
    try:
        if command is None:
            return cmd_article(app, argv)
        handler = _HANDLERS[command]
        return handler(app, argv[1:])
    except UserCancelled:
        app.ui.info("Nada foi aberto.")
        return EXIT_OK
    except WikipediaError as exc:
        app.ui.error(exc.message)
        if exc.hint:
            app.ui.hint(exc.hint)
        return EXIT_ERROR
    except DataError as exc:
        app.ui.error(str(exc))
        return EXIT_ERROR
    except UsageError as exc:
        app.ui.error(str(exc))
        return EXIT_USAGE
