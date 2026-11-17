# Publishing

## Publish the documentation to GitHub Pages

Open `docs/index.html` for a local preview. For an HTTP preview, run
`python -m http.server 8000 --directory docs` from the project root and
visit <http://localhost:8000/>.

1. Commit and push the `docs` folder to the branch you want to publish.
2. In the GitHub repository, open **Settings → Pages**. Under **Source**,
   choose **Deploy from a branch**.
3. Select your branch and the **/docs** folder, then select **Save**.
4. Once deployment completes, open the URL shown in **Settings → Pages**.

The site uses `index.html`, `styles.css` and `script.js` directly.
`.nojekyll` tells GitHub Pages to serve the static files as they are.
Update `index.html` when the Markdown guides or runnable examples change.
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
   | Owner | Your GitHub username or organisation |
   | Repository name | The GitHub repository containing these workflows |
   | Workflow name | `release.yml` |
   | Environment name | `pypi` |

   A pending publisher creates the PyPI project on the first successful upload.
   If you already own the project on PyPI, add the GitHub publisher in its
   [project settings](https://docs.pypi.org/trusted-publishers/adding-a-publisher/).
   GitHub authenticates to PyPI using OpenID Connect, so you do not need to
   create an API token or store a GitHub secret.

### Release a version

1. Confirm `[project].version` in `pyproject.toml` and update the changelog.
   Commit and push the changes. Run **Checks** in GitHub Actions to preview the
   build and inspect the `python-distributions` artifact.
2. Create a GitHub release targeting that commit. Use the package version
   with a `v` prefix as the tag: `v0.1.0` for version `0.1.0`.
3. Publish the GitHub release. **Publish to PyPI** checks the tag, runs the
   Windows test matrix, builds the source distribution and wheel, validates
   both with Twine, and tests the installed wheel. It uploads the verified
   files only after all checks pass.
4. Check the project on PyPI and install it in a clean environment:

   ```powershell
   python -m pip install QtDataTable
   python -c "from qtdatatable import DataTable; print(DataTable.__name__)"
   ```

Use a new version for every release. PyPI does not let you replace files that
have already been uploaded.
