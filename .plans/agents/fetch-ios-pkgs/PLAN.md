# Mobile device package overhaul

[Checklist](PLAN_checklist.md) · [Handoff](PLAN_handoff.md) · [Script](../../../shell/fetch-ios-pkgs.zsh) · [Guide](../../../docs/shell/fetch-ios-pkgs.md)

Keep one self-contained Zsh script and the four existing CLI paths. Find the newest verifiably compatible Apple package set in the catalogs checked, reinstall equal versions and upgrade older installations. Never interrogate a phone, change seed settings, install real packages or operate live services during development.

## G01 · Verify the starting point

| Task | Work and acceptance criteria |
| --- | --- |
| T01.01 | Obtain three independent reviews of the approach, resolve objections and confirm agreement before implementation. Keep the shared plan and mirrored acceptance checks under parent control. |
| T01.02 | After review, measure the existing offline suite, cover confirmed gaps in current behavior and verify it against the unchanged script before replacing behavior. Preserve the source guard, CLI, package ordering, failure handling and simulated service recovery. |

## G02 · Select and protect one complete set

All implementation depends on G01. One writer integrates the shared script. Tests consume agreed interfaces and the public CLI.

| Task | Work and acceptance criteria |
| --- | --- |
| T02.01 | Check the host seed and an independent official production catalog even on a native hit. Handle missing, bad or unavailable sources with diagnostics, deduplicate equivalent products and avoid conflicting records. Use actual package URLs, numeric OS bounds, real hardware architecture including Rosetta, Apple distribution and package metadata. Support both known names and verified renames. Choose the newest compatible complete set, with deterministic ties and a fallback to the last verifiable offering. Avoid evaluating Apple's JavaScript. Respect declared AppleKIS rules, including changes from 13, with only a narrowly recognised fallback. Separate offer visibility for existing installs from hard requirements. Reject unknown eligibility, mismatched components and ambiguous sets. Do not assume another catalog listing alone confers support. |
| T02.02 | For the selected set, compare each applicable component against relevant installed receipt history by package family and numeric version. Cross-check installed framework versions against matching metadata where available. Allow absent, older and equal installs. Stop the entire install before any component changes on downgrade or uncertain ordering. Explain comparisons in dry runs. Allow downloads independently of installed state. Never write receipts or add confirmation, force or override switches. |
| T02.03 | Require trusted Apple HTTPS sources, bounded retries, staged size and catalog digest checks and Apple installer signature validation. Preserve previous files on failed transfers or verification. Avoid installing from changeable public download paths. Install CoreTypes, MobileDevice and applicable AppleKIS in order, retaining the existing privilege messages and verified restart flow only after successful installation. Keep dry runs metadata-only and download-only unprivileged. |

## G03 · Verify, document and deliver

| Task | Work and acceptance criteria |
| --- | --- |
| T03.01 | After integration, test the actual CLI and failure boundaries with offline fixtures. Exercise older and newer Intel, native ARM and Rosetta, catalog fallback, compatibility, dynamic components, version ordering, trust failures and service isolation. Run the complete affected suite, syntax and focused cross-shell checks. Verify discovery against Apple metadata without package installation, recording hardware and simulation limits. |
| T03.02 | After behavior stabilizes, update the linked guide with concise commands, compatibility, safety, troubleshooting and collapsible test details. Check links and historical claims. Obtain an independent review of integrated code, tests and documentation, close findings and confirm the final evidence. |
| T03.03 | After all preceding gates, review the scoped diff and privacy, commit once and push only develop at the end. Verify the remote ref and unchanged master. Record post-publication verification in the delivery report. |

## G04 · Script-specific macOS CI

The requested follow-up is limited to this script on `develop`. Keep future tests for this script in the same workflow. Unrelated scripts need their own scope.

| Task | Work and acceptance criteria |
| --- | --- |
| T04.01 | Add one manually dispatched GitHub Actions workflow with a develop-only job guard. Check native Intel and Apple Silicon execution, syntax and the existing offline suite. Guard against skipped coverage. Document manual use and verify the configuration locally. |
| T04.02 | Push only develop and request a manual run at the published revision. Observe the matching jobs through completion if GitHub accepts the request. Report a registration failure separately from runner failures. Keep master and the default branch setting unchanged. |
| T04.03 | Per the follow-up request, also allow offline runs on develop pushes limited to the script, its Python tests or this workflow. Leave unrelated changes and documentation outside the trigger. Keep live Apple checks manual. Verify the exact pushed run through completion. |

## G05 · Discover public catalogs without a pinned macOS release

Keep direct Apple downloads and the local installation path. The Mac’s true system version and hardware decide eligibility, even when discovery consults another OS family.

| Task | Work and acceptance criteria |
| --- | --- |
| T05.01 | Treat local DeveloperSeed discovery as optional across Intel and Apple Silicon. Replace the pinned public release chain with validated Apple Software Lookup Service versions and independent host-derived catalogs. Keep identifiers, sources and request count bounded. Warn when coverage is incomplete. |
| T05.02 | Require a supported Mac host before discovery. Preserve all distribution, architecture, receipt and package checks. Cover missing, stale and malformed sources, legacy and future releases, older Zsh behavior and refusal of incompatible offers with offline tests and metadata-only checks. |
| T05.03 | Update the guide, review the changes, push only develop and verify the native macOS CI jobs on the pushed revision. |

## G06 · Explain discovery and flag possible format changes

| Task | Work and acceptance criteria |
| --- | --- |
| T06.01 | Add concise notices for unfamiliar seed, public release, catalog and product structures. Keep absent optional sources, transfer failures and ordinary incompatibility distinct. Never use diagnostic evidence to relax selection or trust checks. |
| T06.02 | Trace discovery with `--debug`, optionally to a new private log, independently of install, dry run and download-only modes. Keep diagnostics separate from parser results. Test the modes, log safety, useful notices and fallback. Update the guide. |
| T06.03 | Overwrite a writable regular `--debug FILE` by default with a fresh private log. Preserve unsafe-path checks and cover replacement and failures in tests, help and the guide. Promote this change after develop CI without a separate audit. |

## G07 · Audit the release candidate

| Task | Work and acceptance criteria |
| --- | --- |
| T07.01 | Review the complete release diff and close any blocking findings. Verify staging, package publication, installer output and cleanup with offline tests and a live metadata preview. Keep real installs, devices and services out of scope. |
| T07.02 | Confirm the scope, documentation, develop-only CI triggers and fast-forward ancestry before publishing the candidate. Require independent review of the repair. |
| T07.03 | Protect the complete set in Downloads on a failed save or catchable interruption. Keep existing filenames, verify copies and cover rollback, recovery limits and failure isolation in tests and the guide. Repeat review and validation before promotion. |

The user authorized promotion to `master` only after this audit and successful CI on the exact `develop` commit. Verify both remote refs after promotion and report the final commit and run links in the delivery message.

## G08 · Restart device support independently

| Task | Work and acceptance criteria |
| --- | --- |
| T08.01 | Check the existing recovery tests and host tools without operating live services. Add a mutually exclusive `--restart` mode that shares the installation lock and recovery path, skips package work and reports failure if recovery cannot be confirmed. Keep the existing behavior after a successful install. |
| T08.02 | Adapt service recovery to the detected macOS release, available launchctl commands and observed daemon state. Prefer graceful recovery, avoid unsafe escalation, trace decisions with optional debug logging and verify process replacement. Exercise older and current Intel and Apple Silicon environments through isolated tests. Update the guide. |
| T08.03 | Review the integrated changes, local verification, documentation and publication scope. Require another independent audit and passing CI on the exact develop revision before promoting to master. Report the final checks and branch readback in the delivery message. |

## G09 · Release locks containing macOS metadata

| Task | Work and acceptance criteria |
| --- | --- |
| T09.01 | Confirm the stale Downloads lock contains only metadata and the run has stopped before clearing it. Reproduce the cleanup failure in isolated tests. |
| T09.02 | Remove the full contents of both locks created by this run regardless of metadata names. Preserve other runs’ locks, external files and any recovery set needed after a failed rollback. Warn when cleanup cannot finish. Verify normal, failed and interrupted runs and update the guide. |
| T09.03 | Audit the integrated changes and local verification. Require independent review and successful CI on the exact develop commit before promoting it to master. Verify both remote branches and report the results in the delivery message. |
