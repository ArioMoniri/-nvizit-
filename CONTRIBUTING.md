# Contributing

- One issue, one PR. Branch from `main`.
- Write the failing test first. Paste the red run and the green run in the PR.
- Read `docs/contracts/` before touching an interface. If you change a contract, change the doc in the same PR.
- `make ci-local` runs the same gates as CI.
- Never log names, protocol numbers, answers or transcripts. Use ids.
- Patient-facing text goes in content packs or `src/i18n`, never inline, and needs clinical review.
- Add a line to CHANGELOG.md under Unreleased.
