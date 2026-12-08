"""Persistência local, sanitização, datas relativas e cache do TermPedia."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import tempfile
import time
import unicodedata
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping, Optional
from urllib.parse import urlparse

from .constants import (
    CACHE_LIMIT,
    DATA_DIR_ENV,
    DATA_FILE_NAME,
    DEFAULT_LANG,
    DEFAULT_SHORTCUTS,
    MAX_FAVORITES,
    MAX_HISTORY,
    MAX_SHORTCUT_LENGTH,
    MAX_TITLE_LENGTH,
    RESERVED_NAMES,
)
from .settings import default_config, sanitize_config, validate_language

API_CACHE_TTL = 24 * 60 * 60
API_CACHE_LIMIT = 200
API_CACHE_MAX_BYTES = 2 * 1024 * 1024

_OSC_RE = re.compile(r"\x1b\][^\x07]*(?:\x07|\x1b\\)", re.DOTALL)
_CSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
_ESC_RE = re.compile(r"\x1b(?:[@-_]|\[[^\x1b]*?[A-Za-z])")
_SHORTCUT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,19}$", re.ASCII)
_IMAGE_HOSTS = ("wikimedia.org", "wikipedia.org")
_ARTICLE_HOSTS = ("wikipedia.org",)


class DataError(Exception):
    """Falha ao ler ou gravar os dados locais."""


class ValidationError(ValueError):
    """Texto ou nome inválido para os dados do TermPedia."""


@dataclass
class LoadResult:
    """Resultado da leitura do arquivo de dados."""

    data: dict[str, Any]
    warning: Optional[str] = None


def default_data_dir(environ: Optional[Mapping[str, str]] = None) -> Path:
    """Diretório de dados, respeitando TERMPEDIA_DATA_DIR."""
    env = os.environ if environ is None else environ
    override = env.get(DATA_DIR_ENV, "").strip()
    if override:
        return Path(override).expanduser()
    return Path.home() / ".termpedia"


def default_data() -> dict[str, Any]:
    """Estrutura inicial de dados locais."""
    return {
        "versao_dados": 1,
        "historico": [],
        "favoritos": [],
        "atalhos": dict(DEFAULT_SHORTCUTS),
        "config": default_config(),
    }


def strip_ansi(text: str) -> str:
    """Remove sequências ANSI CSI/OSC e escapes isolados."""
    text = _OSC_RE.sub("", text)
    text = _CSI_RE.sub("", text)
    return _ESC_RE.sub("", text)


def sanitize_text(
    value: Any,
    limit: Optional[int] = None,
    *,
    single_line: bool = False,
) -> str:
    """Remove ANSI e caracteres de controle de qualquer texto exibido."""
    if value is None:
        return ""
    if not isinstance(value, str):
        value = str(value)
    text = value.replace("\r\n", "\n").replace("\r", "\n")
    text = strip_ansi(text)
    cleaned: list[str] = []
    for char in text:
        category = unicodedata.category(char)
        if char == "\n":
            cleaned.append(" " if single_line else "\n")
        elif char == "\t":
            cleaned.append(" ")
        elif category in {"Cc", "Cf", "Cs", "Co", "Cn"}:
            continue
        else:
            cleaned.append(char)
    text = "".join(cleaned)
    if single_line:
        text = " ".join(text.split())
    else:
        text = "\n".join(line.rstrip() for line in text.split("\n")).strip()
    if limit is not None and limit >= 0:
        text = text[:limit]
    return text


def sanitize_title(value: Any) -> str:
    """Valida e normaliza um título de artigo."""
    title = sanitize_text(value, single_line=True).strip()
    if not title:
        raise ValidationError("O assunto não pode ficar vazio.")
    if len(title) > MAX_TITLE_LENGTH:
        raise ValidationError(
            f"O assunto é longo demais (máximo de {MAX_TITLE_LENGTH} caracteres)."
        )
    return title


def fold(text: str) -> str:
    """Minúsculas e sem acentos, para filtros locais."""
    normalized = unicodedata.normalize("NFKD", text)
    return "".join(ch for ch in normalized if not unicodedata.combining(ch)).casefold()


def html_to_text(value: Any) -> str:
    """Remove tags simples e entidades HTML de trechos da busca."""
    if not isinstance(value, str):
        return ""
    text = re.sub(r"<[^>]*>", "", value)
    text = (
        text.replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
        .replace("&nbsp;", " ")
    )
    return sanitize_text(text, single_line=True)


def _host_allowed(url: str, domains: Iterable[str]) -> bool:
    try:
        parsed = urlparse(url)
    except ValueError:
        return False
    if parsed.scheme != "https" or not parsed.hostname:
        return False
    if parsed.username or parsed.password:
        return False
    if parsed.port not in (None, 443):
        return False
    host = parsed.hostname.casefold().rstrip(".")
    return any(host == domain or host.endswith("." + domain) for domain in domains)


def is_allowed_image_url(url: Any) -> bool:
    """Aceita apenas imagens HTTPS de domínios Wikimedia/Wikipedia."""
    return isinstance(url, str) and _host_allowed(url.strip(), _IMAGE_HOSTS)


def is_wikipedia_article_url(url: Any) -> bool:
    """Aceita apenas links HTTPS da Wikipédia."""
    return isinstance(url, str) and _host_allowed(url.strip(), _ARTICLE_HOSTS)


def validate_shortcut_name(name: Any) -> str:
    """Valida e normaliza o nome de um atalho."""
    if not isinstance(name, str):
        raise ValidationError("Nome de atalho inválido.")
    normalized = name.strip()
    if len(normalized) > MAX_SHORTCUT_LENGTH:
        raise ValidationError(
            f"O atalho deve ter no máximo {MAX_SHORTCUT_LENGTH} caracteres."
        )
    if not _SHORTCUT_RE.fullmatch(normalized):
        raise ValidationError(
            "Use letras, números, hífen ou sublinhado; o primeiro caractere "
            "deve ser uma letra ou número."
        )
    if normalized.casefold() in RESERVED_NAMES:
        raise ValidationError("Esse nome é reservado para um comando do TermPedia.")
    return normalized.casefold()


def _now_iso(now: Optional[datetime] = None) -> str:
    moment = now or datetime.now().astimezone()
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return moment.isoformat(timespec="seconds")


def parse_timestamp(value: Any) -> Optional[datetime]:
    """Interpreta timestamps ISO, epoch ou datetime."""
    if isinstance(value, datetime):
        return value if value.tzinfo is not None else value.astimezone()
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return datetime.fromtimestamp(float(value)).astimezone()
        except (OverflowError, OSError, ValueError):
            return None
    if not isinstance(value, str) or not value.strip():
        return None
    text = value.strip()
    try:
        moment = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    if moment.tzinfo is None:
        moment = moment.astimezone()
    return moment


def format_relative_date(value: Any, now: Optional[datetime] = None) -> str:
    """Formata datas como 'agora', 'há 2 min', 'hoje 14:32' ou 'ontem 09:10'."""
    moment = parse_timestamp(value)
    if moment is None:
        return ""
    reference = now or datetime.now().astimezone()
    if reference.tzinfo is None:
        reference = reference.astimezone()
    moment = moment.astimezone(reference.tzinfo)
    delta = reference - moment
    if delta.total_seconds() < 60:
        return "agora"
    if moment.date() == reference.date():
        minutes = int(delta.total_seconds() // 60)
        if minutes < 60:
            return f"há {minutes} min"
        return f"hoje {moment:%H:%M}"
    if moment.date() == (reference.date() - timedelta(days=1)):
        return f"ontem {moment:%H:%M}"
    days = (reference.date() - moment.date()).days
    if 1 < days < 7:
        return f"há {days} dias"
    return f"{moment:%d/%m/%Y}"


def _clean_entry(raw: Any) -> Optional[dict[str, Any]]:
    if not isinstance(raw, Mapping):
        return None
    title = sanitize_text(raw.get("titulo"), single_line=True)
    if not title or len(title) > MAX_TITLE_LENGTH:
        return None
    try:
        lang = validate_language(raw.get("idioma", DEFAULT_LANG))
    except ValueError:
        lang = DEFAULT_LANG
    description = sanitize_text(raw.get("descricao"), single_line=True, limit=500)
    url = sanitize_text(raw.get("url"), single_line=True).strip()
    if not is_wikipedia_article_url(url):
        url = ""
    try:
        frequency = max(1, int(raw.get("frequencia", 1)))
    except (TypeError, ValueError, OverflowError):
        frequency = 1
    entry = {
        "titulo": title,
        "descricao": description,
        "url": url,
        "idioma": lang,
        "visto_em": sanitize_text(raw.get("visto_em"), single_line=True),
        "frequencia": frequency,
    }
    saved_at = sanitize_text(raw.get("favoritado_em"), single_line=True)
    if saved_at:
        entry["favoritado_em"] = saved_at
    return entry


def _sanitize_entries(raw: Any, limit: int) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        return []
    entries: list[dict[str, Any]] = []
    for item in raw:
        entry = _clean_entry(item)
        if entry is not None:
            entries.append(entry)
    return entries[:limit]


def _entry_key(entry: Mapping[str, Any]) -> tuple[str, str]:
    return (fold(entry.get("titulo", "")), str(entry.get("idioma", DEFAULT_LANG)))


def _sanitize_shortcuts(raw: Any) -> dict[str, str]:
    if not isinstance(raw, Mapping):
        return dict(DEFAULT_SHORTCUTS)
    shortcuts: dict[str, str] = {}
    for name, value in raw.items():
        try:
            normalized = validate_shortcut_name(name)
        except ValidationError:
            continue
        subject = sanitize_text(value, single_line=True)
        if not subject or len(subject) > MAX_TITLE_LENGTH:
            continue
        shortcuts[normalized] = subject
    return shortcuts


def sanitize_data(raw: Any) -> dict[str, Any]:
    """Valida todos os campos carregados do disco."""
    if not isinstance(raw, dict):
        return default_data()
    data = {
        "versao_dados": 1,
        "historico": _sanitize_entries(raw.get("historico"), MAX_HISTORY),
        "favoritos": _sanitize_entries(raw.get("favoritos"), MAX_FAVORITES),
        "atalhos": _sanitize_shortcuts(raw.get("atalhos")),
        "config": sanitize_config(raw.get("config")),
    }
    return data


def article_entry(
    title: str,
    description: str,
    url: str,
    lang: str,
    *,
    now: Optional[datetime] = None,
    frequency: int = 1,
) -> dict[str, Any]:
    """Monta uma entrada sanitizada para histórico ou favoritos."""
    safe_title = sanitize_title(title)
    safe_lang = validate_language(lang)
    safe_url = sanitize_text(url, single_line=True).strip()
    if not is_wikipedia_article_url(safe_url):
        safe_url = ""
    try:
        saved_frequency = max(1, int(frequency))
    except (TypeError, ValueError, OverflowError):
        saved_frequency = 1
    return {
        "titulo": safe_title,
        "descricao": sanitize_text(description, single_line=True, limit=500),
        "url": safe_url,
        "idioma": safe_lang,
        "visto_em": _now_iso(now),
        "frequencia": saved_frequency,
    }


def add_history(
    data: dict[str, Any],
    entry: Mapping[str, Any],
    *,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Adiciona ao histórico, movendo duplicatas para o topo e somando uso."""
    cleaned = _clean_entry(entry)
    if cleaned is None:
        raise ValidationError("Artigo inválido para o histórico.")
    previous = 0
    history = data.setdefault("historico", [])
    key = _entry_key(cleaned)
    remaining: list[dict[str, Any]] = []
    for item in history:
        if not isinstance(item, dict):
            continue
        if _entry_key(item) == key:
            try:
                previous = max(previous, int(item.get("frequencia", 1)))
            except (TypeError, ValueError, OverflowError):
                previous = max(previous, 1)
            continue
        remaining.append(item)
    cleaned["visto_em"] = _now_iso(now)
    cleaned["frequencia"] = previous + 1
    remaining.insert(0, cleaned)
    data["historico"] = remaining[:MAX_HISTORY]
    return cleaned


def add_favorite(
    data: dict[str, Any],
    entry: Mapping[str, Any],
    *,
    now: Optional[datetime] = None,
) -> dict[str, Any]:
    """Adiciona ou atualiza um favorito, sem duplicatas."""
    cleaned = _clean_entry(entry)
    if cleaned is None:
        raise ValidationError("Artigo inválido para os favoritos.")
    cleaned["favoritado_em"] = _now_iso(now)
    favorites = data.setdefault("favoritos", [])
    key = _entry_key(cleaned)
    previous = 1
    for item in favorites:
        if isinstance(item, dict) and _entry_key(item) == key:
            try:
                previous = max(previous, int(item.get("frequencia", 1)))
            except (TypeError, ValueError, OverflowError):
                previous = max(previous, 1)
    favorites[:] = [
        item
        for item in favorites
        if not isinstance(item, dict) or _entry_key(item) != key
    ]
    cleaned["frequencia"] = max(previous, int(cleaned.get("frequencia", 1)))
    favorites.insert(0, cleaned)
    del favorites[MAX_FAVORITES:]
    return cleaned


def remove_favorite(data: dict[str, Any], index: int) -> Optional[dict[str, Any]]:
    """Remove um favorito pelo índice exibido (base zero)."""
    favorites = data.setdefault("favoritos", [])
    if not 0 <= index < len(favorites):
        return None
    return favorites.pop(index)


def find_favorite(
    data: dict[str, Any],
    query: str,
) -> tuple[int, Optional[dict[str, str]]]:
    """Encontra um favorito por título exato ou trecho."""
    favorites = data.setdefault("favoritos", [])
    needle = fold(sanitize_text(query, single_line=True))
    if not needle:
        return -1, None
    for index, item in enumerate(favorites):
        if fold(item.get("titulo", "")) == needle:
            return index, item
    for index, item in enumerate(favorites):
        if needle in fold(item.get("titulo", "")):
            return index, item
    return -1, None


def last_viewed(data: Mapping[str, Any]) -> Optional[dict[str, str]]:
    """Retorna a entrada mais recente do histórico."""
    history = data.get("historico", [])
    if isinstance(history, list) and history:
        first = history[0]
        return first if isinstance(first, dict) else None
    return None


class DataStore:
    """Leitura e gravação atômica de ``data.json`` e do cache."""

    def __init__(
        self,
        path: Optional[Path] = None,
        *,
        data_dir: Optional[Path] = None,
        environ: Optional[Mapping[str, str]] = None,
    ) -> None:
        if path is not None:
            self.path = Path(path).expanduser()
        else:
            directory = Path(data_dir).expanduser() if data_dir else default_data_dir(environ)
            self.path = directory / DATA_FILE_NAME

    @property
    def data_dir(self) -> Path:
        return self.path.parent

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache"

    def load(self) -> LoadResult:
        """Lê e valida os dados; em corrupção, preserva um backup."""
        if not self.path.exists():
            return LoadResult(default_data())
        try:
            text = self.path.read_text(encoding="utf-8")
        except (OSError, UnicodeError) as exc:
            return LoadResult(
                default_data(),
                f"Não consegui ler {self.path}: {sanitize_text(str(exc))}. "
                "Comecei com dados vazios.",
            )
        try:
            raw = json.loads(text)
        except (json.JSONDecodeError, UnicodeError, RecursionError):
            backup = self._backup_corrupt()
            fresh = default_data()
            try:
                self.save(fresh)
            except DataError:
                pass
            if backup is not None:
                warning = (
                    "Seu arquivo de dados estava corrompido. Guardei uma cópia "
                    f"em {backup.name} e comecei um novo."
                )
            else:
                warning = (
                    "Seu arquivo de dados estava corrompido e não consegui "
                    "guardar uma cópia. Comecei com dados vazios."
                )
            return LoadResult(fresh, warning)
        if not isinstance(raw, dict):
            backup = self._backup_corrupt()
            detail = f" Guardei uma cópia em {backup.name}." if backup else ""
            return LoadResult(
                default_data(),
                "O arquivo de dados não tinha o formato esperado." + detail,
            )
        return LoadResult(sanitize_data(raw))

    def save(self, data: Mapping[str, Any]) -> None:
        """Grava os dados de forma atômica e com permissões restritas."""
        directory = self.data_dir
        try:
            directory.mkdir(parents=True, exist_ok=True)
            if os.name == "posix":
                try:
                    os.chmod(directory, 0o700)
                except OSError:
                    pass
            fd, temporary = tempfile.mkstemp(
                prefix=".termpedia-", suffix=".tmp", dir=str(directory)
            )
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as handle:
                    json.dump(data, handle, ensure_ascii=False, indent=2)
                    handle.write("\n")
                    handle.flush()
                    os.fsync(handle.fileno())
                if os.name == "posix":
                    os.chmod(temporary, 0o600)
                os.replace(temporary, self.path)
                if os.name == "posix":
                    try:
                        os.chmod(self.path, 0o600)
                    except OSError:
                        pass
            except Exception:
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
                raise
        except OSError as exc:
            raise DataError(
                f"Não consegui salvar os dados em {self.path}: "
                f"{sanitize_text(str(exc))}"
            ) from exc

    def _backup_corrupt(self) -> Optional[Path]:
        stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
        candidate = self.path.with_name(f"{self.path.name}.corrupt-{stamp}.bak")
        counter = 1
        while candidate.exists():
            candidate = self.path.with_name(
                f"{self.path.name}.corrupt-{stamp}-{counter}.bak"
            )
            counter += 1
        try:
            self.path.replace(candidate)
            return candidate
        except OSError:
            try:
                shutil.copy2(self.path, candidate)
                return candidate
            except OSError:
                return None

    def clear_cache(self) -> int:
        """Remove os arquivos do cache de imagens."""
        directory = self.cache_dir
        if not directory.exists():
            return 0
        removed = 0
        try:
            for item in directory.iterdir():
                if item.is_file() or item.is_symlink():
                    item.unlink()
                    removed += 1
                elif item.is_dir():
                    shutil.rmtree(item)
                    removed += 1
        except OSError as exc:
            raise DataError(
                f"Não consegui limpar todo o cache: {sanitize_text(str(exc))}"
            ) from exc
        return removed


def image_cache_path(
    cache_dir: Path,
    url: str,
    width: int,
    colors: int,
    dither: bool = False,
) -> Path:
    """Nome do cache: hash da URL, largura, paleta e dither."""
    material = f"{url}|{int(width)}|{int(colors)}|{int(bool(dither))}"
    digest = hashlib.sha256(material.encode("utf-8")).hexdigest()[:24]
    return Path(cache_dir) / f"{digest}.png"


def api_cache_dir(cache_dir: Path) -> Path:
    """Subpasta do cache para respostas JSON da Wikipédia."""
    return Path(cache_dir) / "api"


def api_cache_path(cache_dir: Path, url: str) -> Path:
    """Arquivo de cache estável para uma URL de API."""
    digest = hashlib.sha256(url.encode("utf-8")).hexdigest()[:24]
    return api_cache_dir(cache_dir) / f"{digest}.json"


def read_api_cache(
    cache_dir: Path,
    url: str,
    *,
    ttl: int = API_CACHE_TTL,
    now: Optional[float] = None,
) -> Optional[tuple[Any, bool]]:
    """Lê uma resposta em cache; devolve (payload, está_fresca)."""
    path = api_cache_path(cache_dir, url)
    try:
        if not path.exists():
            return None
        moment = time.time() if now is None else now
        fresh = (moment - path.stat().st_mtime) <= max(0, ttl)
        raw = path.read_text(encoding="utf-8")
        return json.loads(raw), fresh
    except (OSError, ValueError, UnicodeError, RecursionError):
        try:
            path.unlink()
        except OSError:
            pass
        return None


def write_api_cache(cache_dir: Path, url: str, payload: Any) -> None:
    """Grava uma resposta JSON de forma atômica, com limite de tamanho."""
    directory = api_cache_dir(cache_dir)
    try:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        if len(encoded) > API_CACHE_MAX_BYTES:
            return
        directory.mkdir(parents=True, exist_ok=True)
        if os.name == "posix":
            try:
                os.chmod(directory, 0o700)
            except OSError:
                pass
        fd, temporary = tempfile.mkstemp(
            prefix=".termpedia-api-", suffix=".json", dir=str(directory)
        )
        try:
            with os.fdopen(fd, "wb") as handle:
                handle.write(encoded)
                handle.flush()
                os.fsync(handle.fileno())
            if os.name == "posix":
                os.chmod(temporary, 0o600)
            os.replace(temporary, api_cache_path(cache_dir, url))
        finally:
            if os.path.exists(temporary):
                try:
                    os.unlink(temporary)
                except OSError:
                    pass
        prune_cache(directory, API_CACHE_LIMIT)
    except OSError:
        return


def prune_cache(directory: Path, limit: int = CACHE_LIMIT) -> int:
    """Mantém no máximo ``limit`` arquivos, removendo os mais antigos."""
    path = Path(directory)
    if not path.exists():
        return 0
    try:
        files = [item for item in path.iterdir() if item.is_file()]
    except OSError:
        return 0
    excess = len(files) - max(0, limit)
    if excess <= 0:
        return 0
    def _mtime(item: Path) -> float:
        try:
            return item.stat().st_mtime
        except OSError:
            return 0.0
    files.sort(key=_mtime)
    removed = 0
    for item in files[:excess]:
        try:
            item.unlink()
            removed += 1
        except OSError:
            continue
    return removed
