"""Synthetic regressions for the opt-in 10-K hierarchy path (no network)."""

from __future__ import annotations

import pytest

from sec_parser import Edgar10KParser, Edgar10QParser, TitleElement, TreeBuilder
from sec_parser.processing_engine.html_tag_parser import HtmlTagParser
from sec_parser.semantic_elements.table_element.table_element import TableElement


def document(
    body, labels=("Business", "Risks", "Properties", "Legal", "Markets", "Accounts")
):
    rows = "".join(
        f'<tr><td><b>{title}</b></td><td><a href="#s{i}">{i + 1}</a></td></tr>'
        for i, title in enumerate(labels)
    )
    tails = "".join(
        f'<p id="s{i}"><b>{title}</b></p><p>Later paragraph.</p>'
        for i, title in enumerate(labels)
        if i
    )
    return f"<html><body><p><b>TABLE OF CONTENTS</b></p><table>{rows}</table>{body}{tails}</body></html>"


def parse(source):
    return Edgar10KParser(hierarchy="toc").parse(source)


def headings(source):
    nodes = list(TreeBuilder().build(parse(source)).nodes)
    return [n for n in nodes if isinstance(n.semantic_element, TitleElement)]


def find(nodes, text):
    return next(n for n in nodes if n.text.strip() == text)


def test_toc_header_does_not_own_body():
    ns = headings(
        document(
            '<p id="s0"><b>Business</b></p><p><b>Overview</b></p><p>Real body.</p>'
        )
    )
    n = find(ns, "Business")
    assert n.parent is None
    assert not any(x.text == "TABLE OF CONTENTS" for x in ns)


def test_toc_custom_parent_and_body_children():
    source = document(
        '<p id="s0"><b>Business</b></p><p><b><u>Operations</u></b></p><p><b>Domestic</b></p><p>Paragraph.</p>'
    )
    ns = headings(source)
    assert find(ns, "Operations").parent is find(ns, "Business")
    assert find(ns, "Domestic").parent is find(ns, "Operations")


def test_sibling_headings_not_chained():
    source = document(
        '<p id="s0"><b>Business</b></p><p><b>General</b></p><p>One.</p><p><b>Description</b></p><p>Two.</p>'
    )
    ns = headings(source)
    assert find(ns, "General").parent is find(ns, "Business")
    assert find(ns, "Description").parent is find(ns, "Business")


def test_italic_subsection_is_deeper():
    source = document(
        '<p id="s0"><b>Business</b></p><p><b>Description</b></p><p><i>Franchises</i></p><p>Details.</p>'
    )
    ns = headings(source)
    assert find(ns, "Franchises").parent is find(ns, "Description")


def test_repeated_heading_is_not_deleted_as_page_header():
    source = document(
        '<p id="s0"><b>Business</b></p><p><b><u>Products</u></b></p><p><b>Automotive</b></p><p>One.</p><p><b><u>Technology</u></b></p><p><b>Automotive</b></p><p>Two.</p>'
    )
    ns = headings(source)
    autos = [n for n in ns if n.text == "Automotive"]
    assert len(autos) == 2
    assert [n.parent.text for n in autos] == ["Products", "Technology"]


def test_inline_span_split_part_is_reconstructed():
    ns = headings(
        "<html><body><p><b><span>P</span><span>ART I</span></b></p><p><b>ITEM 1. BUSINESS</b></p><p>Body.</p></body></html>"
    )
    assert find(ns, "ITEM 1. BUSINESS").parent is find(ns, "PART I")


def test_no_toc_uses_styles_without_first_seen_pollution():
    ns = headings(
        "<html><body><p><b><u>Products</u></b></p><p><b>Cars</b></p><p><b>Storage</b></p></body></html>"
    )
    assert find(ns, "Cars").parent is find(ns, "Products")
    assert find(ns, "Storage").parent is find(ns, "Products")


def test_table_is_not_converted_to_heading():
    table = "<table><tr><th>Year</th><th>Value</th></tr><tr><td>2023</td><td>100</td></tr><tr><td>2022</td><td>90</td></tr></table>"
    es = parse(document('<p id="s0"><b>Business</b></p>' + table))
    ts = [e for e in es if isinstance(e, TableElement) and "2023" in e.text]
    assert len(ts) == 1 and "rowspan" not in ts[0].get_source_code()
    assert "<td>100</td>" in ts[0].get_source_code()


def test_missing_anchor_does_not_fabricate_title():
    source = document("<p>Only a paragraph, no Business target.</p>")
    assert not any(n.text == "Business" for n in headings(source))


def test_parser_can_be_reused_without_cross_document_state():
    p = Edgar10KParser(hierarchy="toc")
    a = p.parse(document('<p id="s0"><b>Business</b></p><p><b>General</b></p>'))
    b = p.parse(
        "<html><body><p><b><u>Products</u></b></p><p><b>Cars</b></p></body></html>"
    )
    ns = list(TreeBuilder().build(b).nodes)
    assert find(ns, "Cars").parent is find(ns, "Products")
    assert a


def test_parse_from_tags_uses_same_hierarchy():
    source = document('<p id="s0"><b>Business</b></p><p><b>General</b></p>')
    p = Edgar10KParser(hierarchy="toc")
    es = p.parse_from_tags(HtmlTagParser().parse(source))
    ns = list(TreeBuilder().build(es).nodes)
    assert find(ns, "General").parent is find(ns, "Business")


def test_invalid_mode_rejected():
    with pytest.raises(ValueError):
        Edgar10KParser(hierarchy="unknown")


def test_custom_pipeline_and_toc_rejected():
    with pytest.raises(ValueError):
        Edgar10KParser(get_steps=lambda: [], hierarchy="toc")


def test_legacy_mode_is_default():
    a = Edgar10KParser()
    b = Edgar10KParser(hierarchy="legacy")
    assert [type(s) for s in a.get_default_steps()] == [
        type(s) for s in b.get_default_steps()
    ]


def test_10q_pipeline_unchanged():
    assert any(
        type(s).__name__ == "TopSectionManagerFor10Q"
        for s in Edgar10QParser().get_default_steps()
    )
