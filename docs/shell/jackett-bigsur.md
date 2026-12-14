# 🛠️ jackett_bigsur.zsh

[← Back to the toolkit](../../README.md)

[`jackett_bigsur.zsh`](../../shell/jackett_bigsur.zsh) keeps Jackett current on older macOS using the **official Mono release**, rather than copying new tracker definitions into an outdated .NET installation. It targets Intel macOS Big Sur 11.x with Mono 6.12 installed.

Jackett's modern macOS binaries use a newer .NET runtime. The upstream Mono build is maintained alongside them, includes the current server, updater, indexers and web interface, and runs with the separately installed Mono runtime. No Jackett source build, binary patch or compatibility cache is needed. The updater removes only the dashboard notice suggesting a switch from Mono to standalone Jackett. Security warnings and all other notices remain intact.

## Basic Usage

Run these commands from the repository root:

```zsh
zsh shell/jackett_bigsur.zsh
zsh shell/jackett_bigsur.zsh --help
```

An optional alias can point to your checkout:

```zsh
alias jackettupdate='zsh "$HOME/Apps/Scripts/shell/jackett_bigsur.zsh"'
jackettupdate
```

Each run downloads the latest stable `Jackett.Binaries.Mono.tar.gz` from [official Jackett GitHub releases](https://github.com/Jackett/Jackett/releases). The updater requires the GitHub-provided SHA-256 digest and advertised archive size, verifies the archive and its managed assembly versions, and stages the complete release beside the installation.

The notice removal message refers to the **staged copy** of `Content/index.html`. It can appear even when the installed bundle already matches and Jackett stays running. If the notice is absent, the updater skips the patch. If the notice's HTML has changed unexpectedly, the updater warns and leaves the page intact.

The updater compares the prepared release with the installed bundle, ignoring Finder's `.DS_Store` files and permission-only differences. It skips an identical bundle, refreshes a modified bundle of the same version and refuses a downgrade. The downloaded archive is temporary.

If `HOMEBREW_GITHUB_API_TOKEN` is exported, the release metadata request uses it first to avoid the lower anonymous API rate limit. If the authenticated request fails, the script retries without a key. If no key is present, metadata is requested anonymously. The token is not printed, included in command-line arguments, or sent to the archive download URL. No GitHub CLI login is required.

## Installation and Settings

First install a compatible [Mono runtime and development tools](https://www.mono-project.com/download/stable/) and extract the official Mono release into `~/Apps/Jackett-Mono/`. The updater expects an existing complete bundle and an existing Jackett configuration. It is not an installer or a configuration migration tool.

The editable globals at the top of the script use the defaults below; no environment setup is required. Exported environment variables are optional overrides:

| Variable | Default | Behavior |
| --- | --- | --- |
| `JACKETT_INSTALL_DIR` | `$HOME/Apps/Jackett-Mono` | Existing Mono bundle, separate from the configuration. The final folder name must not be `Jackett`. |
| `JACKETT_XDG_CONFIG_HOME` | `$HOME/Library/Application Support` | Parent of the existing `Jackett/` configuration directory. Must match the service's `XDG_CONFIG_HOME`. |
| `JACKETT_MANAGE_LAUNCH_AGENT` | `true` | Inspect and preserve the state of the matching running agent. Set exactly `false` for a separate stopped installation. |
| `JACKETT_LAUNCH_AGENT_DIR` | `$HOME/Library/LaunchAgents` | Absolute directory containing the LaunchAgent plist; paths with spaces are supported. |
| `JACKETT_LAUNCH_AGENT` | `Jackett` | Simple plist filename under the selected directory; `.plist` suffix optional. |
| `JACKETT_BACKUP_ARCHIVE` | `<installation>.backup.tar.gz` | Single private rotating archive, outside the bundle and configuration. The parent must already exist. |

For an isolated, existing stopped copy, choose its own configuration parent and installation:

```zsh
JACKETT_INSTALL_DIR="$HOME/Apps/Jackett-Mono-Test" \
JACKETT_XDG_CONFIG_HOME="$HOME/.config" \
JACKETT_MANAGE_LAUNCH_AGENT=false \
zsh shell/jackett_bigsur.zsh
```

### Configuration and LaunchAgent

By default Mono resolves application data under `~/.config/Jackett/`. To continue using an existing native macOS Jackett configuration without relocating it, set `XDG_CONFIG_HOME` to the **parent** directory, `$HOME/Library/Application Support`. This retains the same `Jackett/ServerConfig.json` (including the port and API key), saved indexers and `DataProtection` key files. Back up the original configuration before the first Mono launch. Do not run two Jackett instances against the same data directory.

See the [example Jackett LaunchAgent](../../examples/launch-agents/Jackett.plist), derived from the migrated LaunchAgent configuration. Replace `/Users/Admin` with your actual home directory, check the Mono and installation paths and adjust the locale if needed before copying it into the selected LaunchAgent directory. The example's `RunAtLoad` and `KeepAlive` settings mean loading it starts Jackett; do not load it until you are ready.

Configure the LaunchAgent with the following values (use expanded, absolute paths, not literal `$HOME` expressions in the plist):

| Plist key | Value |
| --- | --- |
| `ProgramArguments[0]` | Absolute path to the installed `mono` executable (`command -v mono`) |
| `ProgramArguments[1]` | `$HOME/Apps/Jackett-Mono/JackettConsole.exe` |
| Remaining arguments | `--NoRestart`, `--NoUpdates` |
| `WorkingDirectory` | `$HOME/Apps/Jackett-Mono` |
| `EnvironmentVariables.XDG_CONFIG_HOME` | `$HOME/Library/Application Support` |

The port is read from the preserved configuration. Disable Jackett's built-in automatic updater when using this external updater, to avoid concurrent replacement or unexpected restarts. Preserve existing launchd settings (for example `KeepAlive`, `RunAtLoad`, and logging).

<details>
<summary>Manual launch and separate test instance</summary>

To start the configured agent after ensuring it is not loaded:

```zsh
launchctl bootstrap "gui/$(id -u)" "$HOME/Library/LaunchAgents/Jackett.plist"
```

For a separate test using an unused local port and the default Mono config directory, use a separate extracted copy with no existing production `~/.config/Jackett` configuration:

```zsh
cd "$HOME/Apps/Jackett-Mono-Test" && \
  XDG_CONFIG_HOME="$HOME/.config" mono ./JackettConsole.exe --Port 9118 --ListenPrivate --NoUpdates
```

Automatic configuration migration can move old configuration files, so use a separate working directory and data directory for tests. Do not run a manual instance from the same installation while updating it.

</details>

### LaunchAgent handling

A matching running agent is unloaded only after the candidate has been verified, then restored from the original plist in the same launchd user domain. The plist, arguments and environment are not rewritten on update. Missing or unloaded agents remain unloaded; a registered idle agent is refused on a replacement so it cannot start during the directory swap. A different or ambiguous service binding is also refused. Unload/reload messages show the plist's actual label (for example `Jackett`) only when that action is attempted.

When agent handling is disabled, stop the instance yourself first. The updater checks for users of the managed assemblies and manual Mono invocations before replacing the installation. Do not start an instance midway through an update.

## Indexers and Compatibility

Each replacement uses the entire upstream bundle, including compiled C# indexers, all packaged YAML definitions and all web files. It removes obsolete files by replacing the complete directory rather than merging over the existing one. Previously suppressed definitions that remain in the release are included unchanged; definitions retired upstream are absent. **No compatibility overrides** from a legacy installation are reused.

The configuration directory is not edited by the updater. Jackett itself handles declared indexer replacements and removes configurations for indexer IDs no longer available when it starts. The pre-update archive includes the old indexer configurations and their backups, so they remain recoverable. Do not infer unsupported configurations from YAML filenames alone; some indexers are compiled into the application. Individual indexer logins and tracker access must still be verified on the running version.

## Backups and Recovery

One `$HOME/Apps/Jackett-Mono.backup.tar.gz` is retained by default. It contains the **previous full application folder and the existing `Jackett/` configuration**, including its indexer settings, `.bak` files, logs, and DataProtection keys. The archive is private (mode `0600`); do not share or publish it. A replacement backup is created only when a different bundle is needed, verified before it rotates the previous archive, and stored outside the installation. An initial migration snapshot at the same path is superseded on the next changed-bundle update. The unchanged-bundle path does not rotate the backup.

Before startup is attempted, an interrupted or failed swap restores the original bundle and previously running agent where possible. If recovery identities are ambiguous, the script preserves transaction material and reports its location. After an attempted bootstrap, the new release and backup remain in place on failure because Jackett might already have migrated its configuration. A successful bootstrap is not a service health check. To restore manually, stop Jackett, inspect the archive with `tar -tzf`, then extract into an empty staging directory. Preserve the current folders separately and restore the matching bundle and configuration together from their respective archive roots, rather than overlaying old files on newer ones. Verify ownership, directory paths, and service settings before starting again.

A per-installation lock prevents overlapping updates. If Finder writes a `.DS_Store` file during cleanup, the updater checks that it still owns the directory, removes that file and retries removing the empty directory. If cleanup still fails, a warning identifies the directory to inspect.

If a run is forcibly killed or the Mac loses power, inspect the sibling `.Jackett-Mono.jackett-lock` and `.Jackett-Mono.txn.*` directories (or the names corresponding to your installation) before attempting recovery. Never remove a lock belonging to an active updater.

## Requirements and Validation

Run as the signed-in macOS user with write access to the bundle, its parent and the backup directory. The Mono SDK must provide `mono` and `monodis`; the updater uses zsh, `curl`, `jq`, `tar`, `gzip`, `shasum`, `diff`, `perl`, `lsof`, `ps`, `osascript` and macOS launchd/plist tools. Python is only used by the isolated test suite, not by the updater.

Automated tests exercise staged full-archive replacement, same-version drift detection, targeted dashboard notice removal, preservation of security warnings, Finder metadata during cleanup, metadata authentication/fallback, backup rotation, checksum and archive rejection, service-state preservation, interrupted swaps and recovery without launching Jackett. An isolated native update using official Mono release **v0.25.118** on Intel Big Sur verified the real archive SHA-256, complete replacement and backup permissions.

A subsequent authorized live update of **v0.25.118** on 2026-12-10 verified the actual unload/reload, a new running process, the existing authenticated Torznab capabilities endpoint (HTTP 200), unchanged production configuration/keys, a rotated private backup, and removal of only the standalone Jackett notice. A repeat live run was a no-op with the same process and backup. These checks do not test individual tracker logins or authenticated dashboard rendering. Future releases still require runtime validation.
