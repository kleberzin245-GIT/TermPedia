"""Constantes públicas, padrões e tabelas de comandos do TermPedia."""

from __future__ import annotations

import re

APP_NAME = "TermPedia"
VERSION = "1.1.0"
TAGLINE = "A Wikipédia no seu terminal, em pixel art."
DESCRIPTION = TAGLINE
PROJECT_URL = "https://github.com/kleberzin245-GIT/TermPedia"
USER_AGENT = f"{APP_NAME}/{VERSION} ({PROJECT_URL})"

DATA_DIR_ENV = "TERMPEDIA_DATA_DIR"
DEBUG_ENV = "TERMPEDIA_DEBUG"
OFFLINE_ENV = "TERMPEDIA_OFFLINE"

DATA_FILE_NAME = "data.json"
CACHE_DIR_NAME = "cache"
CACHE_LIMIT = 50
MAX_HISTORY = 200
MAX_FAVORITES = 200
MAX_TITLE_LENGTH = 300
MAX_SHORTCUT_LENGTH = 20

DEFAULT_LANG = "pt"
LANGUAGE_PATTERN = re.compile(r"^[a-z]{2,3}(?:-[a-z]{2,4})?$")
LANGUAGES = {
    "pt": "português",
    "en": "inglês",
    "es": "espanhol",
    "fr": "francês",
    "de": "alemão",
    "it": "italiano",
    "nl": "neerlandês",
    "pl": "polonês",
    "ru": "russo",
    "uk": "ucraniano",
    "ja": "japonês",
    "zh": "chinês",
    "ar": "árabe",
    "tr": "turco",
    "sv": "sueco",
    "fa": "persa",
    "ca": "catalão",
    "eo": "esperanto",
}

HTTP_TIMEOUT = 10
MAX_DOWNLOAD_BYTES = 5 * 1024 * 1024
MAX_PIXEL_WIDTH = 96
MIN_PIXEL_WIDTH = 16
DEFAULT_PIXEL_WIDTH = 40
MAX_PIXEL_HEIGHT = 48
MAX_COLORS = 64
MIN_COLORS = 4
DEFAULT_COLORS = 24
SATURATION_FACTOR = 1.15
CONTRAST_FACTOR = 1.15
ASCII_RAMP = " .:-=+*#%@"

IMAGE_MODES = ("auto", "cores", "ascii", "desligada")
IMAGE_MODE_LABELS = {
    "auto": "automático",
    "cores": "cores",
    "ascii": "ASCII",
    "desligada": "desligada",
}
IMAGE_MODE_ALIASES = {
    "auto": "auto",
    "automatico": "auto",
    "automático": "auto",
    "cores": "cores",
    "cor": "cores",
    "color": "cores",
    "colorido": "cores",
    "ascii": "ascii",
    "texto": "ascii",
    "desligada": "desligada",
    "desligado": "desligada",
    "off": "desligada",
    "nenhuma": "desligada",
}

RENDER_MODES = ("auto", "blocos", "braille", "ascii")
RENDER_MODE_LABELS = {
    "auto": "automático",
    "blocos": "blocos ▀",
    "braille": "braille",
    "ascii": "ASCII",
}
RENDER_MODE_ALIASES = {
    "auto": "auto",
    "automatico": "auto",
    "automático": "auto",
    "blocos": "blocos",
    "bloco": "blocos",
    "blocks": "blocos",
    "meio-bloco": "blocos",
    "braille": "braille",
    "pontos": "braille",
    "ascii": "ascii",
    "texto": "ascii",
    "rampa": "ascii",
}

SUMMARY_SIZES = {"curto": 450, "medio": 1000, "longo": 2200}
SUMMARY_SIZE_LABELS = {
    "curto": "curto",
    "medio": "médio",
    "longo": "longo",
}

DEFAULT_CONFIG = {
    "idioma": DEFAULT_LANG,
    "tamanho": DEFAULT_PIXEL_WIDTH,
    "cores": DEFAULT_COLORS,
    "imagem": "auto",
    "render": "auto",
    "dither": False,
    "resumo": "medio",
    "tema": "xp",
    "animacoes": True,
}

DEFAULT_SHORTCUTS = {
    "sp": "São Paulo",
    "py": "Python (linguagem de programação)",
    "ia": "Inteligência artificial",
}

COMMANDS = (
    ("<assunto>", "", "Mostra o artigo com pixel art"),
    ("buscar <termo>", "pesquisar, search", "Busca e lista resultados"),
    ("aleatorio", "random, sorte", "Abre um artigo aleatório"),
    ("ler [assunto]", "", "Lê o artigo completo, paginado"),
    ("exportar [md|html] [assunto]", "export", "Exporta o artigo em Markdown ou HTML"),
    ("web [assunto]", "", "Abre o artigo no navegador"),
    ("historico [filtro|número]", "hist", "Lista ou reabre do histórico"),
    ("favoritos [filtro|número]", "fav, favs", "Lista ou abre favoritos"),
    ("favoritar [assunto]", "", "Favorita o último artigo ou um assunto"),
    ("desfavoritar [número|assunto]", "", "Remove um favorito"),
    ("atalhos [filtro]", "atalho", "Lista atalhos"),
    ("atalhos add <nome> <assunto>", "", "Cria ou atualiza um atalho"),
    ("atalhos remover <nome>", "", "Remove um atalho"),
    ("config", "configuracoes", "Abre as configurações"),
    ("config idioma <código>", "", "Define o idioma"),
    ("config tamanho <16-96>", "", "Define a largura da pixel art"),
    ("config cores <4-64>", "", "Define a paleta"),
    ("config render <modo>", "", "Define blocos, braille ou ASCII"),
    ("config dither <on|off>", "", "Liga ou desliga o dithering"),
    ("config tema <nome>", "", "Define xp, escuro, claro, mono ou neon"),
    ("config animacoes <on|off>", "", "Liga ou desliga animações"),
    ("stats", "estatisticas", "Estatísticas dos seus dados locais"),
    ("backup", "copia", "Copia seus dados para backups/"),
    ("limpar [sim]", "", "Apaga histórico e cache"),
    ("ajuda", "help, h, ?", "Mostra a ajuda"),
    ("versao", "version, v", "Mostra a versão"),
)

ALIASES = {
    "buscar": ("buscar", "pesquisar", "search"),
    "aleatorio": ("aleatorio", "random", "sorte"),
    "ler": ("ler",),
    "exportar": ("exportar", "export", "exporta"),
    "web": ("web",),
    "historico": ("historico", "hist"),
    "favoritos": ("favoritos", "fav", "favs"),
    "favoritar": ("favoritar",),
    "desfavoritar": ("desfavoritar",),
    "atalhos": ("atalhos", "atalho"),
    "config": ("config", "configuracoes"),
    "stats": ("stats", "estatisticas"),
    "backup": ("backup", "copia"),
    "limpar": ("limpar",),
    "ajuda": ("ajuda", "help", "h", "?"),
    "versao": ("versao", "version", "v"),
}

ALIAS_TO_COMMAND = {
    alias: command for command, aliases in ALIASES.items() for alias in aliases
}

RESERVED_NAMES = frozenset(ALIAS_TO_COMMAND) | frozenset(
    {"q", "0", "tela", "sair", "add", "remover", "sim", "s", "nao", "não"}
)

MENU_QUIT = frozenset({"q", "0", "sair"})
MENU_CLEAR = frozenset({"tela", "limpar tela", "redesenhar"})

EXIT_OK = 0
EXIT_ERROR = 1
EXIT_USAGE = 2

PILLOW_HINT = (
    "Pillow não está instalado; a pixel art fica indisponível. "
    "Instale com: python3 -m pip install Pillow"
)
