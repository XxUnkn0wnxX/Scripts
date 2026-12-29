from __future__ import annotations

import plistlib
import shlex
from datetime import datetime
from pathlib import Path

import pytest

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
            folder("[work] R&D", bookmark("Docs", "https://docs.test/")),
        ),
        folder("Other", bookmark("Elsewhere", "https://elsewhere.test/")),
    )
    path.write_bytes(plistlib.dumps(data, fmt=plistlib.FMT_BINARY))
    return path


@pytest.fixture(autouse=True)
def plain_rich_output(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setenv("COLUMNS", "120")
    monkeypatch.setenv("NO_COLOR", "1")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(exporter, "DEFAULT_OUTPUT_DIR", tmp_path)
    monkeypatch.setattr(exporter, "console", exporter.make_console())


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


def test_scoped_search_finds_descendants_without_printing_the_whole_tree(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scoped = ["--list", "BookmarksMenu", "/", "Gaming", "--search", "satisfactory"]
    for extra in ([], ["--all"]):
        assert exporter.run(args(source, *scoped, *extra)) == 0
        output = capsys.readouterr().out
        assert "BookmarksMenu / Gaming / Console / Satisfactory" in output
        assert "Folders under" not in output and "📁" not in output
        assert "\x1b[" not in output

    with pytest.raises(exporter.CliError, match="No matching folder"):
        exporter.run(args(source, "--list", "Other", "--search", "Satisfactory"))


def test_repeated_searches_dedupe_matches_and_show_reusable_paths(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert exporter.run(args(source, "--search", "gaming", "--search", "Gaming")) == 0
    output = capsys.readouterr().out
    assert "Matched Folders" in output
    assert "BookmarksMenu / Gaming" in output
    assert "Bookmarks / BookmarksMenu" not in output
    assert output.count("BookmarksMenu / Gaming") == 1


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


def test_search_path_with_brackets_and_shell_characters_can_be_reused(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert exporter.run(args(source, "--search", "R&D")) == 0
    output = capsys.readouterr().out
    table, path = output.split("--list ", 1)
    assert "[work] R&D" in table
    assert exporter.run(args(source, "--list", *shlex.split(path), "--tree")) == 0
    assert "Docs" in capsys.readouterr().out


def test_copying_a_path_cannot_select_a_different_branch_or_option(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "paths.plist"
    data = folder(
        "Bookmarks",
        folder("Work", folder("CI/CD"), folder("CI", folder("CD")), folder(r"Q\A")),
        folder("--all"),
    )
    source.write_bytes(plistlib.dumps(data))
    for name in ("CI/CD", r"Q\A", "--all"):
        assert exporter.run(args(source, f"--search={name}")) == 0
        hint = capsys.readouterr().out.split("→ ", 1)[1]
        output = tmp_path / "selected.html"
        assert exporter.run(args(source, *shlex.split(hint), "--export", str(output))) == 0
        capsys.readouterr()
        html = output.read_text(encoding="utf-8")
        assert html.count("<H3>") == 1
        assert f"<H3>{name}</H3>" in html


def test_duplicate_siblings_have_unique_paths_but_keep_their_exported_names(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    source = tmp_path / "duplicates.plist"
    source.write_bytes(plistlib.dumps(folder(
        "Bookmarks", folder("Notes [1]"), folder("Notes"), folder("Notes", bookmark("Last", "https://example.org")),
    )))
    output = tmp_path / "notes.html"
    with pytest.raises(exporter.CliError, match="More than one"):
        exporter.run(args(source, "--list", "Notes", "--export", str(output)))
    assert not output.exists()
    choices = capsys.readouterr().out
    assert "Notes [2]" in choices and "Notes [3]" in choices
    assert exporter.run(args(source, "--list", "Notes [3]", "--export", str(output))) == 0
    html = output.read_text(encoding="utf-8")
    assert "<H3>Notes</H3>" in html and "Last" in html


def test_search_tree_shows_only_matching_contents_at_the_requested_depth(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    selection = args(source, "--search", "Gaming", "--tree")
    assert exporter.run(selection) == 0
    output = capsys.readouterr().out
    assert "Game hub" in output and "Console" in output
    assert "Satisfactory" not in output and "Elsewhere" not in output
    assert exporter.run([*selection, "--all"]) == 0
    output = capsys.readouterr().out
    assert "Satisfactory" in output and "https://factory.test/" in output
    assert "Retro Gaming" not in output


def test_list_distinguishes_table_and_both_folder_only_depths(
    source: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    scope = args(source, "--list", "BookmarksMenu / Gaming")
    assert exporter.run(scope) == 0
    table = capsys.readouterr().out
    assert "Subfolders" in table and "Console" in table and "Satisfactory" not in table
    assert exporter.run([*scope, "--tree", "--folders-only"]) == 0
    shallow = capsys.readouterr().out
    assert "Console" in shallow and "Satisfactory" not in shallow and "Game hub" not in shallow
    assert exporter.run([*scope, "--all"]) == 0
    deep = capsys.readouterr().out
    assert "Satisfactory" in deep and "Game hub" not in deep and "Factory" not in deep


def test_export_writes_only_selected_folder_and_escapes_html(source: Path, tmp_path: Path) -> None:
    output = tmp_path / "exports" / "gaming.html"
    assert exporter.run(args(source, "--list", "BookmarksMenu", "/", "Gaming", "--export", str(output))) == 0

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
    assert exporter.run(args(source, "--list", "--export", "--output", str(output))) == 0
    html = output.read_text(encoding="utf-8")
    assert 'ADD_DATE="1735689600">Game hub</A>' in html  # 2025-01-01 00:00 UTC
    assert "Elsewhere" in html


def test_export_without_path_uses_sandboxed_dated_output(source: Path, tmp_path: Path) -> None:
    assert exporter.run(args(source, "--list", "BookmarksMenu", "/", "Gaming", "--export")) == 0
    outputs = list(tmp_path.glob("Gaming-*.html"))
    assert len(outputs) == 1
    assert "<H3>Gaming</H3>" in outputs[0].read_text(encoding="utf-8")


def test_search_export_requires_one_folder_and_writes_only_that_folder(
    source: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    output = tmp_path / "matched.html"
    assert exporter.run(args(source, "--search", "Gaming", "--export", str(output))) == 0
    html = output.read_text(encoding="utf-8")
    assert "<H3>Gaming</H3>" in html
    assert "Retro Gaming" not in html
    assert "Export complete" in capsys.readouterr().out

    ambiguous = tmp_path / "ambiguous.html"
    with pytest.raises(exporter.CliError, match="one unique"):
        exporter.run(args(source, "--search", "gam", "--export", str(ambiguous)))
    assert not ambiguous.exists()
    matches = capsys.readouterr().out
    assert "BookmarksMenu / Gaming" in matches and "BookmarksMenu / Retro Gaming" in matches


def test_export_refuses_to_overwrite_source(source: Path) -> None:
    original = source.read_bytes()
    with pytest.raises(exporter.CliError, match="source plist"):
        exporter.run(args(source, "--list", "--export", "-o", str(source)))
    assert source.read_bytes() == original


@pytest.mark.parametrize(
    "options",
    [
        ("--tree",),
        ("--list", "--folders-only"),
        ("--list", "--output", "out.html"),
    ],
)
def test_invalid_option_combinations_are_rejected(source: Path, options: tuple[str, ...]) -> None:
    with pytest.raises(SystemExit) as error:
        exporter.run(args(source, *options))
    assert error.value.code == 2


def test_export_rejects_conflicting_output_paths(source: Path, tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as error:
        exporter.run(
            args(source, "--list", "--export", str(tmp_path / "one.html"), "--output", str(tmp_path / "two.html"))
        )
    assert error.value.code == 2


def test_missing_and_invalid_sources_report_cli_errors(tmp_path: Path) -> None:
    missing = tmp_path / "missing.plist"
    with pytest.raises(exporter.CliError, match="was not found"):
        exporter.load_bookmarks(missing)

    invalid = tmp_path / "invalid.plist"
    invalid.write_bytes(b"not a plist")
    with pytest.raises(exporter.CliError, match="Could not read"):
        exporter.load_bookmarks(invalid)
