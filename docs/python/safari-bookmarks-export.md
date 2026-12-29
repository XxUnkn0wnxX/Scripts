<a id="safari_bookmarks_exportpy"></a>

# 🔖 Safari bookmark exporter

↩️ [Back to repository README](../../README.md)

Use [`safari_bookmarks_export.py`](../../python/safari_bookmarks_export.py) to find a Safari bookmark folder, browse its contents or save it as HTML for Firefox and Chrome. Safari can stay closed.

## Quick start

Run these examples from the repository root after [setup](#dependencies). The examples use fictional folders. Replace `Design` with a folder name of your own, or start with `--list` to see your top-level folders.

```bash
python/safari_bookmarks_export.py --search Design
python/safari_bookmarks_export.py --search Design --tree
python/safari_bookmarks_export.py --search Design --export design.html
```

**Search always includes nested folders.** The first command finds the folder, the second previews its contents and the third saves the whole folder when there’s one match. An existing output file will be replaced, so choose a fresh filename if you want to keep an earlier export.

## Dependencies

[Rich](https://github.com/Textualize/rich) (`rich>=13.7.1`) renders the terminal output. Only the [tests](#testing) need `pytest>=8.4.0`. Both are listed in [requirements.txt](../../requirements.txt).

<details>
<summary>🧰 First-time setup</summary>

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

</details>

## Finding a folder

Search checks folder names. It ignores case and prefers exact matches. If there’s no exact match, it looks for names containing your text. Use `--list` to narrow the search to one branch.

<details>
<summary>🔍 Search inside Work and reuse the result</summary>

```bash
python/safari_bookmarks_export.py --list Work --search design
```

```text
🔍 Search  design  ·  Work
Matched Folders
╭────────┬───────────┬────────────╮
│ Folder │ Bookmarks │ Subfolders │
├────────┼───────────┼────────────┤
│ Design │         3 │          1 │
╰────────┴───────────┴────────────╯
→ --list 'Work / Projects / Design'
```

Copy the part starting with `--list` to select that exact folder. Keep the quotes around paths with spaces or shell characters such as `&`.

```bash
python/safari_bookmarks_export.py --list 'Work / Projects / Design' --tree
```

</details>

<details>
<summary>📋 Choose between several matches</summary>

```bash
python/safari_bookmarks_export.py --search des --export design.html
```

```text
🔍 Search  des  ·  All Safari bookmarks
Matched Folders
╭───┬──────────────┬───────────┬────────────╮
│ # │ Folder       │ Bookmarks │ Subfolders │
├───┼──────────────┼───────────┼────────────┤
│ 1 │ Design       │         3 │          1 │
│ 2 │ Design Ideas │         1 │          0 │
╰───┴──────────────┴───────────┴────────────╯
1. --list 'Work / Projects / Design'
2. --list 'Personal / Design Ideas'
⚠ Export needs one unique folder. Use a --list path above. No file was written.
```

Choose a path and export it directly.

```bash
python/safari_bookmarks_export.py --list 'Personal / Design Ideas' --export ideas.html
```

</details>

<details>
<summary>🗂️ Select folders with slashes or identical names</summary>

Use the printed `--list` argument exactly as shown. A slash inside a folder name appears as `\/`, while a plain `/` separates folders. For example, the first command selects one folder named `CI/CD` under Work. The second selects a folder named `CD` inside `CI`.

```bash
python/safari_bookmarks_export.py --list 'Work / CI\/CD'
python/safari_bookmarks_export.py --list 'Work / CI / CD'
```

When two folders under the same parent share a name, the exporter gives them distinct labels such as `Notes [1]` and `Notes [2]`. Use the current labels to select one. The HTML keeps the original name. For names starting with a dash, use `--search=--all` or the printed `--list=--all` form.

</details>

## Browsing

Start with `--list` to see the top-level folders. Use exact folder names separated by `/` to go deeper. The counts include bookmarks in subfolders.

| View | Arguments |
| --- | --- |
| Immediate folders and counts | `--list Work` |
| Immediate folders as a tree | `--list Work --tree --folders-only` |
| All nested folders as a tree | `--list Work --all` |
| Immediate folders, bookmark titles and URLs | `--list Work --tree` |
| All nested folders, titles and URLs | `--list Work --tree --all` |

<details>
<summary>📁 Compare a folder table with a folder-only tree</summary>

```bash
python/safari_bookmarks_export.py --list Work
```

```text
Folders under Work
╭──────────────┬───────────┬────────────╮
│ Folder       │ Bookmarks │ Subfolders │
├──────────────┼───────────┼────────────┤
│ Projects     │         4 │          3 │
│ Reading List │         1 │          0 │
╰──────────────┴───────────┴────────────╯
2 folders · 5 bookmarks in listed folders
```

Wider terminals also show a Path column. Add `--all` to expand the hierarchy.

```bash
python/safari_bookmarks_export.py --list Work --all
```

```text
📁 Work  (5)
├── 📁 Projects  (4)
│   ├── 📁 Design  (3)
│   │   └── 📁 Reference  (2)
│   └── 📁 Research  (1)
└── 📁 Reading List  (1)
```

</details>

<details>
<summary>🔖 Preview the bookmarks inside a search result</summary>

```bash
python/safari_bookmarks_export.py --search design --tree --all
```

```text
🔍 Search  design  ·  All Safari bookmarks
→ --list 'Work / Projects / Design'
📁 Design  (3)
├── 🔖 Style guide
│      https://example.org/style
└── 📁 Reference  (2)
    ├── 🔖 Icons
    │      https://example.org/icons
    └── 🔖 Fonts
           https://example.org/fonts
```

Leave off `--all` to see only the first level inside each match.

</details>

## Exporting

Use `--export` for a dated HTML file beside the script or `--export FILE` to choose a destination. Relative paths start in your current directory. Exports always include every nested folder and bookmark in the selection, regardless of the display options.

<details>
<summary>💾 Save a single folder or all top-level folders</summary>

```bash
python/safari_bookmarks_export.py --search Design --export design.html
```

```text
╭─ ✓ Export complete ─────────╮
│ Work / Projects / Design    │
│ 3 bookmarks  ·  1 subfolder │
│ Output  design.html         │
╰─────────────────────────────╯
```

For a dated file such as `python/Design-2026-06-03_14-22-10.html`, omit the filename.

```bash
python/safari_bookmarks_export.py --list 'Work / Projects / Design' --export
```

To save all top-level folders together, leave the path after `--list` empty.

```bash
python/safari_bookmarks_export.py --list --export bookmarks.html
```

The exporter refuses to overwrite the source plist. Keep exported HTML private if it contains personal links.

</details>

### Importing

- **Firefox** — Bookmarks → Manage Bookmarks → Import and Backup → Import Bookmarks from HTML
- **Chrome** — Bookmarks Manager → three-dot menu → Import bookmarks

## Arguments

<details>
<summary>📋 Show all options</summary>

| Argument | Behaviour |
| --- | --- |
| `--list [PATH]` | List folders or select an exact path for browsing, search or export. |
| `--search NAME` | Find folders recursively. Repeat for several names. Each name must match. Duplicate results appear once. |
| `--tree` | Include bookmark titles and URLs in the selected or matched folders. |
| `--all` | Expand the displayed tree to every level. Searches already include all levels. |
| `--folders-only` | Hide bookmarks in a `--tree` view. |
| `--export [FILE]` | Export the selection as HTML. A search must resolve to a single folder. |
| `-s`, `--source PLIST` | Read a different plist. Defaults to `$HOME/Library/Safari/Bookmarks.plist`. |
| `-o`, `--output FILE` | Older spelling for the destination in `--export -o FILE`. Specify the file only once. |
| `-h`, `--help` | Show usage and examples. |

Set `NO_COLOR=1` to turn off terminal colours. Redirected output is also plain text.

</details>

## Testing

<details>
<summary>🧪 Run the Safari bookmark exporter tests</summary>

From the repository root, [activate the virtual environment](#dependencies) and run the [Safari bookmark exporter test suite](../../tests/safari_bookmarks_export/).

```bash
python -m pytest --disable-plugin-autoload tests/safari_bookmarks_export
```

The tests use temporary plist files and leave your Safari bookmarks untouched. They check recursive search, both tree views, HTML contents, ambiguous selections and protection of the source file.

</details>
