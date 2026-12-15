"""Render the offline manual from the Markdown guides and the example sources."""

import argparse
import ast
import re
import tomllib
from collections import Counter
from html import escape, unescape
from pathlib import Path

import markdown
from api_index import api_index
from pygments import highlight
from pygments.formatters import HtmlFormatter
from pygments.lexers import PythonLexer

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"
EXAMPLES = ROOT / "examples"
GUIDES = {
    "Start here": {
        "getting-started": "Install the widget and build your first editable table.",
        "working-with-records": "Track a job by ID through sorting, editing and export.",
        "migration": "Move an existing app from 1.0 and check its behaviour.",
    },
    "Build a table": {
        "columns-and-values": "Map lookup labels, calculate totals and validate related fields.",
        "filters-and-sorting": "Combine conditions, handle blanks and save a reusable view.",
        "editing-workflows": "Paste a rectangle, replace text, undo edits and remember settings.",
        "layout-and-actions": "Configure the ribbon, menus, keyboard and selection callbacks.",
        "customisation": "Choose widths, editors, badges, colours and density.",
    },
    "Connect data": {
        "http-apis": "Load JSON from an API, map fields and refresh safely.",
        "data-sources-and-workers": "Run background queries and navigate large results by page.",
        "loading-and-dataframes": "Stream batches, handle cancellation and convert dataframes.",
        "sql-and-saving": "Save a reviewed batch to SQLite and handle conflicting edits.",
        "files-and-export": "Import CSV and Excel files, diagnose errors and export matches.",
        "reports-and-printing": "Summarise a selection, print a view or create a PDF.",
    },
    "Reference": {
        "api-reference": "Look up behaviour, defaults, return values and signals.",
        "api-index": "Jump to a specific method, property, signal or type.",
        "examples": "Copy complete applications and provider implementations.",
        "troubleshooting": "Diagnose display, edit, refresh and file problems.",
    },
    "Development": {
        "architecture": "Understand the model and view, thread ownership and test suite.",
        "benchmarks": "Reproduce the measurements and check performance limits.",
        "publishing": "Rebuild this guide, verify the wheel and prepare a release.",
        "release-notes": "Review changes by version.",
    },
}


def code_card(language: str, text: str) -> str:
    if language == "python":
        ast.parse(text)
        rendered = highlight(text, PythonLexer(), HtmlFormatter(nowrap=True))
    else:
        rendered = escape(text)
    label = {"python": "Python", "powershell": "PowerShell", "sh": "Terminal"}.get(language, "Text")
    return f'<div class="code-card"><div class="code-header"><span class="code-label">{label}</span></div><pre tabindex="0"><code class="highlight">{rendered}</code></pre></div>'


def example_id(path: Path) -> str:
    return path.stem.replace("_", "-")


def examples() -> str:
    blocks = [
        '<h1 id="examples">Examples</h1>',
        "<p>Run each command from the checkout after installing the project. Expand a file to read or copy its full source.</p>",
    ]
    for path in sorted(EXAMPLES.glob("*.py")):
        code = path.read_text(encoding="utf-8")
        caption = path.stem.replace("_", " ").capitalize()
        command = (
            f"python examples/{path.name}"
            if "__main__" in code
            else "Provider definitions for use in your own application"
        )
        blocks.append(
            f'<details class="example" id="{example_id(path)}"><summary>{caption} · <code>{command}</code></summary>{code_card("python", code)}</details>'
        )
    return "\n".join(blocks)


def render(name: str) -> str:
    if name == "examples":
        return examples()
    if name == "api-index":
        return api_index()
    if name == "release-notes":
        source = (
            (ROOT / "CHANGELOG.md")
            .read_text(encoding="utf-8")
            .replace("# Changelog", "# Release notes", 1)
        )
    else:
        source = (DOCS / f"{name}.md").read_text(encoding="utf-8")
    html = markdown.markdown(source, extensions=["tables", "fenced_code", "toc"])
    html = re.sub(
        r'<pre><code(?: class="language-([^"]+)")?>(.*?)</code></pre>',
        lambda m: code_card(m[1], unescape(m[2])),
        html,
        flags=re.DOTALL,
    )
    html = html.replace("<table>", '<div class="table-wrap" tabindex="0"><table>').replace(
        "</table>", "</table></div>"
    )
    html = html.replace("<th>", '<th scope="col">')
    html = re.sub(r'href="([\w-]+)\.md(?:#([^"]+))?"', lambda m: f'href="#{m[2] or m[1]}"', html)
    html = re.sub(
        r'href="../examples/([\w-]+\.py)"', lambda m: f'href="#{example_id(Path(m[1]))}"', html
    )
    html = html.replace('href="../examples/"', 'href="#examples"')
    html = html.replace('href="index.html#', 'href="#')
    html = html.replace('href="https://harry-g25.github.io/QtDataTable/#', 'href="#')
    return html


def build() -> str:
    included = {name for group in GUIDES.values() for name in group}
    missing_guides = {p.stem for p in DOCS.glob("*.md")} - included
    if missing_guides:
        raise ValueError(f"Add these guides to GUIDES: {missing_guides}")
    version = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "version"
    ]
    navigation = []
    directory = []
    articles = []
    for group, guides in GUIDES.items():
        directory.append(f"<section><h3>{group}</h3><ul>")
        navigation.append(f'<div class="nav-group"><p class="nav-label">{group}</p><ul>')
        if not articles:
            navigation.append(
                '<li><a href="#top">Overview</a></li><li><a href="#all-guides">All guides</a></li>'
            )
        for name, description in guides.items():
            sections = []

            def heading(
                match: re.Match[str],
                name: str = name,
                description: str = description,
                sections=sections,
            ) -> str:
                level = int(match[1]) + 1
                slug = name if level == 2 else match[2]
                title = match[3]
                if slug == "datatable":
                    slug = "datatable-constructor"
                    title = "DataTable constructor"
                if level == 2:
                    directory.append(
                        f'<li><a href="#{slug}">{title}</a><p>{escape(description)}</p></li>'
                    )
                    navigation.append(f'<li><a href="#{slug}">{title}</a></li>')
                else:
                    sections.append(f'<a href="#{slug}">{title}</a>')
                    navigation.append(
                        f'<li class="sub-item"><a class="sub-link" href="#{slug}">{title}</a></li>'
                    )
                return f'<h{level} id="{slug}" tabindex="-1">{title}<a class="heading-link" href="#{slug}" aria-label="Link to this section">#</a></h{level}>'

            article = render(name)
            article = re.sub(r'<h([1-4]) id="([^"]+)">(.*?)</h\1>', heading, article)
            if sections:
                toc = (
                    '<nav class="in-guide" aria-label="In this guide">'
                    + "".join(sections)
                    + "</nav>"
                )
                article = article.replace("</h2>", "</h2>" + toc, 1)
            articles.append(
                f'<section class="doc-section" aria-labelledby="{name}">\n{article}\n<a class="guide-return" href="#all-guides">↑ All guides</a></section>'
            )
        navigation.append("</ul></div>")
        directory.append("</ul></section>")
    template = (ROOT / "scripts" / "guide.html").read_text(encoding="utf-8")
    template = template.replace("{{VERSION}}", escape(version)).replace(
        "<!-- directory -->", "\n".join(directory)
    )
    document = template.replace("<!-- contents -->", "\n".join(navigation)).replace(
        "<!-- articles -->", "\n".join(articles)
    )
    ids = re.findall(' id="([^"]+)"', document)
    duplicates = {i for i, count in Counter(ids).items() if count > 1}
    missing = set(re.findall('href="#([^"]+)"', document)) - set(ids)
    if missing or duplicates:
        raise ValueError(f"Missing targets {missing}, duplicate IDs {duplicates}")
    for asset in re.findall('(?:src="assets/|data-demo=")([^"]+)"', document):
        if not (DOCS / "assets" / asset).exists():
            raise ValueError(f"Missing asset {asset}")
    return document


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    output = DOCS / "index.html"
    html = build()
    if args.check:
        if output.read_text(encoding="utf-8") != html:
            raise SystemExit("Stale documentation. Run python scripts/build_docs.py")
    else:
        output.write_text(html, encoding="utf-8", newline="\n")
    print(
        f"Verified {len(list(DOCS.glob('*.md')))} guides and {len(list(EXAMPLES.glob('*.py')))} examples."
    )


if __name__ == "__main__":
    main()
