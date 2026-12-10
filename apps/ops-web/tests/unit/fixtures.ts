import { readFileSync } from "node:fs";
import { join } from "node:path";

const dir = join(process.cwd(), "tests", "fixtures") + "/";

/** Recorded /ops/v1 envelopes (services/metrics/tests/record_ops_fixtures.py). */
export function envelope<T = unknown>(name: string, variant: "ops" | "ops-empty" = "ops"): { source: string; updated_at: string; data: T } {
  return JSON.parse(readFileSync(`${dir}${variant}/${name}.json`, "utf8"));
}
export const data = <T,>(name: string, variant: "ops" | "ops-empty" = "ops") => envelope<T>(name, variant).data;
