# Install and package SVG Vectorizer

## Install in Codex

1. Download the source ZIP from [GitHub Releases](https://github.com/Lainterus1/svg-vectorizer/releases/latest) and extract it to a persistent directory. The plugin manifest is `.codex-plugin/plugin.json` at the archive root.
2. In your supported Codex client, ask Plugin Creator to add the extracted folder to your personal marketplace. Give it the absolute path and ask it to preserve existing catalogue entries. If you already registered your marketplace, install the plugin with `codex plugin add --json svg-vectorizer@<marketplace-name>`. The result includes the installed folder as `installedPath`.
3. Install the Python and Node dependencies in that installed folder using the [CLI setup](USAGE.md#install). Open a new Codex task so it discovers both skills.
4. Ask Codex to trace a supplied PNG, or to draw an editable SVG and move a named part. You can inspect the `SKILL.md` it selected to confirm that the task used the installed copy.

[Tracing skill](../skills/vectorize/SKILL.md) · [Authoring skill](../skills/svg-create/SKILL.md) · [Codex plugin guide](https://developers.openai.com/plugins/build/plugins)

## Update from 0.1.1

Extract the new release into a new folder. Point your existing marketplace entry at that folder, then install the updated version with the same plugin selector. Repeat dependency setup in the newly installed folder and open a new task. Confirm that the client reports `0.5.0` and offers both skills. For a CLI checkout, reinstall the editable package and run `npm ci --ignore-scripts` from the updated source directory.

Keep your artwork in your project directory. For recovery, keep the previous plugin folder until both workflows pass. Repoint the marketplace entry and reinstall that copy if recovery is needed.

## Build a clean ZIP

```bash
.venv/bin/python -m unittest discover -s specs -v
.venv/bin/python -m unittest discover -s tests -v
.venv/bin/python -m tests.smoke --output-dir build/smoke
.venv/bin/python scripts/package_plugin.py -o dist/svg-vectorizer.zip
```

The builder packages exact paths from [distribution-files.json](../distribution-files.json), with plugin files at the archive root. It checks required files and manifest images and rejects unsafe paths, symbolic links and Windows reparse points. Archive ordering, entry modes and timestamps are fixed. Repeated builds with the same inputs in the same environment produce identical bytes. The builder prints the SHA-256.

Extract into a fresh directory, install dependencies and repeat the tests. The ZIP contains source and metadata. It depends on the documented Python and Node runtimes.

## License and provenance

The original MIT license and copyright 2026 Lainterus1 are preserved. SVG Vectorizer was extracted from the High Grade project. The package runs independently. The demo artwork is original project material.

Dependencies retain their own licenses. See the [requirements](../requirements.txt) and [Node package manifest](../package.json). GitHub Releases distributes the standalone package. OpenAI directory submission has its own [publishing workflow](https://developers.openai.com/plugins/deploy/submission).
