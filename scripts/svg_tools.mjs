// One short-lived process: dependency preflight, optimization and actual rendering.
import fs from 'node:fs';
import { inflateSync } from 'node:zlib';

function fail(message) {
  process.stderr.write(`${message}\n`);
  process.exit(1);
}

async function dependency(name, label) {
  try {
    return await import(name);
  } catch (error) {
    fail(`${label} не установлен или не загружается. В корне плагина выполните npm ci --ignore-scripts. ${error.message}`);
  }
}

try {
  const request = JSON.parse(fs.readFileSync(0, 'utf8'));
  const optimizer = request.optimize ? await dependency('svgo', 'SVGO') : null;
  const { Resvg } = await dependency('@resvg/resvg-js', 'SVG renderer (resvg)');
  if (request.action === 'check') {
    process.stdout.write('{}');
    process.exit(0);
  }
  const render = (svg) => {
    const result = new Resvg(svg, {font: {loadSystemFonts: false}}).render();
    return {pixels: result.pixels, width: result.width, height: result.height,
      png: request.preview ? result.asPng().toString('base64') : undefined};
  };
  function difference(before, after) {
    if (before.width !== after.width || before.height !== after.height) {
      fail('Невалидный результат: SVGO изменил размеры изображения.');
    }
    let max = 0;
    for (let i = 0; i < before.pixels.length; i++) {
      max = Math.max(max, Math.abs(before.pixels[i] - after.pixels[i]));
    }
    return max;
  }
  // For authored documents the caller validates and bounds every viewport first.
  const authorExport = request.action === 'author-export';
  const before = authorExport ? null : render(request.svg);
  let svg = request.svg;
  if (optimizer) {
    // Explicit list: no removeHiddenElems/removeUselessDefs/removeViewBox or forced merge.
    svg = optimizer.optimize(svg, {
      multipass: false,
      plugins: [
        'removeDoctype', 'removeXMLProcInst', 'removeComments', 'removeMetadata',
        'removeEditorsNSData', 'cleanupAttrs', 'convertColors',
        {name: 'convertPathData', params: {
          floatPrecision: 5, applyTransforms: false,
          makeArcs: {threshold: 0, tolerance: 0},
          straightCurves: false, convertToQ: false, smartArcRounding: false,
        }},
        'sortAttrs',
      ],
    }).data;
  }
  if (authorExport) {
    // Preserve namespaces, CSS, text and preserveAspectRatio. Change only the
    // outer viewport in these temporary render inputs, never the deliverable.
    function atSize(xml, width, height) {
      const setViewport = {name: 'deliveryViewport', fn: (root) => {
        const outer = root.children.find(node => node.type === 'element');
        if (!outer.attributes.viewBox) {
          outer.attributes.viewBox = `0 0 ${parseFloat(outer.attributes.width)} ${parseFloat(outer.attributes.height)}`;
        }
        outer.attributes.width = String(width);
        outer.attributes.height = String(height);
      }};
      const image = render(optimizer.optimize(xml, {plugins: [setViewport]}).data);
      if (image.width !== width || image.height !== height) fail('Unexpected delivery viewport');
      return image;
    }
    const comparisons = [];
    for (const [width, height] of request.sizes) {
      const delta = difference(atSize(request.svg, width, height), atSize(svg, width, height));
      if (delta > 2) fail(`Export changed pixels at ${width}x${height}: ${delta}/255 (limit 2)`);
      comparisons.push({width, height, max_difference: delta});
    }
    await new Promise(resolve => process.stdout.write(JSON.stringify({svg, comparisons}), resolve));
    process.exit(0);
  }
  const after = optimizer ? render(svg) : before;
  const maxDifference = difference(before, after);
  if (maxDifference > 2) {
    fail(`Невалидный результат: SVGO изменил отрисовку (разница канала ${maxDifference}/255). Попробуйте --no-optimize.`);
  }
  const expectedAlpha = request.alphaZlib && inflateSync(Buffer.from(request.alphaZlib, 'base64'));
  if (expectedAlpha && expectedAlpha.length !== after.width * after.height) {
    fail('Невалидный результат: размеры альфа-канала изменились.');
  }
  let visible = false;
  let opaque = true;
  for (let i = 3; i < after.pixels.length; i += 4) {
    if (expectedAlpha && Math.abs(after.pixels[i] - expectedAlpha[(i - 3) / 4]) > 2) {
      fail('Невалидный результат: прозрачность SVG отличается от исходного растра.');
    }
    visible ||= after.pixels[i] > 0;
    opaque &&= after.pixels[i] === 255;
  }
  process.stdout.write(JSON.stringify({svg, width: after.width, height: after.height,
    visible, opaque, maxDifference, png: after.png}));
} catch (error) {
  fail(`Ошибка SVG processing/validation: ${error.message}`);
}
