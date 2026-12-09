# Lossless video rotation

Scope: `shell/mkv_mux.zsh`, `shell/mkv_utils.zsh`, their existing tests and guides. No unrelated changes or push. Preserve existing user flows and safety/publication guarantees; the new operation must compose with removal, reorder and optional metadata.

## G01 — Rotation-aware remux
- T01.01: Implement source playback-rotation preservation on Choices 1 and 2, using native display-matrix/projection metadata rather than filename extensions. Support absolute signed whole-degree `--rotate <degrees>`, including zero; preserve video packet payload, existing audio/subtitle behavior, safe and non-safe output naming and failure isolation. Do not overwrite a target with a known incorrect rotation.
- T01.02: Validate source and output rotation in real FFmpeg/MKVToolNix commands, both write modes, default/override/zero, MP4/MOV and MKV, with unchanged packet hashes; include existing audio replacement and volume-boost behavior.

## G02 — Matroska utility
- T02.01: Extend Matroska Mux with Action 3 (rotate video tracks), composable with 1/2 and optional metadata. Bind rotation to selected retained output video IDs and their original IDs; validate per-file binding, input and Back/EOF, no writes on dry-run. Only Action 3 requires each targeted video's existing rotation to match the reference (unset and zero equivalent); auto-skip different rotation and continue eligible files. Non-targeted videos and ordinary Edit/Mux/Extract never use rotation as a selection restriction. Keep existing ledger, staging/UID validation and title-only fast path unchanged except narrowly scoped projection validation/visibility. `mkv_mux` always operates per file without reference matching.
- T02.02: Preserve retained projection properties by default on every Mux/track Edit, compare projection metadata in existing output oracle before promotion and in Edit verification. Only change explicitly requested roll; do not flatten unrelated spherical/mirrored projection data. Use native MKVToolNix preservation when possible.
- T02.03: Validate rotation alone, remove+reorder+rotate+metadata, default preservation, Edit (including title-only), dry-run and mismatches; mixed queue skips selected source rotation mismatches but accepts differing unselected/ordinary-operation rotation, including absent/zero compatibility. Check per-track identity, unchanged packet payload, no unintended modification, no staging leak.
- T02.04: Extend Matroska Analyze (main Choice 4) to show reference video rotation, compare effective video projection per original track ID in addition to existing ID/type/codec matching, and report rotation/projection mismatches per file and track. Count mixed mismatches once, preserve failed/not-attempted totals, spinner, and read-only behavior. Cover matching, differing, zero/default, and mixed mismatches.

## G03 — Verification and documentation
- T03.01: Add focused regression tests in existing suites; run all existing affected MKV tests and a bounded native/interactive test matrix with disposable dummy inputs. Existing assertions stay intact except intentional new menu-choice domain.
- T03.02: Update both guides/help to accurately describe rotation behavior and compatibility limits. Obtain independent Astra design and final review for both scripts/docs; resolve material findings. Commit only after verified acceptance; do not push.
- T03.03: Diagnose every failing existing MKV test against the exact pre-rotation revision. Keep the baseline copy disposable/read-only; fix validated stale test contracts or genuine defects only on active `develop`, preserving intended existing MKV behavior and meaningful safety coverage. Verify the affected failures and obtain final audit agreement.

Order: T01.01 then T01.02; T02.01 and T02.02 share a config/executor contract and must integrate before T02.03. T03.01 spans both; T03.02 follows verification. The parent owns all integration and plan writes.
