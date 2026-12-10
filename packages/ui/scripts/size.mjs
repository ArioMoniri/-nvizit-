// Per-component JS cost as an app would pay it: minified ESM, react/react-dom external, gzip.
// "initial" = chunks loaded on import; "lazy" = chunks fetched later (motion features).
import { build } from "esbuild";
import { readdirSync, rmSync } from "node:fs";
import { gzipSync } from "node:zlib";
import { join } from "node:path";

const external = ["react", "react-dom", "react/jsx-runtime", "react-dom/client"];
const targets = [
  ...readdirSync("src/components").filter((f) => f.endsWith(".tsx")).map((f) => [f.replace(".tsx", ""), `src/components/${f}`]),
  ...readdirSync("src/charts").filter((f) => f.endsWith(".tsx") && f !== "ChartFrame.tsx").map((f) => [`charts/${f.replace(".tsx", "")}`, `src/charts/${f}`]),
  ["format", "src/format/index.ts"],
  ["barrel: { Button, StatusBadge } from @onvizit/ui", null, 'export { Button, StatusBadge } from "./src/index.ts";'],
  ["barrel: booth set", null, 'export { VoiceOrb, Typewriter, ChatBubble, AnswerButton, ProgressHonest, QuestionStage, ModeSwitch, SignaturePad, AlarmTakeover } from "./src/index.ts";'],
];

const kb = (n) => `${(n / 1024).toFixed(1)} kB`;
const rows = [];
for (const [name, entry, contents] of targets) {
  const outdir = join("node_modules/.cache/size", name.replace(/[^\w]/g, "_"));
  rmSync(outdir, { recursive: true, force: true });
  const res = await build({
    ...(entry ? { entryPoints: { main: entry } } : { stdin: { contents, resolveDir: ".", loader: "ts", sourcefile: "main.ts" }, entryNames: "main" }),
    bundle: true, minify: true, format: "esm", splitting: true, outdir, write: false, metafile: true,
    external, platform: "browser", jsx: "automatic", logLevel: "silent",
  });
  const files = Object.fromEntries(res.outputFiles.map((f) => [f.path.split("/").pop(), f.contents]));
  const main = Object.keys(files).find((f) => f.startsWith("main"));
  const seen = new Set();
  const walk = (f) => {
    if (seen.has(f)) return;
    seen.add(f);
    const out = res.metafile.outputs[Object.keys(res.metafile.outputs).find((k) => k.endsWith(f))];
    for (const imp of out?.imports ?? []) if (imp.kind === "import-statement" && !external.includes(imp.path)) walk(imp.path.split("/").pop());
  };
  walk(main);
  const gz = (names) => names.reduce((a, f) => a + gzipSync(files[f]).length, 0);
  const raw = (names) => names.reduce((a, f) => a + files[f].length, 0);
  const initial = [...seen];
  const lazy = Object.keys(files).filter((f) => f.endsWith(".js") && !seen.has(f));
  rows.push([name, kb(raw(initial)), kb(gz(initial)), lazy.length ? kb(gz(lazy)) : "—"]);
}
console.log("| Import | initial min | initial gzip | lazy gzip |\n|---|---|---|---|");
for (const r of rows) console.log(`| ${r.join(" | ")} |`);
