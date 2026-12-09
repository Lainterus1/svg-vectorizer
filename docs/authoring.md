# Author editable SVG

Use the project's installed `svg-author` executable. Each subcommand accepts `--help`. The working file is ordinary SVG. New drawings use integer pixel dimensions. Preview and web delivery also accept a positive viewBox as the intrinsic canvas. Raster previews are capped at 16 megapixels. Geometry uses SVG user units. An invalid document produces a nonzero exit status. The `validate` command writes its structured document diagnostics to stdout.

## Geometry

```sh
echo '<g id="ticks" transform="translate(4 0)"><circle id="dot" cx="24" cy="8" r="2" fill="#269"/></g>' |
  svg-author create - --size 56 48 --repeat dot 8 --turn 45 --pivot 24 24 -o dial.svg
```

Pass UTF-8 child elements as a file or use stdin. The tool supplies the root canvas, renders the result and writes the SVG atomically. Use groups, circles, ellipses, rectangles, lines, polygons, polylines and paths (including Béziers and arcs). Gradients, stops, masks and clipping paths accept local references. Set fill, stroke, opacity and transform as SVG attributes. The authoring subset also supports title and desc. Authoring commands accept presentation attributes on editable geometry. Preview also supports static embedded CSS.

Use SVG transform lists for translation, rotation, scaling and reflection. For example, `translate(40 0) scale(-1 1)` reflects x before translating it. For repeat index i starting at zero, the copy applies the original transform, rotation by i times the angular step around the parent-space pivot, then translation by i times the linear step. The parent's transform applies last. COUNT includes the original. Copies acquire stable IDs, and references inside a duplicated group follow that copy.

## Preview

```sh
svg-author preview dial.svg --size 56x48 -o view.png
svg-author preview dial.svg --sheet --size 28x24 --background white --background '#242424' -o sizes.png
svg-author preview dial.svg --region 12 8 24 16 --size 96x64 -o detail.png
```

Preview resolves embedded style rules and inline declarations in memory, including class selectors, inheritance, specificity and `!important`. Static presentation properties such as fill, stroke and opacity are supported. Unsupported CSS (for example conditional rules or unresolved variables) produces a diagnostic. External stylesheets are outside this workflow. Single previews default to the native size on transparency. Target size sets the viewport, using the document's aspect-ratio policy. Region coordinates are x, y, width and height in document units. The sheet includes native pixel dimensions and labels each size and background. Open the PNG to judge the drawing.

## Local revisions

```sh
svg-author ids dial.svg
echo '[{"id":"dot","set":{"fill":"#cc5522"},"move":[2,0]}]' |
  svg-author edit dial.svg -
```

Changes are applied in order, in one batch. A move uses parent coordinates. A null attribute value removes that attribute. IDs remain stable. By default edit replaces the source after both renders succeed. Pass `-o revised.svg` to write a separate SVG. The JSON result identifies changed objects, the bounding box of pixel differences (left, top, right exclusive, bottom exclusive), and the review directory beside the output. Each review contains before.png, after.png and difference.png. The last is a grayscale image of the maximum RGBA channel difference; black pixels are unchanged. Each successful edit has a separate review. Missing or duplicate IDs reject the batch.

## Inspect an existing SVG

```sh
svg-author inspect drawing.svg
svg-author inspect drawing.svg --at 42 18
svg-author inspect drawing.svg --select '/svg[1]/g[2]/path[1]'
svg-author inspect drawing.svg --select '#indicator'
```

The command reads a UTF-8 SVG and writes JSON to stdout. It accepts documents outside the editable subset. The full report lists objects in source order with indexed paths, parents, effective style, directly declared properties and their sources, references, and local and accumulated transforms. Follow a parent to find the declaration of an inherited property. Local stylesheets and inline declarations participate in the CSS cascade. Duplicate IDs and unresolved references have diagnostics.

Bounds are `[xmin, ymin, xmax, ymax]` in the root SVG user coordinate system, including descendant transforms. The six matrix numbers use SVG order. Geometry bounds follow the vector shape. Paint bounds include the fill and expanded stroke before clipping, masking, viewport cropping and coverage by later objects. Curves, joins, caps and dashes are measured with floating-point geometry. Null indicates empty or unmeasured bounds; consult the object's warnings. Group bounds aggregate the measured children.

At a point, `hits` lists filled or stroked contours front to back. `objects` also includes nearby bounding boxes, including hidden geometry. `unmeasured` identifies objects that could not be located. A contour can be covered, match its background or have a partially transparent paint server. The drawn color and the ordering of these candidates help explain the visible pixel. Text, use instances, external resources, conditional CSS, unresolved units and rendering effects have limited coverage. External resources are never fetched. Use a render when a diagnostic depends on an unsupported feature.

## Align and distribute editable shapes

```sh
svg-author align working.svg handle inset label --axis y --anchor end
svg-author align working.svg inset --axis x --anchor center --to 80
svg-author distribute working.svg handle inset label --axis x --by gaps
```

Supply the IDs of distinct shapes or groups in the editable SVG. Positions are geometric bounds in root user units before stroke, masking and clipping. Layout translates each selected object in its own parent's coordinates, preserving groups and existing transforms. For alignment choose start (left/top), center or end (right/bottom). The first selected object supplies the target unless `--to` gives an absolute coordinate. Distribution fixes the outer objects in spatial order and spaces at least three objects by equal edge gaps or equal center intervals. A negative gap corresponds to overlap. By default layout edits the source atomically. Use `-o another.svg` for a separate working copy.

## Combine closed contours

```sh
svg-author boolean union working.svg body tab --result-id opening --append -o construction.svg
svg-author boolean intersect construction.svg opening limit --result-id trimmed --append -o trimmed.svg
svg-author boolean subtract trimmed.svg plate trimmed -o cut.svg
```

A boolean operation uses the closed fill geometry of each selected shape, including its fill rule. A group contributes the union of its drawable shapes. The tool normalizes nested transforms and reflections into document coordinates. It uses shape outlines before paint, stroke expansion, clipping and masking. For subtraction the first ID is the base and each subsequent ID removes material. Union and intersection combine all operands.

The default output has the source viewport and a single black compound path with actual holes. An empty result produces an empty named group and reports `"empty": true`. Open contours are rejected. The output path must differ from the source, so each operand remains independently editable. `--append` adds a named result to a copy of the whole scene for chaining. This path is a snapshot; rerun the operation after revising its inputs.

Geometry commands also accept editor layer names, hidden template layers, local mask instances and `mask-type="alpha"` or `"luminance"`. Select the named source shapes for layout or subtraction. A mask affects paint. Boolean operations use the original closed outlines, including selected shapes on a hidden layer.

## Validate and export a web SVG

```sh
svg-author validate working.svg
svg-author export working.svg -o web.svg --size 48x32 --size 216x144
```

Validation reports JSON with a severity, code and structural path for each finding. It checks a self-contained static drawing's XML, viewport, supported elements and geometry, unique IDs, CSS and fragment references, paint and clip targets, reference cycles and accessible label references. It accepts the editable shapes above, local use instances, static styles, editor layer annotations, descriptive text and metadata. Width and height may be numeric pixel lengths or supplied by a positive viewBox. External resources and unsupported elements produce errors. The checks cover this drawing subset. For example, live text objects and filters require workflows outside this exporter.

Paint extending beyond the root viewport produces a warning including the bounds before clipping. An intentional crop can be exported. Unmeasured instances are flagged for visual inspection. A validation error returns a nonzero status.

Export applies the bundled SVGO profile, checks the resulting document and compares the original and candidate using resvg at the native size and each requested viewport. The comparison permits at most 2 levels out of 255 in any premultiplied RGBA channel at any pixel. Both images use the document's viewBox and aspect-ratio policy. For pixel canvases without a viewBox the comparison uses their intrinsic dimensions as the viewBox. The JSON result includes the maximum difference for each size and both file lengths. Publication is atomic. A validation error, a visual mismatch or a source change during export preserves an existing destination.
