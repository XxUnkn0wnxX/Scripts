# 📝 TODO

[← Back to the toolkit](README.md)

**Browse:** [🛠️ Prowlarr](#prowlarr-big-sur-patch-and-update-script) · [📦 iOS packages](#ios-27-mobile-device-package-discovery) · [📥 Discord downloader](#cross-platform-discord-bundle-downloader) · [🎵 Apple media sign-in](#apple-media-sign-in-recovery)

## Prowlarr Big Sur patch and update script

<details>
<summary>✅ Completed — standalone older-macOS compatibility utility</summary>

- [x] Implement [`shell/prowlarr_bigsur.zsh`](shell/prowlarr_bigsur.zsh), documented in the [usage guide](docs/shell/prowlarr-bigsur.md), [full plan](.plans/agents/prowlarr-bigsur-patch/PLAN.md), [checklist](.plans/agents/prowlarr-bigsur-patch/PLAN_checklist.md), and [handoff](.plans/agents/prowlarr-bigsur-patch/PLAN_handoff.md). The [completed outline](.plans/project-plans/completed/prowlarr-bigsur-patch/PLAN.md) remains the rough project summary.
  - No arguments target `/Applications/Prowlarr.app`; also support one app-bundle path and `-h` / `--help`.
  - Add `--dl [stable|pre]` to download, patch, sign and install the official full macOS Intel/x64 app ZIP: bare `--dl` defaults to **stable**, while `--dl pre` selects **prereleases**. Support an optional destination app path, exclude the loose Core package and always replace from the selected family regardless of the installed version.
  - Discover versions/assets dynamically and save the full app ZIP under `$HOME/Downloads`, replacing the matching archive after successful validation.
  - Stage the bundle, set plist/executable minimums to macOS `11.0`, preserve SDK/tool metadata, apply and verify a local recursive signature, then replace the app and refresh its registration.
  - In either mode, inspect the matching LaunchAgent and restore it only if it was already loaded and this script unloaded it. Never start an initially unloaded agent; preserve its plist/environment.
  - Expose `PROWLARR_MANAGE_LAUNCH_AGENT` (default `true`) and `PROWLARR_LAUNCH_AGENT` (default `Prowlarr`) as editable/exportable globals. `false` skips all agent handling; resolve names only below `$HOME/Library/LaunchAgents`.
  - Omit Prowlarr's custom-update-script integration, PID/sandbox arguments and detached updater job. Invoke the utility directly or through an alias.
  - Use exclusive locking and one `/Applications/Prowlarr.backup.zip`, replacing it after successful archive creation/validation. Clean temporary uncompressed copies after success.
  - Ctrl+C restores the previous app before startup; retain the new app once startup may have occurred. Preserve recovery material on unresolved failures.
  - Validate with disposable fixtures and simulated service actions, then run the user's explicitly authorized live `--dl pre` smoke test. Declared-version/signature checks do not establish future Big Sur runtime compatibility.

Status: **completed and published to both branches on 2026-11-15**. All 83 focused tests, native Big Sur checks, final Astra review and the live `--dl pre` smoke test passed. The original running/listening LaunchAgent was restored with an unchanged plist; the `prowlarr-update` alias is installed locally.

</details>

## iOS 27 mobile-device package discovery

<details>
<summary>✅ Completed — implementation and validation record</summary>

- [x] Complete the `fetch-ios-pkgs.zsh` update, with promotion to `master` authorized by the user on 2026-09-26.
  - The [original implementation record](.plans/project-plans/completed/ios-27-package-script-plan.md) covers the September 2026 parser fix and user-reported Big Sur installation.
- [x] Extend discovery and verification in the [January 2027 overhaul](.plans/agents/fetch-ios-pkgs/PLAN.md).
  - Check Apple’s public catalogs and any usable native seed against the Mac’s OS, hardware and the product’s AppleKIS rules. Keep reinstalls and upgrades available while blocking downgrades.
  - See the [guide and offline tests](docs/shell/fetch-ios-pkgs.md) for package verification, hardware coverage and remaining live validation limits.

</details>

## Cross-platform Discord bundle downloader

<details>
<summary>📥 Planned — download-only Discord bundle CLI</summary>

- [ ] Create a stripped-down Python CLI that only discovers, lists, and downloads Discord client bundles.
  - Carry over only `--channel`, `--dl`, and `--update-select` from the macOS Discord install manager.
  - Support Discord Stable, PTB, and Canary through `--channel`.
  - Use `--OS` as a target-platform selector with `OSX`/`macOS`, `Linux`, and `Win`/`Windows` aliases.
  - Query the selected platform and channel's Discord manifest, then probe the matching CDN artifacts for selection and download.

</details>

- Keep the tool download-only: no client installation or replacement, data cleanup, relaunch handling, module repair, OpenAsar or BetterDiscord injection, or `VersionLock` changes.

This future Python tool's `--OS` option will select the Discord bundle platform. It is separate from the current macOS manager's numeric `--OS` filter for `LSMinimumSystemVersion`.

## Apple media sign-in recovery

<details>
<summary>🎵 Planned — shared sign-in for Music, Apple TV and Podcasts on older Macs</summary>

- [ ] Build a shareable Python utility that guides one native Apple sign-in and checks each affected app. See the [pending project plan](.plans/project-plans/todo/apple-media-sign-in-plan.md).
  - Investigate a supported route that works independently of Podcasts, starting with Intel Macs on Big Sur.
  - Keep [the manual Podcasts workaround](.plans/project-plans/todo/apple-media-sign-in-plan.md#current-workaround) available while that route remains unproven.
  - Leave credentials with Apple and preserve libraries, downloads, Sync Library settings and existing accounts.

</details>
