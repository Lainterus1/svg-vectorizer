---
name: svg-create
description: Draw original editable SVG illustrations, icons, diagrams and artwork from a brief, preview artwork, arrange existing shapes, combine outlines into editable designs and cut files, revise objects, diagnose visual defects, or validate and export a lightweight SVG for the web. Use for requests such as «нарисуй SVG», «создай векторную иллюстрацию», «измени деталь рисунка» or «почему пропала деталь на SVG».
---

# Create and revise SVG artwork

Use the installed `svg-author` CLI from this plugin. From this file, the plugin root is two directories above the skill directory. On Unix the executable is `.venv/bin/svg-author` under that root. On Windows use `.venv/Scripts/svg-author.exe`. Keep the artwork and review files in the requesting workspace.

- **Create.** Supply ordinary SVG child elements on stdin or in a fragment file. `svg-author create - --size W H -o art.svg` provides the canvas and assigns IDs to unnamed shapes. Give meaningful IDs to parts likely to be revised. Use native curves, groups and transforms. For regular spacing or rotation, see `create --help`.
- **Look at the drawing.** `svg-author preview art.svg --size 128x96 -o view.png` renders a PNG. Open it with the image viewer at the requested size to judge the actual silhouette, spacing and contrast. For comparisons use repeated `--size` or `--background` with `--sheet`. Choose a composition suited to the brief.
- **Arrange existing shapes.** Use the input's geometry as the source. Select the objects with `inspect` or `ids`, place them with `align` and `distribute`, and keep the resulting groups in the working SVG. These commands account for nested transforms and unequal widths or heights.
- **Build cut outlines.** Use `boolean union` for joined silhouettes, `intersect` for trims and `subtract` for openings. For a chain, use `--append --result-id NAME -o intermediate.svg` and select that named path in the next command. Derive the delivery outline from the arranged working geometry so later edits can use the same operations. The [geometry guide](../../docs/authoring.md#combine-closed-contours) gives complete invocations.
- **Inspect an existing drawing.** Use `svg-author inspect file.svg` for the source tree, paint order, computed styles, references, document transforms and bounds. Narrow it with `--at X Y` (root viewBox units) or `--select PATH_OR_#ID`. Point hits run front to back before compositing. Check their paint, ancestors and warnings before attributing a defect to an object. Inspection reads the file without editing it.
- **Revise.** `svg-author ids art.svg` lists selectable parts. Pass a batch such as `[{"id":"accent","set":{"fill":"#387f82"}},{"id":"handle","move":[3,0]}]` to `svg-author edit art.svg -` on stdin. The result includes changed IDs and the paths to the revised SVG and its review directory. Inspect the after image and difference when judging a local revision.

- **Prepare a web delivery.** Use `svg-author validate working.svg` to locate document and reference errors. Review clipping warnings against the intended crop. Use `svg-author export working.svg -o web.svg --size WIDTHxHEIGHT` with each requested display size. It keeps the editable source and reports byte counts and pixel differences. See [validation and export](../../docs/authoring.md#validate-and-export-a-web-svg).

The [CLI guide](../../docs/authoring.md) lists supported geometry, transform order and preview options. For tracing an existing raster, use the plugin's vectorize skill.
