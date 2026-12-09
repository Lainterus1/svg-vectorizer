# SVG Vectorizer

Create and edit SVG artwork, trace PNG, JPEG and WebP images, and export visually checked SVGs. Runs locally as a Codex plugin and CLI.

[Download the release](https://github.com/Lainterus1/svg-vectorizer/releases/latest) · [Install the CLI](#quick-start) · [Install in Codex](docs/DISTRIBUTION.md#install-in-codex)

## Trace a raster image

![A transparent PNG and the SVG paths traced from it, shown on a checkerboard](examples/before-after.png)

Trace logos, icons and line art to vector paths and preserve transparency. [View the input and output](examples/README.md#trace-the-project-mark)

## Create, edit and export an SVG

![An editable planetarium emblem and its optimized SVG export side by side](examples/web-export.png)

The planetarium emblem goes from 4,248 to 974 bytes with identical resvg pixels at 48 × 32, 96 × 64 and 216 × 144. The editable source stays intact. [View the SVGs and reproduce the export](examples/README.md#export-the-planetarium-emblem)

## Quick start

From the extracted release or a clone on Linux or macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install --only-binary=:all: -r requirements.txt -e .
npm ci --ignore-scripts
.venv/bin/vectorize examples/demo-input.png -o traced.svg --preset logo
.venv/bin/svg-author validate examples/planetarium.svg
.venv/bin/svg-author export examples/planetarium.svg -o web.svg --size 48x32 --size 216x144
```

[Requirements and Windows instructions](docs/USAGE.md#install) · [Codex setup and updates](docs/DISTRIBUTION.md)

## Workflows

- **Trace** with VTracer, choose a preset, then optimize with SVGO and verify the result with resvg. [Tracing options](docs/USAGE.md)
- **Author** and preview editable shapes, revise named parts, inspect the paint stack, align objects, and combine closed contours. [Authoring commands](docs/authoring.md)
- **Deliver** a self-contained web SVG after structural checks and render comparisons at the requested sizes. [Validation and export](docs/authoring.md#validate-and-export-a-web-svg)

Both CLIs work with local files after dependency installation. [Privacy](docs/PRIVACY.md) · [License](LICENSE) · [Executable examples](docs/behavior.md) · [Report an issue](https://github.com/Lainterus1/svg-vectorizer/issues)
