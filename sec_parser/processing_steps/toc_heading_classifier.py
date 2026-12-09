"""Opt-in 10-K heading correction using verified local TOC targets.

No company names, network access, PDF pages, questions, or answer labels.
The legacy TitleClassifier remains unchanged.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import re
import unicodedata
import warnings

from bs4 import BeautifulSoup, Tag, XMLParsedAsHTMLWarning

from sec_parser.processing_steps.abstract_classes.abstract_elementwise_processing_step import (
    AbstractElementwiseProcessingStep,
    ElementProcessingContext,
)
from sec_parser.semantic_elements.abstract_semantic_element import (
    AbstractSemanticElement,
)
from sec_parser.semantic_elements.semantic_elements import (
    EmptyElement,
    ImageElement,
    IrrelevantElement,
    PageNumberElement,
)
from sec_parser.semantic_elements.table_element.table_element import TableElement
from sec_parser.semantic_elements.title_element import TitleElement


def normalized(text: str) -> str:
    return " ".join(
        re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKC", text).lower())
    )


def inline_styles(tag: Tag) -> dict[str, str]:
    return {
        k.strip().lower(): v.strip().lower()
        for k, v in re.findall(r"([\w-]+)\s*:\s*([^;]+)", tag.get("style", ""))
    }


def source_text(tag: Tag) -> str:
    """Do not insert spaces between spans splitting the same word."""
    boundary = {"div", "p", "td", "th", "tr", "table", "li", "br", "hr"}
    pieces: list[str] = []

    def walk(node):
        if not isinstance(node, Tag):
            pieces.append(str(node))
            return
        if node.name in boundary:
            pieces.append(" ")
        for child in node.children:
            walk(child)
        if node.name in boundary:
            pieces.append(" ")

    walk(tag)
    return " ".join("".join(pieces).split())


@dataclass(frozen=True)
class HeadingStyle:
    bold: bool = False
    italic: bool = False
    underline: bool = False
    size: float = 0
    indent: float = 0

    @property
    def emphasized(self) -> bool:
        return self.bold or self.italic or self.underline

    @property
    def key(self) -> tuple:
        return (
            self.underline,
            self.bold,
            not self.italic,
            round(self.size * 2) / 2,
            -round(self.indent, 1),
        )


def heading_style(tag: Tag) -> HeadingStyle:
    total = bold = italic = underline = 0
    size = 0.0
    for text in tag.find_all(string=True):
        n = len(str(text).strip())
        if not n:
            continue
        chain = []
        p = text.parent
        while isinstance(p, Tag):
            chain.append(p)
            if p is tag:
                break
            p = p.parent
        style = {}
        for p in reversed(chain):
            style.update(inline_styles(p))
            if p.name in {"b", "strong"}:
                style["font-weight"] = "700"
            if p.name in {"i", "em"}:
                style["font-style"] = "italic"
            if p.name == "u":
                style["text-decoration"] = "underline"
        weight = style.get("font-weight", "")
        bold += n * (weight in {"bold", "bolder"} or bool(re.match(r"[6-9]00", weight)))
        italic += n * (style.get("font-style") == "italic")
        underline += n * ("underline" in style.get("text-decoration", ""))
        m = re.match(r"([\d.]+)(pt|px)", style.get("font-size", ""))
        if m:
            size = max(size, float(m[1]) * (0.75 if m[2] == "px" else 1))
        total += n
    indent = 0.0
    for name in ["margin-left", "padding-left", "text-indent"]:
        m = re.match(r"(-?[\d.]+)", inline_styles(tag).get(name, ""))
        if m:
            indent += float(m[1])
    return HeadingStyle(
        bold >= max(total, 1) * 0.85,
        italic >= max(total, 1) * 0.85,
        underline >= max(total, 1) * 0.85,
        size,
        indent,
    )


@dataclass
class TocContext:
    levels: dict[str, int] = field(default_factory=dict)
    entries: list[dict] = field(default_factory=list)
    rejected: list[dict] = field(default_factory=list)


def build_toc_context(source: str | bytes) -> TocContext:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
        soup = BeautifulSoup(source, "lxml")
    all_tags = list(soup.find_all())
    order = {id(t): i for i, t in enumerate(all_tags)}
    context = TocContext()
    for table in soup.find_all("table"):
        # Restrict directory candidates to the front, not the final exhibits index.
        if order[id(table)] > len(all_tags) * 0.15:
            continue
        rows = [r for r in table.find_all("tr") if r.find_parent("table") is table]
        links = table.select('a[href^="#"]')
        numbered = sum(bool(re.search(r"\s+\d+\s*$", source_text(r))) for r in rows)
        linked_pages = sum(bool(re.fullmatch(r"\d+", source_text(a))) for a in links)
        if (
            len(links) < 6
            or len(rows) < 6
            or max(numbered, linked_pages) < len(rows) * 0.5
        ):
            continue
        for row in rows:
            for a in row.select('a[href^="#"]'):
                fragment = a["href"][1:]
                label = re.sub(r"\s+\d+\s*$", "", source_text(row)).strip()
                target = soup.find(id=fragment) or soup.find(attrs={"name": fragment})
                if not target or not label:
                    context.rejected.append(
                        dict(fragment=fragment, reason="missing local target or label")
                    )
                    continue
                candidates = [target] + list(
                    target.find_all(["p", "div", "h1", "h2", "h3", "h4", "h5", "h6"])
                )
                candidates += list(
                    target.find_all_next(
                        ["p", "div", "h1", "h2", "h3", "h4", "h5", "h6"], limit=20
                    )
                )
                expected = normalized(label)
                match = next(
                    (
                        t
                        for t in candidates
                        if 0 < len(source_text(t)) <= 250
                        and (
                            normalized(source_text(t)) == expected
                            or expected in normalized(source_text(t))
                            or normalized(source_text(t)) in expected
                        )
                        and len(normalized(source_text(t))) >= 3
                    ),
                    None,
                )
                if match is None:
                    context.rejected.append(
                        dict(
                            fragment=fragment, reason="target heading text not verified"
                        )
                    )
                    continue
                text = source_text(match)
                key = normalized(text)
                if re.match(r"part\s+[ivx]+\b", key):
                    level = 0
                elif re.match(r"items?\s+\d", key):
                    level = 1
                else:
                    label_cells = [
                        c
                        for c in row.find_all(["td", "th"])
                        if len(normalized(source_text(c)).split()) >= 2
                    ]
                    level = (
                        0
                        if heading_style(label_cells[0] if label_cells else row).bold
                        else 1
                    )
                if key in context.levels and context.levels[key] != level:
                    context.rejected.append(
                        dict(fragment=fragment, reason="conflicting title level")
                    )
                    continue
                context.levels[key] = level
                context.entries.append(
                    dict(title=text, label=label, fragment=fragment, level=level)
                )
    return context


class TocHeadingClassifier(AbstractElementwiseProcessingStep):
    """Classify headings before repeated-header filtering, then assign levels.

    A verified directory target resets local style state. Styles are ordered
    within that scope, not by their first appearance on the cover or TOC.
    """

    def __init__(self, context: TocContext):
        super().__init__()
        self.context = context
        self.started = not bool(context.entries)
        self.base_level = -1
        self.local_stack: list[tuple[tuple, int]] = []

    def _process_element(
        self, element: AbstractSemanticElement, _: ElementProcessingContext
    ) -> AbstractSemanticElement:
        if isinstance(
            element,
            (
                TableElement,
                EmptyElement,
                ImageElement,
                IrrelevantElement,
                PageNumberElement,
            ),
        ):
            return element
        text = element.text.strip()
        key = normalized(text)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", XMLParsedAsHTMLWarning)
            soup = BeautifulSoup(element.get_source_code(), "lxml")
        tag = soup.body or soup
        short = (
            0 < len(text) <= 220
            and len(key.split()) <= 32
            and bool(re.search(r"[a-zA-Z]", text))
        )
        if not short:
            return element
        explicit = None
        if re.fullmatch(r"part\s+[ivx]+", key):
            explicit = 0
        elif re.match(r"items?\s+\d+[a-z]?\b", key):
            explicit = 1
        # Do not promote front-matter style labels, or a missing-link directory.
        if key in self.context.levels or explicit is not None:
            self.started = True
            level = self.context.levels.get(key, explicit)
            self.base_level = level
            self.local_stack = []
        elif not self.started or key in {"table of contents", "contents"}:
            return element
        else:
            style = heading_style(tag)
            if not style.emphasized:
                return element
            while self.local_stack and self.local_stack[-1][0] <= style.key:
                self.local_stack.pop()
            level = (
                self.local_stack[-1][1] + 1 if self.local_stack else self.base_level + 1
            )
            self.local_stack.append((style.key, level))
        return TitleElement.create_from_element(
            element, level=level, log_origin=self.__class__.__name__
        )
