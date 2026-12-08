"""Camada visual do TermPedia: banner, artigos, busca no texto e paginação.

As primitivas de cor, painéis, tabelas e navegação vivem em ``visual.py`` e
``interactive.py``, compartilhadas com o TermSearch. Este módulo apenas adapta
esses componentes à identidade do TermPedia.
"""

from __future__ import annotations

from typing import Optional, Sequence

from .constants import APP_NAME, TAGLINE, VERSION
from .data import fold
from .visual import (
    Console as BaseConsole,
    Palette,
    display_width,
    pad,
    strip_ansi,
    truncate,
    wrap_text,
)

_ART = [
    "████████╗███████╗██████╗ ███╗   ███╗██████╗ ███████╗██████╗ ██╗ █████╗",
    "╚══██╔══╝██╔════╝██╔══██╗████╗ ████║██╔══██╗██╔════╝██╔══██╗██║██╔══██╗",
    "   ██║   █████╗  ██████╔╝██╔████╔██║██████╔╝█████╗  ██║  ██║██║███████║",
    "   ██║   ██╔══╝  ██╔══██╗██║╚██╔╝██║██╔═══╝ ██╔══╝  ██║  ██║██║██╔══██║",
    "   ██║   ███████╗██║  ██║██║ ╚═╝ ██║██║     ███████╗██████╔╝██║██║  ██║",
    "   ╚═╝   ╚══════╝╚═╝  ╚═╝╚═╝     ╚═╝╚═╝     ╚══════╝╚═════╝ ╚═╝╚═╝  ╚═╝",
]

__all__ = [
    "Console",
    "Palette",
    "display_width",
    "truncate",
    "wrap_text",
    "strip_ansi",
    "pad",
]


class Console(BaseConsole):
    """Console do TermPedia com artigo ilustrado e leitura pesquisável."""

    def banner(self) -> None:
        super().banner(
            _ART, APP_NAME, TAGLINE, VERSION, subtitle=APP_NAME.upper()
        )

    def _heading(self, title: str, description: str = "") -> None:
        self.blank()
        marker = self.symbol("▌", "|")
        self.write(
            "  "
            + self.style(marker, "accent", "bold")
            + " "
            + self.style(truncate(title, max(10, self.width - 4)), "bold", "text")
        )
        if description:
            self.write(
                "    "
                + self.style(truncate(description, self.width - 6), "dim")
            )

    def _source(self, link: str, lang: Optional[str] = None) -> None:
        self.blank()
        source = "Fonte: Wikipédia"
        if lang and lang != "pt":
            source += f" ({lang})"
        dot = self.symbol("·", "-")
        full = f"{source} {dot} {link}"
        width = max(20, self.width - 2)
        for line in wrap_text(full, width):
            self.write("  " + self.style(line, "dim"))

    def _image_frame(
        self, image_lines: Sequence[str], image_width: int
    ) -> list[str]:
        """Moldura discreta: barras laterais e legenda na base."""
        bar = self.style(self.symbol("│", "|"), "border")
        width = max(1, int(image_width))
        rows = [bar + pad(line, width) + bar for line in image_lines]
        dot = self.symbol("·", "-")
        caption = f"imagem {dot} Wikipédia"
        if self.unicode:
            label = f"─ {caption} "
            rows.append(
                self.style("╰", "border")
                + self.style(
                    label + "─" * max(0, width - display_width(label)),
                    "border",
                    "dim",
                )
                + self.style("╯", "border")
            )
        else:
            label = f"- {caption} "
            rows.append(
                self.style("+", "border")
                + self.style(
                    label + "-" * max(0, width - display_width(label)),
                    "border",
                    "dim",
                )
                + self.style("+", "border")
            )
        return rows

    def article(
        self,
        title: str,
        summary: str,
        *,
        description: str = "",
        image_lines: Optional[Sequence[str]] = None,
        image_width: int = 0,
        link: str = "",
        lang: Optional[str] = None,
        warning: Optional[str] = None,
    ) -> None:
        """Mostra título, imagem emoldurada e resumo, lado a lado se couber."""
        framed = self._image_frame(image_lines or [], image_width)
        frame_width = max(0, image_width) + 2
        self._heading(title, description)
        if warning:
            self.warning(warning)
        self.blank()

        side_by_side = (
            self.width >= 100 and bool(framed) and image_width >= 12
        )
        text_width = max(20, self.width - 4)
        if side_by_side:
            text_width = max(24, self.width - frame_width - 8)
        summary_lines = wrap_text(summary, text_width)
        if not summary_lines:
            summary_lines = ["Sem resumo disponível."]

        if side_by_side:
            gap = "    "
            rows = max(len(framed), len(summary_lines))
            for index in range(rows):
                left = framed[index] if index < len(framed) else ""
                right = summary_lines[index] if index < len(summary_lines) else ""
                if left and right:
                    self.write(
                        "  "
                        + left
                        + " " * max(0, frame_width - display_width(left))
                        + gap
                        + right
                    )
                elif left:
                    self.write("  " + left)
                elif right:
                    self.write("  " + " " * (frame_width + len(gap)) + right)
        else:
            if framed:
                for line in framed:
                    self.write("  " + line)
                self.blank()
            for line in summary_lines:
                self.write("  " + line)

        if link:
            self._source(link, lang)
        else:
            self.blank()
            self.write("  " + self.style("Fonte: Wikipédia", "dim"))
        self.blank()

    # -- leitura com busca no texto -------------------------------------

    @staticmethod
    def _find_occurrences(
        lines: Sequence[str], query: str
    ) -> list[tuple[int, int, int]]:
        """Localiza ocorrências por linha, ignorando caixa e acentos."""
        cleaned = query.strip()
        if not cleaned:
            return []
        needle = fold(cleaned)
        hits: list[tuple[int, int, int]] = []
        for index, line in enumerate(lines):
            folded = fold(line)
            haystack = folded if len(folded) == len(line) else line.casefold()
            search = needle if len(folded) == len(line) else cleaned.casefold()
            if not search:
                continue
            start = 0
            while True:
                position = haystack.find(search, start)
                if position < 0:
                    break
                hits.append((index, position, position + len(search)))
                start = position + max(1, len(search))
        return hits

    def _mark_spans(self, line: str, spans: list[tuple[int, int]]) -> str:
        if not spans:
            return line
        parts: list[str] = []
        last = 0
        for start, end in sorted(spans):
            if start < last:
                continue
            parts.append(line[last:start])
            fragment = line[start:end]
            if self.color:
                parts.append(self.style(fragment, "bold", "highlight"))
            else:
                parts.append(self.style(f"[{fragment}]", "bold"))
            last = end
        parts.append(line[last:])
        return "".join(parts)

    def highlight(self, text: str, query: str) -> str:
        """Marca ocorrências de ``query`` para exibição fora da paginação."""
        hits = self._find_occurrences([text], query)
        return self._mark_spans(text, [(start, end) for _, start, end in hits])

    def paginate(
        self,
        title: str,
        text: str,
        *,
        link: str = "",
        lang: Optional[str] = None,
        searchable: bool = True,
    ) -> bool:
        """Exibe texto paginado; em TTY aceita /termo, n e N."""
        self._heading(title)
        self.blank()
        width = max(20, min(self.width - 4, 110))
        lines = wrap_text(text, width)
        if not lines:
            lines = ["Este artigo não tem texto completo disponível."]
        page_size = max(8, self.height - 8)
        pages = [
            lines[index : index + page_size]
            for index in range(0, len(lines), page_size)
        ]
        total = len(pages)

        if not self.interactive:
            for line in lines:
                self.write("  " + line)
            if link:
                self._source(link, lang)
            self.blank()
            return True

        query = ""
        hits: list[tuple[int, int, int]] = []
        hit_index = -1
        page_index = 0
        dot = self.symbol("·", "-")
        while True:
            page_lines = pages[page_index]
            if query:
                spans: dict[int, list[tuple[int, int]]] = {}
                base = page_index * page_size
                for line_no, start, end in hits:
                    if base <= line_no < base + page_size:
                        spans.setdefault(line_no - base, []).append((start, end))
                for offset, line in enumerate(page_lines):
                    self.write("  " + self._mark_spans(line, spans.get(offset, [])))
            else:
                for line in page_lines:
                    self.write("  " + line)

            options = f"página {page_index + 1}/{total}  {dot}  [Enter] próxima"
            if total > 1:
                options += f"  {dot}  [b] anterior"
            if searchable:
                options += f"  {dot}  [/] buscar"
            if query:
                options += f"  {dot}  [n] próxima  {dot}  [N] anterior"
            options += f"  {dot}  [q] sair: "
            answer = self.ask("  " + options).strip()
            lowered = answer.casefold()
            if lowered in {"q", "sair"}:
                self.blank()
                self.info("Leitura interrompida.")
                return False
            if lowered.startswith("/"):
                term = answer[1:].strip()
                if not term:
                    query, hits, hit_index = "", [], -1
                    self.info("Busca no texto limpa.")
                    continue
                hits = self._find_occurrences(lines, term)
                if not hits:
                    self.warning(f'Nenhuma ocorrência de "{term}" neste artigo.')
                    continue
                query = term
                hit_index = 0
                line_no = hits[0][0]
                page_index = min(total - 1, line_no // page_size)
                self.info(
                    f'{len(hits)} ocorrência(s) de "{term}"  {dot}  '
                    f"mostrando a primeira."
                )
                self.blank()
                continue
            if answer == "N":
                if not hits:
                    self.warning("Busque algo com /termo primeiro.")
                    continue
                hit_index = (hit_index - 1) % len(hits)
                page_index = min(total - 1, hits[hit_index][0] // page_size)
                self.info(f"ocorrência {hit_index + 1}/{len(hits)}")
                self.blank()
                continue
            if lowered in {"n", "n.", "próxima", "proxima", "próximo", "proximo"}:
                if not hits:
                    self.warning("Busque algo com /termo primeiro.")
                    continue
                hit_index = (hit_index + 1) % len(hits)
                page_index = min(total - 1, hits[hit_index][0] // page_size)
                self.info(
                    f"ocorrência {hit_index + 1}/{len(hits)}"
                )
                self.blank()
                continue
            if lowered in {"b", "voltar"} and total > 1:
                page_index = max(0, page_index - 1)
                self.blank()
                continue
            if not answer:
                if page_index + 1 >= total:
                    break
                page_index += 1
                self.blank()
                continue
            self.warning("Use Enter, /termo, n, N, b ou q.")
            self.blank()
        if link:
            self._source(link, lang)
        self.blank()
        return True
