"""Build stable documentation targets from the declared package API without starting Qt."""

import ast
from html import escape
from pathlib import Path

PACKAGE = Path(__file__).resolve().parents[1] / "src" / "qtdatatable"
SIGNAL_NOTES = {
    "page_changed": "A page has been accepted. Read its rows, matching count and totals.",
    "export_progress": "Number of rows processed by the current CSV writer.",
    "export_finished": "The export finished. The argument is None on success or the exception on failure.",
}
ALIAS_NOTES = {
    "RowData": "An independent record keyed by field name. May include metadata.",
    "RowInput": "A record mapping or positional cells in column definition order.",
    "RowId": "A stable hashable identifier. Supply row_key to keep IDs across replacements.",
    "RibbonItem": "One name in the ordered list of ribbon controls.",
    "DEFAULT_RIBBON": "The initial order when both search and filtering are enabled.",
    "Expression": "A single predicate or a group of predicates.",
}


def signature(name, func):
    """Keep public parameters, including keyword-only markers and default values."""
    args = func.args
    if args.args and args.args[0].arg in ("self", "cls"):
        args.args.pop(0)
    public = [
        (a, v)
        for a, v in zip(args.kwonlyargs, args.kw_defaults, strict=True)
        if not a.arg.startswith("_")
    ]
    args.kwonlyargs = [a for a, _ in public]
    args.kw_defaults = [v for _, v in public]
    if any(ast.unparse(d) == "property" for d in func.decorator_list):
        return f"{name}: {ast.unparse(func.returns)}"
    label = f"{name}({ast.unparse(args)})"
    if func.name != "__init__" and func.returns:
        label += f" -> {ast.unparse(func.returns)}"
    return label


def entry(name, label, note, related=""):
    ident = "api-" + name.lower().replace(".", "-").replace("_", "-")
    paragraphs = "".join(f"<p>{escape(p)}</p>" for p in note.split("\n\n") if p)
    return (
        f'<div class="api-entry" id="{ident}" data-symbol="{name}" tabindex="-1">'
        f'<a href="#{ident}"><code>{escape(label)}</code></a>{paragraphs}{related}</div>'
    )


def describe(name, node):
    if isinstance(node, ast.FunctionDef):
        return entry(name, signature(name, node), ast.get_docstring(node) or "")
    if not isinstance(node, ast.ClassDef):
        return entry(name, ast.unparse(node), ALIAS_NOTES.get(name, ""))
    label = name
    fields = []
    members = []
    for member in node.body:
        if isinstance(member, ast.AnnAssign) and isinstance(member.target, ast.Name):
            if not member.target.id.startswith("_"):
                fields.append(ast.unparse(member).replace("field(default_factory=dict)", "{}"))
        if isinstance(member, ast.FunctionDef):
            if member.name == "__init__":
                label = signature(name, member)
            elif not member.name.startswith("_") and member.name != "resizeEvent":
                symbol = f"{name}.{member.name}"
                note = ast.get_docstring(member) or ast.get_docstring(node) or ""
                members.append((member.name, entry(symbol, signature(symbol, member), note)))
        if (
            isinstance(member, ast.Assign)
            and isinstance(member.value, ast.Call)
            and ast.unparse(member.value.func) == "Signal"
        ):
            key = ast.unparse(member.targets[0])
            if key.startswith("_"):
                continue
            symbol = f"{name}.{key}"
            note = SIGNAL_NOTES.get(
                key, "Qt signal. See the signal reference for its arguments and timing."
            )
            link = (
                '<a href="#signals">Signal reference</a>'
                if name == "DataTable"
                else '<a href="#query-backed-tables">Page controller</a>'
            )
            members.append(
                (key, entry(symbol, f"{symbol} = {ast.unparse(member.value)}", note, link))
            )
    extra = ""
    if fields:
        extra = (
            '<ul class="api-fields">'
            + "".join(f"<li><code>{escape(f)}</code></li>" for f in fields)
            + "</ul>"
        )
    main = entry(name, label, ast.get_docstring(node) or "", extra)
    return "\n".join([main, *(block for _, block in sorted(members))])


def api_index():
    exports = ast.parse((PACKAGE / "__init__.py").read_text(encoding="utf-8")).body
    names = next(
        ast.literal_eval(n.value)
        for n in exports
        if isinstance(n, ast.Assign) and ast.unparse(n.targets[0]) == "__all__"
    )
    modules = {
        item.name: n.module for n in exports if isinstance(n, ast.ImportFrom) for item in n.names
    }
    declarations = {}
    for module in sorted(set(modules.values())):
        for node in ast.parse((PACKAGE / f"{module}.py").read_text(encoding="utf-8")).body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                name = node.name
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                name = ast.unparse(
                    node.target if isinstance(node, ast.AnnAssign) else node.targets[0]
                )
            else:
                continue
            if modules.get(name) == module:
                declarations[name] = node
    blocks = [
        '<h1 id="api-index">API index</h1>',
        "<p>Search for a name with <kbd>/</kbd> or choose a group below. Each signature links to its own entry. "
        'Read the <a href="#api-reference">API reference</a> for behaviour, examples and errors. '
        "Type annotations include internal names for callbacks and value types. Only the top-level names shown here are package exports.</p>",
    ]
    groups = {
        "Table widget": ["DataTable"],
        "Column builder": ["Column"],
        "Appearance and layouts": [
            "ColumnConfig",
            "ColumnLayout",
            "CellStyle",
            "BadgeStyle",
            "ThemeConfig",
            "RibbonItem",
            "DEFAULT_RIBBON",
        ],
        "Rows and predicates": [
            "RowId",
            "RowData",
            "RowInput",
            "Changes",
            "Filter",
            "FilterGroup",
            "Expression",
        ],
        "Page providers": [
            "ApiPagination",
            "JsonApiPageSource",
            "DataSource",
            "Page",
            "PageRequest",
            "PageController",
            "SQLiteSource",
            "iter_matching",
        ],
        "Files and adapters": [
            "ApiLoadError",
            "JsonApiSource",
            "ExportSnapshot",
            "ImportValidationError",
            "LoadConflictError",
            "TableColumn",
            "rows_from_cursor",
            "iter_rows_from_cursor",
            "rows_from_pandas",
            "rows_from_polars",
        ],
    }
    if sorted(n for group in groups.values() for n in group) != sorted(names):
        raise ValueError("The API index must list each public export once")
    for title, group in groups.items():
        slug = "index-" + title.lower().replace(" ", "-")
        blocks.append(f'<h2 id="{slug}">{title}</h2>')
        for name in group:
            contents = describe(name, declarations[name])
            count = contents.count('data-symbol="') - 1
            if count:
                contents = f'<details class="api-group"><summary>{name} · {count} members</summary>{contents}</details>'
            blocks.append(contents)
    return "\n".join(blocks)
