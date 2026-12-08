"""Testes de persistência, sanitização, datas e cache."""

from __future__ import annotations

import json
import os
import stat
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

from termpedia_core.constants import DEFAULT_SHORTCUTS, MAX_HISTORY
from termpedia_core.data import (
    API_CACHE_TTL,
    DataError,
    DataStore,
    add_favorite,
    add_history,
    article_entry,
    default_data,
    find_favorite,
    fold,
    format_relative_date,
    image_cache_path,
    is_allowed_image_url,
    is_wikipedia_article_url,
    prune_cache,
    read_api_cache,
    remove_favorite,
    sanitize_data,
    sanitize_text,
    sanitize_title,
    validate_shortcut_name,
    ValidationError,
    write_api_cache,
)
from termpedia_core.settings import (
    sanitize_config,
    validate_colors,
    validate_language,
    validate_width,
    normalize_image_mode,
    normalize_summary_size,
    summary_chars,
)


class DataStoreTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.path = Path(self.temp.name) / "data.json"
        self.store = DataStore(self.path)

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_save_is_atomic_and_private(self) -> None:
        data = default_data()
        data["historico"].append(
            article_entry("Gato", "felino", "https://pt.wikipedia.org/wiki/Gato", "pt")
        )
        self.store.save(data)
        self.assertTrue(self.path.exists())
        loaded = self.store.load()
        self.assertEqual(loaded.data["historico"][0]["titulo"], "Gato")
        leftovers = [p.name for p in self.path.parent.iterdir() if p.name.endswith(".tmp")]
        self.assertEqual(leftovers, [])
        if os.name == "posix":
            mode = stat.S_IMODE(self.path.stat().st_mode)
            self.assertEqual(mode, 0o600)

    def test_corrupt_json_creates_backup(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("{isso não é json", encoding="utf-8")
        loaded = self.store.load()
        self.assertIn("corrompido", loaded.warning or "")
        backups = list(self.path.parent.glob("data.json.corrupt-*.bak"))
        self.assertEqual(len(backups), 1)
        self.assertIn("isso não é json", backups[0].read_text(encoding="utf-8"))
        self.assertEqual(loaded.data["historico"], [])
        self.assertTrue(self.path.exists())
        self.assertIn("versao_dados", self.path.read_text(encoding="utf-8"))

    def test_shortcuts_and_config_survive_roundtrip(self) -> None:
        data = default_data()
        data["atalhos"]["br"] = "Brasil"
        data["config"]["idioma"] = "en"
        self.store.save(data)
        loaded = self.store.load()
        self.assertEqual(loaded.data["atalhos"]["br"], "Brasil")
        self.assertEqual(loaded.data["config"]["idioma"], "en")

    def test_load_sanitizes_entries_and_ignores_bad_shortcuts(self) -> None:
        payload = {
            "historico": [
                {
                    "titulo": "\x1b[31mGato\x1b[0m\x07",
                    "descricao": "felino",
                    "url": "http://evil.example/",
                    "idioma": "pt",
                    "visto_em": "2026-12-07T14:32:00+00:00",
                }
            ],
            "atalhos": {
                "ok": "Brasil",
                "config": "Inválido",
                "a" * 21: "Longo",
                "-ruim": "Inválido",
                "com espaço": "Inválido",
            },
            "config": {"idioma": "PT", "tamanho": 999, "cores": "x", "imagem": "???"},
        }
        loaded = sanitize_data(payload)
        self.assertEqual(loaded["historico"][0]["titulo"], "Gato")
        self.assertEqual(loaded["historico"][0]["url"], "")
        self.assertEqual(loaded["atalhos"], {"ok": "Brasil"})
        self.assertEqual(loaded["config"]["idioma"], "pt")
        self.assertEqual(loaded["config"]["tamanho"], 40)

    def test_old_data_gets_new_defaults_and_frequency(self) -> None:
        payload = {
            "versao_dados": 0,
            "historico": [
                {
                    "titulo": "Gato",
                    "descricao": "felino",
                    "url": "https://pt.wikipedia.org/wiki/Gato",
                    "idioma": "pt",
                    "visto_em": "2026-12-07T14:32:00+00:00",
                }
            ],
            "favoritos": [],
            "atalhos": {},
            "config": {"idioma": "en"},
        }
        loaded = sanitize_data(payload)
        self.assertEqual(loaded["versao_dados"], 1)
        self.assertEqual(loaded["historico"][0]["frequencia"], 1)
        self.assertEqual(loaded["config"]["tema"], "escuro")
        self.assertEqual(loaded["config"]["render"], "auto")
        self.assertTrue(loaded["config"]["animacoes"])

    def test_cache_limit_removes_oldest(self) -> None:
        cache = self.path.parent / "cache"
        cache.mkdir()
        for index in range(55):
            item = cache / f"{index}.png"
            item.write_bytes(b"x")
            os.utime(item, (1000 + index, 1000 + index))
        removed = prune_cache(cache, 50)
        self.assertEqual(removed, 5)
        self.assertFalse((cache / "0.png").exists())
        self.assertTrue((cache / "54.png").exists())

    def test_clear_cache_and_cache_key(self) -> None:
        first = image_cache_path(self.store.cache_dir, "https://x.org/a.png", 40, 24)
        second = image_cache_path(self.store.cache_dir, "https://x.org/a.png", 40, 24)
        other = image_cache_path(self.store.cache_dir, "https://x.org/a.png", 41, 24)
        self.assertEqual(first, second)
        self.assertNotEqual(first, other)
        self.store.cache_dir.mkdir(parents=True)
        first.write_bytes(b"x")
        self.assertEqual(self.store.clear_cache(), 1)

    def test_api_cache_ttl_and_freshness(self) -> None:
        url = "https://pt.wikipedia.org/api/teste"
        write_api_cache(self.store.cache_dir, url, {"ok": True})
        cached = read_api_cache(self.store.cache_dir, url, ttl=API_CACHE_TTL)
        self.assertIsNotNone(cached)
        payload, fresh = cached  # type: ignore[misc]
        self.assertEqual(payload, {"ok": True})
        self.assertTrue(fresh)
        stale = read_api_cache(
            self.store.cache_dir,
            url,
            ttl=API_CACHE_TTL,
            now=time.time() + API_CACHE_TTL + 5,
        )
        self.assertIsNotNone(stale)
        self.assertFalse(stale[1])  # type: ignore[index]


class DataLogicTests(unittest.TestCase):
    def setUp(self) -> None:
        self.data = default_data()

    def _entry(self, title: str, lang: str = "pt") -> dict[str, str]:
        return article_entry(
            title,
            f"descrição de {title}",
            f"https://{lang}.wikipedia.org/wiki/{title.replace(' ', '_')}",
            lang,
        )

    def test_history_limit_and_consecutive_duplicate(self) -> None:
        for index in range(MAX_HISTORY + 5):
            add_history(self.data, self._entry(f"Artigo {index}"))
        self.assertEqual(len(self.data["historico"]), MAX_HISTORY)
        self.assertEqual(self.data["historico"][0]["titulo"], f"Artigo {MAX_HISTORY + 4}")
        before = len(self.data["historico"])
        add_history(self.data, self._entry(f"Artigo {MAX_HISTORY + 4}"))
        self.assertEqual(len(self.data["historico"]), before)
        self.assertEqual(self.data["historico"][0]["titulo"], f"Artigo {MAX_HISTORY + 4}")

    def test_history_counts_frequency_and_moves_to_top(self) -> None:
        add_history(self.data, self._entry("Gato"))
        add_history(self.data, self._entry("Python"))
        add_history(self.data, self._entry("Gato"))
        self.assertEqual(self.data["historico"][0]["titulo"], "Gato")
        self.assertEqual(self.data["historico"][0]["frequencia"], 2)
        self.assertEqual(self.data["historico"][1]["titulo"], "Python")
        self.assertEqual(len(self.data["historico"]), 2)

    def test_favorites_are_unique_and_removable(self) -> None:
        entry = self._entry("Python")
        add_favorite(self.data, entry)
        add_favorite(self.data, entry)
        self.assertEqual(len(self.data["favoritos"]), 1)
        index, found = find_favorite(self.data, "pyth")
        self.assertEqual(index, 0)
        self.assertEqual(found["titulo"], "Python")
        removed = remove_favorite(self.data, 0)
        self.assertEqual(removed["titulo"], "Python")
        self.assertEqual(self.data["favoritos"], [])

    def test_sanitize_text_removes_ansi_and_controls(self) -> None:
        raw = "\x1b[31mVermelho\x1b[0m\x07 \x1b]8;;https://x\x07link\x1b]8;;\x07\u202e"
        self.assertEqual(sanitize_text(raw), "Vermelho link")
        self.assertEqual(sanitize_text("a\nb", single_line=True), "a b")
        self.assertNotIn("\x1b", sanitize_text(raw))

    def test_title_validation(self) -> None:
        self.assertEqual(sanitize_title("  Albert   Einstein  "), "Albert Einstein")
        with self.assertRaises(ValidationError):
            sanitize_title("\x1b[2J\x07")
        with self.assertRaises(ValidationError):
            sanitize_title("x" * 301)

    def test_shortcut_names(self) -> None:
        self.assertEqual(validate_shortcut_name("BR_2"), "br_2")
        for invalid in ("-x", "a" * 21, "config", "hist", "com espaço", "á"):
            with self.assertRaises(ValidationError, msg=invalid):
                validate_shortcut_name(invalid)

    def test_relative_dates(self) -> None:
        now = datetime(2026, 12, 7, 15, 0, tzinfo=timezone.utc)
        self.assertEqual(
            format_relative_date(now - timedelta(seconds=20), now=now), "agora"
        )
        self.assertEqual(
            format_relative_date(now - timedelta(minutes=2), now=now), "há 2 min"
        )
        self.assertEqual(
            format_relative_date(
                datetime(2026, 12, 7, 13, 32, tzinfo=timezone.utc), now=now
            ),
            "hoje 13:32",
        )
        self.assertEqual(
            format_relative_date(
                datetime(2026, 12, 6, 9, 10, tzinfo=timezone.utc), now=now
            ),
            "ontem 09:10",
        )
        self.assertEqual(
            format_relative_date(now - timedelta(days=3), now=now), "há 3 dias"
        )
        self.assertEqual(
            format_relative_date(
                datetime(2026, 11, 30, 12, 0, tzinfo=timezone.utc), now=now
            ),
            "30/11/2026",
        )

    def test_urls_are_restricted(self) -> None:
        self.assertTrue(
            is_allowed_image_url("https://upload.wikimedia.org/x.png")
        )
        self.assertFalse(is_allowed_image_url("http://upload.wikimedia.org/x.png"))
        self.assertFalse(is_allowed_image_url("https://evil.example/x.png"))
        self.assertFalse(
            is_allowed_image_url("https://upload.wikimedia.org.evil.example/x.png")
        )
        self.assertTrue(
            is_wikipedia_article_url("https://pt.wikipedia.org/wiki/Gato")
        )
        self.assertFalse(is_wikipedia_article_url("https://example.org/wiki/Gato"))

    def test_fold(self) -> None:
        self.assertEqual(fold("Inteligência ARTIFICIAL"), "inteligencia artificial")


class SettingsTests(unittest.TestCase):
    def test_language_validation(self) -> None:
        self.assertEqual(validate_language("pt"), "pt")
        self.assertEqual(validate_language("pt-br"), "pt-br")
        for invalid in ("PT", "p", "portugues", "pt_br", "", "pt-BR"):
            with self.assertRaises(ValueError, msg=invalid):
                validate_language(invalid)

    def test_numeric_validation(self) -> None:
        self.assertEqual(validate_width(16), 16)
        self.assertEqual(validate_width(96), 96)
        self.assertEqual(validate_colors(4), 4)
        self.assertEqual(validate_colors(64), 64)
        for invalid in (15, 97, "x", True):
            with self.assertRaises(ValueError):
                validate_width(invalid)
        for invalid in (3, 65, "x", False):
            with self.assertRaises(ValueError):
                validate_colors(invalid)

    def test_mode_and_summary_validation(self) -> None:
        self.assertEqual(normalize_image_mode("Automático"), "auto")
        self.assertEqual(normalize_image_mode("DESLIGADO"), "desligada")
        self.assertEqual(normalize_summary_size("médio"), "medio")
        self.assertEqual(summary_chars("curto"), 450)
        with self.assertRaises(ValueError):
            normalize_image_mode("vídeo")
        with self.assertRaises(ValueError):
            normalize_summary_size("gigante")

    def test_sanitize_config_ignores_invalid(self) -> None:
        config = sanitize_config(
            {"idioma": "en", "tamanho": 12, "cores": 32, "imagem": "ascii"}
        )
        self.assertEqual(config["idioma"], "en")
        self.assertEqual(config["tamanho"], 40)
        self.assertEqual(config["cores"], 32)
        self.assertEqual(config["imagem"], "ascii")
