# Experimental TOC-aware 10-K hierarchy

This research fork adds an **opt-in** heading correction path. It is not an
upstream release and does not claim universal SEC filing accuracy. The existing
10-Q pipeline and default 10-K heading pipeline are retained.

```python
import sec_parser as sp

html = open("filing.htm", "rb").read()
parser = sp.Edgar10KParser(hierarchy="toc")
elements = parser.parse(html)
tree = sp.TreeBuilder().build(elements)
print(sp.render(tree))
print(parser.hierarchy_diagnostics)
```

`hierarchy="legacy"` remains the default. Custom `get_steps` is supported only
in legacy mode, rather than silently overriding the requested TOC mode.
`parse_from_tags` and repeated calls to the same parser also build fresh context.

## What changes

The old style classifier assigns levels in the order that highlighted styles
first appear. Cover pages and contents headings can therefore become parents of
unrelated body sections. Repeated subheadings can also be removed as page headers
before they are recognized as headings.

The new path:

1. Finds candidate contents tables near the start of the filing.
2. Resolves local `href="#fragment"` targets and checks the target heading text.
   Missing targets and conflicting levels are reported, not fabricated.
3. Uses explicit PART/ITEM numbering and verified TOC levels as scope boundaries.
4. Orders emphasized inline styles within the current scope, including underline,
   bold, italic, font size and indentation. It does not reuse first-seen cover styles.
5. Classifies headings before repeated-page-header filtering, preserving repeated
   genuine subheadings. It leaves tables and images as their existing element types.
6. Keeps body blocks separate instead of applying the legacy adjacent-text merger.
   This is intentional for navigation; element counts need not match legacy mode.

The fork also fixes a small shared table-metrics error: a row containing `th` but
no `td` should not make table detection fail. This improvement applies to both
legacy and TOC modes; it does not infer missing cell values or normalize financial
tables into an accounting schema.

No PDF parser, LLM, GPU, question/answer labels, company-name rules or network call
is used by the hierarchy code. Source element HTML and table spans remain available
through the normal semantic-element API. PDF physical-page alignment belongs in a
separate dataset adapter and is not supplied by this module.

## Limits

- Front-directory detection currently scans the first 15% of DOM tags and needs
  at least six linked rows. Sparse/late directories can fall back to styles.
- Directory matching is text-based after local fragment resolution. Repeated
  identical target titles, ambiguous styles and inconsistent source markup remain
  potential failure modes; reported diagnostics do not certify complete coverage.
- External CSS, arbitrary font inheritance and every SEC filing template are not
  implemented. A style-derived tree is still a heuristic, not a native semantic truth.
- Short bold/italic notes can still be false headings. Images are retained as
  source elements, not understood or mapped to PDF pages.
- The initial real-document regressions are two previously inspected 10-K filings
  (a custom TOC and a PART/ITEM document), not an independent whole-corpus benchmark.
- Using original filing HTML is an HTML-assisted input setting. Do not present it
  as identical to a PDF-only baseline unless all compared systems receive the same
  upstream representation.

Run the network-free synthetic regressions with:

```bash
python -m pytest -q tests/unit/processing_steps/test_toc_10k_hierarchy.py
```

The upstream MIT license and attribution are retained. No datasets, account
credentials or private research artifacts are required by these tests.
