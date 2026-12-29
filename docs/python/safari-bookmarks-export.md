<a id="safari_bookmarks_exportpy"></a>

# 🔖 safari_bookmarks_export.py

↩️ [Back to repository README](../../README.md)

[`safari_bookmarks_export.py`](../../python/safari_bookmarks_export.py) lets you browse Safari bookmark folders and export them to an HTML file you can import into Firefox or Chrome. Safari can stay closed.

**Looking for a nested folder?** Add `--all` to search below the first level. For example, this finds a folder named `Satisfactory` anywhere under `Gaming`.

```bash
python/safari_bookmarks_export.py --list BookmarksMenu / Gaming --search "satisfactory" --all
```

## Dependencies

Run these commands from the repository root for first-time setup. The script uses the local `.venv` and [Rich](https://github.com/Textualize/rich) from [requirements.txt](../../requirements.txt).

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## Listing

Start with `--list` to see the top-level folders and bookmark counts. Follow the path one folder at a time using exact names separated by `/`. Matching ignores case. Quote names containing spaces or shell characters such as `&`.

```bash
python/safari_bookmarks_export.py --list
python/safari_bookmarks_export.py --list BookmarksMenu / Gaming
python/safari_bookmarks_export.py --list BookmarksMenu / Gaming / "Console Games" --tree
```

The displayed path starts with the root label `Bookmarks`. Start your command with the first folder **below** that label, such as `BookmarksMenu`.

## Searching

`--search` checks **folder names only**. It ignores case and prefers exact matches. If there is no exact match, it returns folders containing the search text.

| Where to search | Arguments |
| --- | --- |
| Top-level folders | `--search "BookmarksMenu"` |
| Direct children of Gaming | `--list BookmarksMenu / Gaming --search "satisfactory"` |
| All folders below Gaming | `--list BookmarksMenu / Gaming --search "satisfactory" --all` |
| All folders in the plist | `--list --all --search "satisfactory"` |

For example, if the path is `Gaming / Console Games / Satisfactory`, a direct search under `Gaming` stops at `Console Games`. With `--all` it also checks `Satisfactory`.

When you combine `--list` and `--search`, the script prints the listing first. Look for **Matched Folders** at the end. You can repeat `--search` to look for several names in the same scope.

## Exporting

Use the exact folder path from the search results with `--list` and `--export`. The export always includes the selected folder, its subfolders and their bookmarks. You can leave off `--all` and `--tree`.

```bash
python/safari_bookmarks_export.py --list BookmarksMenu / Gaming / "Console Games" / Satisfactory --export
python/safari_bookmarks_export.py --list BookmarksMenu / Gaming --export -o gaming.html
```

The first command creates a dated file beside the script, such as `python/Satisfactory-2026-06-03_14-22-10.html`. The second writes `gaming.html` in the current directory. An existing output file will be replaced. The script refuses to overwrite the source plist.

Use `--list --export` without a path to export all top-level folders. Search and export are separate operations.

## Arguments

| Argument | Behaviour |
| --- | --- |
| `--list [PATH]` | List top-level folders or the direct child folders at an exact path. Sets the scope for search and export. |
| `--search QUERY` | Find folders by name. Repeatable. Cannot be combined with `--export`. |
| `--all` | With `--list`, show all nested folders and include them in searches. |
| `--tree` | With `--list`, show folders, bookmark titles and URLs. Add `--all` for every level. |
| `--folders-only` | With `--tree`, hide individual bookmarks. |
| `--export` | Write the folders selected by `--list` to Netscape bookmarks HTML. |
| `-o`, `--output FILE` | Choose the HTML destination. Requires `--export`. |
| `-s`, `--source FILE` | Read a different plist. Defaults to `$HOME/Library/Safari/Bookmarks.plist`. |
| `-h`, `--help` | Show usage and examples. |

## Importing

- **Firefox** — Bookmarks → Manage Bookmarks → Import and Backup → Import Bookmarks from HTML
- **Chrome** — Bookmarks Manager → three-dot menu → Import bookmarks

## Testing

<details>
<summary>🧪 Run the Safari bookmark exporter tests</summary>

From the repository root, [activate the virtual environment](#dependencies) and run the [Safari bookmark exporter test suite](../../tests/safari_bookmarks_export/).

```bash
python -m pytest --disable-plugin-autoload tests/safari_bookmarks_export
```

The tests cover folder searches, tree views, HTML exports and common input errors. They create temporary plist files and leave your Safari bookmarks untouched.

</details>
