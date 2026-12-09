# Validation and audit

## Release and compatibility evidence

- Official release v0.25.118, SHA-256 `9d74fc8110d5fa25c7c084d582692dd57243c9d2f20819ab92778d8b26f099f0`, exact source revision `eab39667b04eba9498f532e40e78822467a259c6`. The installed Mono server, updater and common assemblies report `0.25.118.0`.
- The 587 packaged YAML definitions and shipped web assets match the exact release source byte-for-byte; only nonpackaged `schema.json` and a local Finder file differ. The old bundle contains 581 YAML definitions. Six previously suppressed definitions are restored; six formerly suppressed definitions are absent upstream; eleven shared definitions differ. The legacy UI banner marker is absent in Mono.
- All 48 configured indexer IDs have exact case-sensitive matches in the release's YAML or native C# source. No configured indexer files were removed or reconfigured. Upstream `IndexerManagerService` handles replacements and retires unsupported configurations at startup. Actual tracker login/decryption remains to be checked by the operator.

## Isolated updater validation

- Real isolated native stage/replace using the exact official archive, exported Homebrew token, synthetic config and an intentionally stale YAML file passed: archive digest, exact payload equality after replacement, stale YAML removed, private mode-0600 backup containing previous bundle and synthetic config, gzip/list checks. No Jackett execution or live service manipulation.
- zsh syntax checks passed on system and Homebrew zsh. Python fixture compile checks passed.
- Final Jackett fixture suite: 22 passed in 54.85 s (wall 55.63 s, user 32.27 s, system 16.97 s). Covers auth precedence/fallback, same-version no-op and drift, digest/metadata/archive rejection, loaded/unloaded/missing/idle/foreign agents, custom path/name, manual and relative Mono process, backup rotation, lock, interrupt and rollback, bootstrap failure.
- Focused Prowlarr path/agent/help coverage: 13 passed in the combined selected run (74 unrelated Prowlarr cases deselected). The initial Jackett custom-path fixture failed because the fake launchctl log omitted the bootstrap plist argument, not because the updater failed; corrected only the log and reran the entire Jackett suite. Prowlarr code and fixtures were unchanged after their passing run.
- Test cost was proportionate to the selected process/transaction scope; no full unrelated repository suite was added. The isolated native proof used actual macOS tar/renames/Mono metadata and official asset, not simulated binaries.

## Host migration

- Verified original job unloaded in user and GUI domains; no listener on production or test ports at migration. New plist lint passed. The existing main configuration has the same SHA-256 manifest before/after (server, indexers and backups, DataProtection keys). Port 8083, API key and settings preserved without edits; the separate test configuration was not merged.
- The initial single rotating archive `$HOME/Apps/Jackett-Mono.backup.tar.gz` was created while stopped and verified (gzip, tar members, 48 indexer JSON files, matching ServerConfig bytes, mode 0600). It contains both the Mono bundle and complete main configuration. The next changed-bundle update rotates this archive. The legacy application folder is retained; legacy script/cache and original plist are separately preserved as small private recovery metadata. The alias and legacy entry point both route to the new repository script. No restart or production run attempted.

## Astra review

- Initial architecture: PASS WITH NOTES; incorporated running-vs-idle distinction, complete same-version comparison, pre-start recoverability, matching Mono assembly/service binding and binary-only rollback prohibition after attempted startup.
- Jackett guide/README: initial REVISE resolved guarded test `cd`, precise lock/transaction paths, staged paired restoration, same-version diff exclusions and first-backup rotation. Final PASS; also implemented and tested actual `mono-sgen64` process guard.
- Both guides' editable LaunchAgent directory/name settings: PASS. Added custom directory+name fixtures and path-with-spaces documentation.
- Example plists preserve every actual key/value after replacing the real home prefix with `/Users/Admin`; both passed plist lint and structured equivalence. No example was installed or loaded.
- Final examples/guide/README delta: PASS from Astra Max after clarifying the migrated Jackett plist has not been started. All example keys preserved, `/Users/Admin` is the dummy home path, relative links resolve, RunAtLoad/KeepAlive warnings present.
