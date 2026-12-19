<a id="psn-account-id"></a>

# 🎮 PSN Account ID for Chiaki and PS4 Saves

↩️ [Back to repository README](../../README.md)

[`psn_account_id.py`](../../python/psn_account_id.py) looks up a PSN username or converts an account number you already have. Paste **Chiaki Base64** into Chiaki’s **PSN Account-ID** field. Use **PS4 save hex** for the 16-digit save folder ID.

```text
Chiaki Base64  782riWdFIwE=
PS4 save hex   0123456789abcdef
```

## Basic Usage

**Already have an ID?** Convert it offline with Python alone. All three examples produce the sample output above. Run commands from the repository root.

```bash
python3 python/psn_account_id.py --hex 0123456789abcdef
python3 python/psn_account_id.py --decimal 81985529216486895
python3 python/psn_account_id.py --base64 782riWdFIwE=
```

Use `--hex` for save folder names even when they contain only digits. [Chiaki encodes the account number](https://github.com/chiaki-ng/chiaki-ng/blob/main/scripts/psn-account-id.py) as eight little-endian bytes. Hex output keeps leading zeros.

## Setup for Online Lookups

Sign in with **your own account** to look up yourself or another player. [PSNAWP](https://pypi.org/project/psnawp/3.0.3/) is an unofficial Python library that contacts Sony directly. Avoid bulk lookups.

Use Python 3.10 or later. Skip the first command if `.venv` already exists.

**macOS and Linux**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
```

**Windows PowerShell**

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
```

For the examples below, Windows users can replace `.venv/bin/python` with `.\.venv\Scripts\python.exe`.

## Sign In

Choose either method. Both verify your account, save a session and print your IDs.

### Browser

```bash
.venv/bin/python python/psn_account_id.py --auth
```

1. Sign in at [PlayStation Account Management](https://www.playstation.com/acct/management) and complete any verification.
2. Press **Enter** in the terminal to open [Sony’s session page](https://ca.account.sony.com/api/v1/ssocookie). The script prints and opens both links in your default browser. Use the same browser profile for both.
3. Paste the **whole JSON response** or the **64-character NPSSO** at the masked prompt and press **Enter**. You’ll see stars, then a confirmation such as `****A7b2`. The script extracts only `npsso`. No redirect URL is needed.

Already signed in? Add `--signed-in` to open the JSON page directly.

### Cookie File

```bash
.venv/bin/python python/psn_account_id.py --cookies ".tmp/cookies.txt"
```

Export cookies for `ca.account.sony.com` from your signed-in browser as [Netscape cookies.txt](https://curl.se/docs/http-cookies.html) or a JSON array. The [importer](../../python/psn_cookies.py) sends only matching cookies to Sony’s session page and extracts the NPSSO automatically. The export stays unchanged.

Relative paths start in your current directory. In Bash or Zsh, you can also use a quoted path such as `--cookies "$SOMEXPORT/cookies.txt"`.

> [!WARNING]
> Treat cookies, the JSON response and the NPSSO like passwords. Never put their contents in commands, screenshots or chat. Keep exports outside Git and remove them when you’re done.

## Look Up a Player

```bash
.venv/bin/python python/psn_account_id.py --me
.venv/bin/python python/psn_account_id.py --username ExamplePlayer
.venv/bin/python python/psn_account_id.py -u ExamplePlayer --only base64
```

Replace `ExamplePlayer` with the current PSN Online ID. Without a saved session, a lookup prompts once for Sony’s JSON or NPSSO.

## Arguments

<table>
  <thead><tr><th>Argument</th><th>Effect</th></tr></thead>
  <tbody>
    <tr><td><nobr><code>--auth</code></nobr></td><td>Sign in through the browser. Add <code>--signed-in</code> to skip the login page.</td></tr>
    <tr><td><nobr><code>--cookies FILE</code></nobr></td><td>Sign in from an export. With <code>--me</code> or <code>-u</code>, use it once and leave the saved session alone.</td></tr>
    <tr><td><nobr><code>--remember-npsso</code></nobr></td><td>Also save the NPSSO during sign-in for an extra recovery attempt.</td></tr>
    <tr><td><nobr><code>--me</code></nobr></td><td>Look up your own account.</td></tr>
    <tr><td><nobr><code>-u NAME</code></nobr></td><td>Look up a player. Also accepts <code>--username</code> and <code>--online-id</code>.</td></tr>
    <tr><td><nobr><code>--no-session</code></nobr></td><td>Skip saved credentials for one lookup.</td></tr>
    <tr><td><nobr><code>--logout</code></nobr></td><td>Remove the local session. Your browser stays signed in.</td></tr>
    <tr><td><nobr><code>--only FORMAT</code></nobr></td><td>Print just <code>base64</code> or <code>hex</code> to standard output.</td></tr>
  </tbody>
</table>

## Saved Session

The script creates [Git-ignored](../../.gitignore) `.psn-auth/` in the repository root on sign-in. A successful sign-in replaces the previous account. [Session storage](../../python/psn_session.py) uses an owner-only plaintext `session.json` on macOS and Linux, or a [Windows-protected](https://learn.microsoft.com/en-us/windows/win32/api/dpapi/nf-dpapi-cryptprotectdata) `session.dat` on Windows.

Lookups renew tokens as needed. If the refresh token expires or Sony rejects it, the script tries the saved NPSSO once if you enabled `--remember-npsso`. If Sony rejects it too, run `--auth` again.

## Troubleshooting

- **Invalid cookies** — Sign in again and export fresh Sony cookies. A PlayStation-only export may omit Sony’s account cookies.
- **No NPSSO in the response** — Reload the session page in the browser profile you signed in with.
- **Rate limited** — Wait before retrying. If you know the account number, offline conversion is always available.
