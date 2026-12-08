"""Validação e normalização das preferências do TermPedia."""

from __future__ import annotations

import unicodedata
from typing import Any, Mapping, Optional

from .constants import (
    DEFAULT_COLORS,
    DEFAULT_CONFIG,
    DEFAULT_LANG,
    DEFAULT_PIXEL_WIDTH,
    IMAGE_MODE_ALIASES,
    IMAGE_MODES,
    LANGUAGE_PATTERN,
    LANGUAGES,
    MAX_COLORS,
    MAX_PIXEL_WIDTH,
    MIN_COLORS,
    MIN_PIXEL_WIDTH,
    RENDER_MODE_ALIASES,
    RENDER_MODES,
    SUMMARY_SIZES,
    SUMMARY_SIZE_LABELS,
)


def _fold(value: str) -> str:
    decomposed = unicodedata.normalize("NFKD", value)
    return "".join(ch for ch in decomposed if not unicodedata.combining(ch)).casefold()


def validate_language(code: Any) -> str:
    """Valida um código de idioma como ``pt`` ou ``pt-br``."""
    if not isinstance(code, str):
        raise ValueError("O idioma deve ser um código curto, como pt ou en.")
    normalized = code.strip()
    if not LANGUAGE_PATTERN.fullmatch(normalized):
        raise ValueError(
            "Idioma inválido. Use letras minúsculas, de 2 a 3 caracteres "
            "(ex.: pt, en, es) e, se quiser, um sufixo com hífen (ex.: pt-br)."
        )
    return normalized


def language_name(code: str) -> str:
    """Nome amigável do idioma, com fallback para o próprio código."""
    try:
        normalized = validate_language(code)
    except ValueError:
        normalized = DEFAULT_LANG
    return LANGUAGES.get(normalized, normalized)


def validate_width(value: Any) -> int:
    """Valida a largura máxima da pixel art."""
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("O tamanho deve ser um número inteiro entre 16 e 96.") from exc
    if isinstance(value, bool) or not MIN_PIXEL_WIDTH <= number <= MAX_PIXEL_WIDTH:
        raise ValueError("O tamanho deve ficar entre 16 e 96.")
    return number


def validate_colors(value: Any) -> int:
    """Valida a quantidade de cores da paleta."""
    try:
        number = int(value)
    except (TypeError, ValueError) as exc:
        raise ValueError("O número de cores deve ser um inteiro entre 4 e 64.") from exc
    if isinstance(value, bool) or not MIN_COLORS <= number <= MAX_COLORS:
        raise ValueError("O número de cores deve ficar entre 4 e 64.")
    return number


def normalize_image_mode(value: Any) -> str:
    """Normaliza o modo de imagem para auto, cores, ascii ou desligada."""
    if not isinstance(value, str):
        raise ValueError("Modo de imagem inválido. Use auto, cores, ascii ou desligada.")
    normalized = _fold(value.strip())
    mode = IMAGE_MODE_ALIASES.get(normalized)
    if mode not in IMAGE_MODES:
        raise ValueError("Modo de imagem inválido. Use auto, cores, ascii ou desligada.")
    return mode


def normalize_summary_size(value: Any) -> str:
    """Normaliza o tamanho do resumo para curto, medio ou longo."""
    if not isinstance(value, str):
        raise ValueError("Tamanho do resumo inválido. Use curto, medio ou longo.")
    normalized = _fold(value.strip())
    if normalized not in SUMMARY_SIZES:
        raise ValueError("Tamanho do resumo inválido. Use curto, medio ou longo.")
    return normalized


def normalize_render_mode(value: Any) -> str:
    """Normaliza o renderizador da pixel art."""
    if not isinstance(value, str):
        raise ValueError("Renderizador inválido. Use auto, blocos, braille ou ascii.")
    normalized = _fold(value.strip())
    mode = RENDER_MODE_ALIASES.get(normalized, normalized)
    if mode not in RENDER_MODES:
        raise ValueError("Renderizador inválido. Use auto, blocos, braille ou ascii.")
    return mode


def normalize_toggle(value: Any) -> bool:
    """Interpreta on/off, sim/não ou booleano."""
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = _fold(value.strip())
        if normalized in {"on", "sim", "s", "1", "true", "ligado", "ligadas"}:
            return True
        if normalized in {"off", "nao", "não", "n", "0", "false", "desligado", "desligadas"}:
            return False
    raise ValueError("Use on/off (ou sim/não).")


def theme_name(value: Any) -> str:
    """Valida e normaliza um tema, rejeitando valores desconhecidos."""
    if not isinstance(value, str):
        raise ValueError("Tema desconhecido. Use xp, escuro, claro, mono ou neon.")
    key = _fold(value.strip())
    aliases = {
        "dark": "escuro",
        "light": "claro",
        "mono": "mono",
        "monocromatico": "mono",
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
    if key not in aliases:
        raise ValueError("Tema desconhecido. Use xp, escuro, claro, mono ou neon.")
    return aliases[key]


def summary_chars(size: str) -> int:
    """Retorna o limite de caracteres do resumo escolhido."""
    try:
        key = normalize_summary_size(size)
    except ValueError:
        key = "medio"
    return SUMMARY_SIZES[key]


def summary_label(size: str) -> str:
    """Rótulo em português do tamanho de resumo."""
    try:
        key = normalize_summary_size(size)
    except ValueError:
        key = "medio"
    return SUMMARY_SIZE_LABELS[key]


def sanitize_config(raw: Any) -> dict[str, Any]:
    """Mantém apenas preferências válidas, preenchendo o resto com padrões."""
    config = dict(DEFAULT_CONFIG)
    if not isinstance(raw, Mapping):
        return config

    validators = {
        "idioma": validate_language,
        "tamanho": validate_width,
        "cores": validate_colors,
        "imagem": normalize_image_mode,
        "render": normalize_render_mode,
        "dither": normalize_toggle,
        "resumo": normalize_summary_size,
        "tema": theme_name,
        "animacoes": normalize_toggle,
    }
    for key, validator in validators.items():
        if key not in raw:
            continue
        try:
            config[key] = validator(raw[key])
        except (TypeError, ValueError):
            pass
    return config


def default_config() -> dict[str, Any]:
    """Cópia das preferências padrão."""
    return dict(DEFAULT_CONFIG)


def current_language(config: Optional[Mapping[str, Any]] = None) -> str:
    """Idioma efetivo de uma configuração, com fallback seguro."""
    if not config:
        return DEFAULT_LANG
    try:
        return validate_language(config.get("idioma", DEFAULT_LANG))
    except ValueError:
        return DEFAULT_LANG


def default_image_width() -> int:
    """Largura padrão da pixel art."""
    return DEFAULT_PIXEL_WIDTH


def default_colors() -> int:
    """Paleta padrão."""
    return DEFAULT_COLORS
