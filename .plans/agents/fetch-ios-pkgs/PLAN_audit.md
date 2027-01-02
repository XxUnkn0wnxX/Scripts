# Mobile device package acceptance audit

[Plan](PLAN.md) · [Checklist](PLAN_checklist.md) · [Handoff](PLAN_handoff.md)

## Review scope

The 2 January 2027 review covers the planned overhaul, offline tests, guide and repository links on `develop` based on `75bb178`. The reviewed script is Git blob `a5170c3682a19bc65f2f1a969620016e8e19f5aa`. Publication is a separate final step.

Three independent checks agreed on the approach before the script changed. They covered host eligibility and catalog fallback, version safety and the testing boundary. The original 94 tests and the expanded 99-test baseline both passed against the unchanged script. Implementation review returned the following findings for correction before acceptance.

| Finding ID | Task IDs | Summary | Repair state |
| --- | --- | --- | --- |
| F01 | T02.01 | Nested eligibility checks, unlinked AppleKIS predicates and contradictory catalog copies could escape validation. | Verified closed |
| F02 | T02.02, T02.03 | Primary and supporting framework records needed independent checks and missing installed version evidence could look like absence. | Verified closed |
| F03 | T02.02, T03.01 | A missing-file error reference in an early JXA draft crashed `osascript` on Big Sur. | Verified closed |
| F04 | T02.02, T02.03 | Separate home directories could permit two simultaneous installations into the same system volume. | Verified closed |
| F05 | T02.02 | Reducing mixed receipt layouts to a single maximum could hide a newer installed build. | Verified closed |
| F06 | T03.01 | The temporary Zsh 5.3.1 build lacked the optional regex module used during receipt inventory. | Verified closed |
| F07 | T02.01, T03.01 | Removing whitespace could alter a distribution rule. Unknown platform or specification declarations also needed explicit rejection. | Verified closed |

## Repairs and evidence

- **F01** — Unknown eligibility rules and ambiguous references reject the candidate. Fixtures exercise nested restrictions, changed AppleKIS thresholds, an orphaned predicate and the explicit catalog conflict diagnostic.
- **F02** — The script checks declared bundles in both Apple locations and compares the package’s embedded metadata to its catalog metadata. The offer threshold stays separate when the primary framework is unlisted. Tests exercise conflicting metadata, a newer supporting framework and present bundles with missing version data.
- **F03** — The file checks use Foundation without a bridged error reference. Missing, malformed and relocated paths ran without a new crash report. The comparison harness also checks the exit status so a signal cannot pass as a validation failure.
- **F04** — A machine-wide lock covers the final version check, install and service recovery. A pre-existing lock stops the installation and is left intact. The installer reads verified private files.
- **F05** — Each matching receipt is compared directly to the selected version. Tests cover both known timestamp layouts, an unknown layout, a hidden downgrade in either order, and a successful three-component reinstall with older receipts still present.
- **F06** — The inventory now uses system `awk`. The final 39 focused tests passed on Zsh 5.3.1 and 5.9.2. The full suite passed 171 tests on 5.8 with no skips. Switching shells did not change the OS or system frameworks.
- **F07** — The final audit caught a line break after a JavaScript return that changed the meaning of the predicate. The selector now preserves string contents and token boundaries, checks the known platform shape and specification, and rejects unfamiliar script structure. Nine regression cases cover these changes. The final code passed another review, the three shell checks and a replay against the real Apple distributions.

## Final disposition

The parent and independent acceptance reviewer agreed on closing the findings and accepting T01.01 through T03.02 against the final script and integration tests (`31384096fd7c80d90562f9fb6181043eeb7f658a`). The [checklist](PLAN_checklist.md) leaves T03.03 for the remote delivery verification.

## Evidence limits

The platform and version reviews agreed the repairs addressed the selection and downgrade risks. The host was Intel Big Sur. The [guide](../../../docs/shell/fetch-ios-pkgs.md) separates actual download verification from host simulation. Automated tests use doubles for network, installers and service operations. No install, live restart, phone operation or native Apple Silicon run was part of this audit.
