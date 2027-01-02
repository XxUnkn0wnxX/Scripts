<a id="fetch-ios-pkgszsh"></a>

# 📦 fetch-ios-pkgs.zsh

[← Back to the toolkit](../../README.md) · [Script](../../shell/fetch-ios-pkgs.zsh) · [Offline tests](../../tests/fetch_ios_pkgs/)

Find the newest complete Apple device-support package set the script can verify for this Mac. The script downloads directly from Apple over HTTPS and installs locally. Package discovery needs internet access. You can also restart device support offline with `--restart`. Neither action requires a connected iPhone, a seed file or a running Software Update service.

**Credit** — This script builds on [bogdanw’s original MacRumors post](https://forums.macrumors.com/threads/itunes-software-updates.2416893/page-3?post=33894235#post-33894235), which showed how to use Apple’s seed catalog to find the MobileDevice and CoreTypes downloads.

> [!WARNING]
> The default command and `--restart` can interrupt device connections. Wait for any iPhone update, restore, sync or pairing to finish before running either.

## 🚀 Usage

Start with a preview from the repository root.

```zsh
/bin/zsh shell/fetch-ios-pkgs.zsh --dry-run
```

Check the detected macOS version, hardware architecture, Apple product ID, URLs and proposed action for each component. If you only need to restart device support, skip the preview and run `/bin/zsh shell/fetch-ios-pkgs.zsh --restart`.

| Arguments | Result |
| --- | --- |
| *(none)* | Check versions, verify and save the packages, install them in order, then attempt service recovery. |
| `--dry-run` | Fetch catalog and package metadata and check installed versions. No package payloads or service actions. |
| `--download-only` | Verify and save the complete set in `~/Downloads`, regardless of installed versions. No installation or service actions. |
| `--restart` | Restart only `usbmuxd` offline. Skip catalogs, receipts, downloads and installation. Return a nonzero exit status if recovery cannot be confirmed. |
| `--help` or `-h` | Show usage offline. |
| `--debug` | Add discovery and service recovery diagnostics to the console. The selected mode still applies, including normal installation when no other mode is given. |
| `--debug FILE` | Also write diagnostics to a `.log` or `.txt` file. **Overwrites the previous log** each time. |

Choose at most one of `--dry-run`, `--download-only` and `--restart`. You can add `--debug` once to any mode. Installation and service recovery share a lock and can request administrator access. Password entry in Terminal is invisible.

**Equal versions reinstall and older versions upgrade.** If an installed component is newer or its version cannot be compared safely, the script blocks the entire installation. A blocked preview returns a failure status and explains why.

**`--debug` alone still installs and attempts service recovery.** Use `--dry-run --debug` for a safe preview. Use `--restart --debug` to see service recovery diagnostics without fetching catalogs or packages.

<details>
<summary>🔍 Trace discovery and understand maintenance notices</summary>

| Command | What happens |
| --- | --- |
| `/bin/zsh shell/fetch-ios-pkgs.zsh --dry-run --debug` | Preview with console diagnostics. |
| `/bin/zsh shell/fetch-ios-pkgs.zsh --debug discovery.log --dry-run` | Preview and save diagnostics to `discovery.log`. |
| `/bin/zsh shell/fetch-ios-pkgs.zsh --download-only --debug "device support.txt"` | Download and verify packages, then leave them uninstalled. Save diagnostics to the quoted filename. |
| `/bin/zsh shell/fetch-ios-pkgs.zsh --restart --debug recovery.log` | Restart only `usbmuxd` and save service recovery diagnostics. |
| `/bin/zsh shell/fetch-ios-pkgs.zsh --debug install.log` | **Run the normal installation** and save diagnostics. |

Diagnostics go to standard error. Discovery traces show the target OS and hardware, seed locations and field names, public release families, catalog requests, candidate order, distribution and package metadata requests, and selection or rejection reasons. Restart traces show service observations and recovery decisions. The log omits URL queries and fragments from request traces, raw manifests, passwords and installer output. Review paths and product details before sharing.

During installation, Terminal shows the installer's verbose output (`-verboseR`) whether or not you use `--debug`.

Relative filenames use the current directory. Each run starts a fresh private log after argument validation. Reusing a writable regular file replaces its contents without prompting or appending. Choose another name to keep the previous run. Directories, symbolic links and special files are refused before any network or service activity. If writing fails later, the script warns and continues with console diagnostics.

**Maintenance notices appear even without `--debug`.** An unfamiliar seed field, changed catalog structure or unsupported installer rule may mean the script needs an update. For example, a new field called `FutureSeed` could produce this notice.

```text
Maintenance: Unfamiliar seed fields ignored: FutureSeed. The script may need an update.
```

Discovery continues with recognised sources and rules. The script never follows an unfamiliar field just because it contains a URL. A missing optional seed, a failed request or an ordinary OS or CPU mismatch does not by itself indicate a format change. There is no background monitoring or stored history of past catalogs.

</details>

## 🧭 Mac compatibility

The script checks for macOS on Intel (`x86_64`) or Apple Silicon (`arm64`) before making requests. It uses the Mac’s built-in Zsh, `curl`, `osascript` with JavaScript for Automation and Foundation, `xar` and `pkgutil`. JavaScript for Automation requires OS X 10.10 or later. Apple’s package requirements can be stricter. ARM capability and Rosetta translation checks take precedence over an Intel result from `uname`.

Use a native Terminal on Apple Silicon. The script does not require or install Rosetta. The translation check keeps an Intel shell from misidentifying the Mac. It does not change how macOS launches mobile services.

**Oldest shell tested** — Zsh [5.0.5](https://github.com/apple-oss-distributions/zsh/blob/zsh-61/zsh/Config/version.mk), the version Apple shipped with OS X Yosemite. The full offline suite ran on a temporary build of that shell on Big Sur. The Mac still needs working system tools, HTTPS access and a compatible Apple package set. A new shell alone cannot provide those.

These Apple catalog and package checks ran on an Intel Mac with Big Sur 11.7.11 on 2 January 2027.

| Host evaluated | What was verified |
| --- | --- |
| Actual Intel Big Sur 11.7.11 | Previews with and without native seed discovery selected `142-44118` and reported **reinstall** for CoreTypes and MobileDevice. An isolated download verified both packages. |
| Simulated Intel Yosemite 10.10.5 and El Capitan 10.11.4 | No complete set qualified on 10.10.5. At the declared minimum of 10.11.4, the selector chose `012-08532`. |
| Simulated Intel Sierra 10.12.6 | Product `012-08532` declared 10.11.4 through 10.12.6. The script downloaded and verified CoreTypes and MobileDeviceSU2 in isolation. |
| Simulated Intel High Sierra 10.13.6 | The selector chose `142-44118`, whose declared minimum is 10.13. |
| Simulated Apple Silicon macOS 14.7 | The selector chose `142-44118` with AppleKIS. All three real packages passed separate verification on Big Sur. |

On Intel macOS 15.8.3 and Apple Silicon macOS 15.8.3 and 26.7.3, the [offline CI run](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53262876029) passed all 199 tests per Mac. The [live metadata run](https://github.com/XxUnkn0wnxX/Scripts/actions/runs/53262888884) repeated those tests. Each Mac found a native seed, checked seven public catalogs and selected `142-44118` with AppleKIS. The three components were eligible for upgrade on those runners.

Legacy OS and Rosetta cases remain simulated. No run installed Apple packages, restarted mobile services or tested a connected device. The script cannot establish support for a specific iPhone or iOS release, install iOS itself, or guarantee that Apple still serves a usable set for every older Mac.

<details>
<summary>🔎 Where the script looks and how it selects a package set</summary>

**The seed file is optional.** Intel and Apple Silicon Macs use the same discovery process. A working native catalog never stops the public search.

1. **Native catalog** — If available, the script reads the first valid `DeveloperSeed` URL from `SeedCatalogs.plist` in Apple’s `Seeding.framework`. It checks `Resources`, `Versions/Current/Resources` and other installed version directories. It never enrolls the Mac in a beta or changes update settings.
2. **Public catalogs** — Each package search asks [Apple’s Software Lookup Service](https://developer.apple.com/documentation/devicemanagement/deploying-software-updates-using-declarative-management) for [public macOS versions](https://gdmf.apple.com/v2/pmv). The script takes only version numbers from `PublicAssetSets.macOS` and constructs production catalog URLs on `swscan.apple.com`. It checks up to 12 distinct families, newest first. There is no fixed list of current releases.
3. **This Mac’s catalogs** — Even if the lookup fails or omits an older Mac, the script includes its own release family and any older compatibility alias reported by `sw_vers`. For example, Big Sur can also report `10.16`. That alias helps find catalogs. Only the true OS version and hardware determine eligibility.

The script rejects conflicting records and tries the combined results by newest `PostDate`, breaking ties by ascending product ID. It checks Apple’s distribution for OS bounds, allowed architectures, active components and matching package identities. It reads recognised rules without executing downloaded JavaScript. All modes skip incompatible or unverifiable candidates. An older Mac can therefore reach the last compatible set still listed in the catalogs it could read.

CoreTypes and MobileDevice must come from one product. Known filenames include `MobileDeviceOnDemand.pkg`, `MobileDeviceOnDemandPackage.pkg` and `MobileDeviceSU2.pkg`. A renamed MobileDevice package needs a matching distribution and package identity. The selected product controls AppleKIS eligibility. For example, `142-44118` activates it at macOS 13. An inactive AppleKIS is left out.

**Maintenance** — New numeric macOS releases follow the same lookup automatically. Recheck discovery if Apple moves the seed file, changes its keys, or changes the public feed or catalog naming scheme. New distribution rules and package formats also need review before the script can trust them.

</details>

<details>
<summary>🧾 Receipts, package verification and install order</summary>

A receipt is the Mac’s record of an installed package. The script reads matching receipt families across builds and checks the installed versions of relevant Apple bundles, including relocated copies under `/Library/Apple`. It never edits or forgets receipts. A missing receipt alone does not block a fresh installation, but a newer framework still can. Apple’s offer visibility check does not suppress an equal-version reinstall.

A preview cannot authenticate package bytes. Both download modes require approved Apple HTTPS sources, the expected file size, the catalog’s XAR table-of-contents digest and the Apple Software Update signing chain. The script extracts the flat archive into private temporary storage and compares its embedded package identity, version and declared bundles with the selected metadata. Verification runs no package scripts.

**Where the files go** — Each run creates a private working folder under `/private/tmp` and cleans it up on exit. The script checks that the parent is a root-owned directory with the sticky bit set and refuses a symbolic link. A custom `TMPDIR` cannot redirect package staging.

Both download modes save verified copies in **`~/Downloads`**. The script compares every staged copy byte for byte with its verified original before replacing any file. A transfer, verification or copy failure leaves existing downloads in place. A dry run saves no packages.

The files keep their individual names, so the final replacements happen one at a time. If a replacement fails or the script catches Ctrl-C, a hangup or a termination request during that step, it attempts to restore the previous set. Wait for **Files saved in** before opening the packages.

On exit, the script removes the lock folders it created, including any Finder files, sidecars and nested metadata. It verifies each folder from inside before clearing its contents. If another run takes over the same name, cleanup cannot follow that name into the new folder. If rollback fails, the script keeps the Downloads lock and backups for recovery and still releases its separate install and restart lock.

After the full set passes, normal mode repeats the installed-version check under a lock shared by copies of this script. The installer reads the original verified files from the private folder in this order.

1. CoreTypes
2. MobileDevice
3. AppleKIS when active

If an installer fails, later installs and service recovery stop. Earlier successful installs cannot be rolled back automatically.

</details>

<details>
<summary>🛠️ Troubleshooting and service recovery</summary>

- **Missing seed file** — Public discovery continues automatically. No enrollment or replacement file is needed.
- **Incomplete catalog coverage** — If Apple’s release lookup fails, the script still checks the Mac’s own catalog families and any usable seed. A failed catalog request can hide a newer set. Retry later if the result looks old. Older Macs also need working HTTPS and trusted certificates.
- **No compatible product** — Check the source and rejection warnings. A retired catalog, unrecognised Apple rule, missing package metadata or unsupported Mac can prevent selection. The script will not assemble a set from different products.
- **Verification failed** — Check network access, free space and macOS certificate trust. Allow space for the downloads, temporary extraction and final copies. No installation starts after a failed check.
- **Lock already exists or cleanup warned** — Check for another run before retrying. Even a folder containing only metadata can mark an active run. Once you confirm the script has stopped, check `~/Downloads/.fetch-ios-pkgs.lock` and `/private/tmp/.fetch-ios-pkgs.install.lock`. Remove a stale lock only if it is yours and contains no recovery files. If the lock changed, locate the original folder before attempting recovery.
- **Interrupted save** — A power loss or forced kill can stop cleanup. If recovery fails or another program replaces a file, leave the packages unopened. Once you confirm the script has stopped, preserve the hidden Downloads lock folder, including any `save.*/previous/` backups, by moving it aside. Resolve any stale install lock, then run `--download-only` again for a complete verified set.
- **Restart not confirmed** — `--restart` reports failure and returns a nonzero status unless it observes a replacement `usbmuxd` process. After a normal install, the same recovery failure is a warning and the successful installation result remains successful. Finder and iTunes may still need to rediscover the device. Unlock and reconnect the cable once it is safe to do so.

Both restart paths target only `com.apple.usbmuxd`. The script checks the local `launchctl` commands and reads the system job table with administrator privileges. It stops if it cannot verify the job state or macOS denies a request.

| Observed state | Recovery |
| --- | --- |
| Running | Request `SIGTERM` through `launchctl kill` and wait up to 10 seconds for launchd to report a different PID. |
| Registered but idle | Request `launchctl kickstart` without forcing termination and check for a running PID. |
| Unregistered | On macOS 10.x only, try loading the Apple service plist after checking the path, ownership, permissions and label. Confirm the result with launchd. |

On macOS 10.x, `stop` and `start` are fallbacks when the corresponding newer commands are unavailable. Recovery never requests `kickstart -k`, `SIGKILL` or `unload`. It leaves Finder, iTunes and other device services alone.

</details>

<details>
<summary>🧪 Run the offline tests</summary>

On macOS, use a Python 3 environment with pytest installed. From the repository root, run the [focused suite](../../tests/fetch_ios_pkgs/).

```zsh
python3 -m pytest -q tests/fetch_ios_pkgs
```

The tests use `/bin/zsh` by default. To try another installed Zsh, set `FETCH_IOS_PKGS_ZSH` to its absolute path for that command.

```zsh
FETCH_IOS_PKGS_ZSH=/usr/local/bin/zsh python3 -m pytest -q tests/fetch_ios_pkgs
```

Fixtures exercise the real macOS metadata parser with generated release lists, catalogs, distributions, receipts and bundle plists. They cover older and future releases, missing or stale seeds, failed lookups and incompatible offers on Intel and Apple Silicon. Diagnostic tests cover maintenance notices, console and file traces across modes, private log creation and replacement, unsafe paths and failed writes.

Save tests interrupt a three-package update, truncate a staged copy, fail a rename and replace a file during rollback. They check that prior files survive and recovery preserves unrelated changes. Lock tests add nested metadata, retry immediately, simulate cleanup failures and check that replacement folders, symlink targets and recovery backups survive.

Other checks simulate Rosetta detection, transfer failures, package trust failures, installer results and `launchctl` service observations and actions. The suite makes no live Apple requests or service restarts. Changing the shell still uses the host’s Foundation and system tools. Python and pytest are needed only for tests.

</details>

<details>
<summary>🍎 GitHub Actions on Intel and Apple Silicon</summary>

The [Fetch iOS packages workflow](../../.github/workflows/fetch-ios-pkgs.yml) runs the offline suite on pushes to `develop` that change the script, Python files under `tests/fetch_ios_pkgs/` or the workflow itself. Documentation-only changes, unrelated scripts, other branches, tags and pull request events do not trigger it. A newer qualifying push replaces an unfinished automatic run. Manual runs stay independent.

Live Apple checks require a manual dispatch. Choose `develop` in **Run workflow** or run the command below from the repository root. The workflow skips jobs on every other ref, including `master`.

```sh
gh workflow run fetch-ios-pkgs.yml --ref develop -f apple_check=offline
```

Replace `offline` with the desired check to opt in to Apple requests.

| Apple check | What runs on each Mac |
| --- | --- |
| `offline` | Check native execution, hardware detection and Zsh syntax, then run all [iOS package tests](../../tests/fetch_ios_pkgs/). Missing or skipped coverage fails the job. |
| `metadata` | Run the offline checks and then `--dry-run` against Apple’s catalogs and the runner’s installed versions. |
| `download-only` | Run the offline checks and then verify real packages with `--download-only` in temporary storage. |

The three jobs use macOS 15 on Intel and macOS 15 and 26 on Apple Silicon. Each can run for up to 30 minutes once assigned a runner. One failure leaves the other jobs running. No mode installs Apple packages, uploads downloads or restarts mobile services.

</details>

[January 2027 plan](../../.plans/agents/fetch-ios-pkgs/PLAN.md) · [Checklist](../../.plans/agents/fetch-ios-pkgs/PLAN_checklist.md) · [Original 2026 implementation](../../.plans/project-plans/completed/ios-27-package-script-plan.md)
