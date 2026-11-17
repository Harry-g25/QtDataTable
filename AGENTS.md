# QtDataTable development

- Use the `src` layout. The public widget owns the view and its models.
- Keep row identity in the source model. Convert proxy indexes before reading or changing records.
- Validate batches before notifying Qt. Use incremental signals for inserts, deletes, and edits.
- Perform widget and model mutations on the GUI thread.
- Keep public API docstrings, the reference, examples, and tests in sync.
- Run `python -m pytest`, `ruff check .`, `ruff format --check .`, and `mypy` before release.
- Use the benchmark harness when changing sorting, filtering, or rendering.

