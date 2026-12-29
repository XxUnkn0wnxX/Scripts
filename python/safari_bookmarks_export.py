#!/usr/bin/env python3
"""
Export selected Safari bookmark folders to browser-importable HTML.
"""

from __future__ import annotations

import argparse
import html
import os
import plistlib
import re
import shlex
import sys
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timezone
from functools import cached_property
from pathlib import Path
from typing import Any, Iterable, Optional, Sequence

SCRIPT_PATH = Path(__file__).resolve()
SCRIPT_DIR = SCRIPT_PATH.parent


def is_repo_root(candidate: Path) -> bool:
    return (candidate / ".git").exists() or (
        (candidate / "requirements.txt").is_file() and (candidate / "docs").is_dir()
    )


def resolve_repo_root(start_dir: Path, max_depth: int = 1) -> Path:
    candidate = start_dir.resolve()
    fallback = candidate

    for depth in range(max_depth + 1):
        if depth == 1:
            fallback = candidate
        if is_repo_root(candidate):
            return candidate
        parent = candidate.parent
        if parent == candidate:
            break
        candidate = parent

    return fallback


REPO_ROOT = resolve_repo_root(SCRIPT_DIR)
REPO_VENV_DIR = REPO_ROOT / ".venv"
DOCS_PATH = REPO_ROOT / "docs" / "python" / "safari-bookmarks-export.md"


def normalize_platform_path(path: Path) -> str:
    return os.path.normcase(str(path.resolve()))


def resolve_repo_venv_python() -> Optional[Path]:
    candidates = [
        REPO_VENV_DIR / "bin" / "python",
        REPO_VENV_DIR / "bin" / "python3",
        REPO_VENV_DIR / "Scripts" / "python.exe",
    ]
    return next((candidate for candidate in candidates if candidate.exists()), None)


def ensure_repo_venv_or_reexec(argv: Optional[Sequence[str]] = None) -> None:
    active_argv = list(argv if argv is not None else sys.argv[1:])
    repo_venv_python = resolve_repo_venv_python()
    if not REPO_VENV_DIR.exists() or repo_venv_python is None:
        docs_hint = str(DOCS_PATH.relative_to(REPO_ROOT)) if DOCS_PATH.exists() else "docs/python/safari-bookmarks-export.md"
        raise SystemExit(
            "No local .venv was found for safari_bookmarks_export.py.\n"
            f"Create one in {REPO_ROOT} and install the repo requirements before running the script.\n"
            f"See {docs_hint} for setup instructions."
        )

    if normalize_platform_path(Path(sys.prefix)) != normalize_platform_path(REPO_VENV_DIR) and os.environ.get(
        "SAFARI_BOOKMARKS_EXPORT_REEXEC"
    ) != "1":
        os.environ["SAFARI_BOOKMARKS_EXPORT_REEXEC"] = "1"
        os.execv(str(repo_venv_python), [str(repo_venv_python), str(SCRIPT_PATH), *active_argv])


if __name__ == "__main__":
    ensure_repo_venv_or_reexec()


try:
    from rich import box
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich.text import Text
    from rich.theme import Theme
    from rich.tree import Tree
except ModuleNotFoundError as error:
    raise SystemExit(
        f"Missing dependency: {error.name}. From the repository root, run "
        ".venv/bin/python -m pip install -r requirements.txt"
    ) from error


DEFAULT_SOURCE = "$HOME/Library/Safari/Bookmarks.plist"
DEFAULT_OUTPUT_DIR = SCRIPT_DIR
SAFARI_EPOCH_OFFSET = 978307200

THEME = Theme({
    "folder": "bold cyan",
    "bookmark": "green",
    "count": "bold magenta",
    "match": "bold yellow",
    "muted": "dim",
    "accent": "cyan",
    "success": "bold green",
    "warning": "yellow",
    "failure": "bold red",
})


def make_console(*, stderr: bool = False) -> Console:
    stream = sys.stderr if stderr else sys.stdout
    colour = stream.isatty() and "NO_COLOR" not in os.environ and os.environ.get("TERM") != "dumb"
    return Console(
        stderr=stderr, theme=THEME, color_system="auto" if colour else None,
        highlight=False, markup=False, emoji=False,
    )


console = make_console()
error_console = make_console(stderr=True)


class CliError(RuntimeError):
    """Raised for user-visible CLI failures."""


class SelectionError(CliError):
    """The user can narrow or correct the requested folder selection."""


@dataclass
class BookmarkNode:
    title: str
    path: tuple[str, ...] = ()
    url: Optional[str] = None
    added: Optional[int] = None
    children: list["BookmarkNode"] = field(default_factory=list)

    @property
    def is_folder(self) -> bool:
        return self.url is None

    @cached_property
    def bookmark_count(self) -> int:
        if not self.is_folder:
            return 1
        return sum(child.bookmark_count for child in self.children)

    @cached_property
    def subfolder_count(self) -> int:
        return sum(1 + child.subfolder_count for child in self.children if child.is_folder)

    @property
    def display_path(self) -> str:
        parts = (part.replace("\\", "\\\\").replace("/", "\\/") for part in self.path)
        return " / ".join(parts) or self.title

    @property
    def label(self) -> str:
        return self.path[-1] if self.path else self.title


def get_title(item: dict[str, Any], fallback: str = "Untitled") -> str:
    title = item.get("Title")
    if isinstance(title, str) and title.strip():
        return title.strip()

    uri_dict = item.get("URIDictionary")
    if isinstance(uri_dict, dict):
        uri_title = uri_dict.get("title")
        if isinstance(uri_title, str) and uri_title.strip():
            return uri_title.strip()

    return fallback


def safari_timestamp_to_unix(value: Any) -> Optional[int]:
    if isinstance(value, datetime):
        # plistlib returns UTC dates without timezone information by default.
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return int(value.timestamp())
    if isinstance(value, (int, float)):
        return int(value + SAFARI_EPOCH_OFFSET)
    return None


def parse_safari_item(item: dict[str, Any]) -> Optional[BookmarkNode]:
    item_type = item.get("WebBookmarkType")
    if item_type == "WebBookmarkTypeLeaf":
        url = item.get("URLString")
        if not isinstance(url, str) or not url:
            return None
        title = get_title(item, url)
        return BookmarkNode(
            title=title,
            url=url,
            added=safari_timestamp_to_unix(item.get("WebBookmarkDateAdded")),
        )

    children = item.get("Children")
    if item_type == "WebBookmarkTypeList" or isinstance(children, list):
        title = get_title(item, "Bookmarks")
        parsed_children = [
            parsed
            for child in children or []
            if isinstance(child, dict)
            for parsed in [parse_safari_item(child)]
            if parsed is not None
        ]
        return BookmarkNode(title=title, children=parsed_children)

    return None


def load_bookmarks(source: Path) -> BookmarkNode:
    if not source.exists():
        raise CliError(f"Safari bookmarks plist was not found: {source}")

    try:
        with source.open("rb") as bookmark_file:
            plist = plistlib.load(bookmark_file)
    except Exception as error:
        raise CliError(f"Could not read Safari bookmarks plist: {error}") from error

    if not isinstance(plist, dict):
        raise CliError("Safari bookmarks plist did not contain the expected dictionary root.")

    root = parse_safari_item(plist)
    if root is None or not root.is_folder:
        raise CliError("Safari bookmarks plist did not contain a recognizable bookmark tree.")
    assign_folder_paths(root)
    return root


def iter_folders(parent: BookmarkNode, *, recursive: bool = False) -> Iterable[BookmarkNode]:
    for child in parent.children:
        if child.is_folder:
            yield child
            if recursive:
                yield from iter_folders(child, recursive=True)


def assign_folder_paths(parent: BookmarkNode) -> None:
    """Give duplicate siblings distinct paths without changing their exported titles."""
    folders = list(iter_folders(parent))
    names = Counter(folder.title.casefold() for folder in folders)
    positions: Counter[str] = Counter()
    for folder in folders:
        key = folder.title.casefold()
        label = folder.title
        if names[key] > 1:
            # Skip labels already used by real folders such as "Notes [1]".
            while label.casefold() in names:
                positions[key] += 1
                label = f"{folder.title} [{positions[key]}]"
        folder.path = (*parent.path, label)
        assign_folder_paths(folder)


def split_folder_path(query: str) -> list[str]:
    parts = [""]
    for token in re.split(r"(\\[\\/]|/)", query):
        if token == "/":
            parts.append("")
        else:
            parts[-1] += token[1:] if token in (r"\/", "\\\\") else token
    return parts


def resolve_exact_folder_path(root: BookmarkNode, query: str) -> BookmarkNode:
    current = root
    for segment in split_folder_path(query):
        name = segment.strip()
        if not name:
            raise SelectionError(f"Empty folder name in {query!r}. Check the slashes in --list.")
        matches = [f for f in iter_folders(current) if name.casefold() in (f.label.casefold(), f.title.casefold())]
        if not matches:
            raise SelectionError(f"No folder named {name!r} under {current.display_path}. Check the exact --list path.")
        if len(matches) > 1:
            print_folders(matches, heading="Matched Folders", matches=True)
            raise SelectionError(f"More than one folder named {name!r}. Choose a numbered --list path above.")
        current = matches[0]
    return current


def resolve_target_folders(root: BookmarkNode, searches: Sequence[str]) -> list[BookmarkNode]:
    folders = list(iter_folders(root, recursive=True))
    selected: dict[int, BookmarkNode] = {}
    for search in searches:
        query = search.strip().casefold()
        if not query:
            raise SelectionError("Enter a folder name after --search.")
        matches = [folder for folder in folders if query == folder.title.casefold()]
        if not matches:
            matches = [folder for folder in folders if query in folder.title.casefold()]
        if not matches:
            raise SelectionError(
                f"No matching folder for {search!r} under {root.display_path}. "
                "Check the spelling or try a shorter name."
            )
        # A folder can match multiple queries. Distinct folders may have identical names.
        for folder in matches:
            selected[id(folder)] = folder
    return list(selected.values())


def slugify(value: str) -> str:
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", value.strip())
    cleaned = cleaned.strip("-._")
    return cleaned or "safari-bookmarks"


def default_output_path(folders: Sequence[BookmarkNode]) -> Path:
    if len(folders) == 1:
        base_name = slugify(folders[0].title)
    else:
        base_name = "selected-safari-bookmarks"
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    return DEFAULT_OUTPUT_DIR / f"{base_name}-{timestamp}.html"


def format_add_date(node: BookmarkNode) -> str:
    return f' ADD_DATE="{node.added}"' if node.added else ""


def write_html_node(lines: list[str], node: BookmarkNode, indent: int) -> None:
    prefix = "    " * indent
    escaped_title = html.escape(node.title, quote=True)

    if node.is_folder:
        lines.append(f"{prefix}<DT><H3>{escaped_title}</H3>")
        lines.append(f"{prefix}<DL><p>")
        for child in node.children:
            write_html_node(lines, child, indent + 1)
        lines.append(f"{prefix}</DL><p>")
        return

    escaped_url = html.escape(node.url or "", quote=True)
    lines.append(f'{prefix}<DT><A HREF="{escaped_url}"{format_add_date(node)}>{escaped_title}</A>')


def export_html(folders: Sequence[BookmarkNode], output: Path) -> None:
    lines = [
        "<!DOCTYPE NETSCAPE-Bookmark-file-1>",
        '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
        "<TITLE>Safari Bookmarks Export</TITLE>",
        "<H1>Safari Bookmarks Export</H1>",
        "<DL><p>",
    ]
    for folder in folders:
        write_html_node(lines, folder, 1)
    lines.append("</DL><p>")

    output.write_text("\n".join(lines) + "\n", encoding="utf-8")


def quantity(count: int, name: str) -> str:
    return f"{count:,} {name}{'' if count == 1 else 's'}"


def path_hint(folder: BookmarkNode, prefix: str = "→") -> Text:
    path = folder.display_path
    separator = "=" if path.startswith("-") else " "
    return Text.assemble((f"{prefix} --list{separator}", "accent"), shlex.quote(path))


def print_folders(folders: Sequence[BookmarkNode], *, heading: str, matches: bool = False) -> None:
    if not folders:
        console.print(Text(heading, style="folder"))
        console.print("No subfolders. Use --tree to see any bookmarks here.", style="muted")
        return

    # Keep paths out of cramped columns. Match paths always get a copyable line.
    show_path = not matches and console.width >= 100
    numbered = matches and len(folders) > 1
    table = Table(
        title=Text(heading, style="folder"), title_justify="left",
        box=box.ROUNDED, border_style="muted", header_style="bold",
    )
    if numbered:
        table.add_column("#", justify="right", style="muted")
    table.add_column("Folder", style="match" if matches else "folder")
    table.add_column("Bookmarks", style="count", justify="right")
    table.add_column("Subfolders", justify="right")
    if show_path:
        table.add_column("Path", style="muted")
    for index, folder in enumerate(folders, 1):
        cells = [Text(folder.label), f"{folder.bookmark_count:,}", f"{folder.subfolder_count:,}"]
        if numbered:
            cells.insert(0, str(index))
        if show_path:
            cells.append(Text(folder.display_path))
        table.add_row(*cells)
    console.print(table)
    if matches:
        for index, folder in enumerate(folders, 1):
            console.print(path_hint(folder, f"{index}." if numbered else "→"), soft_wrap=True)
    else:
        total = sum(folder.bookmark_count for folder in folders)
        console.print(f"{quantity(len(folders), 'folder')} · {quantity(total, 'bookmark')} in listed folders", style="muted")


def folder_label(folder: BookmarkNode) -> Text:
    return Text.assemble(("📁 " + folder.label, "folder"), (f"  ({folder.bookmark_count:,})", "count"))


def print_tree(root: BookmarkNode, *, recursive: bool, bookmarks: bool) -> None:
    def add_children(branch: Tree, parent: BookmarkNode) -> None:
        for child in parent.children:
            if child.is_folder:
                subtree = branch.add(folder_label(child))
                if recursive:
                    add_children(subtree, child)
            elif bookmarks:
                branch.add(Text.assemble(
                    ("🔖 " + child.title, "bookmark"), ("\n   " + (child.url or ""), "muted"),
                ))

    tree = Tree(folder_label(root), guide_style="muted")
    add_children(tree, root)
    console.print(tree)


def export_selection(folders: Sequence[BookmarkNode], source: Path, output: Path) -> None:
    if not folders:
        raise SelectionError("No folders were selected for export.")
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        if output.exists() and output.samefile(source):
            raise CliError("The HTML output would overwrite the source plist. Choose a different file.")
        export_html(folders, output)
    except OSError as error:
        raise CliError(f"Could not write {output}: {error.strerror}") from error

    selection = folders[0].display_path if len(folders) == 1 else quantity(len(folders), "top-level folder")
    bookmarks = sum(folder.bookmark_count for folder in folders)
    subfolders = sum(folder.subfolder_count for folder in folders)
    summary = Text.assemble(
        (selection, "folder"), "\n",
        (quantity(bookmarks, "bookmark"), "count"), "  ·  ", quantity(subfolders, "subfolder"), "\n",
        ("Output  ", "accent"), str(output),
    )
    console.print(Panel.fit(
        summary, title=Text("✓ Export complete", style="success"), title_align="left",
        border_style="green", padding=(0, 1),
    ))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog=SCRIPT_PATH.name,
        description="Browse Safari bookmark folders and export them to HTML for Firefox or Chrome.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=(
            "Examples:\n"
            "  %(prog)s --list\n"
            '  %(prog)s --list "Work / Projects" --all\n'
            '  %(prog)s --search "design" --tree\n'
            '  %(prog)s --list Work --search "design" --export design.html\n'
            "\nSearch always includes nested folders. --all controls the displayed tree."
        ),
    )
    parser.add_argument(
        "--list", nargs="*", metavar="PATH",
        help="List top-level folders or select an exact path separated by /.",
    )
    parser.add_argument(
        "--search", action="append", dest="searches", metavar="NAME",
        help="Find folders anywhere or under --list. Exact names win over partial matches. Repeatable.",
    )
    parser.add_argument("--all", action="store_true", help="Show all levels of the folder tree.")
    parser.add_argument("--tree", action="store_true", help="Show a tree including bookmark titles and URLs.")
    parser.add_argument("--folders-only", action="store_true", help="Hide bookmarks in a --tree view.")
    parser.add_argument(
        "--export", nargs="?", const="", metavar="FILE",
        help="Save as HTML. A search must match one folder. Omit FILE for a dated file beside the script.",
    )
    parser.add_argument(
        "-s", "--source", default=DEFAULT_SOURCE, metavar="PLIST",
        help="Read a different Safari plist (default: %(default)s).",
    )
    parser.add_argument("-o", "--output", metavar="FILE", help="Also accepts --export -o FILE for compatibility.")
    return parser


def run(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    exporting = args.export is not None
    if args.list is None and not args.searches:
        parser.error("choose --list or --search NAME")
    if args.folders_only and not args.tree:
        parser.error("--folders-only requires --tree")
    if args.output is not None and not exporting:
        parser.error("--output requires --export")
    if args.output is not None and args.export:
        parser.error("give the output file once, using --export FILE or --export -o FILE")

    source = Path(os.path.expandvars(args.source)).expanduser()
    root = load_bookmarks(source)
    path = " ".join(args.list or []).strip()
    if args.list and not path:
        raise SelectionError("Enter a folder path or use --list on its own for all top-level folders.")
    scope = resolve_exact_folder_path(root, path) if path else root

    if args.searches:
        targets = resolve_target_folders(scope, args.searches)
        if not exporting or len(targets) != 1 or args.tree:
            location = scope.display_path if path else "All Safari bookmarks"
            console.print(Text.assemble(
                ("🔍 Search  ", "accent"), (", ".join(args.searches), "match"), ("  ·  ", "muted"), location,
            ))
        if exporting and len(targets) != 1:
            print_folders(targets, heading="Matched Folders", matches=True)
            raise SelectionError("Export needs one unique folder. Use a --list path above. No file was written.")
        if args.tree:
            for folder in targets:
                console.print(path_hint(folder), soft_wrap=True)
                print_tree(folder, recursive=args.all, bookmarks=not args.folders_only)
        elif not exporting:
            print_folders(targets, heading="Matched Folders", matches=True)
    else:
        if args.tree or args.all:
            print_tree(scope, recursive=args.all, bookmarks=args.tree and not args.folders_only)
        elif not exporting:
            heading = f"Folders under {scope.display_path}" if path else "Safari Bookmark Folders"
            print_folders(list(iter_folders(scope)), heading=heading)
        if not exporting:
            return 0
        targets = [scope] if path else list(iter_folders(root))

    if exporting:
        destination = args.export or args.output
        output = Path(destination).expanduser() if destination else default_output_path(targets)
        export_selection(targets, source, output)
    return 0


def main() -> None:
    try:
        raise SystemExit(run())
    except CliError as error:
        if isinstance(error, SelectionError):
            error_console.print(Text.assemble(("⚠ ", "warning"), str(error)))
        else:
            error_console.print(Text.assemble(("✗ Error  ", "failure"), str(error)))
        raise SystemExit(1) from error


if __name__ == "__main__":
    main()
