// ASTRAL AGE entrypoint for make.fun.
//
// The sandbox has no video tools and no network, so the video itself is
// made before entry by render.py on the author's machine. This program
// only hands in the sheet of stills that render.py made from that video:
// it copies keyframes.jpg next to this file to the output path and
// prints that path.
//
// keyframes.jpg is the 8-still sheet the judge sees, built from video.mp4
// with the exact ffmpeg commands in the competition rules.
import { copyFileSync, existsSync, readFileSync, statSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const sheet = join(here, "keyframes.jpg");
const outDir = process.env.MAKEFUN_OUTPUT_DIR || "/output";
const out = join(outDir, "entry.png");

if (!existsSync(sheet)) {
  throw new Error("keyframes.jpg is missing next to main.ts");
}
const size = statSync(sheet).size;
if (size > 1048576) {
  throw new Error(`keyframes.jpg is ${size} bytes, over the 1 MiB gate`);
}
const head = readFileSync(sheet).subarray(0, 3);
if (head[0] !== 0xff || head[1] !== 0xd8 || head[2] !== 0xff) {
  throw new Error("keyframes.jpg is not a JPEG");
}
// Read the JPEG frame header (SOF0/SOF2) and hold the sheet to the gate:
// at most 1024 by 1024 pixels. The sheet render.py makes is 1004 by 886,
// so this only ever trips if the sheet was rebuilt wrong.
const buf = readFileSync(sheet);
let width = 0;
let height = 0;
for (let i = 2; i + 9 < buf.length; i += 1) {
  if (buf[i] !== 0xff) continue;
  const marker = buf[i + 1];
  if (marker === 0xc0 || marker === 0xc2) {
    height = (buf[i + 5] << 8) | buf[i + 6];
    width = (buf[i + 7] << 8) | buf[i + 8];
    break;
  }
  if (marker === 0xd8 || marker === 0x01 || (marker >= 0xd0 && marker <= 0xd7)) continue;
  const len = (buf[i + 2] << 8) | buf[i + 3];
  if (len < 2) break;
  i += len + 1;
}
if (width === 0 || height === 0) {
  throw new Error("keyframes.jpg has no JPEG frame header");
}
if (width > 1024 || height > 1024) {
  throw new Error(`keyframes.jpg is ${width}x${height}, over the 1024x1024 gate`);
}

mkdirSync(outDir, { recursive: true });
copyFileSync(sheet, out);
console.log(out);
