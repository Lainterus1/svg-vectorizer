# Reproduce the README examples

Run these commands from the repository root after installing both CLIs. The previews use the actual inputs and outputs. Their labels use a system font, so the preview PNGs can vary by machine.

## Trace the project mark

The [transparent PNG](demo-input.png) is rendered from the [project mark](../assets/logo.svg). The [traced SVG](demo-output.svg) was produced by the plugin with the logo preset. The checkerboard shows transparency in both previews.

```bash
node examples/render-demo.mjs input
.venv/bin/vectorize examples/demo-input.png -o examples/demo-output.svg --preset logo --simplify 1 --filter-speckle 0
```

## Export the planetarium emblem

The [editable emblem](planetarium.svg) includes a local gradient, an accessible title and a deliberately cropped hill. The [web export](planetarium-web.svg) keeps the title and removes editing metadata. The export report gives file sizes and the maximum channel difference at each viewport. For this example the measured difference is zero at every size.

```bash
.venv/bin/svg-author validate examples/planetarium.svg
.venv/bin/svg-author export examples/planetarium.svg -o examples/planetarium-web.svg --size 48x32 --size 216x144
node examples/render-demo.mjs preview
```

The three preview surfaces are [trace](before-after.png), [web export](web-export.png), and the [GitHub social card](../assets/social-preview.png). The example art and project mark are covered by the [MIT license](../LICENSE).
