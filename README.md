<a id="personal-script-toolkit"></a>

# 🧰 Personal Script Toolkit

A small collection of Python scripts, shell helpers, Cronus Zen files, and Tampermonkey userscripts I use for media work, quick automation, and a few game-specific tasks.

[![Python utilities](https://img.shields.io/badge/Python-utilities-3776AB?style=flat-square&logo=python&logoColor=white)](#python-utilities) [![Shell helpers](https://img.shields.io/badge/Shell-helpers-4EAA25?style=flat-square&logo=gnubash&logoColor=white)](#shell-utilities) [![Userscripts](https://img.shields.io/badge/Userscripts-Tampermonkey-00485B?style=flat-square&logo=tampermonkey&logoColor=white)](#userscripts-tampermonkey) [![License: GPL v3](https://img.shields.io/badge/License-GPL_v3-blue?style=flat-square)](COPYING.md)

**Browse:** [📚 Cheat sheets](#markdown-cheat-sheets) · [🐍 Python](#python-utilities) · [💻 Shell](#shell-utilities) · [🎵 Audio](#audio-helpers) · [🔌 Zsh plugins](#oh-my-zsh-plugins)<br>
[🎮 Zen scripts](#zen-scripts) · [🛠️ Tools](#tools) · [💾 References](#other) · [🌐 Userscripts](#userscripts-tampermonkey) · [📝 TODO](TODO.md)

> Python dependencies: `pip install -r requirements.txt`

<details>
<summary>📂 Repo layout</summary>

Repo layout:

- Python CLIs live under [`python/`](python/)
- Shell scripts live under [`shell/`](shell/)
- Audio shell helpers live under [`shell/audio/`](shell/audio/)
- Oh My Zsh plugins live under [`shell/oh-my-zsh/`](shell/oh-my-zsh/)
- Downloadable tools live under [`tools/`](tools/)
- Example macOS LaunchAgent plists live under [`examples/launch-agents/`](examples/launch-agents/)
- Python utility guides live under [`docs/python/`](docs/python/)
- Shell utility guides live under [`docs/shell/`](docs/shell/)
- Markdown cheat sheets live under [`docs/cheat-sheets/`](docs/cheat-sheets/)
- Other reference guides live under [`docs/other/`](docs/other/)
- Zen script guides live under [`docs/zen-scripts/`](docs/zen-scripts/)
- Userscript guides live under [`docs/userscripts/`](docs/userscripts/)

</details>

## Markdown Cheat Sheets

| Reference | Description |
| --- | --- |
| [Discord Markdown & Message Formatting Cheat Sheet](docs/cheat-sheets/discord-markdown-cheat-sheet.md) | Discord text formatting, mentions, timestamps, emoji markup, message tokens, and client-specific caveats. |
| [Markdown & GitHub Flavored Markdown Cheat Sheet](docs/cheat-sheets/md-and-gh-cheat-sheet.md) | Portable Markdown, GFM extensions, and GitHub-specific formatting with source and rendered examples. |
| [GitHub Badges & README UI Cheat Sheet](docs/cheat-sheets/github-badges-and-readme-ui.md) | Build, release, download, coverage, and custom badges plus GitHub-safe README layout elements. |

## [Python Utilities](python/)

| Item | Description | Docs |
| --- | --- | --- |
| [`yt-transcribe.py`](python/yt-transcribe.py) | Download YouTube captions and export them as text or DOCX. | [Docs](docs/python/yt-transcribe.md) |
| [`pyconvert.py`](python/pyconvert.py) | Convert decimal and hex values between common numeric formats. | [Docs](docs/python/pyconvert.md) |
| [`psn_account_id.py`](python/psn_account_id.py) | Look up a PSN account and print PS4 save hex, the decimal account ID and Chiaki Base64. | [Docs](docs/python/psn-account-id.md) |
| [`MediaFire.py`](python/MediaFire.py) | Combine two MediaFire quickkeys into one shareable link. | [Docs](docs/python/mediafire.md) |
| [`nord_ovpn_picker.py`](python/nord_ovpn_picker.py) | Browse and download NordVPN OpenVPN configs. | [Docs](docs/python/nord-ovpn-picker.md) |
| [`vpnroute.py`](python/vpnroute.py) | Turn domains or URLs into VPN route output. | [Docs](docs/python/vpnroute.md) |
| [`safari_bookmarks_export.py`](python/safari_bookmarks_export.py) | Export selected Safari bookmark folders to Firefox/Chrome HTML. | [Docs](docs/python/safari-bookmarks-export.md) |

## [Shell Utilities](shell/)

| Item | Description | Docs |
| --- | --- | --- |
| [`mkv_extract_tracks.sh`](shell/mkv_extract_tracks.sh) | Extract every attachment from each MKV in the current folder. | [Docs](docs/shell/mkv-extract-tracks.md) |
| [`mkv_mux.zsh`](shell/mkv_mux.zsh) | Interactive MKV remux and volume-boost helper. | [Docs](docs/shell/mkv-mux.md) |
| [`mkv_utils.zsh`](shell/mkv_utils.zsh) | Interactive Matroska Edit, Mux, Extract and Analyze utility with single or batched actions. | [Docs](docs/shell/mkv-utils.md) |
| [`satisfactory_balancer.zsh`](shell/satisfactory_balancer.zsh) | Satisfactory splitter, balancer, and compressor planner. | [Docs](docs/shell/satisfactory-balancer.md) |
| [`satisfactory-modeler.zsh`](shell/satisfactory-modeler.zsh) | macOS-only launcher and updater wrapper for Satisfactory Modeler. | [Docs](docs/shell/satisfactory-modeler.md) |
| [`discord_install_manager.zsh`](shell/discord_install_manager.zsh) | macOS-only Discord Stable/PTB/Canary updater reset, OS-aware app replacement, and OpenAsar/BetterDiscord wrapper-aware injection helper. | [Docs](docs/shell/discord-install-manager.md) |
| [`prowlarr_bigsur.zsh`](shell/prowlarr_bigsur.zsh) | Older-macOS compatibility patcher for the Intel Big Sur Prowlarr app, with stable/prerelease downloads and LaunchAgent state preservation. | [Docs](docs/shell/prowlarr-bigsur.md) |
| [`jackett_bigsur.zsh`](shell/jackett_bigsur.zsh) | Full official Jackett Mono release updater for older macOS, with private rotating backup and LaunchAgent state preservation. | [Docs](docs/shell/jackett-bigsur.md) |
| [`brew-custom-compare.zsh`](shell/brew-custom-compare.zsh) | Compare custom tap formulas against upstream Homebrew versions. | [Docs](docs/shell/brew-custom-compare.md) |
| [`fetch-ios-pkgs.zsh`](shell/fetch-ios-pkgs.zsh) | Find, verify, reinstall or upgrade compatible Apple mobile-device support packages. | [Docs](docs/shell/fetch-ios-pkgs.md) |
| [`codex-sync-model-provider.zsh`](shell/codex-sync-model-provider.zsh) | macOS-only guarded sync of the configured Codex model provider into persisted SQLite thread and session metadata. | [Docs](docs/shell/codex-sync-model-provider.md) |

## [Audio Helpers](shell/audio/)

| Item | Description | Docs |
| --- | --- | --- |
| [`shell/audio/strip_audio_tags.zsh`](shell/audio/strip_audio_tags.zsh) | Strip metadata from `.m4a` files in the current folder. | [Docs](docs/shell/strip-audio-tags.md) |
| [`shell/audio/fix_tags.zsh`](shell/audio/fix_tags.zsh) | Rebuild `.m4a` metadata by exporting, stripping, and reapplying tags. | [Docs](docs/shell/fix-tags.md) |

## [Oh My Zsh Plugins](shell/oh-my-zsh/)

| Item | Description |
| --- | --- |
| [`shell/oh-my-zsh/`](shell/oh-my-zsh/) | Docs index for custom Oh My Zsh plugins in this repo. |
| [`pyactivate`](shell/oh-my-zsh/plugins/pyactivate/README.md) | Multi-virtualenv selection, active-root tracking, parent/child project switching, automatic deactivation when you leave the tracked root, and optional `fzf`-based selection. |
| [`codex-profiles`](shell/oh-my-zsh/plugins/codex-profiles/README.md) | Discover and complete Codex profile names, pick a profile, and start or resume sessions with configurable launch flags. |
| [`bitratecheck`](shell/oh-my-zsh/plugins/bitratecheck/README.md) | List per-stream video and audio bitrates from ffprobe-readable files, with packet-scan averages when needed. |

## [Zen Scripts](Zen%20Scripts/)

| Item | Description | Docs |
| --- | --- | --- |
| [`BO3 AO-Mod (Version 2.4d) [ZEN].gpc`](Zen%20Scripts/BO3%20AO-Mod%20%28Version%202.4d%29%20%5BZEN%5D.gpc) | Cronus Zen Black Ops 3 mod script with in-game toggles and feedback. | [Docs](docs/zen-scripts/bo3-ao-mod.md) |

## [Tools](tools/)

| Item | Description |
| --- | --- |
| [`GPC Builder by Jimmy CrakCrn.zip`](tools/GPC%20Builder%20by%20Jimmy%20CrakCrn.zip) | Portable Cronus Zen GPC scripting IDE by Jimmy CrakCrn with a code editor, validator, component builder, OLED layout designer, embedded references, and Anthropic API-powered assistance. |

## Other

| Item | Description |
| --- | --- |
| [Seagate Exos 3.5-inch SATA Model-Code Reference](docs/other/Seagate%20Exos%203.5in%20SATA%20Model%20Codes.md) | Capacity-based lookup for standard, factory-recertified, and excluded Seagate Exos SATA model codes. |

## [Userscripts (Tampermonkey)](userscripts/)

| Item | Description | Docs |
| --- | --- | --- |
| [`PSPrices-PlayStation-Checkout-Link.user.js`](https://raw.githubusercontent.com/XxUnkn0wnxX/Scripts/master/userscripts/PSPrices-PlayStation-Checkout-Link.user.js) | Adds regional PS Store checkout-link panels and an unlocked badge, hides unlock prompts and site-wide promos, and provides saved advanced timing and fallback settings. | [Docs](docs/userscripts/psprices-playstation-checkout-link.md) |
| [`PSPrices-Collection-Live-Search.user.js`](https://raw.githubusercontent.com/XxUnkn0wnxX/Scripts/master/userscripts/PSPrices-Collection-Live-Search.user.js) | Adds cached live substring search to PSPrices avatar and theme collections, with background indexing, platform/free filters, progressive detail hydration, and saved advanced settings. | [Docs](docs/userscripts/psprices-collection-live-search.md) |
| [`PSPrices-Show-Product-SKU.user.js`](https://raw.githubusercontent.com/XxUnkn0wnxX/Scripts/master/userscripts/PSPrices-Show-Product-SKU.user.js) | Displays and copies the public PlayStation product SKU on PSPrices product pages, with Avatar SKU, Theme SKU, or generic SKU labels and matching helper text in a native-style panel below buy, checkout, or unavailable-store sections. | [Docs](docs/userscripts/psprices-show-product-sku.md) |
| [`Steam-Reveal-Spoilers.user.js`](https://raw.githubusercontent.com/XxUnkn0wnxX/Scripts/master/userscripts/Steam-Reveal-Spoilers.user.js) | Automatically reveals Steam Community spoiler text by unwrapping spoiler spans on page load and dynamic updates. | [Docs](docs/userscripts/steam-reveal-spoilers.md) |
| [`StackExchange-Reveal-Spoilers.user.js`](https://raw.githubusercontent.com/XxUnkn0wnxX/Scripts/master/userscripts/StackExchange-Reveal-Spoilers.user.js) | Automatically reveals Stack Exchange spoiler blocks by applying the site's visible spoiler class to existing and dynamically added spoilers. | [Docs](docs/userscripts/stackexchange-reveal-spoilers.md) |
| [`Youtube-shorts-switcher.user.js`](https://raw.githubusercontent.com/XxUnkn0wnxX/Scripts/master/userscripts/Youtube-shorts-switcher.user.js) | Opens YouTube Shorts in the normal watch player through an action button or a recorded, saved keyboard shortcut. | [Docs](docs/userscripts/youtube-shorts-switcher.md) |
| [`reddit-fluid-width.user.js`](https://raw.githubusercontent.com/XxUnkn0wnxX/Scripts/master/userscripts/reddit-fluid-width.user.js) | Applies a constrained fluid width to Reddit post/comment pages with live, saved width and sidebar settings, while keeping feed layouts native. | [Docs](docs/userscripts/reddit-fluid-width.md) |
| [`github-fluid-width.user.js`](https://raw.githubusercontent.com/XxUnkn0wnxX/Scripts/develop/userscripts/github-fluid-width.user.js) | Controls capped and naturally full-width GitHub workspaces through live, saved settings; includes a full-width override toggle and preserves sidebars, controls, and local scrolling. | [Docs](docs/userscripts/github-fluid-width.md) |

GitHub Fluid Width, Reddit Fluid Width, YouTube Shorts Switcher, PSPrices Live
Search, and PSPrices Checkout Link have settings panels in the userscript
manager's menu on every page of their matched hosts. Their page-changing
features retain the scope described in each guide. All five include **Reset
defaults**. The two fluid-width panels and YouTube save automatically; the two
PSPrices panels use **Save settings**, then a reload to apply changes. Closing
a PSPrices panel without saving discards its draft. SKU and the two spoiler
scripts have no settings panel.

---

Some scripts expect Homebrew-installed tooling such as `mkvtoolnix`, `ffmpeg`, `jq`, `fzf`, or Microsoft Word for DOCX workflows. Check the linked doc page for each script before running it.

_All tools and scripts in this repo were vibe coded with OpenAI agents._
