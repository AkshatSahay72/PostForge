import fs from "node:fs";
import path from "node:path";
import zlib from "node:zlib";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const distAssets = path.resolve(__dirname, "../dist/assets");

const files = fs.readdirSync(distAssets).filter((f) => f.endsWith(".js") || f.endsWith(".css"));
let totalInitialJsGz = 0;
let mainCssGz = 0;
const details = [];

for (const f of files) {
  const buf = fs.readFileSync(path.join(distAssets, f));
  const gz = zlib.gzipSync(buf).length;
  details.push({ file: f, rawKB: (buf.length / 1024).toFixed(2), gzKB: (gz / 1024).toFixed(2) });
  if (f.startsWith("index-") && f.endsWith(".js")) totalInitialJsGz += gz;
  if (f.startsWith("index-") && f.endsWith(".css")) mainCssGz += gz;
}

console.log(JSON.stringify({ initialJsGzKB: Number((totalInitialJsGz / 1024).toFixed(2)), mainCssGzKB: Number((mainCssGz / 1024).toFixed(2)), details }, null, 2));
