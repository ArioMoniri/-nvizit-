#!/usr/bin/env node
/**
 * Renders the bitmap app icons from the BrandMark orb SVGs (owner decision 156): `favicon.ico` (16, 32 and
 * 48 px, the simplified still orb of favicon.svg) and `apple-touch-icon.png` (180 px, the full orb on the
 * light wash, since iOS fills transparency with black). Run after `UPDATE_BRAND_ICONS=1 pnpm test`:
 *   node packages/ui/scripts/brand-icons.mjs apps/patient-web/public [apps/ops-web/public]
 * Uses the Chromium of @playwright/test.
 */
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { chromium } from "@playwright/test";

const dirs = process.argv.slice(2);
if (dirs.length === 0) {
  console.error("usage: brand-icons.mjs <public dir>...");
  process.exit(2);
}

const WASH =
  "radial-gradient(55% 50% at 12% 8%, #DDF5EF 0%, transparent 70%), radial-gradient(50% 45% at 92% 18%, #ECE6FB 0%, transparent 70%), radial-gradient(60% 50% at 78% 100%, #FBE7F1 0%, transparent 72%), radial-gradient(55% 45% at 6% 96%, #E3EEFC 0%, transparent 70%), #F8F8FB";

/** One PNG of `svg` at `size` px; `tile` puts it on the wash at 72 %. */
async function png(page, svg, size, tile) {
  const inner = tile ? `<div style="width:${size}px;height:${size}px;display:grid;place-items:center;background:${WASH}"><div style="width:${size * 0.72}px;height:${size * 0.72}px">${svg}</div></div>` : `<div style="width:${size}px;height:${size}px">${svg}</div>`;
  await page.setViewportSize({ width: size, height: size });
  await page.setContent(`<!doctype html><style>html,body{margin:0;background:transparent}svg{display:block;width:100%;height:100%}</style>${inner}`);
  return page.screenshot({ omitBackground: !tile, clip: { x: 0, y: 0, width: size, height: size } });
}

/** An ICO holding PNG images (Windows Vista and later, every browser). */
function ico(images) {
  const head = Buffer.alloc(6 + 16 * images.length);
  head.writeUInt16LE(0, 0);
  head.writeUInt16LE(1, 2);
  head.writeUInt16LE(images.length, 4);
  let offset = head.length;
  images.forEach(({ size, data }, i) => {
    const e = 6 + 16 * i;
    head.writeUInt8(size >= 256 ? 0 : size, e);
    head.writeUInt8(size >= 256 ? 0 : size, e + 1);
    head.writeUInt8(0, e + 2);
    head.writeUInt8(0, e + 3);
    head.writeUInt16LE(1, e + 4);
    head.writeUInt16LE(32, e + 6);
    head.writeUInt32LE(data.length, e + 8);
    head.writeUInt32LE(offset, e + 12);
    offset += data.length;
  });
  return Buffer.concat([head, ...images.map((x) => x.data)]);
}

const browser = await chromium.launch();
const page = await browser.newPage({ deviceScaleFactor: 1 });
for (const dir of dirs) {
  const simple = readFileSync(resolve(dir, "favicon.svg"), "utf8");
  const full = readFileSync(resolve(dir, "brand/orb-icon.svg"), "utf8");
  const images = [];
  for (const size of [16, 32, 48]) images.push({ size, data: await png(page, size >= 48 ? full : simple, size, false) });
  writeFileSync(resolve(dir, "favicon.ico"), ico(images));
  writeFileSync(resolve(dir, "apple-touch-icon.png"), await png(page, full, 180, true));
  console.log(`${dir}: favicon.ico (16, 32, 48), apple-touch-icon.png (180)`);
}
await browser.close();
