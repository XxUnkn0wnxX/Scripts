from __future__ import annotations

import json
import os
import plistlib
import re
import subprocess
import sys
from pathlib import Path

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "shell/fetch-ios-pkgs.zsh"
ZSH_PATH = os.environ.get("FETCH_IOS_PKGS_ZSH", "/bin/zsh")

if sys.platform != "darwin" or not Path("/usr/bin/osascript").is_file():
    pytest.skip("fetch-ios-pkgs tests require macOS osascript", allow_module_level=True)
if not Path(ZSH_PATH).is_file():
    pytest.skip(f"fetch-ios-pkgs tests require zsh at {ZSH_PATH}", allow_module_level=True)
assert SCRIPT_PATH.is_file(), f"Missing script: {SCRIPT_PATH}"


COMPARE_COMMAND = r'''
curl() { return 97; }
sudo() { return 98; }
source "$1" || exit $?
# Keep the source guard fail-closed through the comparison call too.
curl() { return 97; }
sudo() { return 98; }
read_catalog_data compare "$2" "$3" "$4"
'''


def _package(
    role: str = "CoreTypes",
    *,
    version: str = "1.0.0.0.1792217672",
    bundles: list[dict[str, str]] | None = None,
) -> dict:
    package_name = {
        "CoreTypes": "CoreTypes",
        "MobileDevice": "MobileDeviceOnDemand",
        "AppleKIS": "AppleKIS",
    }[role]
    return {
        "role": role,
        "id": f"com.apple.pkg.{package_name}.2000A47",
        "version": version,
        "bundles": bundles or [],
    }


def _run_compare(
    tmp_path: Path,
    packages: list[dict],
    *,
    receipts: dict[str, bytes | dict] | None = None,
    bundle_plists: dict[str, bytes | dict] | None = None,
) -> subprocess.CompletedProcess[str]:
    selection = tmp_path / "selection.json"
    receipt_dir = tmp_path / "receipts"
    host_root = tmp_path / "host"
    receipt_dir.mkdir()
    selection.write_text(json.dumps({"packages": packages}), encoding="utf-8")
    host_root.mkdir()

    for filename, contents in (receipts or {}).items():
        path = receipt_dir / f"{filename}.plist"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(contents if isinstance(contents, bytes) else plistlib.dumps(contents))
    for path, contents in (bundle_plists or {}).items():
        target = host_root / path.lstrip("/")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(contents if isinstance(contents, bytes) else plistlib.dumps(contents))

    env = {
        "PATH": "/usr/bin:/bin:/usr/sbin:/sbin",
        "LC_ALL": "C",
        "HOME": str(host_root),
        "TMPDIR": str(tmp_path),
    }
    result = subprocess.run(
        [
            ZSH_PATH,
            "-f",
            "-c",
            COMPARE_COMMAND,
            "fetch-ios-pkgs-test",
            str(SCRIPT_PATH),
            str(selection),
            str(receipt_dir),
            str(host_root),
        ],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    # JXA validation errors exit 1. A signal or a crashed subprocess must fail the test.
    assert result.returncode in (0, 1), result.stderr
    return result


def _assert_action(result: subprocess.CompletedProcess[str], role: str, action: str) -> None:
    output = result.stdout + result.stderr
    assert re.search(rf"\b{re.escape(role)}\b.*\b{re.escape(action)}\b", output, re.I), output


@pytest.mark.parametrize(
    ("installed", "selected"),
    [
        ("1.0.0.0.1.1772003596", "1.0.0.0.1792217672"),
        ("1.0.0.0.1.1772003596", "1.0.0.0.1.1792217672"),
    ],
    ids=["historical-package-version", "historical-build-suffix"],
)
def test_older_real_world_receipt_build_is_an_upgrade(
    tmp_path: Path, installed: str, selected: str
) -> None:
    package = _package(version=selected)
    previous_id = "com.apple.pkg.CoreTypes.1940D10"
    result = _run_compare(
        tmp_path,
        [package],
        receipts={
            previous_id: {
                "pkgid": previous_id,
                "pkg-version": installed,
            }
        },
    )

    assert result.returncode == 0, result.stderr or result.stdout
    _assert_action(result, "CoreTypes", "upgrade")


@pytest.mark.parametrize(
    ("installed", "selected", "action"),
    [
        ("1.0.0.0.9.999999999", "1.0.0.0.10.1000000000", "upgrade"),
        ("1.0.0.0.10.1000000000", "1.0.0.0.9.999999999", "downgrade"),
        ("1.9007199254740993", "1.9007199254740992", "downgrade"),
        ("1.0000008", "1.8.0", "reinstall"),
    ],
)
def test_version_components_compare_as_large_numbers(
    tmp_path: Path, installed: str, selected: str, action: str
) -> None:
    package = _package(version=selected)
    result = _run_compare(
        tmp_path,
        [package],
        receipts={package["id"]: {"pkgid": package["id"], "pkg-version": installed}},
    )

    _assert_action(result, "CoreTypes", action)
    assert (result.returncode != 0) is (action == "downgrade")


def test_equal_receipt_version_is_reinstall(tmp_path: Path) -> None:
    package = _package()
    result = _run_compare(
        tmp_path,
        [package],
        receipts={package["id"]: {"pkgid": package["id"], "pkg-version": package["version"]}},
    )

    assert result.returncode == 0, result.stderr or result.stdout
    _assert_action(result, "CoreTypes", "reinstall")


def test_missing_receipt_is_install_and_unrelated_receipt_is_ignored(tmp_path: Path) -> None:
    package = _package()
    unrelated_id = "com.apple.pkg.UnrelatedFamily.2000A47"
    result = _run_compare(
        tmp_path,
        [package],
        receipts={unrelated_id: {"pkgid": unrelated_id, "pkg-version": "99.0"}},
    )

    assert result.returncode == 0, result.stderr or result.stdout
    _assert_action(result, "CoreTypes", "install")


@pytest.mark.parametrize(
    "receipt",
    [
        b"not a plist",
        {"pkgid": "com.apple.pkg.SomeOtherReceipt.2000A47", "pkg-version": "1.0"},
        {"pkgid": "com.apple.pkg.CoreTypes.2000A47", "pkg-version": "not-a-version"},
    ],
    ids=["malformed-plist", "mismatched-id", "malformed-version"],
)
def test_uncertain_receipt_fails_closed(tmp_path: Path, receipt: bytes | dict) -> None:
    package = _package()
    result = _run_compare(tmp_path, [package], receipts={package["id"]: receipt})

    assert result.returncode != 0
    assert "CoreTypes" in result.stdout + result.stderr


def test_any_active_downgrade_makes_comparison_fail(tmp_path: Path) -> None:
    core = _package("CoreTypes", version="1.0.0.0.9")
    mobile = _package("MobileDevice", version="2.0.0")
    result = _run_compare(
        tmp_path,
        [core, mobile],
        receipts={
            core["id"]: {"pkgid": core["id"], "pkg-version": "1.0.0.0.10"},
        },
    )

    assert result.returncode != 0
    _assert_action(result, "CoreTypes", "downgrade")
    _assert_action(result, "MobileDevice", "install")


@pytest.mark.parametrize(
    "bundle_path",
    [
        "/System/Library/PrivateFrameworks/MobileDevice.framework/Versions/A/Resources/Info.plist",
        "/Library/Apple/System/Library/PrivateFrameworks/MobileDevice.framework/Versions/A/Resources/Info.plist",
    ],
    ids=["system", "relocated-library-apple"],
)
def test_newer_bundle_version_fails_as_downgrade(tmp_path: Path, bundle_path: str) -> None:
    package = _package(
        "MobileDevice",
        version="1860.49.2",
        bundles=[
            {
                "identifier": "com.apple.mobiledevice",
                "version": "1860.49.2",
                "path": bundle_path.removeprefix("/Library/Apple"),
            }
        ],
    )
    result = _run_compare(
        tmp_path,
        [package],
        bundle_plists={bundle_path: {"CFBundleIdentifier": "com.apple.mobiledevice", "CFBundleVersion": "1860.50.0"}},
    )

    assert result.returncode != 0
    _assert_action(result, "MobileDevice", "downgrade")


@pytest.mark.parametrize(
    "bundle_path",
    [
        "/System/Library/PrivateFrameworks/MobileDevice.framework/Versions/A/Resources/Info.plist",
        "/Library/Apple/System/Library/PrivateFrameworks/MobileDevice.framework/Versions/A/Resources/Info.plist",
    ],
    ids=["system", "relocated-library-apple"],
)
def test_malformed_bundle_version_fails_closed(tmp_path: Path, bundle_path: str) -> None:
    package = _package(
        "MobileDevice",
        version="1860.49.2",
        bundles=[
            {
                "identifier": "com.apple.mobiledevice",
                "version": "1860.49.2",
                "path": bundle_path.removeprefix("/Library/Apple"),
            }
        ],
    )
    result = _run_compare(tmp_path, [package], bundle_plists={bundle_path: b"not a plist"})

    assert result.returncode != 0
    assert "MobileDevice" in result.stdout + result.stderr


def test_history_includes_other_builds_and_legacy_family_without_matching_unrelated_ids(tmp_path: Path):
    selected = _package("MobileDevice", version="1.0.0.0.1792217672")
    versions = {
        "com.apple.pkg.MobileDeviceOnDemand.1900A22": "1.0.0.0.1.1755912268",
        "com.apple.pkg.MobileDeviceOnDemand.2000A47": selected["version"],
        "com.apple.pkg.MobileDeviceSU2.2100A01": "1.0.0.0.1.1800000000",
        "com.apple.pkg.MobileDeviceDevelopment": "99.0",
    }
    result = _run_compare(
        tmp_path, [selected],
        receipts={key: {"pkgid": key, "pkg-version": value} for key, value in versions.items()},
    )
    assert result.returncode != 0
    _assert_action(result, "MobileDevice", "downgrade")
    assert "1.0.0.0.1.1800000000" in result.stderr


def test_inactive_kis_cannot_block_the_pair_but_active_kis_can(tmp_path: Path):
    kis = _package("AppleKIS")
    receipts = {kis["id"]: {"pkgid": kis["id"], "pkg-version": "1.0.0.0.1800000000"}}
    for active in (False, True):
        folder = tmp_path / str(active)
        folder.mkdir()
        components = [_package("CoreTypes"), _package("MobileDevice")]
        if active:
            components.append(kis)
        result = _run_compare(folder, components, receipts=receipts)
        assert (result.returncode != 0) is active
        if active:
            _assert_action(result, "AppleKIS", "downgrade")


def test_installed_bundle_without_version_evidence_is_not_treated_as_absent(tmp_path: Path):
    name = "/System/Library/PrivateFrameworks/RemotePairing.framework"
    bundle = {"identifier": "com.apple.RemotePairing", "version": "280.0.12",
              "path": name + "/Versions/A/Resources/Info.plist"}
    result = _run_compare(
        tmp_path, [_package("MobileDevice", bundles=[bundle])],
        bundle_plists={name + "/Versions/B/Resources/Info.plist": {"CFBundleVersion": "999"}},
    )
    assert result.returncode != 0
    assert "no readable version" in result.stderr


@pytest.mark.parametrize("newer_first", (True, False))
def test_incomparable_history_cannot_hide_newer_installed_build(tmp_path: Path, newer_first: bool):
    versions = ["1.0.0.0.1.1800000000", "1.0.0.0.2.0"]
    if not newer_first:
        versions.reverse()
    receipts = {}
    for index, version in enumerate(versions):
        key = f"com.apple.pkg.CoreTypes.2000A{index}"
        receipts[key] = {"pkgid": key, "pkg-version": version}
    result = _run_compare(tmp_path, [_package()], receipts=receipts)
    assert result.returncode == 1
    assert "Incomparable receipt versions" in result.stderr
    assert "1.0.0.0.1.1800000000 is newer" in result.stderr
    _assert_action(result, "CoreTypes", "downgrade")


def test_unknown_timestamp_layout_blocks_without_other_receipts(tmp_path: Path):
    package = _package()
    receipt = {"pkgid": package["id"], "pkg-version": "1.0.0.0.2.1800000000"}
    result = _run_compare(tmp_path, [package], receipts={package["id"]: receipt})
    assert result.returncode == 1
    assert "Incomparable receipt versions" in result.stderr


def test_newer_secondary_framework_vetoes_equal_receipts_and_older_history(tmp_path: Path):
    bundle = {
        "identifier": "com.apple.RemotePairing",
        "version": "280.0.12",
        "path": "/System/Library/PrivateFrameworks/RemotePairing.framework/Versions/A/Resources/Info.plist",
    }
    mobile = _package("MobileDevice", bundles=[bundle])
    old = "com.apple.pkg.MobileDeviceSU2.1560A34"
    installed = {"CFBundleIdentifier": bundle["identifier"], "CFBundleVersion": "280.0.13"}
    result = _run_compare(
        tmp_path, [mobile],
        receipts={
            old: {"pkgid": old, "pkg-version": "1.0.0.0.1.1653670824"},
            mobile["id"]: {"pkgid": mobile["id"], "pkg-version": mobile["version"]},
        },
        bundle_plists={"/Library/Apple" + bundle["path"]: installed},
    )
    assert result.returncode == 1
    _assert_action(result, "MobileDevice", "downgrade")
    assert "RemotePairing 280.0.13 is newer" in result.stderr
