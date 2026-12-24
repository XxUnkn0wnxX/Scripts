# Apple media sign-in recovery for older Macs

[← Task index](../../../TODO.md#apple-media-sign-in-recovery) · [Back to the toolkit](../../../README.md)

**Pending proposal · 25 December 2026 · No implementation yet**

Build a shareable Python script that helps someone sign in once through an Apple-owned window and check whether Music, Apple TV and Podcasts picked up the same media account. Start with Intel Macs running macOS Big Sur 11. The first research question is whether macOS offers a reliable way to do this **without opening Podcasts**.

[Current workaround](#current-workaround) · [What happened](#what-happened-on-big-sur) · [Proposed flow](#proposed-recovery-flow) · [Implementation](#implementation-order) · [Validation](#validation-and-release)

## Current workaround

If Music keeps asking for a password or TV closes the sign-in window without signing in, stop repeating the prompt.

1. Dismiss the stuck prompt. Check **Account** in Podcasts, Music and TV. If a connected media account differs from the intended one or you cannot confirm whose account it is, stop. Leave it signed in. The account used for iCloud may legitimately differ.
2. If Podcasts already shows the intended account, go to step 4. Otherwise choose **Podcasts → Account → Sign In**. In Apple's signed-out prompt, enter the Apple ID used for media purchases. Replace `local` only if it appears in the editable sign-in field. Cancel if a different identity is locked in.
3. Complete the password and any verification prompts in Apple's window. Never enter them into a script, terminal, issue report or chat.
4. Check **Account** in Music and TV separately. Confirm the intended account appears and stays signed in when you return to the app. If necessary, quit and reopen the affected app once when playback and downloads are idle. If both work, stop.

Apple documents the shared sign-in in its Big Sur guides for [Music](https://support.apple.com/en-au/guide/music/mus46db3a1a/1.1/mac/11.0), [Podcasts](https://support.apple.com/en-au/guide/podcasts/pod03a631aa/1.1/mac/11.0) and [TV](https://support.apple.com/en-au/guide/tvapp-mac/atv2c05f7d2/1.1/mac/11.0). This workaround succeeded on one affected Mac. Other versions and failure modes need separate evidence.

**Leave the library and downloads alone.** Keep Sync Library at its existing setting. Apple [warns that switching it off removes downloaded music](https://support.apple.com/en-au/118287). An empty library view, a failed download or a subscription problem needs separate diagnosis after sign-in.

## What happened on Big Sur

One Intel Mac running macOS 11.7.11 with Music 1.1.6 developed a loop after an Apple ID password change. The observations below are a sanitised case study for future tests.

| Observation | What the script should learn from it |
| --- | --- |
| Web sign-in and two-factor verification worked. Music repeated the prompt and TV appeared to finish without staying signed in. | Treat password acceptance and an app retaining its Store session as separate outcomes. |
| The same account record went from App Store, Books and iTunes active to just App Store and Books. Some prompts prefilled `local`. | Working purchases in a different app and the text in a field are clues. Neither establishes the current Music or TV state. |
| Apple authentication succeeded during unsuccessful attempts. A background account sync also rejected duplicate saves. | A successful handshake, a duplicate warning or a single HTTP error cannot establish the cause. |
| After a Podcasts sign-in, `PodcastsAuthAgent` reported success, iTunes became active on the original record and both TV and Music were confirmed signed in. | Check the target apps after the handoff. The incident recovered without deleting data or restarting services. |

The exact fault remains unknown. The evidence does not establish database corruption, prove what `local` means internally or show that every old Mac has this bug. Keep App Store, Books, iCloud, Messages, device authorisation and subscriptions outside the promise of one media sign-in.

## Can we avoid opening Podcasts?

Investigate these routes in order. Prefer the simplest supported route that completes the entire recovery on the target OS.

| Candidate | Evidence required before using it |
| --- | --- |
| Public macOS Media & Purchases sign-in or account renewal | Find a documented user-facing entry point or public API available on the specific macOS release. Prove it opens Apple's own sign-in and restores Music and TV, including a case where the App Store already works. |
| A documented way to open Apple's authentication window independently | Check whether the installed helper exposes a supported external interface. The presence of a helper bundle, a process name or a successful launch proves nothing about a completed login. |
| Guided native app sign-in | If the first two routes cannot be verified, offer the working Podcasts steps. If Podcasts is missing or already signed in, show the available native Music or TV menu and explain the limits. Never rotate through apps automatically. |

On the inspected Big Sur system, `PodcastsAuthAgent` was a separate Apple-signed helper with private AuthKit and Accounts entitlements. The public macOS 11.3 SDK exposed no documented iTunes Store account type for third-party renewal. Music and TV exposed no sign-in command in their scripting dictionaries. Recheck on each proposed target. Python, PyObjC and a native wrapper cannot confer Apple's private privileges.

[Sign in with Apple](https://developer.apple.com/documentation/xcode/configuring-sign-in-with-apple) signs a user into the developer's app. [MusicKit authorisation](https://developer.apple.com/documentation/musickit/musicauthorization) grants that app access to music data. Neither is evidence that macOS renewed its shared Store session.

**Decision point** — If an independent route cannot be demonstrated, record that result. A guided utility can still help people, but describe it as assisted recovery and keep independent login open. Do not ship a direct call to a private helper, undocumented URL, private framework or internal service as a substitute.

## Proposed recovery flow

1. **Check the environment.** Identify the OS, architecture, available Apple apps and whether a local graphical session is available. Show only the checks relevant to that Mac. With no GUI, offer the manual instructions and stop. Never request administrator access.
2. **Find out what is broken.** Record which apps the user wants to verify. Ask them to check connected media accounts locally, including in the app that would handle sign-in. Offer fixed choices for the intended account, signed out, different account or unsure. If an existing account differs or its identity is uncertain, stop before opening a sign-in window. A signed-out field prefilled with `local` alone does not establish a conflict. If everything is healthy, finish without intervention.
3. **Separate connectivity and account problems.** If the user reports failed web verification, an account lock, service outage or connectivity error, pause recovery. Link to [Apple's connection checks](https://support.apple.com/en-au/108093) and [sign-in help](https://support.apple.com/en-au/118446). Never reset a password or change the network, clock or security settings.
4. **Offer one route.** Name the Apple app or system pane, explain what will open and let the user continue or cancel. Check that the target is the expected Apple-signed system component. Never trust an app name alone or accept a user-supplied handler. If the target cannot be verified, give manual instructions only. Keep all credential entry in Apple's UI.
5. **Return control to the user.** Let them finish verification at their own pace. Accept a simple completed, cancelled or still looping response. Bound subprocess time and any automatic observation. On interruption stop observing, leave the Apple window alone and offer a later verification step. Never resubmit credentials.
6. **Verify each app.** Ask the user to check the intended account locally in each requested app, without typing its name into the tool. Record separate results for Music, TV and Podcasts, including which were skipped. Explain that signing in, downloading media and Sync Library completing are separate checks.

### How to report results

Count only requested apps. An unrequested app used for sign-in cannot turn a failed result into partial success. Label confirmations as user-reported, and keep optional log observations separate.

| Result | Minimum evidence | Next action |
| --- | --- | --- |
| Already signed in | The user confirms each requested app was healthy before the attempt. | Exit without intervention. |
| Recovered | At least one affected app changed to signed in and the user confirms all requested apps now retain the intended account. | Stop. Show which apps were checked. |
| Signed in now | All requested apps work but the prior state is unknown, as in a standalone `verify` run. | Report current access without attributing a fix. |
| Partial | At least one works and another still fails or is unverified. | Identify the remaining app and offer a manual check. |
| Unverified | Only a launched window, a password success, a log event or unavailable evidence. | Explain what is missing. Do not claim success. |
| Still failing, cancelled or unsupported | The same prompt returns, the user stops or no suitable route exists. | Give the reason and a safe next step. No automatic second attempt. |

For example, a useful result is “Music and Podcasts are signed in. TV still asks for a password. No further sign-in was attempted.” Do not interpret missing log lines as a failed login or an active iTunes flag as proof that all apps work.

## Script design and privacy

Propose one portable entry point at `python/apple_media_sign_in.py`, focused tests in `tests/apple_media_sign_in/` and a guide in `docs/python/apple-media-sign-in.md`. These paths and commands are proposals. No tool is installed or available yet.

| Proposed invocation | Behaviour |
| --- | --- |
| No arguments or `--help` | Explain the symptom, privacy boundaries and available actions. No side effects. |
| `status` | Read-only environment checks and a guided check of the account menus. It must work without access to system logs. |
| `login` | Offer one verified Apple-owned route, then perform the guided checks. |
| `verify` | Check the result after a manual login without starting another one. |
| `diagnose` | Optional, explicitly requested summary of recent relevant events. Explain what will be inspected before reading anything. |

- Prefer the Python standard library and built-in macOS tools. Resolve fixed system executables, pass argument lists without a shell and cap output and runtime. Keep platform calls separate from the decision logic so tests can substitute simulated results.
- Keep the default flow usable without PyObjC, Homebrew, Accessibility, Full Disk Access or screen recording. If no suitable Python is installed, the manual guide must still work. Establish the minimum Python version on the actual test systems before documenting support.
- Never request or store an email address, password, verification code, cookie, account identifier or token. Do not inspect Keychain, open the Accounts database, automate credential fields, capture screenshots or read the clipboard. No telemetry, remote login proxy, background agent or persistent account state.
- Keep optional diagnostics separate. Restrict them to a short, disclosed time window and relevant processes in the current user's session. Skip collection if that scope cannot be enforced. Convert recognised events in memory to fixed categories and counts. Drop unknown fields and raw lines, including on errors. A missing tool, redaction, denied access or a changed log format must fall back to manual verification. Never ask for broader permissions to improve the report.
- Print only a previewable summary of coarse OS and app versions, steps tried and per-app outcomes. No raw output, home paths, device names, account details or automatic uploads. The user decides what to share.
- Never sign out a working account, switch accounts, deauthorise a computer, force-quit apps, restart daemons, clear caches, change preferences or touch libraries. If interrupted, discard transient observations. Only Apple's own sign-in can change the session. Do not attempt to roll it back by signing out.

## Implementation order

| Phase | Work | Ready to advance when |
| --- | --- | --- |
| 1. Prove the route | Recheck Apple's public interfaces and app behaviour on Big Sur. Document available, unsupported and unknown paths. | A route has credible evidence or the independent route is explicitly unresolved and the guided scope is agreed. |
| 2. Build the read-only core | Implement environment checks, app selection, result rules and privacy-safe messages with synthetic fixtures. | A healthy Mac gets no intervention. Missing evidence cannot produce a false success. |
| 3. Add the native handoff | Connect the selected route to one user-confirmed launch and the same verification logic. | Cancellation, timeout and failure leave control with the user. Re-running verification cannot reopen a prompt. |
| 4. Assess optional diagnostics | Add only signals that help distinguish a real failure from an incomplete check. | The basic flow still works with logging unavailable. Sensitive test values never reach output. Drop diagnostics from the first release if they cannot meet this bar. |
| 5. Prepare for other users | Test the standalone download and write the manual fallback, troubleshooting guide, support matrix and safe issue template. | The validation below supports every published claim. Record gaps and defer publishing until requested. |

## Validation and release

Use small table-driven tests with a fake clock, fixture events and an injected app launcher. Run the repository's focused Python checks first. Use synthetic data throughout automated tests and prevent real launches, network access and account changes.

| Scenario | Required proof |
| --- | --- |
| The original loop | Replay password success, missing iTunes activity, `local`, duplicate warnings and a later successful sign-in. Only the final app checks permit a recovered result. |
| Healthy, partially signed in or different media account | No unnecessary prompts. An unexpected or uncertain connected account stops the launch. A working App Store cannot hide a failing Music app. |
| Standalone verification and app selection | With no prior result, report current access only. If only TV was requested and still fails, a successful Podcasts sign-in cannot count towards TV's result. |
| Cancel, Ctrl+C, timeout, delayed verification or repeated prompt | At most one requested launch, no retries or cleanup of user data, clear next action. |
| Missing or lookalike app, unsupported OS, no desktop, localised menus or blocked logs | Never launch an unverified target. Give a useful manual fallback or an explicit limitation. No dependence on English log text or menu coordinates for success. |
| Privacy and sharing | Seed fake addresses, identifiers, paths, tokens and multiline errors. Check stdout, stderr, reports and failure paths for leaks. Reject unexpected subprocesses and filesystem writes. |
| Second run | Already healthy apps stay signed in. Verification alone never launches a login. |

For an **opt-in live trial**, start with a read-only pass on an Intel Big Sur Mac. Use a naturally affected session or a consenting tester for recovery. Never break a working account to reproduce the bug. The tester handles Apple's prompts privately and confirms the intended accounts, existing playlists, downloads and unchanged Sync Library setting before and after. Record only sanitised outcomes and distinguish manual results from script-assisted ones.

Before calling the tool shareable, run it from a clean directory outside this checkout. Document the tested macOS, CPU and Python combinations, the exact route used and known limitations. Test each additional version or architecture before claiming support. Include manual recovery steps, sample redacted output, removal instructions and guidance on when to contact Apple. A successful assisted trial cannot establish that a Podcasts-independent route works.

## When work starts

Keep this proposal pending until implementation is explicitly requested. At that point, follow the repository's project instructions, expand the agreed scope into `.plans/agents/apple-media-sign-in/` and link the active plan, checklist and handoff from here and the [TODO entry](../../../TODO.md#apple-media-sign-in-recovery). Start with the independent sign-in feasibility check. Saving this proposal does not authorise live account tests, software installation or publication.
