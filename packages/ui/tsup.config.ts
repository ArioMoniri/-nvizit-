import { cpSync, mkdirSync } from "node:fs";
import { defineConfig } from "tsup";

export default defineConfig({
  entry: {
    index: "src/index.ts",
    "charts/index": "src/charts/index.ts",
    "format/index": "src/format/index.ts",
    "motion/index": "src/motion/index.ts",
    tokens: "src/tokens.ts",
  },
  format: ["esm"],
  dts: true,
  sourcemap: true,
  clean: true,
  treeshake: false,
  splitting: true,
  target: "es2022",
  external: ["react", "react-dom", "react/jsx-runtime", "motion", /^@visx\//],
  onSuccess: async () => {
    mkdirSync("dist/charts", { recursive: true });
    for (const f of ["tokens.css", "components.css", "fonts.css"]) cpSync(`src/${f}`, `dist/${f}`);
    cpSync("src/charts/charts.css", "dist/charts/charts.css");
    cpSync("src/fonts", "dist/fonts", { recursive: true });
  },
});
