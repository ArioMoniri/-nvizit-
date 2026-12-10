# History

## 0.1.0 — fresh implementation

The build prompt referred to an upstream protocols engine to start from. That source was not
provided to this repository, so `onvizit_protocols` is a fresh implementation written test-first
against `docs/contracts/api.md` and `docs/contracts/safety-properties.md`. No code was copied.

Consequences:

- The DSL ("v2") is defined by `src/onvizit_protocols/dsl.py` and documented in
  `content/packs/README.md`; it is not guaranteed to be compatible with any earlier pack format.
- P1–P15 follow the reconstruction in `docs/contracts/safety-properties.md`, which itself must be
  reconciled with ROUND2/ROUND3 before the first clinical pilot.

Contents:

- DSL v2 schema with signed numeric values (`unsigned_values()` for the ops console).
- Compiler: include merging, structural validation, P14 (no multi-select red flags), precedence
  cycle detection, clip text normalisation + sha256, compiled pack hash.
- `to_spoken_tr`: Turkish number/unit expander (P12).
- Triage rules engine over confirmed answers (P1, P2).
- CAF runtime: frontier, static order, ranker/planner guards, deadline helpers, deterministic
  coverage-based stop rule with budget and fatigue (P3–P8), monotone progress (P13).
- `SessionEngine` facade: pure replay of the event log, patient summary, clinician `PreVisitNote`
  (P9–P11, P15), event hash chain.

Bugs found by the property suite during development and fixed with a unit test each:

- Answer validation crashed on unhashable values (a list sent for a yes/no item).
- The control value `not_understood` could be stored as a free-text answer through a summary edit.
