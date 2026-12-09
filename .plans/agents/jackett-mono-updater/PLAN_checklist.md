# Acceptance checklist

## G01 — Full upstream releases and safe service handling

- [x] T01.01 — Exact Mono release/indexers checked; legacy patches excluded; configured indexers preserved and recovery planned.
- [x] T01.02 — Complete stable Mono archive with authenticated/anonymous metadata, validation, lock, backup/rollback, strict matching service-state preservation; no compatibility patches.
- [x] T01.03 — Focused isolated validation including auth, safety, failure and service states; measured cost; no Jackett startup.
- [x] T01.04 — Production agent unloaded, private pre-migration backup, main config and port preserved, alias/entry point migrated, old and Mono folders intact, service left unloaded.
- [x] T01.05 — Both scripts have editable directory/name defaults, custom-directory fixtures and default state preservation; Prowlarr live service untouched.
- [x] T01.06 — Promotion-only staged HTML removal, other notices preserved, absent/changed markup safe, repeat no-op verified; authorized live full-flow backup, unload/reload, port and exact dashboard physical HTML verified (authenticated rendering remains operator-only).
- [x] T01.07 — Both scripts print human-readable actual labels, internal domain handling unchanged; focused success/recovery/no-op fixtures pass.
- [x] T01.08 — Authorized live Prowlarr prerelease update verified: digest and selected family, backup, patch/signature, name-only labels, preserved plist, restored running service; publish both only after gates pass.

## G02 — Documentation

- [x] T02.01 — New shell guide and README link accurately document behavior, configuration, backup and manual startup; both guides describe editable LaunchAgent globals.
- [x] T02.03 — Sanitized Jackett and Prowlarr example plists validate and match the installed configuration structure; guides and README link to examples; no agents installed or launched.
- [x] T02.02 — Astra Max sign-off on docs, privacy/links/diff verified, local commit or conditional authorized publication.
