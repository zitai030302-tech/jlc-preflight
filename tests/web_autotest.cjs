#!/usr/bin/env node
/*
 * Browser-free smoke test for the inline application script.  It extracts the
 * declarations that contain the synthetic board generator and checker, then
 * executes the same sample inputs used by the ?autotest=good|bad hook.
 *
 * This keeps the DFM scope regression runnable on hosts without Chromium.
 */
"use strict";

const fs = require("node:fs");
const vm = require("node:vm");

const root = require("node:path").resolve(__dirname, "..");
const html = fs.readFileSync(require("node:path").join(root, "docs/index.html"), "utf8");
if (!/<link\s+rel=["']manifest["']\s+href=["']manifest\.webmanifest["']/i.test(html)
    || !html.includes('navigator.serviceWorker.register("./sw.js")'))
  throw new Error("PWA manifest link or HTTP service-worker registration is missing");
const manifest = fs.readFileSync(require("node:path").join(root, "docs/manifest.webmanifest"), "utf8");
if (!manifest.includes('"display": "standalone"') || !manifest.includes('"start_url": "./index.html"'))
  throw new Error("PWA manifest is incomplete");
if (!manifest.includes('"icons"') || !fs.existsSync(require("node:path").join(root, "docs/icon-192.png"))
    || !fs.existsSync(require("node:path").join(root, "docs/icon-512.png")))
  throw new Error("PWA icon is missing");
const match = html.match(/<script(?:\s[^>]*)?>([\s\S]*?)<\/script>/i);
if (!match) throw new Error("docs/index.html has no inline application script");
const marker = "/* ================= PCB board preview renderer ================= */";
const cut = match[1].indexOf(marker);
if (cut < 0) throw new Error("application declaration marker is missing");

const storage = new Map();
const context = {
  console,
  module: {exports: {}},
  window: {__layerRoleOverrides: {}},
  localStorage: {
    getItem: key => storage.has(key) ? storage.get(key) : null,
    setItem: (key, value) => storage.set(key, String(value)),
    removeItem: key => storage.delete(key),
  },
  Blob,
  DataView,
  Map,
  Set,
  TextDecoder,
  TextEncoder,
  Uint8Array,
  Array,
  Date,
  Error,
  JSON,
  Math,
  Number,
  Object,
  RegExp,
  String,
  Infinity,
  isFinite,
  parseFloat,
  parseInt,
};
// runChecks builds the order checklist and calls this UI helper.  Supplying
// its small pure implementation keeps the declaration-only harness focused
// on parsing, DFM, and score behavior.
context.freePrototypeEligibility = report => {
  if (!report || !report.boardSize || !report.layerCount)
    return {known: false, text: "unknown"};
  const [a, b] = report.boardSize;
  const ok = a <= 100 && b <= 100 && report.layerCount <= 6;
  return {known: true, ok, text: ok ? "within range" : "outside range"};
};

vm.createContext(context);
const declarations = match[1].slice(0, cut) +
  "\nmodule.exports = {sampleFiles, runChecks, parseKicadPCB, encodeShareSummary, decodeShareSummary};\n";
vm.runInContext(declarations, context, {filename: "docs/index.html"});

const {sampleFiles, runChecks, parseKicadPCB, encodeShareSummary, decodeShareSummary} = context.module.exports;
if (typeof sampleFiles !== "function" || typeof runChecks !== "function")
  throw new Error("sampleFiles/runChecks were not exported by the inline script");
if (typeof encodeShareSummary !== "function" || typeof decodeShareSummary !== "function")
  throw new Error("share summary helpers were not exported by the inline script");
if (typeof parseKicadPCB !== "function") throw new Error("KiCad parser was not exported by the inline script");

const expected = new Map([[true, 25], [false, 100]]);
for (const broken of [true, false]) {
  const report = runChecks(sampleFiles(broken));
  const label = broken ? "bad" : "good";
  if (report.score !== expected.get(broken))
    throw new Error(`${label} sample score=${report.score}, expected ${expected.get(broken)}`);
  const line = `score=${report.score};sample=${label};errors=none`;
  process.stdout.write(line + "\n");
}
const shareHash = encodeShareSummary({score: 85, grade: "基本可下单", issues: ["缺少板框", "最小孔径过小"]});
const shareRoundtrip = decodeShareSummary(shareHash);
if (!/^#s=[A-Za-z0-9_-]+$/.test(shareHash) || !shareRoundtrip
    || shareRoundtrip.score !== 85 || shareRoundtrip.issues.length !== 2
    || shareRoundtrip.issues[0] !== "缺少板框")
  throw new Error(`share summary roundtrip failed: ${shareHash}`);
process.stdout.write("share=ok\n");
const kicadSample = `(kicad_pcb (version 20231120) (generator pcbnew)
  (general (thickness 1.6))
  (layer "0" "F.Cu" signal) (layer "31" "B.Cu" signal) (layer "44" "Edge.Cuts" user)
  (gr_rect (start 0 0) (end 20 10) (stroke (width 0.1) (type default)) (fill none) (layer "Edge.Cuts"))
  (footprint "R_0603" (layer "F.Cu") (at 5 5 0)
    (fp_text reference "R1" (at 0 -1) (layer "F.SilkS"))
    (fp_text value "10k" (at 0 1) (layer "F.Fab"))
    (pad "1" smd roundrect (at -0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask"))
    (pad "2" smd roundrect (at 0.8 0) (size 0.8 0.9) (layers "F.Cu" "F.Paste" "F.Mask")))
  (segment (start 1 1) (end 8 1) (width 0.2) (layer "F.Cu") (net 0))
  (via (at 10 5) (size 1) (drill 0.5) (layers "F.Cu" "B.Cu"))
  (zone (net 0) (net_name "") (layer "F.Cu") (hatch edge 0.5)
    (connect_pads (clearance 0.2)) (min_thickness 0.25)
    (polygon (pts (xy 1 1) (xy 19 1) (xy 19 9) (xy 1 9)))))`;
const kb = parseKicadPCB(kicadSample);
if (!kb || !kb.bbox || kb.bbox[0] !== 0 || kb.bbox[2] !== 20 || kb.outline.length < 1
    || kb.footprints.length !== 1 || kb.footprints[0].pads.length !== 2
    || kb.segments.length !== 1 || kb.vias.length !== 1 || kb.zones.length !== 1)
  throw new Error("KiCad parser synthetic sample assertions failed");
process.stdout.write("kicad=ok\n");
process.stdout.write("pwa=ok\n");
