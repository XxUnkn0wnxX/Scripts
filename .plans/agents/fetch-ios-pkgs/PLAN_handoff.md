# Mobile device package handoff
<!-- Parent session history
Codex Session: 01a2d4dc-9f56-73e2-ae6a-ba43aea21b78 | 2027-01-02 | verified in parent session metadata
-->

[Plan](PLAN.md) · [Checklist](PLAN_checklist.md)

## Scope and state

The user requested the full overhaul on 2 January 2027, with concurrent independent reviews, current-behavior tests first, cross-platform coverage, final independent checking and develop-only publication. No live mobile services, device interaction or real installation. All participants use the repository root on develop, initially clean at 75bb17816d4788965a62758d62bcaaebfe1b9e47. At the start, master and origin/develop matched that base.

## Route and ownership

Coordinated route through G01, G02 and G03. The parent owns records, implementation integration and publication. Three read-only reviews cover selection, version safety and verification. T01.02 follows agreement. Separate test writers may own disjoint fixtures after interfaces are fixed. Final documentation follows integration. Audit at the plan gate and again over the complete change before publication. No prior authorization transfers to a new session.

## Verification checkpoint

- Three independent reviews agreed on the design after resolving package identity, receipt history and test isolation. Baseline SHA-256 started with `d13d995cf3b2`. The unchanged script passed 94 original tests in 11.61 s and 99 after adding coverage in 13.15 s.
- Two writers worked on distinct test modules. The parent integrated both with the single script and reviewed the separate guide update. Implementation reviews agreed after correcting the issues in the [audit](PLAN_audit.md).
- The final integrated suite passed 171 tests on system Zsh 5.8 in 49.91 s while the real package verification ran. The 39 focused checks passed on Zsh 5.3.1 in 8.97 s and 5.9.2 in 7.76 s after removing an optional module dependency. All three passed syntax checks. No test was skipped.
- The real Intel Big Sur 11.7.11 preview classified both packages from Apple product `142-44118` as reinstalls. Both current and legacy pairs downloaded to isolated folders. Replaying saved Apple metadata on the final script verified five real packages across the current set with AppleKIS and the legacy pair. No installation or live mobile service action ran.
- See the [guide](../../../docs/shell/fetch-ios-pkgs.md) for the simulated Mac versions, safety boundaries and test commands. The isolated download and receipt fixtures were removed after verification. Host-specific paths and raw diagnostic reports stay outside the repository history.

## Delivery boundary

The original overhaul was published to develop at `2dd2fad`. The remote master branch stayed at `75bb178`.

The user then requested a manual-only workflow, a develop-only push and a run on the new revision. GitHub’s default branch is master. A first manual dispatch can be unavailable until the workflow is registered there. Keep the trigger and branch restrictions intact. Check the remote revision and any existing dispatch before retrying. Treat missing registration as a launch blocker, never as a passed CI run.

The manual workflow passed local validation with actionlint 1.7.12 and an independent review. On Intel Big Sur the native host step passed and the exact offline command ran 171 tests in 31.62 s with no skips. Wrong refs, a mismatched commit, an unexpected CPU, empty results and skipped tests all failed their respective checks. This is local evidence only. The develop-only push of `67ae0a7` was verified. The workflow was absent from the default branch. CLI and direct API dispatch returned HTTP 404 and no run was created.

The user authorised automatic runs only when the script, its tests or its own workflow change. The develop push filter passed 17 local branch and path checks. Live Apple checks are still manual and isolated.

## Hosted macOS results

The [automatic run](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53259970516) registered the workflow. A second [manual dispatch](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53260092923) then succeeded through the GitHub CLI. Both ran on develop at `450cfbca0fbe6355a7f595ec196dfbbc5df836a6`. Master stayed at `75bb178`.

| Native host | Automatic test time | Manual test time |
| --- | --- | --- |
| Intel macOS 15.8.3 | 37.90 s | 66.01 s |
| Apple Silicon macOS 15.8.3 | 21.85 s | 20.09 s |
| Apple Silicon macOS 26.7.3 | 26.44 s | 27.43 s |

Each job reported the expected native architecture and passed all 171 tests with no skips. These are pytest timings. The optional Apple catalog and download steps stayed off in both runs. The [guide](../../../docs/shell/fetch-ios-pkgs.md) includes the tested dispatch command.

## Design decisions from review

- T02.01 uses the native DeveloperSeed and an independent Apple release catalog. Reject unsupported XML layouts, unknown hard gates, conflicting declarations or active assets without matching metadata. Never execute downloaded scripts. Use hostArchitectures for Mac hardware and treat the known framework visibility threshold separately from host eligibility.
- T02.02 compares each known per-build family across the target's history, distinguishes absence from unreadable evidence, compares decimal segments without overflow, and checks the effective system and relocated Apple bundle identifiers and versions. A newer installed receipt or applicable bundle vetoes the whole set. Recheck installed evidence near installation. Metadata-only dry runs cannot authenticate package bytes.
- T02.03 binds the Apple-signed flat package's embedded PackageInfo identity and version to the PKM for every selected component. Validate trusted source, typed size, digest, signature and payload identity for the entire private set before publishing files or using privileges. Avoid redirects to unapproved origins. Preserve single-writer installation and keep public download copies separate from the installer input.

## Dynamic discovery follow-up

The January follow-up starts from `190ac4b` on develop. The user requested dynamic Apple discovery without a release pin and strict compatibility with the actual Mac. Read-only investigation found that Apple publishes single-family production catalogs. Apple’s public release metadata supplies macOS version numbers. A catalog for an old Mac can omit newer support packages. The compatibility alias can also matter when a family has no usable listing. Keep the host checks distinct from the search keys. The independent design review agreed with a bounded numeric search plus host fallbacks and partial-source warnings.

The seed is optional on both CPU families. Accept the first usable DeveloperSeed URL from the framework resources, the current version or another installed version directory. Always search the public families, including the Mac’s own family and its reported compatibility alias even when the public version list omits them. A source failure can limit coverage. The compatibility and integration reviews confirmed that all candidates still pass through the same OS, CPU, AppleKIS and package checks.

On Intel Big Sur, normal discovery and a preview without a seed selected `142-44118`. A third preview suppressed both the seed and the public release lookup. The Mac’s own catalog families still yielded the same reinstall decisions. Metadata replay rejected 10.10.5, selected `012-08532` for Intel 10.11.4 and 10.12.6, and selected `142-44118` for Intel 10.13.6 and ARM 14.7, with AppleKIS only on the latter. No live mobile services or installer were used.

Temporary builds used the source archives in Apple’s [Yosemite](https://github.com/apple-oss-distributions/zsh/tree/zsh-61) and [El Capitan](https://github.com/apple-oss-distributions/zsh/tree/zsh-65) releases. Zsh 5.0.5 exposed two issues. A quoted here-document containing JavaScript needed to be outside command substitution, and local arrays needed separate declarations and assignments. The repaired archive reader has an inert XAR regression test. Independent review accepted the fixes.

The final offline suite passed all 199 tests on Zsh 5.0.5 in 86.44 s during the second temporary shell build and on system Zsh 5.8 in 53.50 s. Focused checks passed on 5.0.8 (61 in 19.15 s), 5.3.1 (14 in 4.23 s) and 5.9.2 (14 in 5.39 s). All five passed syntax checks. Zsh 5.0.5 also completed a live metadata preview and selected the same product. The host OS and frameworks remained Big Sur across those shell versions.

## Dynamic discovery CI

T05.03 passed at `67d1b3a071a5865731e8256a82eceb83b3c32cf2` on develop. The [automatic offline run](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53262876029) and [manual metadata run](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53262888884) each passed all 199 tests on all three native runners with no skips. Each used Zsh 5.9. Master remained at `75bb178`.

| Native host | Offline pytest time | Manual pytest time |
| --- | --- | --- |
| Intel macOS 15.8.3 | 70.53 s | 52.86 s |
| Apple Silicon macOS 15.8.3 | 31.57 s | 24.83 s |
| Apple Silicon macOS 26.7.3 | 31.80 s | 30.09 s |

All three manual previews found the native seed and seven public catalogs. Each selected `142-44118` and reported upgrades for CoreTypes, MobileDevice and AppleKIS. No package payloads, installations or service actions were requested. The subsequent documentation checkpoint records this evidence without changing the script, tests or workflow.

## Discovery diagnostics

Start this follow-up from `c992d34` on develop. The user requested short maintenance notices and optional `--debug` tracing to the console or a supplied file. Debugging is independent of the operational mode. Verify installation and service actions exclusively with mocks. Keep the live check metadata-only.

G06 passed local verification and independent review. A new `.log` or `.txt` is created privately, after argument validation and before discovery. Invalid destinations stop the run. A later log write failure warns and continues on the console. Traces exclude raw manifests, query strings on request URLs, receipt dumps and installer output. Unfamiliar fields are diagnostic evidence only. The guide warns that `--debug` by itself retains installation behavior.

The system Zsh 5.8 suite passed all 222 tests in 59.52 s. All 40 focused cases passed on Zsh 5.0.5 in 16.10 s, 5.3.1 in 16.01 s and 5.9.2 in 13.54 s on Intel Big Sur. The 5.0.5 check exposed a redirection status difference that was corrected before verification. A live dry run checked nine Apple catalogs, selected `142-44118` without AppleKIS and reported two reinstalls. All 56 private log lines matched console diagnostics. No package payload was downloaded, no installer or service action ran, and the temporary shell and traces were removed. The hosted results above apply to the preceding discovery release.

## Release audit

The user authorized a fast-forward to `master` after a clean audit and successful CI. The candidate starts from `c992d34` on `develop`. The reviewed difference from `master` at `75bb178` covers this script, tests, workflow and related documentation only. The workflow still limits automatic runs to relevant changes on `develop` and guards manual jobs by branch.

Independent review found that a shared, unprotected `TMPDIR` could allow another account to replace the parent entry for verified files before installation. Every run now checks the ownership, directory type and sticky bit on `/private/tmp` before creating its private workspace there. The installer uses the verified originals. Both download modes keep copies in `~/Downloads`. The reviewer accepted the repair, tests and guide.

On Intel Big Sur, 225 tests passed on Zsh 5.8 in 51.23 s. Seventeen focused cases passed on both 5.3.1 and 5.9.2, including staging, cleanup and verbose installer output with and without a debug log. The metadata-only preview checked nine catalogs and selected `142-44118` with two equal-version reinstalls and no AppleKIS. All 56 log lines matched console diagnostics.

Publish the candidate to `develop` and verify the matching hosted jobs. If a job fails or the branch tips change, stop promotion and reassess. Fast-forward `master` only to the verified commit, read back both remote refs and return to `develop`. The delivery report carries the final revision and CI links so the promoted tree stays identical to the tested tree.

## Interrupted saves

Before promotion the user asked for protection against incomplete downloads and a further audit. The first candidate, `cac6566`, passed [offline CI](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53265170966) and [verified downloads](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53265195231) on native Intel and Apple Silicon. All six jobs passed 225 tests. Those results predate the rollback work.

The script now byte-compares every staged copy and preserves earlier files before replacing any package. If a save fails or the script catches an interruption, it checks the identity and contents of each replacement before attempting rollback. A recovery conflict preserves the backup directory and Downloads lock. The guide explains how to handle an uncatchable interruption. The individual filenames remain visible throughout the save, so readers should wait for the completion message.

Review caught a directory replacement race and a signal sent only to the launcher. Publication and restoration now use exact-path renames. The launcher handles cancellation in its own process and completes cleanup before exiting. Independent review accepted both fixes. All 16 focused cases passed on Zsh 5.0.5, 5.3.1 and 5.9.2 on Intel Big Sur. A new metadata-only preview again checked nine catalogs and selected `142-44118` without AppleKIS.

All 232 tests passed on system Zsh 5.8 in 76.99 s. The slowest case took 1.32 s and exercised a real filesystem conflict. The release gate requires one more audit of the committed revision and fresh CI before promotion. Verify the remote result and report it without a follow-up change to the tested tree.

## Service-only recovery

Both remote branches reached `b434872` after independent review, [offline CI](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53266301302) and [verified downloads](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53266312193). G08 starts there on develop. The user requested a standalone restart and host-aware recovery with another audit before promotion. The parent owns the script and integration. Simulate all service operations, privileges and process observations in the suite. Never operate a live device or daemon during verification. The existing 16 restart tests passed in 4.05 s on system Zsh before editing.

Both entry points call the same `restart_mobile_services` function under the shared installation lock. Standalone recovery bypasses all package work. The system job label replaces process-name signalling. Recovery probes supported commands, requests a graceful stop for a running job, checks for a changed PID and can start an idle job. Only macOS 10.x can try legacy stop, start or a verified plist load. Privilege denial and malformed job listings stop recovery. No path requests a forced kill or unload.

Review identified ambiguous launchctl output that could have triggered a legacy load. The corrected parser rejects truncated rows, invalid statuses, duplicate targets and incomplete tables. The independent reviewer accepted the correction. The help text and guide table agree on all arguments.

On Intel Big Sur, 265 tests passed on Zsh 5.8 in 79.38 s. The same 54 focused checks passed on Zsh 5.0.5, 5.3.1 and 5.9.2. The command capability test reads local help only. All service observations and changes use fixtures, including the post-install integration case. The final commit still needs its own audit and matching develop CI before promotion. Verify both remote branches and report that evidence without changing the tested tree.

## Lock cleanup

G08 reached both branches at `a0f95a7` after independent review and [develop CI](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53268207402). G09 starts there. A completed install left Finder metadata in the Downloads lock. With no active run, no shared installation lock and no backups in the directory, the parent removed that single file and the empty lock. Both saved packages remained in place.

The parent owns the patch, tests, guide and publication. Use isolated fixture homes for all further cleanup tests and simulate installation and service recovery. A failed restore must retain its recovery directory. Require an independent review and matching develop CI before the requested promotion.

The baseline reproduced the stale lock after a successful save, copy or rename failures and handled signals. Both locks now record their identity after creation. Cleanup verifies the directory, owner, device and inode before removing its entire tree. A changed lock or a failed restore protects the recovery data. Cleanup warnings leave the underlying command result intact. A pre-existing lock still blocks a second run regardless of its contents.

On Intel Big Sur, 272 tests passed on system Zsh in 86.31 s. Review added a check before saving in case the Downloads lock moved during a transfer, plus one regression case. The 21 focused tests passed on Zsh 5.0.5, 5.3.1, 5.8 and 5.9.2 in 18.65, 19.61, 22.99 and 16.66 s respectively. The immediate retry test deliberately completes two runs in the same fixture home.

The pre-promotion audit held `4fb58a6` on develop. A directory swap after the last identity check could redirect recursive removal into a replacement lock. A fixture reproduced the loss of a simulated backup. Cleanup now enters the lock in a subshell, verifies the current directory and clears only its contents on the same volume. It rechecks the original path before removing the empty folder. Two tests swap the name before and after entering the directory and verify that the other run’s backup survives.

The revised 275-test suite passed on system Zsh in 92.08 s. All 17 focused cases passed on Zsh 5.0.5, 5.3.1 and 5.9.2 in 13.28, 14.34 and 12.60 s. The revised commit requires a fresh independent audit and matching develop CI before promotion. Report the results and both remote refs in the delivery message.

## Debug log replacement

G09 reached both branches at `168ed94` after the [final CI run](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53271117380). T06.03 changes the original G06 behavior. Reusing a writable regular log now starts a new private file at the same name. Failed replacement leaves the old log intact. Other hard links retain the old contents. Directories, symbolic links and special files remain blocked.

On Intel Big Sur, 35 focused checks passed in 16.79 s on system Zsh and 14 passed on each of Zsh 5.3.1 and 5.9.2 in 1.99 s and 1.24 s. Two isolated runs confirmed only the second run remained in the log with mode 0600. Service calls were simulated. The user requested promotion of this change after develop CI without a separate audit. The workflow and future promotion policy remain unchanged.
