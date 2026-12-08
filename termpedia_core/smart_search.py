"""Correspondência aproximada e ranking local do TermPedia.

Ignora caixa e acentos; aceita prefixo, substring, siglas e pequenos erros de
digitação. Frequência e recência entram apenas como desempate.
"""

from __future__ import annotations

from datetime import datetime, timezone
from difflib import SequenceMatcher
from typing import Any, Iterable, Mapping, Optional, Sequence

from .data import fold, parse_timestamp

_WORD_SPLIT = (" ", "-", "_", "(", ")", ",", ".", ":", "/")


def acronym(text: str) -> str:
    """Iniciais das palavras de um título."""
    words = [word for word in text.replace("-", " ").split() if word]
    return "".join(word[0] for word in words if word[0].isalnum()).casefold()


def fuzzy_score(query: str, candidate: str) -> float:
    """Pontua de 0 a 1 a semelhança entre consulta e candidato."""
    query_folded = fold(query).strip()
    candidate_folded = fold(candidate).strip()
    if not query_folded or not candidate_folded:
        return 0.0
    if query_folded == candidate_folded:
        return 1.0

    words = [word for word in candidate_folded.replace("-", " ").split() if word]
    if any(word.startswith(query_folded) for word in words):
        return 0.94
    if candidate_folded.startswith(query_folded):
        return 0.92
    if query_folded in candidate_folded:
        return 0.84
    if len(query_folded) >= 2 and acronym(candidate).startswith(query_folded):
        return 0.8

    best = SequenceMatcher(None, query_folded, candidate_folded).ratio()
    for word in words:
        ratio = SequenceMatcher(None, query_folded, word).ratio()
        if query_folded[0] == word[0]:
            best = max(best, ratio)
        elif ratio > 0.9:
            best = max(best, ratio * 0.9)
    # Consultas curtas geram falsos positivos; exigimos o mesmo início.
    if len(query_folded) <= 3:
        if not any(word.startswith(query_folded[:1]) for word in words):
            best *= 0.5
    return best


def _recency_bonus(value: Any, now: Optional[datetime] = None) -> float:
    moment = parse_timestamp(value)
    if moment is None:
        return 0.0
    reference = now or datetime.now(timezone.utc)
    if moment.tzinfo is None:
        moment = moment.astimezone(timezone.utc)
    age_days = max(0.0, (reference - moment).total_seconds() / 86400)
    if age_days <= 1:
        return 5.0
    if age_days <= 7:
        return 3.0
    if age_days <= 30:
        return 1.5
    return 0.0


def _entry_text(entry: Mapping[str, Any]) -> str:
    title = str(entry.get("titulo") or entry.get("title") or "")
    description = str(
        entry.get("descricao") or entry.get("description") or entry.get("snippet") or ""
    )
    return f"{title} {description}".strip()


def rank_entries(
    query: str,
    entries: Sequence[Mapping[str, Any]],
    *,
    limit: int = 20,
    now: Optional[datetime] = None,
) -> list[dict[str, Any]]:
    """Ordena entradas por semelhança, frequência e recência."""
    cleaned = query.strip()
    if not cleaned:
        return [dict(item) for item in entries[:limit]]
    ranked: list[tuple[float, int, dict[str, Any]]] = []
    for position, item in enumerate(entries):
        text = _entry_text(item)
        score = fuzzy_score(cleaned, text)
        if score <= 0.0:
            continue
        try:
            frequency = max(0, int(item.get("frequencia", 1)))
        except (TypeError, ValueError):
            frequency = 1
        last = item.get("visto_em") or item.get("favoritado_em")
        ranking = score * 100 + min(10, frequency) + _recency_bonus(last, now)
        enriched = dict(item)
        enriched["_score"] = score
        enriched["_ranking"] = ranking
        ranked.append((ranking, -position, enriched))
    ranked.sort(reverse=True)
    return [item for _, _, item in ranked[:limit]]


def best_suggestion(
    query: str,
    entries: Iterable[Mapping[str, Any]],
    *,
    threshold: float = 0.72,
) -> Optional[str]:
    """Título mais próximo para uma consulta sem resultados."""
    best_title = ""
    best_score = 0.0
    cleaned = query.strip()
    if not cleaned:
        return None
    for item in entries:
        title = str(item.get("titulo") or item.get("title") or "").strip()
        if not title:
            continue
        score = fuzzy_score(cleaned, title)
        if score > best_score:
            best_title, best_score = title, score
    if best_score >= threshold and fold(best_title) != fold(cleaned):
        return best_title
    return None
