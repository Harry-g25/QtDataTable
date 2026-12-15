"""Exercise the same examples and defaults readers see in the manual."""

import ast
import inspect
import re
import subprocess
import sys
import tomllib
from importlib.metadata import version
from pathlib import Path

import pytest

import qtdatatable
from qtdatatable import Column, DataTable, PageController

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def snippets(path):
    return re.findall(r"```python\n(.*?)```", path.read_text(encoding="utf-8"), re.S)


def test_documented_constructor_defaults_and_public_methods():
    reference = (DOCS / "api-reference.md").read_text(encoding="utf-8")
    signature = re.search(r"`DataTable\((.*?)\)` constructs", reference, re.S).group(1)
    node = ast.parse(f"def constructor({signature}): pass").body[0].args
    documented = {
        arg.arg: ast.literal_eval(value) if value else inspect.Parameter.empty
        for arg, value in zip(
            node.args + node.kwonlyargs, node.defaults + node.kw_defaults, strict=True
        )
    }
    assert documented == {
        p.name: p.default
        for p in inspect.signature(DataTable.__init__).parameters.values()
        if p.name != "self"
    }
    for cls in (Column, DataTable, PageController):
        for name, member in vars(cls).items():
            if name.startswith("_") or name == "resizeEvent":
                continue
            if inspect.isfunction(member) or isinstance(member, classmethod):
                assert re.search(rf"\b{name}\b", reference), name
                assert member.__doc__, name


@pytest.mark.parametrize("guide", ["working-with-records", "editing-workflows", "files-and-export"])
def test_walkthroughs(guide, qtbot, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = DOCS / f"{guide}.md"
    blocks = snippets(path)
    if guide == "editing-workflows":
        blocks = blocks[:3]
    if guide == "files-and-export":
        text = path.read_text(encoding="utf-8")
        (tmp_path / "delivery.csv").write_text(
            re.search(r"```text\n(.*?)```", text, re.S).group(1), encoding="utf-8"
        )
        blocks = blocks[:1]
    namespace = {}
    for block in blocks:
        exec(compile(block, str(path), "exec"), namespace)
    table = next(value for value in namespace.values() if isinstance(value, DataTable))
    qtbot.addWidget(table)
    if guide == "working-with-records":
        assert (tmp_path / "due-jobs.csv").read_text(encoding="utf-8").count("\n") == 3
    if guide == "files-and-export":
        assert table.get_column_values("qty") == [14, 6]


@pytest.mark.parametrize("path", [ROOT / "README.md", DOCS / "getting-started.md"])
def test_first_table(path, tmp_path):
    program = snippets(path)[0].replace(
        "app.exec()",
        """
from PySide6.QtCore import QTimer
assert table.isVisible() and table.row_count()==2
QTimer.singleShot(0, app.quit)
app.exec()
""",
    )
    subprocess.run([sys.executable, "-c", program], cwd=tmp_path, timeout=30, check=True)


@pytest.mark.parametrize(
    "guide",
    [
        "columns-and-values",
        "filters-and-sorting",
        "layout-and-actions",
        "sql-and-saving",
        "reports-and-printing",
        "loading-and-dataframes",
    ],
)
def test_detailed_guide_examples(guide, qtbot, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    path = DOCS / f"{guide}.md"
    namespace = {}
    for number, block in enumerate(snippets(path)):
        if guide == "loading-and-dataframes" and number >= 2:
            continue  # Optional adapters are exercised separately.
        exec(compile(block, str(path), "exec"), namespace)
        if guide == "loading-and-dataframes" and number == 0:
            qtbot.waitUntil(lambda: namespace["received"] == [1000, 2000, 2500])
            assert namespace["jobs"].row_count() == 2500
    for value in namespace.values():
        if isinstance(value, DataTable):
            qtbot.addWidget(value)
    if guide == "reports-and-printing":
        assert (tmp_path / "outstanding-wide.pdf").read_bytes().startswith(b"%PDF")


@pytest.mark.parametrize("adapter", ["pandas", "polars"])
def test_dataframe_guide(adapter, qtbot):
    pytest.importorskip(adapter)
    path = DOCS / "loading-and-dataframes.md"
    block = next(b for b in snippets(path) if f"import {adapter} as" in b)
    namespace = {}
    exec(compile(block, str(path), "exec"), namespace)
    qtbot.addWidget(next(v for v in namespace.values() if isinstance(v, DataTable)))


def test_website_includes_every_guide_example_and_public_symbol():
    html = (DOCS / "index.html").read_text(encoding="utf-8")
    for path in DOCS.glob("*.md"):
        assert f'aria-labelledby="{path.stem}"' in html
        assert f'href="#{path.stem}"' in html
    for path in (ROOT / "examples").glob("*.py"):
        assert f'id="{path.stem.replace("_", "-")}"' in html
    names = set(re.findall('data-symbol="([^"]+)"', html))
    assert {n for n in names if "." not in n} == set(qtdatatable.__all__)
    for cls in (DataTable, Column, PageController):
        for key, value in vars(cls).items():
            if key.startswith("_") or key == "resizeEvent":
                continue
            if inspect.isfunction(value) or isinstance(value, (property, classmethod)):
                assert f"{cls.__name__}.{key}" in names
    assert "_cancel: Event" not in html


def test_site_and_package_share_a_version():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    release = project["version"]
    html = (DOCS / "index.html").read_text(encoding="utf-8")
    assert f"<title>QtDataTable {release} " in html
    assert version("QtDataTable") == release
    assert f"## {release}\n" in (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"v{release}" in (DOCS / "publishing.md").read_text(encoding="utf-8")


def test_pypi_readme_links_to_the_generated_manual():
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    site = project["urls"]["Documentation"]
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    html = (DOCS / "index.html").read_text(encoding="utf-8")
    links = re.findall(r"\]\(([^)]+)\)", readme)
    assert site in links
    for target in links + [project["urls"]["Changelog"]]:
        assert target.startswith("https://"), target
        if not target.startswith(site) or target == site:
            continue
        local = target.removeprefix(site)
        if local.startswith("#"):
            assert f'id="{local[1:]}"' in html
        else:
            assert (DOCS / local).is_file()
