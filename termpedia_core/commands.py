"""Comandos, roteamento e ações compartilhadas entre CLI e menu."""

from __future__ import annotations

import os
from typing import Any, Iterable, Optional, Sequence
from urllib.parse import quote

from . import pixel
from .app import App
from .api import (
    Article,
    NotFoundError,
    SearchResult,
    WikipediaError,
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
from .settings import (
    language_name,
    normalize_image_mode,
    normalize_summary_size,
    summary_label,
    validate_colors,
    validate_language,
    validate_width,
)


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


def _display_results(app: App, results: Sequence[SearchResult], title: str) -> None:
    item_word = "resultado" if len(results) == 1 else "resultados"
    app.ui.section(title, f"{len(results)} {item_word}")
    for index, result in enumerate(results, start=1):
        meta = result.description
        app.ui.list_item(str(index), result.title, meta=meta, accent=True)


def _choose_result(
    app: App,
    results: Sequence[SearchResult],
    prompt: str = "  Escolha um número (Enter cancela): ",
) -> Optional[SearchResult]:
    if not results:
        return None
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


def _resolve_topic(
    app: App,
    subject: str,
    *,
    lang: Optional[str] = None,
) -> Article:
    """Resolve título exato, fallback de busca e desambiguação."""
    app.api.lang = lang or app.lang
    try:
        article = app.api.summary(subject)
    except NotFoundError:
        results = app.api.search(subject, limit=5)
        if not results:
            raise WikipediaError(
                f"Nenhum artigo encontrado para “{subject}”.",
                hint="Tente outro termo ou use 'buscar <termo>'.",
            )
        if len(results) == 1:
            app.ui.warning(f"Mostrando: {results[0].title}")
            article = app.api.summary(results[0].title)
        else:
            app.ui.warning("Não encontrei esse título exato. Talvez você procure:")
            _display_results(app, results, "Resultados")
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


def _image_render_mode(app: App) -> str:
    mode = app.image_mode
    if mode == "desligada":
        return "desligada"
    if mode == "ascii":
        return "none"
    return app.ui.color_mode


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
                    image_lines = pixel.render_pixel_art(image, _image_render_mode(app))
                    image_width = image.width

    summary = article.extract.strip() or article.description.strip()
    if not summary:
        summary = "Este artigo ainda não tem um resumo em texto."
    summary = _truncate_summary(summary, app.summary_limit)

    app.ui.article(
        article.title,
        summary,
        description=article.description,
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


def cmd_search(app: App, tokens: Sequence[str]) -> int:
    query = _clean_query(tokens)
    app.api.lang = app.lang
    results = app.api.search(query, limit=5)
    if not results:
        app.ui.warning(f"Nenhum resultado encontrado para “{query}”.")
        app.ui.hint("Tente outro termo ou confira a grafia.")
        return EXIT_ERROR
    _display_results(app, results, f'Busca por "{query}"')
    if not app.interactive:
        app.ui.hint(
            "Para escolher um resultado, execute em um terminal interativo."
        )
        return EXIT_OK
    chosen = _choose_result(app, results)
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
    "resumo": "resumo",
    "tamanho-resumo": "resumo",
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
    elif key == "resumo":
        config["resumo"] = normalize_summary_size(value)
    else:
        raise UsageError(
            "Configuração desconhecida. Use idioma, tamanho, cores, imagem ou resumo."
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
    app.ui.write(f"  resumo          {summary_label(config['resumo'])}")
    app.ui.hint(
        "Altere com 'config idioma en', 'config tamanho 48', "
        "'config cores 32', 'config imagem ascii' ou 'config resumo longo'."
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
        keys = {"1": "idioma", "2": "tamanho", "3": "cores", "4": "imagem", "5": "resumo"}
        key = keys.get(answer)
        if key is None:
            app.ui.warning("Escolha uma opção de 1 a 5.")
            continue
        hints = {
            "idioma": "Novo idioma (ex.: pt, en, es): ",
            "tamanho": "Novo tamanho (16-96): ",
            "cores": "Nova paleta (4-64): ",
            "imagem": "Modo (auto, cores, ascii, desligada): ",
            "resumo": "Tamanho do resumo (curto, medio, longo): ",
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
        ("--", "trata o restante como assunto literal"),
    )
    for option, description in options:
        ui.write(f"  {ui.style(option, 'cyan'):<28} {description}")
    ui.section("Exemplos")
    ui.write("  termpedia gato")
    ui.write('  termpedia "Albert Einstein"')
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
    "web": cmd_web,
    "historico": cmd_history,
    "favoritos": cmd_favorites,
    "favoritar": cmd_favorite,
    "desfavoritar": cmd_unfavorite,
    "atalhos": cmd_shortcuts,
    "config": cmd_config,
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
