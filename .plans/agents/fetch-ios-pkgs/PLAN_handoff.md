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
