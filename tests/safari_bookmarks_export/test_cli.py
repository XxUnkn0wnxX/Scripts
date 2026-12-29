from __future__ import annotations

import plistlib
from datetime import datetime
from pathlib import Path

import pytest
from rich.console import Console

import safari_bookmarks_export as exporter


def folder(title: str, *children: dict[str, object]) -> dict[str, object]:
    return {
        "WebBookmarkType": "WebBookmarkTypeList",
        "Title": title,
        "Children": list(children),
    }


def bookmark(title: str, url: str) -> dict[str, object]:
    return {
        "WebBookmarkType": "WebBookmarkTypeLeaf",
        "URIDictionary": {"title": title},
        "URLString": url,
    }


@pytest.fixture
def source(tmp_path: Path) -> Path:
    path = tmp_path / "Bookmarks.plist"
    hub = bookmark("Game hub", "https://example.test/?a=1&b=2")
    hub["WebBookmarkDateAdded"] = datetime(2025, 1, 1)
    data = folder(
        "Bookmarks",
        folder(
            "BookmarksMenu",
            folder(
                "Gaming",
                hub,
                folder("Console", folder("Satisfactory", bookmark("Factory", "https://factory.test/"))),
            ),
            folder("Retro Gaming", bookmark("Archive", "https://archive.test/")),
        ),
        folder("Other", bookmark("Elsewhere", "https://elsewhere.test/")),
    )
    path.write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_BINARY))
    return path


@pytest.fixture(autouse=True)
def plain_rich_output(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exporter, "console", Console(force_terminal=False, color_system=None, width=120))


def args(source: Path, *rest: str) -> list[str]:
    return ["--source", str(source), *rest]


def test_search_is_case_insensitive_exact_first_and_partial_when_no_exact(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scoped = ["--list", "BookmarksMenu"]
    assert exporter.run(args(source, *scoped, "--search", "gaming")) == 0
    output = capsys.readouterr().out
    assert "Matched Folders" in output
    matched = output.split("Matched Folders", 1)[1]
    assert "BookmarksMenu / Gaming" in matched
    assert "Retro Gaming" not in matched

    assert exporter.run(args(source, *scoped, "--search", "gam")) == 0
    matched = capsys.readouterr().out.split("Matched Folders", 1)[1]
    assert "BookmarksMenu / Gaming" in matched
    assert "BookmarksMenu / Retro Gaming" in matched


def test_search_defaults_to_direct_children_and_all_includes_descendants(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scoped = ["--list", "BookmarksMenu", "/", "Gaming", "--search", "satisfactory"]
    with pytest.raises(exporter.CliError, match="No matching Safari bookmark folder"):
        exporter.run(args(source, *scoped))

    assert exporter.run(args(source, *scoped, "--all")) == 0
    matches = capsys.readouterr().out.split("Matched Folders", 1)[1]
    assert "BookmarksMenu / Gaming / Console / Satisfactory" in matches


def test_list_tree_and_folders_only_show_expected_scope(source: Path, capsys: pytest.CaptureFixture[str]) -> None:
    assert exporter.run(args(source, "--list", "BookmarksMenu", "/", "Gaming", "--tree")) == 0
    tree = capsys.readouterr().out
    assert "Console" in tree
    assert "Game hub" in tree
    assert "Satisfactory" not in tree

    assert exporter.run(
        args(source, "--list", "BookmarksMenu", "/", "Gaming", "--tree", "--all", "--folders-only")
    ) == 0
    folders = capsys.readouterr().out
    assert "Satisfactory" in folders
    assert "Factory" not in folders
    assert "Game hub" not in folders


def test_export_writes_only_selected_folder_and_escapes_html(source: Path, tmp_path: Path) -> None:
    output = tmp_path / "exports" / "gaming.html"
    assert exporter.run(
        args(source, "--list", "BookmarksMenu", "/", "Gaming", "--export", "--output", str(output))
    ) == 0

    html = output.read_text(encoding="utf-8")
    assert html.startswith("<!DOCTYPE NETSCAPE-Bookmark-file-1>")
    assert "<H3>Gaming</H3>" in html
    assert "https://example.test/?a=1&amp;b=2" in html
    assert "<H3>Console</H3>" in html
    assert "<H3>Satisfactory</H3>" in html
    assert "Factory" in html
    assert "Retro Gaming" not in html
    assert "Elsewhere" not in html


def test_export_preserves_plist_dates_as_utc(source: Path, tmp_path: Path) -> None:
    output = tmp_path / "all.html"
    assert exporter.run(args(source, "--list", "--export", "-o", str(output))) == 0
    html = output.read_text(encoding="utf-8")
    assert 'ADD_DATE="1735689600">Game hub</A>' in html  # 2025-01-01 00:00 UTC
    assert "Elsewhere" in html


def test_export_refuses_to_overwrite_source(source: Path) -> None:
    original = source.read_bytes()
    with pytest.raises(exporter.CliError, match="source plist"):
        exporter.run(args(source, "--list", "--export", "-o", str(source)))
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    "options",
    [
        ("--search", "Other", "--tree"),
        ("--list", "--folders-only"),
        ("--search", "Other", "--all"),
        ("--list", "--output", "out.html"),
        ("--search", "Gaming", "--export"),
    ],
)
def test_invalid_option_combinations_are_rejected(source: Path, options: tuple[str, ...]) -> None:
    with pytest.raises(SystemExit) as error:
        exporter.run(args(source, *options))
    assert error.value.code == 2


def test_missing_and_invalid_sources_report_cli_errors(tmp_path: Path) -> None:
    missing = tmp_path / "missing.plist"
    with pytest.raises(exporter.CliError, match="was not found"):
        exporter.load_bookmarks(missing)

    invalid = tmp_path / "invalid.plist"
    invalid.write_bytes(b"not a plist")
    with pytest.raises(exporter.CliError, match="Could not read"):
        exporter.load_bookmarks(invalid)
