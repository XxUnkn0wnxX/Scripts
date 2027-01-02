<a id="fetch-ios-pkgszsh"></a>

# 📦 fetch-ios-pkgs.zsh

[← Back to the toolkit](../../README.md) · [Script](../../shell/fetch-ios-pkgs.zsh) · [Offline tests](../../tests/fetch_ios_pkgs/)

Find the newest complete Apple device-support package set the script can verify for this Mac. Use it to repair an existing installation or upgrade older components. It works without a connected iPhone and leaves the Mac’s software update settings alone.

> [!WARNING]
> The default command installs system packages and attempts to restart `usbmuxd`. Wait for any active iPhone update, restore, sync or pairing to finish before running it.

## 🚀 Usage

Start with a preview from the repository root.

```zsh
/bin/zsh shell/fetch-ios-pkgs.zsh --dry-run
```

Check the detected macOS version, hardware architecture, Apple product ID, URLs and proposed action for each component. Then choose one mode.

| Command | Result |
| --- | --- |
| `/bin/zsh shell/fetch-ios-pkgs.zsh --dry-run` | Fetch catalog and package metadata and check installed versions. No package payloads or service actions. |
| `/bin/zsh shell/fetch-ios-pkgs.zsh --download-only` | Verify and save the complete set in `~/Downloads`, regardless of installed versions. No installation or service actions. |
| `/bin/zsh shell/fetch-ios-pkgs.zsh` | Check versions, verify and save the packages, install them in order, then attempt service recovery. |
| `/bin/zsh shell/fetch-ios-pkgs.zsh --help` | Show usage offline. `-h` also works. |

Only the default mode can request administrator access. Password entry in Terminal is invisible. **Equal versions reinstall and older versions upgrade.** If an installed component is newer or its version cannot be compared safely, the script blocks the entire installation. A blocked preview returns a failure status and explains why.

## 🧭 Mac compatibility

The script uses macOS tools including Zsh, `curl`, `osascript` with JavaScript for Automation and Foundation, `xar` and `pkgutil`. JavaScript for Automation requires OS X 10.10 or later. Apple’s package requirements can be stricter. ARM capability and Rosetta translation checks take precedence over an Intel result from `uname`.

Use a native Terminal on Apple Silicon. The script does not require or install Rosetta. The translation check keeps an Intel shell from misidentifying the Mac. It does not change how macOS launches mobile services.

These results use Apple metadata checked on 2 January 2027. All commands ran on an Intel Mac with Big Sur 11.7.11.

| Host evaluated | What was verified |
| --- | --- |
| Actual Intel Big Sur 11.7.11 | The preview selected `142-44118` and reported **reinstall** for CoreTypes and MobileDevice. An isolated download verified both packages. |
| Simulated Intel Sierra 10.12.6 | Product `012-08532` declared 10.11.4 through 10.12.6. The script downloaded and verified CoreTypes and MobileDeviceSU2 in isolation. |
| Simulated Intel High Sierra 10.13.6 | The selector chose `142-44118`, whose declared minimum is 10.13. |
| Simulated Apple Silicon macOS 14.7 | The selector chose `142-44118` with AppleKIS. All three real packages passed separate verification on Big Sur. |

The checks did not install software, restart live services or test a connected device. Older Intel systems, Apple Silicon and Rosetta still need testing on matching hardware. The script cannot establish support for a specific iPhone or iOS release, install iOS itself, or guarantee that Apple still serves a usable set for every older Mac.

<details>
<summary>🔎 How the script selects a package set</summary>

The script reads the DeveloperSeed URL from the Mac’s `SeedCatalogs.plist` and also checks Apple’s merged production catalog. It does not enroll the Mac in a beta. The production URL currently points to Apple’s macOS 27 merged index. The host URL is discovered at runtime. Apple may eventually change the index or the metadata format.

A usable catalog can supply candidates if the other fails. The script rejects conflicting records and tries products by newest `PostDate`, breaking ties by ascending product ID. It checks Apple’s distribution for OS bounds, allowed architectures, active components and matching package identities. It reads recognised rules without executing downloaded JavaScript. An incompatible or unverifiable candidate is skipped, so an older Mac can reach the last compatible set still listed.

CoreTypes and MobileDevice must come from one product. Known filenames include `MobileDeviceOnDemand.pkg`, `MobileDeviceOnDemandPackage.pkg` and `MobileDeviceSU2.pkg`. A renamed MobileDevice package needs a matching distribution and package identity. The selected product controls AppleKIS eligibility. For example, `142-44118` activates it at macOS 13. An inactive AppleKIS is left out.

</details>

<details>
<summary>🧾 Receipts, package verification and install order</summary>

A receipt is the Mac’s record of an installed package. The script reads matching receipt families across builds and checks the installed versions of relevant Apple bundles, including relocated copies under `/Library/Apple`. It never edits or forgets receipts. A missing receipt alone does not block a fresh installation, but a newer framework still can. Apple’s offer visibility check does not suppress an equal-version reinstall.

A preview cannot authenticate package bytes. Both download modes require approved Apple HTTPS sources, the expected file size, the catalog’s XAR table-of-contents digest and the Apple Software Update signing chain. The script extracts the flat archive into private temporary storage and compares its embedded package identity, version and declared bundles with the selected metadata. Verification runs no package scripts.

A transfer or verification failure leaves existing downloads in place. After the full set passes, normal mode repeats the installed-version check under a lock shared by copies of this script. It saves copies in `~/Downloads` and installs from the private files in this order.

1. CoreTypes
2. MobileDevice
3. AppleKIS when active

If an installer fails, later installs and service recovery stop. Earlier successful installs cannot be rolled back automatically.

</details>

<details>
<summary>🛠️ Troubleshooting and service recovery</summary>

- **No compatible product** — Check the source and rejection warnings. A retired catalog, unrecognised Apple rule, missing package metadata or unsupported Mac can prevent selection. The script will not assemble a set from different products.
- **Verification failed** — Check network access, free space and macOS certificate trust. Allow space for the downloads, temporary extraction and final copies. No installation starts after a failed check.
- **Lock already exists** — Check for another run before retrying. An interrupted run can leave `~/Downloads/.fetch-ios-pkgs.lock` or `/private/tmp/.fetch-ios-pkgs.install.lock`. Leave a lock alone while another run may still be active.
- **Device still missing** — After successful installation the script attempts to restart only `usbmuxd` and checks for replacement process IDs. A recovery warning leaves the successful installer result intact. Finder and iTunes may still need to rediscover the device. Unlock it and reconnect the cable once it is safe to do so.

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

Fixtures exercise the real macOS metadata parser with generated catalogs, distributions, receipts and bundle plists. They simulate Intel, ARM and Rosetta detection, transfer failures, package trust failures, installer results and daemon recovery. The suite makes no live Apple requests or service changes. Changing the shell still uses the host’s Foundation and system tools. Python and pytest are needed only for tests.

</details>

<details>
<summary>🍎 GitHub Actions on Intel and Apple Silicon</summary>

The [Fetch iOS packages workflow](../../.github/workflows/fetch-ios-pkgs.yml) runs the offline suite on pushes to `develop` that change the script, Python files under `tests/fetch_ios_pkgs/` or the workflow itself. Documentation-only changes, unrelated scripts, other branches, tags and pull request events do not trigger it. A newer qualifying push replaces an unfinished automatic run. Manual runs stay independent.

Live Apple checks require a manual dispatch. GitHub [documents a default-branch requirement](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#workflow_dispatch) for the **Run workflow** button. While this workflow exists only on `develop`, the button may be unavailable and an unregistered workflow can return HTTP 404.

For a manual run, choose `develop` and an Apple check. Once GitHub registers the workflow, you can request the default offline run from the repository root with the GitHub CLI.

```sh
gh workflow run fetch-ios-pkgs.yml --ref develop -f apple_check=offline
```

| Apple check | What runs on each Mac |
| --- | --- |
| `offline` | Check native execution, hardware detection and Zsh syntax, then run all [iOS package tests](../../tests/fetch_ios_pkgs/). Missing or skipped coverage fails the job. |
| `metadata` | Run the offline checks and then `--dry-run` against Apple’s catalogs and the runner’s installed versions. |
| `download-only` | Run the offline checks and then verify real packages with `--download-only` in temporary storage. |

The three jobs use macOS 15 on Intel and macOS 15 and 26 on Apple Silicon. Each can run for up to 30 minutes once assigned a runner. One failure leaves the other jobs running. No mode installs Apple packages, uploads downloads or restarts mobile services.

</details>

[January 2027 plan](../../.plans/agents/fetch-ios-pkgs/PLAN.md) · [Checklist](../../.plans/agents/fetch-ios-pkgs/PLAN_checklist.md) · [Original 2026 implementation](../../.plans/project-plans/completed/ios-27-package-script-plan.md)
