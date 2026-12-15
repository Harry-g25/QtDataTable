# Publishing

## Publish the documentation to GitHub Pages

The static site uses the Markdown guides in `docs/`, the template in
`scripts/guide.html`, the package source, `CHANGELOG.md` and every Python
file in `examples/`. Edit those sources, then regenerate the guide. The
version label comes from `pyproject.toml`. Run these commands from the
project root in a virtual environment.

```sh
python -m pip install -e ".[dev,docs,excel,benchmark]"
python scripts/build_docs.py
python scripts/build_docs.py --check
python scripts/check_examples.py
```

The generator checks Python syntax in snippets, links to examples,
section targets, public exports and duplicate IDs. The example check opens
each runnable program in its own offscreen process with temporary preferences.
The Linux job compares committed HTML with fresh output. Each change to the
manual should update the relevant inputs.

| Change | Files to update |
| --- | --- |
| New guide | Add a Markdown file with a level-one heading. Add its name and short description to `GUIDES` in `scripts/build_docs.py`. Use unique section headings for link targets. |
| Public method | Update its signature and docstring in `src/qtdatatable/`. Describe behaviour and errors in the API reference. Add an example and a test. The API index reads the source directly. |
| New package export | Add it to `__all__` and the appropriate group in `scripts/api_index.py`. |
| Walkthrough or demo | Keep the snippets in execution order. Exercise them in `tests/test_documentation.py`. Example files are embedded in full. |
| Release | Update the version, changelog, installation and migration instructions. Regenerate the site and reinstall the checkout to refresh local metadata. |

Run `python scripts/capture_demo.py` after a
change to the widget appearance. Check the screenshots and GIF in
`docs/assets/` and include them with the updated HTML.

Open `docs/index.html` for a local preview. For an HTTP preview, run
`python -m http.server 8000 --directory docs` from the project root and
visit <http://localhost:8000/>.

1. Commit the generated site together with its sources, including new guides,
   assets, scripts and examples. Push the branch you want to publish.
2. In the GitHub repository, open **Settings → Pages**. Under **Source**,
   choose **Deploy from a branch**.
3. Select your branch and the **/docs** folder, then select **Save**.
4. Once deployment completes, open the [project website](https://harry-g25.github.io/QtDataTable/).
   Check the displayed version, search for `bind_settings` and open an example.

The site uses `index.html`, `styles.css` and `script.js` directly.
`.nojekyll` tells GitHub Pages to serve the static files as they are.
Commit the generated `index.html` alongside its sources.
See [GitHub's publishing source guide](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site).

## Publish to PyPI

### Set up Trusted Publishing

1. Push the project to a GitHub repository with Actions enabled.
2. In the repository's **Settings → Environments**, create an environment
   named `pypi`. Under **Deployment branches and tags**, allow the tag pattern
   `v*`. Restrict who can create release tags in the repository.
3. On [PyPI → Publishing](https://pypi.org/manage/account/publishing/), add a
   [pending GitHub publisher](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/)
   with these values:

   | Field | Value |
   | --- | --- |
   | PyPI project name | `QtDataTable` |
   | Owner | `Harry-g25` |
   | Repository name | `QtDataTable` |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

   A pending publisher creates the PyPI project on the first successful upload.
   If you already own the project on PyPI, add the GitHub publisher in its
   [project settings](https://docs.pypi.org/trusted-publishers/adding-a-publisher/).
   GitHub authenticates to PyPI using OpenID Connect, so you do not need to
   create an API token or store a GitHub secret.

### Release a version

For 2.0.0 the distribution names are `qtdatatable-2.0.0.tar.gz` and
`qtdatatable-2.0.0-py3-none-any.whl`. The source archive includes the guides,
examples and build scripts. The wheel installs the Python package.

```sh
python scripts/build_docs.py --check
python -m pytest
ruff check .
ruff format --check .
mypy
mypy examples
python -m build
python -m twine check --strict dist/qtdatatable-2.0.0.tar.gz dist/qtdatatable-2.0.0-py3-none-any.whl
```

1. Check `git status --short` for untracked code, assets and tests. Commit
   intended source files and push the release commit. Check **Checks** in
   GitHub Actions and inspect the `python-distributions` artifact.
2. Create a GitHub release targeting that commit with tag `v2.0.0`. The
   workflow compares it to the exact version in `pyproject.toml`.
3. Publishing the GitHub release triggers **Publish to PyPI**. A branch push
   alone runs checks. The release job tests Windows, Linux and macOS, builds
   and validates the distributions and tests the installed wheel. It then
   uploads the verified files through the `pypi` environment.
4. After the upload, check the [project on PyPI](https://pypi.org/project/QtDataTable/)
   and install the specific release in a clean virtual environment.

```sh
python -m pip install "QtDataTable==2.0.0"
python -c "from importlib.metadata import version; from qtdatatable import DataTable; print(version('QtDataTable'))"
```

Use a new version for every release. PyPI does not let you replace files that
have already been uploaded.
