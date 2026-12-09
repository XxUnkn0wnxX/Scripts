# Acceptance checklist

## G01 — Rotation-aware remux
- [x] T01.01: Default preservation and absolute override, including zero, with original stream/audio/safety behavior and staged failure isolation.
- [x] T01.02: Native verification across both choices/write modes, default/override/zero, multiple formats, unchanged packets and existing audio paths.

## G02 — Matroska utility
- [x] T02.01: Action 3 composes with 1/2/metadata, validates retained output-to-source identity and input, Back/EOF and dry-run; only targeted current angle must match reference, other operations/no reference guard in mkv_mux.
- [x] T02.02: Retained projection preservation and verification for Mux/track Edit; title-only fast path retained; no unrelated projection changes.
- [x] T02.03: Native and focused tests of rotation, combined configuration, preservation, Edit, dry-run, mismatches/auto-skip continuation and zero/unset, original integrity/staging.
- [x] T02.04: Analyze displays reference rotation, compares projection per common video ID, reports rotation mismatches, counts mixed mismatches once; existing matching/failure/missed/read-only behavior verified.

## G03 — Verification and documentation
- [x] T03.01: Existing affected tests and bounded native matrix pass; focused regressions added.
- [x] T03.02: Both guides/help accurate; independent audit findings resolved; local commit, no push.
- [x] T03.03: All failing existing MKV tests baseline-attributed; stale tests/genuine defects fixed on active develop with validated intended behavior and independent review.
