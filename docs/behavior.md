# SVG Vectorizer behavior catalogue

Run `make specs` from the [plugin directory](../README.md) to exercise both installed commands, `vectorize` and `svg-author`, on temporary files. Run `make check` to include the supporting tests. On Windows, run `.venv\Scripts\python.exe -m unittest discover -s specs -v` and repeat with `-s tests`.

Each scenario names the test method and links to its source file. Pass the method name to `-k` to run it on its own. For example, this runs the visual export rejection on Linux or macOS.

```sh
.venv/bin/python -m unittest discover -s specs -k test_visual_change_prevents_publication -v
```

## SVG-01 · A transparent logo keeps its shape

Convert the synthetic logo from [the smoke test](../tests/smoke.py) with the `logo` preset. The resulting SVG contains vector paths and has no embedded raster. It renders at 192 × 128. The background and central hole are transparent, the blue body is opaque, and the orange marker retains its half opacity within two alpha levels. [test_svg_01_transparent_logo](../specs/test_cli.py)

## SVG-02 · A rejected replacement preserves the drawing

The user already has an SVG. A damaged PNG is submitted to replace it. The command exits with status 1, reports the input error on standard error and leaves the previous SVG byte-for-byte intact. The existing suite also covers failures after tracing and during render validation. [test_svg_02_rejected_replacement](../specs/test_cli.py) · [Pipeline failure tests](../tests/test_vectorize.py)

## SVG-03 · An opacity ramp retains its intermediate levels

Convert a 256 × 64 icon whose alpha increases from 0 to 255 across each row. With SVGO enabled or disabled, the rendered center row stays within two alpha levels of the source at every column. The pipeline also checks the entire rendered alpha channel before writing a transparent image. [test_svg_03_gradual_opacity](../specs/test_cli.py) · [Rejection test](../tests/test_vectorize.py)

## SVG-04 · An automatic conversion preserves a dark two-tone logo

A logo with gray halves at levels 46 and 70 keeps both tones. An explicit `line-art` request renders the same halves in black and white. [test_svg_04_dark_logo_keeps_its_two_tones](../specs/test_cli.py)

## SVG-05 · The logo filter adapts to small artwork

The default `logo` filter keeps both halves of an 8 × 8 red-and-blue mark. On a 128 × 128 logo it removes an isolated 3 × 3 spot. Setting `--filter-speckle 0` preserves the spot. [test_svg_05_logo_filter_respects_image_size](../specs/test_cli.py)

## SVG-06 · Inline icons keep their own transparency

Place two icons with different holes inside one SVG document. Each renders as it did on its own in either order. Repeating a conversion produces identical SVG bytes. [test_svg_06_inline_icons_keep_their_own_holes](../specs/test_cli.py)

## SVG-07 · Replacing a drawing preserves its POSIX access bits

A fresh SVG has mode `0600`. Replacing a regular SVG preserves its ordinary access bits. If conversion fails, both the prior bytes and access bits survive. [test_svg_07_replacement_keeps_read_permissions](../specs/test_cli.py)

## Original artwork

[Creation, preview and edit commands](authoring.md#geometry)

| ID | Observable result | Executable example |
| --- | --- | --- |
| SVG-08 | `create` repeats a transformed object around a pivot with distinct IDs. Invalid path data preserves the previous drawing. | [test_geometry](../specs/test_author.py) |
| SVG-09 | `preview` renders a requested size, a cropped region on a solid background and a sheet with the native size. An invalid region preserves the previous PNG. | [test_preview](../specs/test_author.py) |
| SVG-10 | `ids` identifies the editable circle. A batch edit moves and recolors it, renders the change and preserves the unrelated shape and gradient. A missing target rolls back the batch. | [test_local_batch_edit](../specs/test_author.py) |
| SVG-11 | An ambiguous edit target leaves both the input and a pre-existing destination intact. | [test_ambiguous_edit_preserves_existing_files](../specs/test_author.py) |
| SVG-12 | The preview resolves inherited `currentColor` and a CSS `!important` selector overriding inline fill. The source bytes survive the render. | [test_static_css_preview](../specs/test_author.py) |

## Inspect an existing drawing

[Inspection commands and bounds](authoring.md#inspect-an-existing-svg)

| ID | Observable result | Executable example |
| --- | --- | --- |
| SVG-13 | `inspect` returns the topmost hit first. An unnamed circle can be selected by path with its inherited stroke, transform, paint reference and bounds. | [test_stack_and_selection](../specs/test_inspect.py) |
| SVG-14 | A fully transparent circle retains geometry bounds. Missing references and unmeasured text appear in the report, and inspection preserves the input. | [test_read_unsupported_and_hidden_objects](../specs/test_inspect.py) |
| SVG-15 | A nested viewport and CSS priority produce the expected path bounds, fill and point hit. | [test_css_and_nested_viewport](../specs/test_inspect.py) |

## Layout and cut outlines

[Alignment and distribution](authoring.md#align-and-distribute-editable-shapes) · [Contour operations](authoring.md#combine-closed-contours)

| ID | Observable result | Executable example |
| --- | --- | --- |
| SVG-16 | `align` uses document coordinates across transformed parents. `distribute` equalizes edge gaps or center intervals. | [test_layout_across_parents](../specs/test_geometry.py) |
| SVG-17 | Union, intersection and subtraction produce the expected visible regions. A disjoint intersection is empty. An appended result retains the editable operands. | [test_boolean_render_and_original](../specs/test_geometry.py) |
| SVG-18 | Open contours, selecting both an ancestor and its child, and overwriting boolean operands are rejected. The input and prior destination survive. | [test_rejects_open_contours_and_overlapping_selections](../specs/test_geometry.py) |
| SVG-19 | Union preserves an interior hole when a compound even-odd path is reflected. | [test_reflected_compound_input_keeps_its_hole](../specs/test_geometry.py) |
| SVG-20 | A hidden layer supplies a subtraction operand in a drawing with an alpha or luminance mask. Alignment retains the mask type. An invalid mask type fails. | [test_masked_editor_layers_are_preserved_and_usable_as_operands](../specs/test_geometry.py) |

## Validate and export a web drawing

[Validation, export and pixel tolerance](authoring.md#validate-and-export-a-web-svg)

| ID | Observable result | Executable example |
| --- | --- | --- |
| SVG-21 | `validate` identifies the paths of duplicate IDs, missing or unsuitable targets, cyclic references and invalid geometry. Export preserves the previous file on rejection. | [test_references_and_paths](../specs/test_delivery.py) |
| SVG-22 | Intentional cropping produces a warning. The smaller web copy retains its accessible title, passes pixel comparisons at native and requested sizes, and opens in preview. The editable input remains byte-identical. | [test_export_keeps_source_and_accessible_name](../specs/test_delivery.py) |
| SVG-23 | When optimization changes rendered pixels beyond tolerance, export preserves both the original drawing and the approved destination. | [test_visual_change_prevents_publication](../specs/test_delivery.py) |
| SVG-24 | Malformed XML, a non-SVG root, an invalid viewBox and an external use reference fail validation. | [test_invalid_document_and_external_reference](../specs/test_delivery.py) |

## Other covered behavior

The full check also exercises [raster formats, EXIF orientation, palette limits, pixel budgets and error handling](../tests/test_vectorize.py), [validation of generated markup](../tests/test_validation.py) and [skill registration](../tests/test_plugin_layout.py).
