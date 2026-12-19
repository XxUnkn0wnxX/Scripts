<a id="psn-account-id"></a>

# 🎮 PSN Account ID for Chiaki and PS4 Saves

↩️ [Back to repository README](../../README.md)

[`psn_account_id.py`](../../python/psn_account_id.py) shows your account number or another player’s in three formats. With `--me`, you also see your current PSN Online ID.

```text
PSN Online ID: ExamplePlayer
Hex (Saves): 0123456789abcdef
Decimal (PSN Account ID): 81985529216486895
Base64 (Chiaki): 782riWdFIwE=
```

Use **Hex** for a PS4 save folder, **Decimal** for the numeric ID Sony returns, and **Base64** for Chiaki’s **PSN Account-ID** field.

## Setup

Sign in with **your own account** to look up yourself or another player. [PSNAWP](https://pypi.org/project/psnawp/3.0.3/) is an unofficial Python library that contacts Sony directly. Avoid bulk lookups.

Run the commands for your platform from the repository root with Python 3.10 or later. If `.venv` already exists, start with the activation command on the second line.

**macOS and Linux**

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
```

In a new terminal, activate `.venv` again before running the examples below.

## Sign In

Signing in saves your session and NPSSO automatically. If there’s no saved session, you’ll also see your account ID in all three formats. Replacing a session with `--auth`, `--npsso` or `--cookies FILE` just confirms the update. Use `--me` or `--user NAME` to display the IDs again.

### Browser

```bash
python python/psn_account_id.py --auth
```

Sign in at [PlayStation Account Management](https://www.playstation.com/acct/management), complete any verification and press **Enter** in the terminal to open [Sony’s session page](https://ca.account.sony.com/api/v1/ssocookie).

**Already signed in?** Run this shortcut to open the session page directly.

```bash
python python/psn_account_id.py --npsso
```

**Clipboard fallback**

`--auth` and `--npsso` always print each URL. If your browser fails to launch, the script tries to copy the public link and confirms when it succeeds. Use the printed URL if copying fails. Open both pages in the same browser profile.

The script uses `pbcopy` on macOS, `clip.exe` on Windows, or `wl-copy`, `xclip` or `xsel` on Linux. It never copies cookies, tokens or account IDs.

Paste the **whole JSON response** or the **64-character NPSSO** at the masked prompt and press **Enter**. You’ll see stars, then a confirmation such as `****A7b2`. The script extracts only `npsso`. No redirect URL is needed.

### Cookie File

Sign in to PlayStation first. An export limited to `playstation.com` or `sonyentertainmentnetwork.com` leaves out the cookies needed for `ca.account.sony.com`. Choose either method in the same browser profile.

- **Current site (recommended)** — Open [Sony’s session page](https://ca.account.sony.com/api/v1/ssocookie), then export cookies for that site from the open tab.
- **All sites** — Export all cookies after signing in. You can skip visiting the session page. The file may also contain private sessions for other sites.

Save the export as [Netscape cookies.txt](https://curl.se/docs/http-cookies.html) or a JSON array.

```bash
python python/psn_account_id.py --cookies ".tmp/cookies.txt"
```

The [importer](../../python/psn_cookies.py) sends only matching cookies to Sony’s session page and extracts the NPSSO automatically. The export stays unchanged.

Relative paths start in your current directory. In Bash or Zsh, you can also use a quoted path such as `--cookies "$SOMEXPORT/cookies.txt"`.

> [!WARNING]
> Treat cookies, the JSON response and the NPSSO like passwords. Never put their contents in commands, screenshots or chat. Keep exports outside Git and remove them when you’re done.

## Look Up a Player

```bash
python python/psn_account_id.py --me
python python/psn_account_id.py --user "ExamplePlayer"
```

For names with quotes or symbols, run `--user` (or `-u`) without a name. Paste the exact text at the `PSN Online ID` prompt and press **Enter**. This keeps the name out of your shell command.

If you skipped sign-in, the first lookup prompts for Sony’s JSON or NPSSO and saves your own session.

## Arguments

<table>
  <thead><tr><th>Argument</th><th>Effect</th></tr></thead>
  <tbody>
    <tr><td><nobr><code>--auth</code></nobr></td><td>Sign in through the browser and save the session.</td></tr>
    <tr><td><nobr><code>--npsso</code></nobr></td><td>Open Sony’s session page if already signed in. Paste the response at the prompt.</td></tr>
    <tr><td><nobr><code>--cookies FILE</code></nobr></td><td>Sign in from an export. With <code>--me</code> or <code>-u</code>, use it once and leave the saved session alone.</td></tr>
    <tr><td><nobr><code>--me</code></nobr></td><td>Show your Online ID and account number. If the extra profile request fails, you still get all three number formats.</td></tr>
    <tr><td><nobr><code>--user [NAME]</code>, <code>-u [NAME]</code></nobr></td><td>Look up a player by Online ID. Omit the name to paste it at a prompt.</td></tr>
    <tr><td><nobr><code>--no-session</code></nobr></td><td>Look up a player without reading or saving a session.</td></tr>
    <tr><td><nobr><code>--logout</code></nobr></td><td>Remove the local session. Your browser stays signed in.</td></tr>
  </tbody>
</table>

## Saved Session

By default, signing in creates [Git-ignored](../../.gitignore) `.psn-auth/` in the repository root. A successful sign-in replaces the previous account in that folder. [Session storage](../../python/psn_session.py) uses an owner-only plaintext `session.json` on macOS and Linux, or a [Windows-protected](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) `session.dat` on Windows.

`--me` and `--user` reuse the access token until it expires or Sony rejects it. You’ll see `Renewing PSN token…` once when renewal starts. If the refresh token expires or Sony rejects it, the script tries the saved NPSSO once.

If prompted, sign in again with `--auth`, `--npsso` or `--cookies FILE`, then repeat the lookup.

<details>
<summary>Advanced — Choose a different session location</summary>

Set `PSNID_HOME` to the absolute path of the **parent directory** for `.psn-auth/`. These examples put it in your home directory.

**macOS and Linux**

```bash
export PSNID_HOME="$HOME"
```

**Windows PowerShell**

```powershell
$env:PSNID_HOME = $HOME
```

Sign in once if the new location has no session. Switching locations leaves the previous session in place. Lookups, renewal and `--logout` use only the selected location. If it’s inside a Git checkout, Git must ignore the session file.

To restore the repository default, run `unset PSNID_HOME` in Bash or Zsh, or `Remove-Item Env:PSNID_HOME` in PowerShell. An empty value also uses the default.

</details>

## Troubleshooting

- **No PSN account found** — Check the player's current Online ID. Sony may have changed or removed the old one.
- **Invalid cookies** — Check that your [cookie export](#cookie-file) includes cookies for `ca.account.sony.com`. If they’ve expired, sign in again and export a fresh copy.
- **No NPSSO in the response** — Reload the session page in the browser profile you signed in with.
- **Rate limited** — Wait before retrying.

## Testing

<details>
<summary>🧪 Run the PSN tests</summary>

From the repository root, [activate the virtual environment](#setup) and run the [PSN test suite](../../tests/psn_account_id/).

```bash
python -m pytest --disable-plugin-autoload tests/psn_account_id
```

The tests use temporary session folders and simulated Sony responses. They ignore any exported `PSNID_HOME` and leave your saved login untouched.

</details>
