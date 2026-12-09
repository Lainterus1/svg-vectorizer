import fs from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { Resvg } from '@resvg/resvg-js';

const here = path.dirname(fileURLToPath(import.meta.url));
const read = (name) => fs.readFileSync(path.join(here, name));
const write = (name, data) => fs.writeFileSync(path.join(here, name), data);
const render = (svg, width) => new Resvg(svg, {
  font: { loadSystemFonts: true, defaultFontFamily: 'Liberation Sans' },
  ...(width ? { fitTo: { mode: 'width', value: width } } : {}),
}).render().asPng();
const picture = (png, x, y, width, height) =>
  `<image x="${x}" y="${y}" width="${width}" height="${height}" href="data:image/png;base64,${png.toString('base64')}"/>`;

function canvas(width, height, content) {
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${width}" height="${height}" viewBox="0 0 ${width} ${height}">
  <defs>
    <pattern id="grid" width="20" height="20" patternUnits="userSpaceOnUse">
      <rect width="20" height="20" fill="#e8ede9"/>
      <path d="M0 0h10v10H0zM10 10h10v10H10z" fill="#f6f8f4"/>
    </pattern>
  </defs>
  <rect width="100%" height="100%" fill="#f4f7f3"/>
  <g font-family="Liberation Sans, sans-serif" fill="#173F35">${content}</g>
</svg>\n`;
}

function comparison(left, right, leftLabel, rightLabel, trace = false) {
  const fill = trace ? 'url(#grid)' : '#e3ede8';
  return canvas(864, 360, `
    <rect x="16" y="16" width="406" height="328" rx="18" fill="${fill}"/>
    <rect x="442" y="16" width="406" height="328" rx="18" fill="${fill}"/>
    <rect x="16" y="290" width="406" height="54" rx="16" fill="#fff"/>
    <rect x="442" y="290" width="406" height="54" rx="16" fill="#fff"/>
    ${picture(left, 58, 38, 322, 228)}
    ${picture(right, 484, 38, 322, 228)}
    <text x="40" y="324" font-size="19" font-weight="bold">${leftLabel}</text>
    <text x="466" y="324" font-size="19" font-weight="bold">${rightLabel}</text>
  `);
}

switch (process.argv[2]) {
  case 'input':
    write('demo-input.png', render(read('../assets/logo.svg')));
    break;
  case 'preview': {
    const png = read('demo-input.png');
    const traced = render(read('demo-output.svg'));
    const editable = render(read('planetarium.svg'), 432);
    const web = render(read('planetarium-web.svg'), 432);
    const tracePlate = comparison(png, traced, 'PNG · 512 × 512', 'SVG · Traced paths', true);
    const exportPlate = comparison(editable, web, 'Editable source', 'Web export');

    write('before-after.svg', tracePlate);
    write('before-after.png', render(tracePlate));
    write('web-export.png', render(exportPlate));
    write('../assets/social-preview.png', render(canvas(1280, 640, `
      ${picture(render(read('../assets/logo.svg')), 64, 56, 60, 60)}
      <text x="64" y="203" font-size="76" font-weight="bold">SVG Vectorizer</text>
      <text x="69" y="257" font-size="30" fill="#43675a">Create, edit and trace SVG artwork locally.</text>
      <rect x="64" y="320" width="550" height="256" rx="24" fill="#e2eee7"/>
      <rect x="638" y="320" width="578" height="256" rx="24" fill="#e2eee7"/>
      ${picture(traced, 220, 344, 238, 148)}
      ${picture(web, 770, 344, 306, 148)}
      <text x="94" y="543" font-size="27" font-weight="bold">Trace a raster image</text>
      <text x="668" y="543" font-size="27" font-weight="bold">Create and export editable SVG</text>
    `)));
    break;
  }
  default:
    throw new Error('Usage: node examples/render-demo.mjs input|preview');
}
