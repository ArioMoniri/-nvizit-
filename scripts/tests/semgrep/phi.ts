// Targets for .semgrep/phi.yml (`scripts/ci/semgrep_rule_tests.sh`). Never built.
declare const logger: { info: (...a: unknown[]) => void };

export function lookup(tc: string, row: { appointmentId: string; patientStory: string }, lookupId: string) {
  // ruleid: onvizit-ts-log-identifier
  console.log("lookup", tc);
  // ruleid: onvizit-ts-log-identifier
  console.error(`lookup failed for ${tc}`);
  // ruleid: onvizit-ts-log-identifier
  console.warn("bound", row.appointmentId);
  // ruleid: onvizit-ts-log-identifier
  console.debug({ lookupId, tc });
  // ruleid: onvizit-ts-log-identifier
  logger.info("story", { patientStory: row.patientStory });
  // ruleid: onvizit-ts-log-identifier
  logger.info("story", row.patientStory);

  // ok: onvizit-ts-log-identifier
  console.log("lookup done", lookupId);
  // ok: onvizit-ts-log-identifier
  logger.info("lookup", { lookupId, appointments: 2 });
}
