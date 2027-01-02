# Mobile device package acceptance

[Plan](PLAN.md) · [Handoff](PLAN_handoff.md) · [Audit](PLAN_audit.md)

## G01 · Verify the starting point

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T01.01 | Three reviews agree after resolving findings, before implementation. |
| [x] | T01.02 | Measured offline baseline and current-behavior coverage pass with the unchanged script. Original 94 passed in 11.61 s, expanded 99 passed in 13.15 s. |

## G02 · Select and protect one complete set

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T02.01 | Multiple catalogs, trusted metadata, compatibility, naming, AppleKIS, ordering, fallback and ambiguity covered for one coherent product. |
| [x] | T02.02 | Read-only family and framework checks allow installs, upgrades and reinstalls, block downgrades and uncertainty, report in dry runs and permit downloads. |
| [x] | T02.03 | Trusted transport, retries, integrity, Apple signer, staging, ordered installation and restart boundaries verified. |

## G03 · Verify, document and deliver

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T03.01 | Offline suite, syntax, cross-shell and metadata checks pass with host and simulation limits stated. |
| [x] | T03.02 | Polished guide, test instructions, links and independent final review of code, tests and documentation complete. |
| [x] | T03.03 | Verified the develop-only push of `2dd2fad`. Remote master stayed at `75bb178`. |

## G04 · Script-specific macOS CI

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T04.01 | One script-specific manual workflow, guarded to develop, with native Mac checks, complete offline coverage, local validation and usage instructions. |
| [x] | T04.02 | Verified the develop-only push at `67ae0a7` and both manual dispatch responses. GitHub returned HTTP 404 before a runner started. The user then authorised a scoped automatic launch. |
| [x] | T04.03 | Verified filtered pushes and CLI dispatch on `450cfbc`. All three native Mac jobs passed on both runs. See the [run evidence](PLAN_handoff.md#hosted-macos-results). |

## G05 · Discover public catalogs without a pinned macOS release

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T05.01 | Dynamic Apple release discovery with optional native seed on both architectures, host fallbacks and explicit partial coverage diagnostics. |
| [x] | T05.02 | Actual Mac eligibility is authoritative. Offline, older Zsh and live metadata checks verify fallback, incompatibility and install safety. |
| [x] | T05.03 | Documentation and review complete. Published `67d1b3a` on develop only. All six hosted jobs passed across the [offline and live metadata runs](PLAN_handoff.md#dynamic-discovery-ci). |

## G06 · Explain discovery and flag possible format changes

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T06.01 | Potential Apple format changes get actionable notices. Expected absences, outages and incompatible hosts retain their ordinary handling. |
| [x] | T06.02 | Console and private file traces work in all modes without altering operations. Tests and the guide cover logging, notices and fallback. |
| [x] | T06.03 | Default log replacement, private permissions, invalid destinations and failure handling verified. Guide and help agree. |

## G07 · Audit the release candidate

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T07.01 | The staging finding is closed. Offline tests cover the verified installer paths, Downloads copies, cleanup and verbose output. The live metadata preview passed. |
| [x] | T07.02 | Independent review passed. The scoped changes, guide, develop-only workflow guards and fast-forward ancestry were checked. Promotion remains conditional on exact-commit CI. |
| [x] | T07.03 | Copy checks, interruption handling and rollback protect the Downloads set. Tests and docs cover incomplete recovery. Independent review and local validation passed. |

## G08 · Restart device support independently

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T08.01 | Service-only mode shares recovery and locking, bypasses packages and returns a meaningful result. Default install semantics remain intact. |
| [x] | T08.02 | Host and capability selection, safe fallback, verification and debug behavior covered in fixtures and the guide. |
| [x] | T08.03 | Candidate reviewed and verified locally. Promotion requires a final independent audit and matching green CI on develop. |

## G09 · Release locks containing macOS metadata

| Done | Task | Acceptance |
| --- | --- | --- |
| [x] | T09.01 | Confirm and clear the inactive metadata-only lock and reproduce the failure in isolation. |
| [x] | T09.02 | Both locks, arbitrary metadata, failure and interruption, recovery files, other runs and cleanup warnings covered in the implementation, tests and guide. |
| [x] | T09.03 | Local candidate audited. Promotion remains gated on independent review and matching develop CI. Report both remote refs after promotion. |
