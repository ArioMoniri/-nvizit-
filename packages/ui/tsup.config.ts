import { cpSync, mkdirSync } from "node:fs";
import { readdirSync } from "node:fs";
import { defineConfig } from "tsup";

// One entry per component and chart so consumers of dist/ can import exactly what they use.
const each = (dir: string) =>
  Object.fromEntries(
    readdirSync(`src/${dir}`)
      .filter((f) => /\.tsx$/.test(f) && !f.includes(".stories."))
      .map((f) => [`${dir}/${f.replace(/\.tsx$/, "")}`, `src/${dir}/${f}`]),
  );

export default defineConfig({
  entry: {
    index: "src/index.ts",
    "charts/index": "src/charts/index.ts",
    "format/index": "src/format/index.ts",
    "motion/index": "src/motion/index.ts",
    "brand/index": "src/brand/index.ts",
    tokens: "src/tokens.ts",
    ...each("components"),
    ...each("charts"),
  },
  format: ["esm"],
  dts: true,
  sourcemap: true,
  clean: true,
  splitting: true,
  target: "es2022",
  external: ["react", "react-dom", "react/jsx-runtime", /^@visx\//],
  onSuccess: async () => {
    mkdirSync("dist/charts", { recursive: true });
    mkdirSync("dist/brand", { recursive: true });
    for (const f of ["tokens.css", "components.css", "fonts.css"]) cpSync(`src/${f}`, `dist/${f}`);
    cpSync("src/charts/charts.css", "dist/charts/charts.css");
    cpSync("src/brand/brand.css", "dist/brand/brand.css");
    cpSync("src/fonts", "dist/fonts", { recursive: true });
  },
});
