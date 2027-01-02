from __future__ import annotations

import hashlib
import json
import os
import plistlib
import re
import shlex
import signal
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from xml.sax.saxutils import escape

import pytest


REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT_PATH = REPO_ROOT / "shell/fetch-ios-pkgs.zsh"
ZSH_PATH = os.environ.get("FETCH_IOS_PKGS_ZSH", "/bin/zsh")

if sys.platform != "darwin" or not Path("/usr/bin/osascript").is_file():
    pytest.skip("fetch-ios-pkgs tests require macOS osascript", allow_module_level=True)
if not Path(ZSH_PATH).is_file():
    pytest.skip(f"fetch-ios-pkgs tests require zsh at {ZSH_PATH}", allow_module_level=True)
assert SCRIPT_PATH.is_file(), f"Missing script: {SCRIPT_PATH}"


UTC = timezone.utc
RELEASE_LOOKUP = "https://gdmf.apple.com/v2/pmv"
CATALOG_TEMPLATE = "https://swscan.apple.com/content/catalogs/others/index-{}.merged-1.sucatalog"


def _release_list(*versions: str) -> str:
    return json.dumps({"PublicAssetSets": {"macOS": [{"ProductVersion": v} for v in versions]}})


def _shell_quote(value: Path | str) -> str:
    return shlex.quote(str(value))


def _run_zsh(body: str, *, cwd: Path, home: Path | None = None) -> subprocess.CompletedProcess[str]:
    env = {"PATH": os.environ.get("PATH", ""), "LC_ALL": "C"}
    isolated_home = home or cwd / "home"
    isolated_home.mkdir(parents=True, exist_ok=True)
    env["HOME"] = str(isolated_home)
    tmpdir = cwd / "tmp"
    tmpdir.mkdir(exist_ok=True)
    env["TMPDIR"] = str(tmpdir)
    command = f"""
# Keep source-time guard functions in case a future script changes call timing.
curl() {{ return 97; }}
sudo() {{ return 98; }}
source {_shell_quote(SCRIPT_PATH)}
# Fail closed if a test path reaches a low-level service call without a mock.
curl() {{ return 97; }}
sudo() {{ return 98; }}
install_lock_path() {{ print -r -- "$TMPDIR/installation.lock"; }}
receipt_database() {{ return 97; }}
usbmuxd_launchctl() {{ return 96; }}
set +e
{body}
"""
    args = [ZSH_PATH, "-f", "-c", command]
    with subprocess.Popen(
        args,
        cwd=cwd,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    ) as process:
        try:
            stdout, stderr = process.communicate(timeout=30)
        except subprocess.TimeoutExpired as error:
            # A stuck shell child can retain the capture pipes after its parent
            # exits. Terminate only this test's isolated process group.
            os.killpg(process.pid, signal.SIGKILL)
            stdout, stderr = process.communicate()
            raise subprocess.TimeoutExpired(args, 30, output=stdout, stderr=stderr) from error
        return subprocess.CompletedProcess(args, process.returncode, stdout, stderr)


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0, second: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, second)


def _iso_seconds(value: datetime) -> str:
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _product(post_date: datetime | str | None, urls: list[str], *, extra: dict | None = None) -> dict:
    product: dict = {}
    if extra:
        product.update(extra)
    product["Packages"] = [{"URL": url} for url in urls]
    if post_date is not None:
        product["PostDate"] = post_date
    return product


def _package_kind(url: str) -> str | None:
    name = Path(urlparse(url).path).name
    if name == "CoreTypes.pkg":
        return "CoreTypes"
    if name == "AppleKIS.pkg":
        return "AppleKIS"
    if name.startswith("MobileDevice") and name.endswith(".pkg"):
        return "MobileDeviceOnDemand" if name != "MobileDeviceSU2.pkg" else "MobileDeviceSU2"
    return None


def _distribution(packages: list[dict], *, minimum: str = "10.11.4", maximum: str | None = None,
                  architectures: str = "x86_64,arm64", kis_minimum: str | None = "13.0") -> str:
    refs = []
    seen = set()
    build = "1560A34" if any(_package_kind(item["URL"]) == "MobileDeviceSU2" for item in packages) else "2000A47"
    for package in packages:
        url = package["URL"]
        kind = _package_kind(url)
        if not kind or kind in seen:
            continue
        seen.add(kind)
        name = Path(urlparse(url).path).name
        active = ' active="Script1(my.target.mountpoint)"' if kind == "AppleKIS" and kis_minimum is not None else ""
        refs.append(f'<pkg-ref id="com.apple.pkg.{kind}.{build}" auth="Root" '
                    f'packageIdentifier="com.apple.pkg.{kind}.{build}"{active}>{escape(name)}</pkg-ref>')
    upper = (f"if (!myTargetSystemVersion || system.compareVersions(myTargetSystemVersion.ProductVersion, '{maximum}') &gt; 0) "
             f"{{ my.result.message = system.localizedStringWithFormat('ERROR_25CBFE41C7', '{maximum}'); my.result.type = 'Fatal'; return false; }}" if maximum else "")
    kis_script = f'''function Script1(prefix) {{
 if (system.compareVersions(system.version.ProductVersion, {kis_minimum}) &gt;= 0) {{ return true; }}
 return false;
}}''' if "AppleKIS" in seen and kis_minimum is not None else ""
    return f'''<?xml version="1.0" encoding="UTF-8"?>
<installer-gui-script minSpecVersion="1">
  <options hostArchitectures="{architectures}" customize="never"/>
  <volume-check script="VolumeCheck()"/>
  <platforms><client arch="i386"/><server arch="i386"/></platforms>
  <choices-outline><line choice="su"/></choices-outline>
  <choice id="su" start_selected="true" visible="Plist0(my.target.mountpoint)">{''.join(refs)}</choice>
  <script>
function VolumeCheck(prefix) {{
 var myTargetSystemVersion = (my.target.systemVersion || system.files.plistAtPath(my.target.mountpoint + "/System/Library/CoreServices/SystemVersion.plist"));
 if (!myTargetSystemVersion || system.compareVersions(myTargetSystemVersion.ProductVersion, '{minimum}') &lt; 0) {{ my.result.message = system.localizedStringWithFormat('ERROR_B85E600482', '{minimum}'); my.result.type = 'Fatal'; return false; }}
 {upper}
 return true;
}}
function Plist0(prefix) {{
 var plist = system.files.plistAtPath(prefix + '/System/Library/PrivateFrameworks/MobileDevice.framework/Versions/A/Resources/Info.plist');
 if (!plist) {{ return true; }}
 var plistKeyValue = plist['CFBundleVersion'];
 if (!plistKeyValue) {{ return true; }}
 if (system.compareVersions(plistKeyValue, '1860.49.2') &gt;= 0) {{ return false; }}
 return true;
}}
{kis_script}
  </script>
</installer-gui-script>'''


def _metadata(kind: str, build: str = "2000A47") -> str:
    bundles = {
        "CoreTypes": '<bundle path="./System/Library/CoreServices/CoreTypes.bundle/Contents/Library/MobileDevices.bundle" id="com.apple.MobileDevices" CFBundleVersion="1860.49.2"/>',
        "MobileDeviceOnDemand": '<bundle path="./System/Library/PrivateFrameworks/AirTrafficHost.framework/Versions/A" id="com.apple.AirTrafficHost" CFBundleVersion="4026.110.1"/>',
        "MobileDeviceSU2": '<bundle path="./System/Library/PrivateFrameworks/AirTrafficHost.framework/Versions/A" id="com.apple.AirTrafficHost" CFBundleVersion="4026.110.1"/>',
        "AppleKIS": '<bundle path="./Library/Apple/System/Library/PrivateFrameworks/DeviceInterface.framework/Versions/A" id="com.apple.DeviceInterface" CFBundleVersion="1"/><bundle path="./Library/Apple/System/Library/PrivateFrameworks/DeviceInterfaceClient.framework/Versions/A" id="com.apple.AppleDeviceInterfaceClient" CFBundleVersion="1"/>',
    }.get(kind, "")
    return (f'<pkg-info identifier="com.apple.pkg.{kind}.{build}" version="1.0.0.0.1792217672">'
            f'<bundle-version>{bundles}</bundle-version></pkg-info>')


def _write_catalog(
    path: Path,
    products: dict[str, dict] | None = None,
    *,
    minified: bool = False,
    binary: bool = False,
    raw: bytes | None = None,
) -> Path:
    if raw is not None:
        path.write_bytes(raw)
        return path
    # URL map is private to this test directory; curl below only copies these files.
    transfers: dict[str, str] = {}
    for product_id, product in (products or {}).items():
        packages = product.get("Packages", [])
        build = "1560A34" if any(_package_kind(item["URL"]) == "MobileDeviceSU2" for item in packages) else "2000A47"
        dist_url = f"https://swdist.apple.com/{product_id}.dist"
        dist_path = path.parent / f"{path.stem}-{product_id}.dist"
        dist_path.write_text(_distribution(packages), encoding="utf-8")
        product["Distributions"] = {"English": dist_url}
        transfers[dist_url] = str(dist_path)
        for package in packages:
            url = package["URL"]
            kind = _package_kind(url)
            if not kind:
                continue
            key = hashlib.sha1(url.encode()).hexdigest()
            metadata_url = f"https://swdist.apple.com/{key}.pkm"
            metadata_path = path.parent / f"{key}.pkm"
            metadata_path.write_text(_metadata(kind, build), encoding="utf-8")
            payload = {"CoreTypes": b"core package", "AppleKIS": b"AppleKIS package"}.get(kind, b"mobile package")
            package.update({"MetadataURL": metadata_url, "Size": len(payload), "Digest": hashlib.sha1(payload).hexdigest()})
            transfers[metadata_url] = str(metadata_path)
    (path.parent / (path.name + ".transfers.json")).write_text(json.dumps(transfers), encoding="utf-8")
    data = plistlib.dumps({"Products": products or {}}, fmt=plistlib.FMT_BINARY if binary else plistlib.FMT_XML, sort_keys=False)
    if minified and not binary:
        data = re.sub(rb">\s+<", b"><", data)
    path.write_bytes(data)
    return path


def _transfer_cases(*catalogs: Path) -> str:
    transfers: dict[str, str] = {}
    for catalog in catalogs:
        mapping = catalog.parent / (catalog.name + ".transfers.json")
        if mapping.exists():
            transfers.update(json.loads(mapping.read_text(encoding="utf-8")))
    return "\n".join(f"    {_shell_quote(url)}) cp {_shell_quote(path)} \"$output\"; return $? ;;" for url, path in transfers.items())


def _select(
    catalog: Path,
    *,
    cwd: Path,
    host_version: str = "11.7.11",
    architecture: str = "x86_64",
    extra_catalogs: tuple[Path, ...] = (),
) -> subprocess.CompletedProcess[str]:
    catalogs = (catalog, *extra_catalogs)
    cases = _transfer_cases(*catalogs)
    catalog_args = " ".join(_shell_quote(item) for item in catalogs)
    result = _run_zsh(f'''curl() {{
  local output="" url="" arg
  while (( $# > 0 )); do
    arg="$1"
    if [[ "$arg" == -o ]]; then shift; output="$1"; elif [[ "$arg" == https://* || "$arg" == ftp://* ]]; then url="$arg"; fi
    shift
  done
  case "$url" in
{cases}
  esac
  return 97
}}
select_catalog_product {_shell_quote(cwd)} {_shell_quote(host_version)} {_shell_quote(architecture)} {catalog_args}''', cwd=cwd)
    if result.returncode == 0:
        selection_path = cwd / "selection.json"
        assert selection_path.is_file()
        assert selection_path.stat().st_mode & 0o077 == 0
        assert isinstance(json.loads(selection_path.read_text(encoding="utf-8")), dict)
    return result


def _assert_selection(
    result: subprocess.CompletedProcess[str],
    *,
    product_id: str,
    post_date: datetime,
    core_url: str,
    mobile_url: str,
    mobile_basename: str,
) -> None:
    assert result.returncode == 0, result.stderr or result.stdout
    assert result.stdout.splitlines() == [
        product_id,
        _iso_seconds(post_date),
        core_url,
        mobile_url,
        mobile_basename,
    ]


def _main_fixture(tmp_path: Path) -> dict[str, Path | str]:
    core_url = "https://swcdn.apple.com/actual/core/CoreTypes.pkg?sig=core#fragment"
    mobile_url = (
        "https://swcdn.apple.com/renamed/mobile/MobileDeviceOnDemandPackage.pkg"
        "?sig=mobile#fragment"
    )
    apple_kis_url = "https://swcdn.apple.com/optional/apple/AppleKIS.pkg?sig=kis#fragment"
    catalog_url = "https://swscan.apple.com/DeveloperSeed.plist?seed=27#catalog"
    post_date = _utc(2026, 9, 14, 17, 26, 37)
    catalog = _write_catalog(
        tmp_path / "catalog.plist",
        {
            "142-23719": _product(
                post_date,
                [
                    "https://swcdn.apple.com/metadata/MobileDeviceOnDemandPackage.smd",
                    core_url,
                    apple_kis_url,
                    mobile_url,
                ],
            )
        },
    )
    core_fixture = tmp_path / "core-source.pkg"
    mobile_fixture = tmp_path / "mobile-source.pkg"
    apple_kis_fixture = tmp_path / "apple-kis-source.pkg"
    core_fixture.write_bytes(b"core package")
    mobile_fixture.write_bytes(b"mobile package")
    apple_kis_fixture.write_bytes(b"AppleKIS package")
    return {
        "catalog": catalog,
        "catalog_url": catalog_url,
        "core_url": core_url,
        "mobile_url": mobile_url,
        "apple_kis_url": apple_kis_url,
        "core_fixture": core_fixture,
        "mobile_fixture": mobile_fixture,
        "apple_kis_fixture": apple_kis_fixture,
        "mobile_basename": "MobileDeviceOnDemandPackage.pkg",
    }


def _main_body(
    fixture: dict[str, Path | str],
    trace: Path,
    args: tuple[str, ...] = (),
    *,
    fail_url: str | None = None,
    partial_download: bool = False,
    fail_install_basename: str | None = None,
    fail_restart: bool = False,
    host_version: str = "11.7.11",
    hardware_architecture: str = "x86_64",
    print_install_action: bool = False,
    embedded_mobile: Path | None = None,
    releases: str | None = None,
    public_catalogs: dict[str, Path] | None = None,
    seed_root: Path | None = None,
    extra_mocks: str = "",
) -> str:
    catalog = _shell_quote(fixture["catalog"])
    catalog_url = _shell_quote(fixture["catalog_url"])
    core_url = _shell_quote(fixture["core_url"])
    mobile_url = _shell_quote(fixture["mobile_url"])
    apple_kis_url = _shell_quote(fixture["apple_kis_url"])
    core_fixture = _shell_quote(fixture["core_fixture"])
    mobile_fixture = _shell_quote(fixture["mobile_fixture"])
    apple_kis_fixture = _shell_quote(fixture["apple_kis_fixture"])
    trace_path = _shell_quote(trace)
    seed_mock = (
        f'seed_catalog_root() {{ print -r -- {_shell_quote(seed_root)}; }}'
        if seed_root is not None else 'get_catalog_url() { print -r -- "$CATALOG_URL"; }'
    )
    if releases is None:
        releases = _release_list(host_version)
    if public_catalogs is None:
        family = ".".join(host_version.split(".")[:2 if host_version.startswith("10.") else 1])
        public_catalogs = {family: Path(fixture["catalog"])}
    public_cases = "\n".join(
        f'        {_shell_quote(CATALOG_TEMPLATE.format(key))}) cp {_shell_quote(path)} "$output"; return $? ;;'
        for key, path in public_catalogs.items()
    )
    transfer_cases = _transfer_cases(*dict.fromkeys([Path(fixture["catalog"]), *public_catalogs.values()]))

    def metadata_path(key: str) -> str:
        digest = hashlib.sha1(str(fixture[key]).encode()).hexdigest()
        return _shell_quote(Path(fixture["catalog"]).parent / f"{digest}.pkm")

    core_metadata = metadata_path("core_url")
    mobile_metadata = _shell_quote(embedded_mobile) if embedded_mobile else metadata_path("mobile_url")
    kis_metadata = metadata_path("apple_kis_url")
    fail_url_value = _shell_quote(fail_url or "")
    fail_install_value = _shell_quote(fail_install_basename or "")
    partial_fail = "1" if partial_download else "0"
    fail_restart_status = "77" if fail_restart else "0"
    host_version_value = _shell_quote(host_version)
    hardware_architecture_value = _shell_quote(hardware_architecture)
    print_install_action_value = "1" if print_install_action else "0"
    quoted_args = " ".join(_shell_quote(arg) for arg in args)
    return f"""
TRACE={trace_path}
CATALOG_URL={catalog_url}
CATALOG_FIXTURE={catalog}
CORE_URL={core_url}
CORE_FIXTURE={core_fixture}
MOBILE_URL={mobile_url}
MOBILE_FIXTURE={mobile_fixture}
APPLE_KIS_URL={apple_kis_url}
APPLE_KIS_FIXTURE={apple_kis_fixture}
FAIL_URL={fail_url_value}
FAIL_INSTALL_BASENAME={fail_install_value}
PARTIAL_FAIL={partial_fail}
HOST_VERSION={host_version_value}
HARDWARE_ARCHITECTURE={hardware_architecture_value}
PRINT_INSTALL_ACTION={print_install_action_value}

{seed_mock}
get_kernel_name() {{ print -r -- Darwin; }}
get_macos_name() {{ print -r -- macOS; }}
get_compat_version() {{ print -r -- "$HOST_VERSION"; }}

snapshot_receipts() {{ mkdir -p "$1"; }}
installed_root() {{ print -r -- "$HOME"; }}
package_signature() {{
  print -r -- 'Status: signed Apple Software'
  print -r -- ' 1. Software Update'
  print -r -- ' 2. Apple Software Update Certification Authority'
  print -r -- ' 3. Apple Root CA'
}}
package_digest() {{ /usr/bin/openssl dgst -sha1 -r "$1" | /usr/bin/awk '{{print $1}}'; }}
extract_package_info() {{
  case "$(basename "$1")" in
    CoreTypes.pkg) cp {core_metadata} "$2/PackageInfo" ;;
    AppleKIS.pkg) cp {kis_metadata} "$2/PackageInfo" ;;
    *) cp {mobile_metadata} "$2/PackageInfo" ;;
  esac
}}

get_macos_version() {{
  print -r -- "$HOST_VERSION"
}}

get_hardware_architecture() {{
  print -r -- "$HARDWARE_ARCHITECTURE"
}}

curl() {{
  local output="" url="" arg
  while (( $# > 0 )); do
    arg="$1"
    if [[ "$arg" == "-o" ]]; then
      shift
      (( $# > 0 )) || return 2
      output="$1"
    elif [[ "$arg" == http://* || "$arg" == https://* ]]; then
      url="$arg"
    fi
    shift
  done
  case "$url" in
    {RELEASE_LOOKUP})
      print -r -- "lookup|$url|$output" >> "$TRACE"
      [[ "$FAIL_URL" == "$url" ]] && return 55
      print -rn -- {_shell_quote(releases)} > "$output"
      return $? ;;
    https://swscan.apple.com/content/catalogs/others/index-*.merged-1.sucatalog)
      print -r -- "catalog-public|$url|$output" >> "$TRACE"
      [[ "$FAIL_URL" == ALL_CATALOGS || "$FAIL_URL" == "$url" ]] && return 55
      case "$url" in
{public_cases}
      esac
      return 44 ;;
    https://swdist.apple.com/*) print -r -- "metadata|$url|$output" >> "$TRACE" ;;
    *) print -r -- "curl|$url|$output" >> "$TRACE" ;;
  esac
  if [[ -n "$FAIL_URL" && ( "$url" == "$FAIL_URL" || ( "$FAIL_URL" == ALL_CATALOGS && "$url" == "$CATALOG_URL" ) ) ]]; then
    if (( PARTIAL_FAIL )); then
      print -rn -- partial-download > "$output"
      print -r -- "partial-written|$output" >> "$TRACE"
    fi
    return 55
  fi
  case "$url" in
{transfer_cases}
  esac
  if [[ "$url" == "$CATALOG_URL" ]]; then
    cp "$CATALOG_FIXTURE" "$output"
    return $?
  fi
  if [[ "$url" == "$CORE_URL" ]]; then
    cp "$CORE_FIXTURE" "$output"
    return $?
  fi
  if [[ "$url" == "$MOBILE_URL" ]]; then
    cp "$MOBILE_FIXTURE" "$output"
    return $?
  fi
  if [[ "$url" == "$APPLE_KIS_URL" ]]; then
    cp "$APPLE_KIS_FIXTURE" "$output"
    return $?
  fi
  return 44
}}

install_pkg() {{
  local package_path="$1"
  print -r -- "install|$package_path" >> "$TRACE"
  if (( PRINT_INSTALL_ACTION )); then
    print -r -- "install-action|$package_path"
  fi
  if [[ "$(basename "$package_path")" == "$FAIL_INSTALL_BASENAME" ]]; then
    return 66
  fi
  [[ -f "$package_path" ]]
}}

restart_mobile_services() {{
  print -r -- "restart" >> "$TRACE"
  print -r -- "restart-action"
  return {fail_restart_status}
}}

sudo() {{
  print -r -- "sudo|$*" >> "$TRACE"
  return 99
}}

{extra_mocks}
fetch_ios_pkgs_main {quoted_args}
"""


def _trace_lines(trace: Path) -> list[str]:
    return trace.read_text(encoding="utf-8").splitlines() if trace.exists() else []


def _run_restart(
    tmp_path: Path,
    states: tuple[str, ...],
    *,
    version: str = "15.0",
    arch: str = "arm64",
    verbs: str = "kill kickstart",
    args: tuple[str, ...] = ("--restart",),
    fail: str = "",
    plist: str = "absent",
) -> tuple[subprocess.CompletedProcess[str], list[str]]:
    """Exercise the actual CLI and job parser with no live launchctl or package calls."""
    trace = tmp_path / "service.trace"
    # The snapshot command runs in a pipeline. Keep its cursor outside the child shell.
    (tmp_path / "cursor").write_text("0")
    setup = f"""
TRACE={_shell_quote(trace)}
STATES=({' '.join(_shell_quote(state) for state in states)})
VERBS={_shell_quote(verbs)}
FAIL={_shell_quote(fail)}
PLIST={_shell_quote(plist)}
get_kernel_name() {{ print -r -- Darwin; }}
get_macos_name() {{ print -r -- 'Mac OS X'; }}
get_macos_version() {{ print -r -- {_shell_quote(version)}; }}
get_hardware_architecture() {{ print -r -- {_shell_quote(arch)}; }}
"""
    mocks = r'''
for cmd in get_catalog_url get_public_catalog_keys fetch_apple_file check_installed \
           receipt_database install_pkg curl sudo; do
  functions[$cmd]='print -r -- "unexpected|$0" >> "$TRACE"; return 98'
done
usbmuxd_has_command() {
  print -r -- "probe|$1" >> "$TRACE"
  [[ " $VERBS " == *" $1 "* ]]
}
usbmuxd_sleep() { print -r -- "sleep|$1" >> "$TRACE"; }
usbmuxd_plist_status() {
  print -r -- "plist|$1" >> "$TRACE"
  case "$PLIST:$1" in
    untrusted:*) return 2 ;;
    both:*|old:/System/Library/*) return 0 ;;
    *) return 1 ;;
  esac
}
usbmuxd_launchctl() {
  [[ -d "$TMPDIR/installation.lock" ]] || { print -r -- 'unlocked' >> "$TRACE"; return 99; }
  print -r -- "command|${LAUNCHCTL_CMD[*]}|$*" >> "$TRACE"
  if [[ "$1" != list ]]; then
    print -r -- "change|$*" >> "$TRACE"
    [[ "$FAIL" != "$1" ]]
    return $?
  fi
  local i="$(<cursor)" state
  (( i += 1 ))
  print -r -- "$i" > cursor
  state="${STATES[$i]:-$STATES[-1]}"
  [[ "$state" != bad-header ]] || { print -r -- 'unrecognized output'; return 0; }
  print -r -- 'PID Status Label'
  [[ "$state" != empty ]] || return 0
  print -r -- '987 0 com.apple.usbmuxd.other'
  print -r -- '- 0 example with spaces'
  case "$state" in
    missing) return 0 ;;
    error) print -r -- '456 0 com.apple.usbmuxd'; return 1 ;;
    truncated) print -r -- '-15 com.apple.usbmuxd'; return 0 ;;
    bad-status) print -r -- '123 bogus com.apple.usbmuxd'; return 0 ;;
    malformed) print -r -- 'incomplete'; return 0 ;;
    duplicate) print -r -- '123 0 com.apple.usbmuxd'; state=456 ;;
  esac
  print -r -- "$state -15 com.apple.usbmuxd"
}
'''
    result = _run_zsh(
        setup + mocks + "fetch_ios_pkgs_main " + " ".join(_shell_quote(arg) for arg in args),
        cwd=tmp_path,
    )
    lines = _trace_lines(trace)
    assert not any(line.startswith(("unexpected|", "unlocked")) for line in lines)
    assert not (tmp_path / "home/Downloads").exists()
    assert not any(line.startswith(("change|unload", "change|bootout")) or
                   "-k" in line or "SIGKILL" in line for line in lines)
    assert "Checking Apple software catalogs" not in result.stdout
    assert not (tmp_path / "tmp/installation.lock").exists()
    return result, lines


def _service_changes(lines: list[str]) -> list[str]:
    return [line.split("|", 1)[1] for line in lines if line.startswith("change|")]

def test_source_is_side_effect_free_and_exposes_public_functions(tmp_path: Path):
    home = tmp_path / "home"
    home.mkdir()
    result = _run_zsh(
        'print -r -- "${+functions[select_catalog_product]} ${+functions[get_catalog_url]} '
        '${+functions[fetch_ios_pkgs_main]}"',
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout == "1 1 1\n"
    assert not (home / "Downloads").exists()


def test_seed_parser_strips_gzip_suffix(tmp_path: Path):
    seed = _write_catalog(
        tmp_path / "seed.plist",
        raw=plistlib.dumps(
            {"DeveloperSeed": "https://swscan.apple.com/SeedCatalog.plist.gz"},
            fmt=plistlib.FMT_XML,
        ),
    )
    original = seed.read_bytes()
    result = _run_zsh(f"read_catalog_data seed {_shell_quote(seed)}", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == "https://swscan.apple.com/SeedCatalog.plist\n"
    assert seed.read_bytes() == original


@pytest.mark.parametrize(
    "seed_value",
    (None, "ftp://swscan.apple.com/SeedCatalog.plist", "not a URL"),
)
def test_seed_parser_rejects_missing_or_invalid_developer_seed(tmp_path: Path, seed_value: str | None):
    root = {} if seed_value is None else {"DeveloperSeed": seed_value}
    seed = _write_catalog(
        tmp_path / "invalid-seed.plist",
        raw=plistlib.dumps(root, fmt=plistlib.FMT_XML),
    )
    result = _run_zsh(f"read_catalog_data seed {_shell_quote(seed)}", cwd=tmp_path)
    assert result.returncode != 0


@pytest.mark.parametrize("debug", (False, True))
def test_install_pkg_calls_installer_with_expected_flags_and_stops_on_failure(tmp_path: Path, debug: bool):
    package_path = tmp_path / "CoreTypes.pkg"
    package_path.write_bytes(b"package")
    trace = tmp_path / "installer.trace"
    body = f"""
TRACE={_shell_quote(trace)}
ios_debug={int(debug)}
if (( ios_debug )); then
  ios_log_file=discovery.log
  open_discovery_log "$ios_log_file" || exit 1
  discovery_debug "discovery finished"
fi
fake_installer() {{
  print -r -- "installer|$*" >> "$TRACE"
  print -r -- "installer progress"
  print -ru2 -- "installer diagnostic"
  return ${{FAKE_STATUS:-0}}
}}
INSTALLER_CMD=(fake_installer)
FAKE_STATUS=0
install_pkg {_shell_quote(package_path)}
first_status=$?
FAKE_STATUS=7
install_pkg {_shell_quote(package_path)}
second_status=$?
print -r -- "status|$first_status|$second_status"
"""
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "status|0|1" in result.stdout
    assert result.stdout.count("installer progress") == result.stderr.count("installer diagnostic") == 2
    if debug:
        assert (tmp_path / "discovery.log").read_text() == "[debug] discovery finished\n"
    assert _trace_lines(trace) == [
        f"installer|-verboseR -pkg {package_path} -target /",
        f"installer|-verboseR -pkg {package_path} -target /",
    ]


@pytest.mark.parametrize("flag", ("--help", "-h"))
def test_help_is_side_effect_free(tmp_path: Path, flag: str):
    home = tmp_path / "home"
    home.mkdir()
    result = _run_zsh(
        f"fetch_ios_pkgs_main {_shell_quote(flag)}",
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode == 0, result.stderr
    assert "Usage:" in result.stdout + result.stderr
    assert not (home / "Downloads").exists()


@pytest.mark.parametrize("flag", ("--help", "-h"))
def test_executable_help_smoke_does_not_fetch_or_create_downloads(tmp_path: Path, flag: str):
    home = tmp_path / "home"
    home.mkdir()
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "TMPDIR": str(tmp_path)}
    result = subprocess.run(
        [ZSH_PATH, "-f", str(SCRIPT_PATH), flag],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr
    assert "Usage:" in result.stdout
    assert "--restart        Restart usbmuxd only" in result.stdout
    assert not (home / "Downloads").exists()


@pytest.mark.parametrize("args", (("--unknown",), ("--dry-run", "--download-only")))
def test_executable_invalid_arguments_return_usage_status_without_side_effects(tmp_path: Path, args: tuple[str, ...]):
    home = tmp_path / "home"
    home.mkdir()
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(home), "TMPDIR": str(tmp_path)}
    result = subprocess.run(
        [ZSH_PATH, "-f", str(SCRIPT_PATH), *args],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 2
    assert not (home / "Downloads").exists()


@pytest.mark.parametrize("args", (
    ("--unknown",), ("--dry-run", "--download-only"), ("--restart", "--restart"),
    ("--dry-run", "--restart"), ("--restart", "--download-only"),
))
def test_invalid_cli_arguments_fail_before_network_or_directories(tmp_path: Path, args: tuple[str, ...]):
    home = tmp_path / "home"
    home.mkdir()
    trace = tmp_path / "trace.log"
    body = f"""
TRACE={_shell_quote(trace)}
get_catalog_url() {{ print -r -- https://swscan.apple.com/catalog.plist; }}
curl() {{ print -r -- called >> "$TRACE"; return 99; }}
fetch_ios_pkgs_main {' '.join(_shell_quote(arg) for arg in args)}
"""
    result = _run_zsh(body, cwd=tmp_path, home=home)
    assert result.returncode == 2
    assert not trace.exists()
    assert not (home / "Downloads").exists()


def test_selector_accepts_old_mobiledevice_name(tmp_path: Path):
    post_date = _utc(2026, 8, 1, 2, 3, 4)
    core_url = "https://swcdn.apple.com/old/core/CoreTypes.pkg?old=1#core"
    mobile_url = "https://swcdn.apple.com/old/mobile/MobileDeviceOnDemand.pkg?old=1#mobile"
    catalog = _write_catalog(
        tmp_path / "old.plist",
        {"100-old": _product(post_date, [core_url, mobile_url])},
    )
    _assert_selection(
        _select(catalog, cwd=tmp_path),
        product_id="100-old",
        post_date=post_date,
        core_url=core_url,
        mobile_url=mobile_url,
        mobile_basename="MobileDeviceOnDemand.pkg",
    )


@pytest.mark.parametrize("minified", (False, True))
@pytest.mark.parametrize("date_first", (False, True))
def test_selector_keeps_product_urls_and_date_together_across_key_order_and_xml_format(
    tmp_path: Path, minified: bool, date_first: bool
):
    old_date = _utc(2026, 8, 1, 2, 3, 4)
    new_date = _utc(2026, 9, 14, 17, 26, 37)
    old_core = "https://swcdn.apple.com/old/CoreTypes.pkg"
    old_mobile = "https://swcdn.apple.com/old/MobileDeviceOnDemand.pkg"
    new_core = "https://swcdn.apple.com/new/different/CoreTypes.pkg?token=new#core"
    new_mobile = "https://swcdn.apple.com/new/MobileDeviceOnDemandPackage.pkg?token=new#mobile"
    products = {
        "142-23719": _product(new_date, [new_mobile, "https://swcdn.apple.com/new/AppleKIS.pkg", new_core]),
        "100-old": _product(old_date, [old_core, old_mobile]),
    }
    if date_first:
        products = {key: dict(reversed(list(value.items()))) for key, value in products.items()}
    catalog = _write_catalog(tmp_path / "ordered.plist", products, minified=minified)
    _assert_selection(
        _select(catalog, cwd=tmp_path),
        product_id="142-23719",
        post_date=new_date,
        core_url=new_core,
        mobile_url=new_mobile,
        mobile_basename="MobileDeviceOnDemandPackage.pkg",
    )


def test_selector_deduplicates_identical_package_urls(tmp_path: Path):
    post_date = _utc(2026, 9, 14, 17, 26, 37)
    core_url = "https://swcdn.apple.com/pair/CoreTypes.pkg?same=1#core"
    mobile_url = "https://swcdn.apple.com/pair/MobileDeviceOnDemandPackage.pkg?same=1#mobile"
    catalog = _write_catalog(
        tmp_path / "duplicates.plist",
        {"100-pair": _product(post_date, [mobile_url, core_url, mobile_url, core_url])},
    )
    _assert_selection(
        _select(catalog, cwd=tmp_path),
        product_id="100-pair",
        post_date=post_date,
        core_url=core_url,
        mobile_url=mobile_url,
        mobile_basename="MobileDeviceOnDemandPackage.pkg",
    )


def test_selector_accepts_native_binary_plist(tmp_path: Path):
    post_date = _utc(2026, 9, 14, 17, 26, 37)
    core_url = "https://swcdn.apple.com/binary/CoreTypes.pkg"
    mobile_url = "https://swcdn.apple.com/binary/MobileDeviceOnDemandPackage.pkg"
    catalog = _write_catalog(
        tmp_path / "binary.plist",
        {"100-binary": _product(post_date, [core_url, mobile_url])},
        binary=True,
    )
    _assert_selection(
        _select(catalog, cwd=tmp_path),
        product_id="100-binary",
        post_date=post_date,
        core_url=core_url,
        mobile_url=mobile_url,
        mobile_basename="MobileDeviceOnDemandPackage.pkg",
    )


@pytest.mark.parametrize("ambiguous", ("mobile", "core"))
def test_selector_rejects_ambiguous_differing_urls(tmp_path: Path, ambiguous: str):
    post_date = _utc(2026, 9, 14, 17, 26, 37)
    mobile_one = "https://swcdn.apple.com/a/MobileDeviceOnDemandPackage.pkg"
    mobile_two = "https://swcdn.apple.com/b/MobileDeviceOnDemandPackage.pkg"
    core_one = "https://swcdn.apple.com/a/CoreTypes.pkg"
    core_two = "https://swcdn.apple.com/b/CoreTypes.pkg"
    urls = [mobile_one, core_one]
    if ambiguous == "mobile":
        urls = [mobile_one, core_one, mobile_two]
    else:
        urls = [mobile_one, core_one, core_two]
    catalog = _write_catalog(tmp_path / f"ambiguous-{ambiguous}.plist", {"100-pair": _product(post_date, urls)})
    result = _select(catalog, cwd=tmp_path)
    assert result.returncode != 0
    assert "warning:" in result.stderr.lower()
    assert len(result.stdout.splitlines()) != 5


@pytest.mark.parametrize(
    "products",
    (
        {"100-no-core": _product(_utc(2026, 9, 1), ["https://swcdn.apple.com/MobileDeviceOnDemand.pkg"])},
        {"100-invalid-date": _product("not-a-date", [
            "https://swcdn.apple.com/CoreTypes.pkg",
            "https://swcdn.apple.com/MobileDeviceOnDemand.pkg",
        ])},
        {"100-missing-date": _product(None, [
            "https://swcdn.apple.com/CoreTypes.pkg",
            "https://swcdn.apple.com/MobileDeviceOnDemand.pkg",
        ])},
    ),
)
def test_selector_rejects_missing_or_invalid_product_metadata(tmp_path: Path, products: dict[str, dict]):
    result = _select(_write_catalog(tmp_path / "invalid.plist", products), cwd=tmp_path)
    assert result.returncode != 0
    assert "warning:" in result.stderr.lower()


@pytest.mark.parametrize(
    "raw",
    (
        b"",
        b"not a plist",
        b"<?xml version=\"1.0\"?><plist version=\"1.0\"><dict/></plist>",
        plistlib.dumps({"Products": {}}, fmt=plistlib.FMT_XML),
    ),
)
def test_selector_rejects_empty_malformed_or_productless_catalogs(tmp_path: Path, raw: bytes):
    result = _select(_write_catalog(tmp_path / "bad.plist", raw=raw), cwd=tmp_path)
    assert result.returncode != 0


def test_selector_rejects_non_http_package_urls(tmp_path: Path):
    post_date = _utc(2026, 9, 14)
    catalog = _write_catalog(
        tmp_path / "non-http.plist",
        {
            "100-pair": _product(
                post_date,
                [
                    "ftp://swcdn.apple.com/CoreTypes.pkg",
                    "ftp://swcdn.apple.com/MobileDeviceOnDemand.pkg",
                ],
            )
        },
    )
    result = _select(catalog, cwd=tmp_path)
    assert result.returncode != 0


def test_selector_warns_when_newest_product_is_incomplete_and_uses_valid_pair(tmp_path: Path):
    old_date = _utc(2026, 8, 1)
    core_url = "https://swcdn.apple.com/old/CoreTypes.pkg"
    mobile_url = "https://swcdn.apple.com/old/MobileDeviceOnDemand.pkg"
    catalog = _write_catalog(tmp_path / "incomplete-newest.plist", {
        "new-incomplete": _product(_utc(2026, 9, 14), [
            "https://swcdn.apple.com/new/MobileDeviceOnDemandPackage.pkg",
        ]),
        "old-complete": _product(old_date, [core_url, mobile_url]),
    })
    result = _select(catalog, cwd=tmp_path)
    _assert_selection(result, product_id="old-complete", post_date=old_date,
                      core_url=core_url, mobile_url=mobile_url,
                      mobile_basename="MobileDeviceOnDemand.pkg")
    assert "Skipping" in result.stderr and "new-incomplete" in result.stderr


def test_selector_excludes_metadata_and_applekis_and_uses_exact_path_basename(tmp_path: Path):
    post_date = _utc(2026, 9, 14, 17, 26, 37)
    core_url = "https://swcdn.apple.com/a/deep/CoreTypes.pkg?download=1#core"
    mobile_url = "https://swcdn.apple.com/b/deep/MobileDeviceOnDemandPackage.pkg?download=1#mobile"
    catalog = _write_catalog(
        tmp_path / "packages.plist",
        {
            "100-pair": _product(
                post_date,
                [
                    "https://swcdn.apple.com/meta/MobileDeviceOnDemandPackage.pkm",
                    "https://swcdn.apple.com/meta/MobileDeviceOnDemandPackage.smd",
                    "https://swcdn.apple.com/other/AppleKIS.pkg",
                    core_url,
                    mobile_url,
                ],
            )
        },
    )
    _assert_selection(
        _select(catalog, cwd=tmp_path),
        product_id="100-pair",
        post_date=post_date,
        core_url=core_url,
        mobile_url=mobile_url,
        mobile_basename="MobileDeviceOnDemandPackage.pkg",
    )


@pytest.mark.parametrize("host_version", ("13.0", "14.6.1", "15.0.0", "26.0", "27.0", "28.0"))
def test_selector_includes_same_product_applekis_on_modern_macos(tmp_path: Path, host_version: str):
    post_date = _utc(2026, 9, 14, 17, 26, 37)
    core_url = "https://swcdn.apple.com/core/CoreTypes.pkg"
    mobile_url = "https://swcdn.apple.com/mobile/MobileDeviceOnDemandPackage.pkg"
    apple_kis_url = "https://swcdn.apple.com/apple/AppleKIS.pkg?token=modern#kis"
    catalog = _write_catalog(
        tmp_path / "modern.plist",
        {"100-modern": _product(post_date, [core_url, mobile_url, apple_kis_url])},
    )
    result = _select(catalog, cwd=tmp_path, host_version=host_version)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "100-modern",
        _iso_seconds(post_date),
        core_url,
        mobile_url,
        "MobileDeviceOnDemandPackage.pkg",
        apple_kis_url,
    ]


def test_selector_allows_missing_applekis_on_modern_macos(tmp_path: Path):
    post_date = _utc(2026, 9, 14)
    core_url = "https://swcdn.apple.com/core/CoreTypes.pkg"
    mobile_url = "https://swcdn.apple.com/mobile/MobileDeviceOnDemandPackage.pkg"
    catalog = _write_catalog(
        tmp_path / "modern-no-kis.plist",
        {"100-modern": _product(post_date, [core_url, mobile_url])},
    )
    result = _select(catalog, cwd=tmp_path, host_version="13.0")
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 5


def test_selector_deduplicates_identical_applekis_on_modern_macos(tmp_path: Path):
    post_date = _utc(2026, 9, 14)
    core_url = "https://swcdn.apple.com/core/CoreTypes.pkg"
    mobile_url = "https://swcdn.apple.com/mobile/MobileDeviceOnDemandPackage.pkg"
    apple_kis_url = "https://swcdn.apple.com/apple/AppleKIS.pkg"
    catalog = _write_catalog(
        tmp_path / "modern-duplicate-kis.plist",
        {"100-modern": _product(post_date, [core_url, mobile_url, apple_kis_url, apple_kis_url])},
    )
    result = _select(catalog, cwd=tmp_path, host_version="13.0")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == apple_kis_url
    assert "duplicate package URLs" in result.stderr


@pytest.mark.parametrize(
    "apple_kis_urls",
    (
        [
            "https://swcdn.apple.com/a/AppleKIS.pkg",
            "https://swcdn.apple.com/b/AppleKIS.pkg",
        ],
        ["ftp://swcdn.apple.com/a/AppleKIS.pkg"],
    ),
)
def test_selector_rejects_ambiguous_or_invalid_applekis_on_modern_macos(
    tmp_path: Path, apple_kis_urls: list[str]
):
    post_date = _utc(2026, 9, 14)
    urls = [
        "https://swcdn.apple.com/core/CoreTypes.pkg",
        "https://swcdn.apple.com/mobile/MobileDeviceOnDemandPackage.pkg",
        *apple_kis_urls,
    ]
    result = _select(
        _write_catalog(tmp_path / "modern-invalid-kis.plist", {"100-modern": _product(post_date, urls)}),
        cwd=tmp_path,
        host_version="13.0",
    )
    assert result.returncode != 0


def test_selector_ignores_ambiguous_or_invalid_applekis_on_older_macos(tmp_path: Path):
    post_date = _utc(2026, 9, 14)
    core_url = "https://swcdn.apple.com/core/CoreTypes.pkg"
    mobile_url = "https://swcdn.apple.com/mobile/MobileDeviceOnDemandPackage.pkg"
    catalog = _write_catalog(
        tmp_path / "old-bad-kis.plist",
        {
            "100-old": _product(
                post_date,
                [
                    core_url,
                    mobile_url,
                    "https://swcdn.apple.com/a/AppleKIS.pkg",
                    "https://swcdn.apple.com/b/AppleKIS.pkg",
                    "ftp://swcdn.apple.com/bad/AppleKIS.pkg",
                ],
            )
        },
    )
    result = _select(catalog, cwd=tmp_path, host_version="12.7")
    assert result.returncode == 0, result.stderr
    assert len(result.stdout.splitlines()) == 5


@pytest.mark.parametrize("host_version", ("13", "13.x", "unknown"))
def test_selector_rejects_invalid_host_version(tmp_path: Path, host_version: str):
    post_date = _utc(2026, 9, 14)
    catalog = _write_catalog(
        tmp_path / "invalid-host.plist",
        {
            "100-pair": _product(
                post_date,
                [
                    "https://swcdn.apple.com/core/CoreTypes.pkg",
                    "https://swcdn.apple.com/mobile/MobileDeviceOnDemandPackage.pkg",
                ],
            )
        },
    )
    result = _select(catalog, cwd=tmp_path, host_version=host_version)
    assert result.returncode != 0


def test_selector_ties_choose_ascending_product_id_and_warn(tmp_path: Path):
    post_date = _utc(2026, 9, 14, 17, 26, 37)
    low_core = "https://swcdn.apple.com/low/CoreTypes.pkg"
    low_mobile = "https://swcdn.apple.com/low/MobileDeviceOnDemand.pkg"
    high_core = "https://swcdn.apple.com/high/CoreTypes.pkg"
    high_mobile = "https://swcdn.apple.com/high/MobileDeviceOnDemand.pkg"
    catalog = _write_catalog(
        tmp_path / "tie.plist",
        {
            "200-high": _product(post_date, [high_core, high_mobile]),
            "100-low": _product(post_date, [low_core, low_mobile]),
        },
    )
    result = _select(catalog, cwd=tmp_path)
    _assert_selection(
        result,
        product_id="100-low",
        post_date=post_date,
        core_url=low_core,
        mobile_url=low_mobile,
        mobile_basename="MobileDeviceOnDemand.pkg",
    )
    assert re.search(r"tie|equal|same", result.stderr, re.IGNORECASE)


def _fixture_product(prefix: str, date: datetime, *, kis: bool = True) -> dict:
    urls = [f"https://swcdn.apple.com/{prefix}/CoreTypes.pkg",
            f"https://swcdn.apple.com/{prefix}/MobileDeviceOnDemandPackage.pkg"]
    if kis:
        urls.append(f"https://swcdn.apple.com/{prefix}/AppleKIS.pkg")
    return _product(date, urls)


def test_selector_falls_back_across_catalogs_for_older_compatible_intel_distribution(tmp_path: Path):
    newer = _fixture_product("new", _utc(2026, 10, 1))
    older = _fixture_product("old", _utc(2022, 1, 1), kis=False)
    first = _write_catalog(tmp_path / "seed.plist", {"new": newer})
    second = _write_catalog(tmp_path / "public.plist", {"old": older})
    (tmp_path / "seed-new.dist").write_text(_distribution(newer["Packages"], minimum="13.0"))
    (tmp_path / "public-old.dist").write_text(_distribution(older["Packages"], minimum="10.11.4", maximum="12.7", architectures="x86_64"))
    result = _select(first, cwd=tmp_path, host_version="12.7", extra_catalogs=(second,))
    _assert_selection(result, product_id="old", post_date=_utc(2022, 1, 1),
                      core_url=older["Packages"][0]["URL"], mobile_url=older["Packages"][1]["URL"],
                      mobile_basename="MobileDeviceOnDemandPackage.pkg")
    arm = _select(first, cwd=tmp_path, host_version="12.7", architecture="arm64", extra_catalogs=(second,))
    assert arm.returncode != 0


def test_selector_uses_distribution_kis_threshold_not_host_version_constant(tmp_path: Path):
    product = _fixture_product("threshold", _utc(2026, 9, 1))
    catalog = _write_catalog(tmp_path / "threshold.plist", {"threshold": product})
    (tmp_path / "threshold-threshold.dist").write_text(_distribution(product["Packages"], kis_minimum="15.0"))
    before = _select(catalog, cwd=tmp_path, host_version="14.6")
    after = _select(catalog, cwd=tmp_path, host_version="15.0")
    assert before.returncode == 0, before.stderr
    assert after.returncode == 0, after.stderr
    assert len(before.stdout.splitlines()) == 5
    assert after.stdout.splitlines()[-1] == product["Packages"][2]["URL"]


@pytest.mark.parametrize("damage", ("xml", "unknown-id", "host"))
def test_selector_rejects_bad_newer_distribution_and_uses_older_candidate(tmp_path: Path, damage: str):
    new = _fixture_product("new", _utc(2026, 10, 1))
    old = _fixture_product("old", _utc(2026, 9, 1))
    catalog = _write_catalog(tmp_path / "fallback.plist", {"new": new, "old": old})
    path = tmp_path / "fallback-new.dist"
    if damage == "xml":
        path.write_text("<installer-gui-script>")
    elif damage == "unknown-id":
        path.write_text(path.read_text().replace("com.apple.pkg.MobileDeviceOnDemand.2000A47", "com.apple.pkg.UnknownDevice.2000A47"))
    else:
        data = plistlib.loads(catalog.read_bytes())
        data["Products"]["new"]["Distributions"]["English"] = "https://evil.example.invalid/payload.dist"
        catalog.write_bytes(plistlib.dumps(data))
    result = _select(catalog, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == "old"
    assert ("Maintenance:" in result.stderr) == (damage == "unknown-id")
    if damage == "unknown-id":
        assert "com.apple.pkg.UnknownDevice.2000A47" in result.stderr and "update" in result.stderr


def test_selector_verified_mobile_filename_rename(tmp_path: Path):
    product = _fixture_product("renamed", _utc(2026, 9, 1), kis=False)
    product["Packages"][1]["URL"] = "https://swcdn.apple.com/renamed/MobileDeviceNew.pkg"
    catalog = _write_catalog(tmp_path / "renamed.plist", {"renamed": product})
    result = _select(catalog, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[4] == "MobileDeviceNew.pkg"


@pytest.mark.parametrize("host_version, accepted", (("10.11.3", False), ("10.11.4", True), ("10.12.6", True), ("10.12.7", False)))
def test_legacy_su2_distribution_obeys_both_version_bounds(tmp_path: Path, host_version: str, accepted: bool):
    product = _product(_utc(2022, 1, 1), [
        "https://swcdn.apple.com/legacy/CoreTypes.pkg",
        "https://swcdn.apple.com/legacy/MobileDeviceSU2.pkg",
    ])
    catalog = _write_catalog(tmp_path / "legacy.plist", {"legacy": product})
    (tmp_path / "legacy-legacy.dist").write_text(
        _distribution(product["Packages"], minimum="10.11.4", maximum="10.12.6", architectures="x86_64")
    )
    result = _select(catalog, cwd=tmp_path, host_version=host_version)
    assert (result.returncode == 0) is accepted, result.stderr
    if accepted:
        assert result.stdout.splitlines()[4] == "MobileDeviceSU2.pkg"
    else:
        assert not (tmp_path / "selection.json").exists()


def test_public_catalog_newer_candidate_wins_over_native_candidate(tmp_path: Path):
    native = _fixture_product("native", _utc(2026, 1, 1), kis=False)
    public = _fixture_product("public", _utc(2026, 2, 1), kis=False)
    first = _write_catalog(tmp_path / "native.plist", {"native": native})
    second = _write_catalog(tmp_path / "public.plist", {"public": public})
    result = _select(first, cwd=tmp_path, extra_catalogs=(second,))
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[0] == "public"
    assert result.stdout.splitlines()[2] == public["Packages"][0]["URL"]


def test_same_product_id_with_incomplete_catalog_copy_is_rejected(tmp_path: Path):
    complete = _fixture_product("complete", _utc(2026, 1, 1), kis=False)
    incomplete = _product(_utc(2026, 1, 1), ["https://swcdn.apple.com/incomplete/MobileDeviceOnDemandPackage.pkg"])
    first = _write_catalog(tmp_path / "native.plist", {"same-id": complete})
    second = _write_catalog(tmp_path / "public.plist", {"same-id": incomplete})
    result = _select(first, cwd=tmp_path, extra_catalogs=(second,))
    assert result.returncode != 0
    assert "Discarding conflicting catalog records for same-id" in result.stderr
    assert not (tmp_path / "selection.json").exists()


@pytest.mark.parametrize("damage", ("nested-gate", "nested-choice", "orphan-script", "extra-condition", "doctype", "metadata-url"))
def test_selector_rejects_unrecognized_distribution_and_metadata_inputs(tmp_path: Path, damage: str):
    product = _fixture_product("unsafe", _utc(2026, 9, 1), kis=False)
    catalog = _write_catalog(tmp_path / "unsafe.plist", {"unsafe": product})
    dist = tmp_path / "unsafe-unsafe.dist"
    xml = dist.read_text()
    if damage == "nested-gate":
        xml = xml.replace(
            '<volume-check script="VolumeCheck()"/>',
            '<volume-check script="VolumeCheck()"><allowed-os-versions>'
            '<os-version min="99.0"/></allowed-os-versions></volume-check>',
        )
    elif damage == "nested-choice":
        xml = xml.replace('<line choice="su"/>', '<line choice="su"><line choice="other"/></line>')
    elif damage == "orphan-script":
        xml = xml.replace('</script>', 'function Script1(prefix) { if (system.compareVersions(system.version.ProductVersion, 13.0) &gt;= 0) { return true; } return false; }</script>')
    elif damage == "extra-condition":
        xml = xml.replace(' return true;\n}\nfunction Plist0', ' if (system.version.ProductVersion == "99.0") { return false; }\n return true;\n}\nfunction Plist0', 1)
    elif damage == "doctype":
        xml = xml.replace('<installer-gui-script', '<!DOCTYPE installer-gui-script [<!ENTITY injected "bad">]><installer-gui-script', 1)
    else:
        data = plistlib.loads(catalog.read_bytes())
        data["Products"]["unsafe"]["Packages"][0]["MetadataURL"] = "https://evil.example.invalid/fake.pkm"
        catalog.write_bytes(plistlib.dumps(data))
    dist.write_text(xml)
    result = _select(catalog, cwd=tmp_path)
    assert result.returncode != 0
    assert not (tmp_path / "selection.json").exists()
    if damage in ("nested-gate", "nested-choice", "extra-condition"):
        assert "Maintenance:" in result.stderr and "update" in result.stderr
    if damage == "nested-gate":
        assert "allowed-os-versions" in result.stderr


def test_unconditional_kis_is_selected_on_earlier_macos(tmp_path: Path):
    product = _fixture_product("unconditional", _utc(2026, 9, 1))
    catalog = _write_catalog(tmp_path / "unconditional.plist", {"unconditional": product})
    (tmp_path / "unconditional-unconditional.dist").write_text(_distribution(product["Packages"], kis_minimum=None))
    result = _select(catalog, cwd=tmp_path, host_version="11.7.11")
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines()[-1] == product["Packages"][2]["URL"]


@pytest.mark.parametrize("declaration_version, accepted", (("1.0.0.0.1792217672", True), ("1.0.0.0.1792217673", False)))
def test_optional_package_declaration_must_match_verified_metadata(tmp_path: Path, declaration_version: str, accepted: bool):
    product = _fixture_product("declaration", _utc(2026, 9, 1), kis=False)
    catalog = _write_catalog(tmp_path / "declaration.plist", {"declaration": product})
    dist = tmp_path / "declaration-declaration.dist"
    declaration = f'<pkg-ref id="com.apple.pkg.CoreTypes.2000A47" version="{declaration_version}"/>'
    dist.write_text(dist.read_text().replace('</installer-gui-script>', declaration + '</installer-gui-script>'))
    result = _select(catalog, cwd=tmp_path)
    assert (result.returncode == 0) is accepted, result.stderr
    if accepted:
        assert result.stdout.splitlines()[0] == "declaration"


@pytest.mark.parametrize("blocked_stage", ("receipts", "final-receipts"))
def test_blocked_preflight_never_installs_or_restarts(tmp_path: Path, blocked_stage: str):
    fixture = _main_fixture(tmp_path)
    receipt = tmp_path / "newer-receipt.plist"
    package_id = "com.apple.pkg.CoreTypes.2000A47"
    receipt.write_bytes(plistlib.dumps({"pkgid": package_id, "pkg-version": "1.0.0.0.1792217673"}))
    mocks = f'''snapshot_receipts() {{
  mkdir -p "$1"
  if [[ "${{1:t}}" == {_shell_quote(blocked_stage)} ]]; then
    cp {_shell_quote(receipt)} "$1/{package_id}.plist"
  fi
}}'''
    trace = tmp_path / "blocked.trace"
    result = _run_zsh(_main_body(fixture, trace, extra_mocks=mocks), cwd=tmp_path)
    assert result.returncode != 0
    assert "downgrade" in (result.stdout + result.stderr).lower()
    lines = _trace_lines(trace)
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in lines)
    package_fetches = [line for line in lines if line.startswith("curl|") and ".pkg" in line]
    assert len(package_fetches) == (0 if blocked_stage == "receipts" else 2)
    assert not (tmp_path / "home/Downloads/CoreTypes.pkg").exists()


def test_final_kis_signature_failure_preserves_all_previous_downloads(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    downloads = tmp_path / "home/Downloads"
    downloads.mkdir(parents=True)
    names = ("CoreTypes.pkg", "MobileDeviceOnDemandPackage.pkg", "AppleKIS.pkg")
    for name in names:
        (downloads / name).write_bytes(b"previous " + name.encode())
    signature_mock = '''package_signature() {
  if [[ "${1:t}" == AppleKIS.pkg ]]; then print -r -- "Status: no signature"; return; fi
  print -rl -- 'Status: signed Apple Software' ' 1. Software Update' ' 2. Apple Software Update Certification Authority' ' 3. Apple Root CA'
}'''
    trace = tmp_path / "kis-signature.trace"
    result = _run_zsh(_main_body(fixture, trace, host_version="14.6", extra_mocks=signature_mock), cwd=tmp_path)
    assert result.returncode != 0
    assert "signature" in (result.stdout + result.stderr).lower()
    assert "Package verification failed: AppleKIS.pkg" in result.stderr
    assert any(line.startswith("curl|" + str(fixture["apple_kis_url"])) for line in _trace_lines(trace))
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))
    for name in names:
        assert (downloads / name).read_bytes() == b"previous " + name.encode()


@pytest.mark.parametrize("failure", ("signature", "digest", "identity", "size"))
def test_main_verification_failure_never_installs_or_restarts(tmp_path: Path, failure: str):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "verification.trace"
    mocks = {
        "signature": 'package_signature() { print -r -- "Status: no signature"; }',
        "digest": 'package_digest() { print -r -- 0000000000000000000000000000000000000000; }',
        "identity": """extract_package_info() { print -r -- '<pkg-info identifier="com.apple.pkg.Unexpected.2000A47" version="1.0.0.0.1792217672"/>' > "$2/PackageInfo"; }""",
        "size": '',
    }
    if failure == "size":
        Path(fixture["core_fixture"]).write_bytes(b"wrong-sized payload")
    result = _run_zsh(_main_body(fixture, trace, extra_mocks=mocks[failure]), cwd=tmp_path)
    assert result.returncode != 0
    expected = {"signature": "signature", "digest": "digest mismatch", "identity": "identity and version", "size": "size mismatch"}
    assert expected[failure] in (result.stdout + result.stderr).lower()
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))


@pytest.mark.parametrize("mode", ("--dry-run", "--download-only"))
@pytest.mark.parametrize("installed_version, blocked", (("1.0.0.0.1792217673", True), ("1.0.0.0.1792217672", False)))
def test_main_receipt_comparison_reports_block_and_allows_downloads(
    tmp_path: Path, mode: str, installed_version: str, blocked: bool
):
    fixture = _main_fixture(tmp_path)
    receipt = tmp_path / "receipt.plist"
    package_id = "com.apple.pkg.CoreTypes.2000A47"
    receipt.write_bytes(plistlib.dumps({"pkgid": package_id, "pkg-version": installed_version}))
    mocks = f'snapshot_receipts() {{ mkdir -p "$1"; cp {_shell_quote(receipt)} "$1/{package_id}.plist"; }}'
    trace = tmp_path / "comparison.trace"
    result = _run_zsh(_main_body(fixture, trace, (mode,), extra_mocks=mocks), cwd=tmp_path)
    assert (result.returncode != 0) is (blocked and mode == "--dry-run"), result.stderr + result.stdout
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))
    if mode == "--download-only":
        assert (tmp_path / "home/Downloads/CoreTypes.pkg").read_bytes() == b"core package"
        assert (tmp_path / "home/Downloads/MobileDeviceOnDemandPackage.pkg").read_bytes() == b"mobile package"
    else:
        assert not (tmp_path / "home/Downloads").exists()
        assert "CoreTypes" in result.stdout + result.stderr


def _assert_private_staging_cleaned(lines: list[str]) -> Path:
    lookup = next(line for line in lines if line.startswith("lookup|"))
    staging = Path(lookup.split("|", 2)[2]).parent
    assert staging.parent == Path("/private/tmp") and staging.name.startswith("fetch-ios-pkgs.")
    assert not staging.exists()
    return staging


def test_staging_rejects_unprotected_parents_and_symlinks(tmp_path: Path):
    (tmp_path / "alias").symlink_to("/private/tmp")
    result = _run_zsh('''
staging_parent_is_safe /private/tmp || exit 1
staging_parent_is_safe "$PWD" && exit 2
staging_parent_is_safe "$PWD/alias" && exit 3
staging_parent_is_safe "$PWD/missing" && exit 4
exit 0
''', cwd=tmp_path)
    assert result.returncode == 0, result.stderr


def test_unsafe_staging_stops_before_fetch_or_install(tmp_path: Path):
    trace = tmp_path / "calls"
    body = _main_body(_main_fixture(tmp_path), trace, extra_mocks="staging_parent_is_safe() { return 1; }")
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode != 0 and "private package staging" in result.stderr
    assert not trace.exists() and not (tmp_path / "home/Downloads").exists()


@pytest.mark.parametrize("mode", ("--dry-run", "--download-only", ""))
def test_main_modes_print_selected_urls_and_only_default_installs(tmp_path: Path, mode: str):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / f"{mode or 'default'}.trace"
    home = tmp_path / f"home-{mode or 'default'}"
    home.mkdir()
    args = (mode,) if mode else ()
    result = _run_zsh(_main_body(fixture, trace, args), cwd=tmp_path, home=home)
    assert result.returncode == 0, result.stderr or result.stdout
    assert "[debug]" not in result.stdout + result.stderr and "Maintenance:" not in result.stderr
    output = result.stdout + result.stderr
    assert fixture["core_url"] in output
    assert fixture["mobile_url"] in output
    lines = _trace_lines(trace)
    staging = _assert_private_staging_cleaned(lines)
    assert sum(line.startswith("curl|") for line in lines) == (1 if mode == "--dry-run" else 3)
    assert not any(line.startswith("sudo|") for line in lines)
    downloads = home / "Downloads"
    if mode != "--dry-run":
        assert (downloads / "CoreTypes.pkg").read_bytes() == b"core package"
        assert (downloads / "MobileDeviceOnDemandPackage.pkg").read_bytes() == b"mobile package"
    if mode == "--dry-run":
        assert "administrator password" not in output
        assert "Password is invisible" not in output
        assert not downloads.exists()
        assert not any(line.startswith(("install|", "restart")) for line in lines)
    elif mode == "--download-only":
        assert "administrator password" not in output
        assert "Password is invisible" not in output
        assert (downloads / "CoreTypes.pkg").read_bytes() == b"core package"
        assert (downloads / "MobileDeviceOnDemandPackage.pkg").read_bytes() == b"mobile package"
        assert [line.split("|", 2)[1] for line in lines if line.startswith("curl|")][1:] == [
            str(fixture["mobile_url"]), str(fixture["core_url"])
        ]
        assert not any(line.startswith(("install|", "restart")) for line in lines)
        assert not list(downloads.glob(".fetch-ios-pkgs.*"))
    else:
        if os.geteuid() == 0:
            assert "administrator password" not in output
            assert "Password is invisible" not in output
        else:
            assert "administrator password" in output
            assert "Password is invisible as you type." in output
        assert [Path(line.split("|", 1)[1]).name for line in lines if line.startswith("install|")] == [
            "CoreTypes.pkg",
            "MobileDeviceOnDemandPackage.pkg",
        ]
        installed_paths = [Path(line.split("|", 1)[1]) for line in lines if line.startswith("install|")]
        assert all(path.parent == staging / "packages" for path in installed_paths)
        assert all(downloads not in path.parents for path in installed_paths)
        install_positions = [index for index, line in enumerate(lines) if line.startswith("install|")]
        download_positions = [index for index, line in enumerate(lines) if line.startswith("curl|")][1:]
        assert max(download_positions) < min(install_positions)
        assert lines[-1] == "restart"


def test_normal_install_notice_precedes_first_admin_action_and_lists_selected_packages(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "install-notice.trace"
    home = tmp_path / "install-notice-home"
    home.mkdir()
    result = _run_zsh(
        _main_body(
            fixture,
            trace,
            host_version="14.6.1",
            hardware_architecture="arm64",
            print_install_action=True,
        ),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    output_lines = result.stdout.splitlines()
    first_action = next(index for index, line in enumerate(output_lines) if line.startswith("install-action|"))
    notice_index = output_lines.index("Normal install mode will install these packages into system locations on /:")
    assert notice_index < first_action
    assert output_lines[notice_index + 1 : notice_index + 4] == [
        "  CoreTypes.pkg",
        "  MobileDeviceOnDemandPackage.pkg",
        "  AppleKIS.pkg",
    ]
    service_notice = (
        "Restarting usbmuxd to reload device support; service recovery may ask for an administrator password again."
        if os.geteuid() != 0
        else "Restarting usbmuxd to reload device support."
    )
    service_notice_index = output_lines.index(service_notice)
    restart_action_index = output_lines.index("restart-action")
    assert service_notice_index < restart_action_index
    if os.geteuid() != 0:
        assert "The installer may ask for an administrator password for these changes." in result.stdout
        assert "Password is invisible as you type." in result.stdout
        assert output_lines.count("Password is invisible as you type.") == 2
    else:
        assert "administrator password" not in result.stdout


@pytest.mark.parametrize("mode", ("--dry-run", "--download-only", ""))
def test_modern_main_selects_and_processes_applekis_in_order(tmp_path: Path, mode: str):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / f"modern-{mode or 'default'}.trace"
    home = tmp_path / f"modern-home-{mode or 'default'}"
    home.mkdir()
    if mode == "--download-only":
        (home / "Downloads").mkdir()
        for name in ("CoreTypes.pkg", "MobileDeviceOnDemandPackage.pkg", "AppleKIS.pkg"):
            (home / "Downloads" / name).write_bytes(b"previous package")
    args = (mode,) if mode else ()
    result = _run_zsh(
        _main_body(
            fixture,
            trace,
            args,
            host_version="14.6.1",
            hardware_architecture="arm64",
        ),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode == 0, result.stderr or result.stdout
    output = result.stdout + result.stderr
    assert "macOS version: 14.6.1" in output
    assert "Hardware architecture: arm64" in output
    assert fixture["apple_kis_url"] in output
    lines = _trace_lines(trace)
    assert sum(line.startswith("curl|") for line in lines) == (1 if mode == "--dry-run" else 4)
    if mode != "--dry-run":
        assert [line.split("|", 2)[1] for line in lines if line.startswith("curl|")][1:] == [
            str(fixture["mobile_url"]),
            str(fixture["core_url"]),
            str(fixture["apple_kis_url"]),
        ]
        downloads = home / "Downloads"
        assert (downloads / "CoreTypes.pkg").read_bytes() == b"core package"
        assert (downloads / "MobileDeviceOnDemandPackage.pkg").read_bytes() == b"mobile package"
        assert (downloads / "AppleKIS.pkg").read_bytes() == b"AppleKIS package"
    downloads = home / "Downloads"
    if mode == "--dry-run":
        assert not downloads.exists()
        assert not any(line.startswith(("install|", "restart")) for line in lines)
    elif mode == "--download-only":
        assert {path.name for path in downloads.iterdir()} == {
            "CoreTypes.pkg",
            "MobileDeviceOnDemandPackage.pkg",
            "AppleKIS.pkg",
        }
        assert not any(line.startswith(("install|", "restart")) for line in lines)
    else:
        assert [Path(line.split("|", 1)[1]).name for line in lines if line.startswith("install|")] == [
            "CoreTypes.pkg",
            "MobileDeviceOnDemandPackage.pkg",
            "AppleKIS.pkg",
        ]
        install_positions = [index for index, line in enumerate(lines) if line.startswith("install|")]
        download_positions = [index for index, line in enumerate(lines) if line.startswith("curl|")][1:]
        assert max(download_positions) < min(install_positions)
        assert lines[-1] == "restart"


def test_modern_third_download_failure_prevents_install_and_preserves_completed_files(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "modern-kis-failure.trace"
    home = tmp_path / "home"
    downloads = home / "Downloads"
    downloads.mkdir(parents=True)
    (downloads / "CoreTypes.pkg").write_bytes(b"existing core")
    (downloads / "MobileDeviceOnDemandPackage.pkg").write_bytes(b"existing mobile")
    result = _run_zsh(
        _main_body(
            fixture,
            trace,
            fail_url=str(fixture["apple_kis_url"]),
            host_version="15.0.0",
            hardware_architecture="arm64",
        ),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode != 0
    lines = _trace_lines(trace)
    assert [line.split("|", 2)[1] for line in lines if line.startswith("curl|")] == [
        str(fixture["catalog_url"]),
        str(fixture["mobile_url"]),
        str(fixture["core_url"]),
        str(fixture["apple_kis_url"]),
    ]
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in lines)
    assert (downloads / "CoreTypes.pkg").read_bytes() == b"existing core"
    assert (downloads / "MobileDeviceOnDemandPackage.pkg").read_bytes() == b"existing mobile"
    assert not (downloads / "AppleKIS.pkg").exists()
    assert not list(downloads.glob(".fetch-ios-pkgs.*"))


def test_partial_package_download_failure_preserves_prior_files_and_cleans_staging(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "partial-download-failure.trace"
    home = tmp_path / "home"
    downloads = home / "Downloads"
    downloads.mkdir(parents=True)
    (downloads / "CoreTypes.pkg").write_bytes(b"existing core")
    (downloads / "MobileDeviceOnDemandPackage.pkg").write_bytes(b"existing mobile")
    result = _run_zsh(
        _main_body(fixture, trace, fail_url=str(fixture["core_url"]), partial_download=True),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode != 0
    lines = _trace_lines(trace)
    assert [line.split("|", 2)[1] for line in lines if line.startswith("curl|")] == [
        str(fixture["catalog_url"]), str(fixture["mobile_url"]), str(fixture["core_url"])
    ]
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in lines)
    assert any(line.startswith("partial-written|") for line in lines)
    assert (downloads / "CoreTypes.pkg").read_bytes() == b"existing core"
    assert (downloads / "MobileDeviceOnDemandPackage.pkg").read_bytes() == b"existing mobile"
    assert not list(downloads.glob(".fetch-ios-pkgs.*"))


def test_modern_applekis_installer_failure_stops_before_restart(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "modern-kis-install-failure.trace"
    home = tmp_path / "home"
    home.mkdir()
    result = _run_zsh(
        _main_body(
            fixture,
            trace,
            fail_install_basename="AppleKIS.pkg",
            host_version="26.0",
            hardware_architecture="arm64",
        ),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode != 0
    lines = _trace_lines(trace)
    assert sum(line.startswith("curl|") for line in lines) == 4
    assert [Path(line.split("|", 1)[1]).name for line in lines if line.startswith("install|")] == [
        "CoreTypes.pkg",
        "MobileDeviceOnDemandPackage.pkg",
        "AppleKIS.pkg",
    ]
    assert not any(line.startswith(("restart", "sudo|")) for line in lines)


def test_main_host_version_failure_stops_before_catalog_fetch(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "host-version-failure.trace"
    home = tmp_path / "home"
    home.mkdir()
    result = _run_zsh(
        _main_body(fixture, trace, host_version="not-a-version"),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode != 0
    assert "Failed to determine a valid macOS product version." in result.stderr
    assert not trace.exists()
    assert not (home / "Downloads").exists()


def test_main_unsupported_architecture_stops_before_catalog_fetch(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "architecture-failure.trace"
    home = tmp_path / "home"
    home.mkdir()
    result = _run_zsh(
        _main_body(fixture, trace, hardware_architecture="riscv64"),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode != 0
    assert "Failed to determine a supported hardware architecture." in result.stderr
    assert not trace.exists()
    assert not (home / "Downloads").exists()


def test_second_download_failure_stops_before_install_and_preserves_final_files(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "failure.trace"
    home = tmp_path / "home"
    downloads = home / "Downloads"
    downloads.mkdir(parents=True)
    (downloads / "CoreTypes.pkg").write_bytes(b"pre-existing core")
    result = _run_zsh(
        _main_body(fixture, trace, fail_url=str(fixture["core_url"])),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode != 0
    lines = _trace_lines(trace)
    assert [line.split("|", 2)[1] for line in lines if line.startswith("curl|")] == [
        str(fixture["catalog_url"]),
        str(fixture["mobile_url"]),
        str(fixture["core_url"]),
    ]
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in lines)
    assert (downloads / "CoreTypes.pkg").read_bytes() == b"pre-existing core"
    assert not (downloads / "MobileDeviceOnDemandPackage.pkg").exists()
    assert not list(downloads.glob(".fetch-ios-pkgs.*"))


@pytest.mark.parametrize("stage", ("catalog_url", "mobile_url", "invalid_catalog"))
def test_earlier_fetch_or_parse_failure_stops_before_installation(tmp_path: Path, stage: str):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "early-failure.trace"
    if stage == "invalid_catalog":
        Path(fixture["catalog"]).write_bytes(b"not a plist")
        fail_url = None
    else:
        fail_url = "ALL_CATALOGS" if stage == "catalog_url" else str(fixture[stage])
    result = _run_zsh(_main_body(fixture, trace, fail_url=fail_url), cwd=tmp_path)
    assert result.returncode != 0
    lines = _trace_lines(trace)
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in lines)
    _assert_private_staging_cleaned(lines)
    assert not list((tmp_path / "tmp").iterdir())
    downloads = tmp_path / "home/Downloads"
    assert not downloads.exists() or not list(downloads.iterdir())


def test_main_falls_back_to_public_catalog_when_seed_fetch_fails(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "catalog-fallback.trace"
    result = _run_zsh(_main_body(fixture, trace, ("--dry-run",), fail_url=str(fixture["catalog_url"])), cwd=tmp_path)
    assert result.returncode == 0, result.stderr or result.stdout
    assert "142-23719" in result.stdout
    lines = _trace_lines(trace)
    assert any(line.startswith("catalog-public|") for line in lines)
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in lines)


def _public_requests(trace: Path) -> list[str]:
    return [line.split("|")[1] for line in _trace_lines(trace) if line.startswith("catalog-public|")]


@pytest.mark.parametrize(("args", "mode", "filename"), (
    (("--debug",), "install", None),
    (("--debug", "run.log"), "install", "run.log"),
    (("--dry-run", "--debug"), "dry-run", None),
    (("--debug", "check with spaces.txt", "--dry-run"), "dry-run", "check with spaces.txt"),
    (("--debug", "--download-only"), "download-only", None),
    (("--download-only", "--debug", "download.log"), "download-only", "download.log"),
))
def test_debug_traces_discovery_without_changing_the_mode(
    tmp_path: Path, args: tuple[str, ...], mode: str, filename: str | None,
):
    fixture = _main_fixture(tmp_path)
    root = tmp_path / "Seeding.framework"
    seed = root / "Resources/SeedCatalogs.plist"
    seed.parent.mkdir(parents=True)
    seed.write_bytes(plistlib.dumps({
        "DeveloperSeed": fixture["catalog_url"], "PublicSeed": "not-logged", "CustomerSeed": "not-logged",
    }))
    trace = tmp_path / "calls"
    result = _run_zsh(_main_body(fixture, trace, args, seed_root=root), cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "[debug]" not in result.stdout
    assert "Selected product: 142-23719" in result.stdout
    assert "Maintenance:" not in result.stderr
    messages = result.stderr
    if filename:
        log = tmp_path / filename
        assert log.stat().st_mode & 0o777 == 0o600
        messages = log.read_text()
        assert all(line in result.stderr for line in messages.splitlines())
    else:
        assert not list(tmp_path.glob("*.log")) and not list(tmp_path.glob("*.txt"))
    for label in (f"Mode {mode}", "Target macOS 11.7.11 (x86_64)", "SeedCatalogs.plist",
                  "Seed manifest fields:", "DeveloperSeed", "PublicAssetSets.macOS", "Catalog order: 11",
                  "Catalogs downloaded: 2", "seed.plist: candidate", "public-11.plist: repeat",
                  "142-23719.dist", ".pkm", "passed distribution", "Selected 142-23719"):
        assert label in messages
    for secret in ("?seed=", "#catalog", "?sig=", "not-logged", "administrator password"):
        assert secret not in messages
    calls = _trace_lines(trace)
    assert sum(line.startswith("install|") for line in calls) == (2 if mode == "install" else 0)
    assert ("restart" in calls) == (mode == "install")
    assert (tmp_path / "home/Downloads").exists() == (mode != "dry-run")
    assert sum(line.startswith("curl|") for line in calls) == (1 if mode == "dry-run" else 3)
    assert not list((tmp_path / "tmp").iterdir())


def test_debug_overwrites_existing_log_without_changing_other_links(tmp_path: Path):
    prior = tmp_path / "original.txt"
    prior.write_text("previous run\n" * 500)
    prior.chmod(0o644)
    log = tmp_path / "existing log.txt"
    os.link(prior, log)
    body = _main_body(_main_fixture(tmp_path), tmp_path / "calls", ("--debug", log.name, "--dry-run"))
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert log.read_text().startswith("[debug] Mode dry-run") and "previous run" not in log.read_text()
    assert log.stat().st_mode & 0o777 == 0o600
    assert prior.read_text() == "previous run\n" * 500
    assert prior.stat().st_mode & 0o777 == 0o644


def test_debug_failed_replacement_preserves_log_and_stops_before_fetch(tmp_path: Path):
    logs = tmp_path / "logs"
    logs.mkdir()
    log = logs / "previous.log"
    log.write_text("old log")
    trace = tmp_path / "calls"
    body = _main_body(_main_fixture(tmp_path), trace, ("--debug", str(log)),
                      extra_mocks="replace_file() { return 1; }")
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 1 and "Cannot create or replace debug log" in result.stderr
    assert log.read_text() == "old log" and list(logs.iterdir()) == [log]
    assert not trace.exists()


@pytest.mark.parametrize("case", ("fifo", "symlink", "dangling", "directory", "no-parent"))
def test_debug_refuses_unsafe_logs_before_network_or_install(tmp_path: Path, case: str):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "calls"
    target = tmp_path / "prior.txt"
    target.write_text("unchanged")
    log = tmp_path / "output.log"
    if case == "fifo":
        os.mkfifo(log)
    elif case == "symlink":
        log.symlink_to(target)
    elif case == "dangling":
        log.symlink_to(tmp_path / "absent")
    elif case == "directory":
        log.mkdir()
    else:
        log = tmp_path / "missing/output.log"
    result = _run_zsh(_main_body(fixture, trace, ("--debug", str(log))), cwd=tmp_path)
    assert result.returncode != 0 and not trace.exists()
    assert target.read_text() == "unchanged" and not (tmp_path / "absent").exists()
    assert not (tmp_path / "home/Downloads").exists()


@pytest.mark.parametrize(("args", "code"), (
    (("--debug", "never.log", "--help"), 0),
    (("--debug", "never.log", "--debug"), 2),
    (("--debug", "never.log", "--dry-run", "--download-only"), 2),
    (("--debug", "never.log", "--invalid"), 2),
    (("--debug", "unexpected.pkg"), 2),
))
def test_debug_validates_all_arguments_before_creating_logs(tmp_path: Path, args: tuple[str, ...], code: int):
    trace = tmp_path / "calls"
    result = _run_zsh(_main_body(_main_fixture(tmp_path), trace, args), cwd=tmp_path)
    assert result.returncode == code and not trace.exists()
    assert not (tmp_path / "never.log").exists() and not (tmp_path / "unexpected.pkg").exists()
    if code == 0:
        assert "--debug" in result.stdout and "still installs" in result.stdout


def test_debug_reports_new_seed_and_catalog_formats_without_following_unknown_urls(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    root = tmp_path / "Seeding.framework"
    seed = root / "Resources/SeedCatalogs.plist"
    seed.parent.mkdir(parents=True)
    seed.write_bytes(plistlib.dumps({
        "DeveloperSeed": fixture["catalog_url"],
        "FutureSeed": "https://swscan.apple.com/untrusted.plist?secret=value",
        "AnotherManifest": "private-metadata",
    }))
    catalog = _write_catalog(tmp_path / "new.plist", raw=plistlib.dumps({"NextProducts": {}}))
    trace = tmp_path / "calls"
    body = _main_body(fixture, trace, ("--dry-run", "--debug", "evidence.log"),
                      public_catalogs={"11": catalog}, seed_root=root)
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0 and "Selected product: 142-23719" in result.stdout
    log = (tmp_path / "evidence.log").read_text()
    for messages in (log, result.stderr):
        assert "Maintenance:" in messages and "may need an update" in messages
        assert "FutureSeed" in messages and "AnotherManifest" in messages
        assert "no Products dictionary" in messages and "NextProducts" in messages
        assert "private-metadata" not in messages and "secret=value" not in messages
    assert "untrusted.plist" not in trace.read_text()


def test_maintenance_notices_are_visible_without_debug_and_fallback_remains_eligible(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    root = tmp_path / "Seeding.framework"
    seed = root / "Resources/SeedCatalogs.plist"
    seed.parent.mkdir(parents=True)
    seed.write_bytes(plistlib.dumps({"OtherSeed": "unused"}))
    trace = tmp_path / "calls"
    body = _main_body(fixture, trace, ("--dry-run",), seed_root=root,
                      releases='{"PublicAssetSets":{"macOS":{"NextVersion":"99.0"}}}')
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0 and "Selected product: 142-23719" in result.stdout
    assert "Maintenance: SeedCatalogs.plist" in result.stderr
    assert "Maintenance: Apple release metadata" in result.stderr
    assert "[debug]" not in result.stderr and "99.0" not in result.stderr
    assert _public_requests(trace) == [CATALOG_TEMPLATE.format("11")]


def test_debug_logs_terminal_parser_errors_and_deduplicates_seed_aliases(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    root = tmp_path / "Seeding.framework"
    seed = root / "Versions/A/Resources/SeedCatalogs.plist"
    seed.parent.mkdir(parents=True)
    seed.write_bytes(plistlib.dumps({"DeveloperSeed": {"manifest": "ignored"}}))
    (root / "Versions/Current").symlink_to("A")
    (root / "Resources").symlink_to("Versions/Current/Resources")
    public = _write_catalog(tmp_path / "changed.plist", raw=plistlib.dumps({
        "Products": {"new": {"NextPackages": []}},
    }))
    trace = tmp_path / "calls"
    body = _main_body(fixture, trace, ("--debug", "failed.log"), seed_root=root,
                      public_catalogs={"11": public})
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode != 0
    log = (tmp_path / "failed.log").read_text()
    assert log.count("unfamiliar DeveloperSeed value type") == 1
    assert "Missing or invalid DeveloperSeed catalog URL" in log
    assert "no recognised Packages lists" in log
    assert "No complete device support products" in log
    assert not any(line.startswith(("install|", "restart", "sudo|", "curl|")) for line in _trace_lines(trace))


def test_debug_log_includes_the_host_rejection_without_fetching(tmp_path: Path):
    trace = tmp_path / "calls"
    body = _main_body(_main_fixture(tmp_path), trace, ("--debug", "host.txt"), hardware_architecture="unknown")
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode != 0 and not trace.exists()
    assert "Failed to determine a supported hardware architecture." in (tmp_path / "host.txt").read_text()


@pytest.mark.parametrize("field", ("Distributions", "MetadataURL"))
def test_maintenance_reports_changed_product_fields_without_trusting_a_replacement(tmp_path: Path, field: str):
    fixture = _main_fixture(tmp_path)
    catalog = Path(fixture["catalog"])
    data = plistlib.loads(catalog.read_bytes())
    product = data["Products"]["142-23719"]
    if field == "Distributions":
        product["Distributions"] = {"FutureFormat": "https://swdist.apple.com/unknown.dist"}
    else:
        core = next(pkg for pkg in product["Packages"] if "CoreTypes.pkg" in pkg["URL"])
        core["NewManifestURL"] = core.pop("MetadataURL")
    catalog.write_bytes(plistlib.dumps(data))
    trace = tmp_path / "calls"
    result = _run_zsh(_main_body(fixture, trace, ("--debug", "report.txt"),
                                 seed_root=tmp_path / "absent"), cwd=tmp_path)
    log = (tmp_path / "report.txt").read_text()
    assert result.returncode != 0 and "Maintenance:" in log
    assert ("Distributions" if field == "Distributions" else "NewManifestURL") in log
    assert "unknown.dist" not in trace.read_text() and not (tmp_path / "home/Downloads").exists()
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))


def test_debug_log_write_failure_continues_with_console_trace(tmp_path: Path):
    trace = tmp_path / "calls"
    body = _main_body(_main_fixture(tmp_path), trace, ("--debug", "lost.log", "--dry-run"),
                      extra_mocks="open_discovery_log() { exec 3>&-; return 0; }")
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "debug log write failed" in result.stderr and "[debug] Selected 142-23719" in result.stderr
    assert "Maintenance:" not in result.stderr and "Dry run complete" in result.stdout
    assert not (tmp_path / "home/Downloads").exists()


@pytest.mark.parametrize("seed_present", (True, False))
def test_global_discovery_checks_future_public_releases_with_or_without_seed(tmp_path: Path, seed_present: bool):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "global.trace"
    products = {
        "arm-only": _fixture_product("arm", _utc(2030, 3, 1)),
        "new-os": _fixture_product("new-os", _utc(2030, 2, 1)),
        "compatible": _fixture_product("compatible", _utc(2030, 1, 1)),
    }
    future = _write_catalog(tmp_path / "future.plist", products)
    (tmp_path / "future-arm-only.dist").write_text(
        _distribution(products["arm-only"]["Packages"], architectures="arm64")
    )
    (tmp_path / "future-new-os.dist").write_text(
        _distribution(products["new-os"]["Packages"], minimum="13.0")
    )
    empty = _write_catalog(tmp_path / "empty.plist")
    root = tmp_path / "Seeding.framework"
    if seed_present:
        seed = root / "Versions/B/Resources/SeedCatalogs.plist"
        seed.parent.mkdir(parents=True)
        seed.write_bytes(plistlib.dumps({"DeveloperSeed": fixture["catalog_url"]}, fmt=plistlib.FMT_BINARY))
    body = _main_body(
        fixture, trace, ("--dry-run",),
        releases=_release_list("11.7.11", "43.2", "100.0", "43.10", "12.5"),
        public_catalogs={"43": future, "12": empty, "11": empty},
        seed_root=root,
    )
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr or result.stdout
    assert "Selected product: compatible" in result.stdout and "AppleKIS URL:" not in result.stdout
    assert "Unsupported host architecture x86_64" in result.stderr
    assert "Incompatible macOS 11.7.11" in result.stderr
    assert "production catalog 100 unavailable" in result.stderr
    assert "Maintenance:" not in result.stderr
    assert _public_requests(trace) == [CATALOG_TEMPLATE.format(v) for v in ("100", "43", "12", "11")]
    lines = _trace_lines(trace)
    assert sum(line.startswith("lookup|") for line in lines) == 1
    assert [line.split("|")[1] for line in lines if line.startswith("curl|")] == (
        [fixture["catalog_url"]] if seed_present else []
    )
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in lines)
    assert not (tmp_path / "home/Downloads").exists()


@pytest.mark.parametrize("failure", ("unavailable", "malformed", "wrong-platform"))
def test_global_discovery_uses_compat_alias_when_seed_and_lookup_are_unusable(tmp_path: Path, failure: str):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "alias.trace"
    empty = _write_catalog(tmp_path / "empty.plist")
    bad_seed = tmp_path / "Resources/SeedCatalogs.plist"
    bad_seed.parent.mkdir()
    bad_seed.write_bytes(b"malformed seed")
    body = _main_body(
        fixture, trace, ("--dry-run",),
        releases='{"PublicAssetSets":{"iOS":[{"ProductVersion":"51.3"}]}}' if failure == "wrong-platform" else "{",
        fail_url=RELEASE_LOOKUP if failure == "unavailable" else None,
        public_catalogs={"11": empty, "10.16": Path(fixture["catalog"])},
        seed_root=tmp_path, extra_mocks="get_compat_version() { print 10.16; }",
    )
    # The real OS qualifies, while substituting the alias as the target would fail.
    packages = plistlib.loads(Path(fixture["catalog"]).read_bytes())["Products"]["142-23719"]["Packages"]
    (tmp_path / "catalog-142-23719.dist").write_text(_distribution(packages, minimum="11.0"))
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr or result.stdout
    assert "Selected product: 142-23719" in result.stdout and "AppleKIS URL:" not in result.stdout
    assert "Apple release" in result.stderr and "no usable native" in result.stderr
    assert ("Maintenance:" in result.stderr) == (failure == "wrong-platform")
    assert _public_requests(trace) == [CATALOG_TEMPLATE.format(v) for v in ("11", "10.16")]


@pytest.mark.parametrize("seed_present", (False, True))
@pytest.mark.parametrize(("host", "arch", "family", "name"), (
    ("10.11.4", "x86_64", "10.11", "Mac OS X"),
    ("10.12.6", "x86_64", "10.12", "Mac OS X"),
    ("11.0.1", "arm64", "11", "macOS"),
    ("15.8.5", "x86_64", "15", "macOS"),
    ("43.0", "arm64", "43", "macOS"),
))
def test_global_discovery_keeps_host_absent_from_release_list(
    tmp_path: Path, host: str, arch: str, family: str, name: str, seed_present: bool,
):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "host.trace"
    root = tmp_path / "Seeding.framework"
    host_catalog = Path(fixture["catalog"])
    empty = _write_catalog(tmp_path / "empty.plist")
    if seed_present:
        seed = root / "Resources/SeedCatalogs.plist"
        seed.parent.mkdir(parents=True)
        seed.write_bytes(plistlib.dumps({"DeveloperSeed": fixture["catalog_url"]}))
        fixture["catalog"] = empty
    body = _main_body(
        fixture, trace, ("--dry-run",), host_version=host, hardware_architecture=arch,
        releases=_release_list("55.1"),
        public_catalogs={"55": empty, family: host_catalog}, seed_root=root,
        extra_mocks=f"""get_compat_version() {{ return 1; }}
get_macos_name() {{ print -r -- {_shell_quote(name)}; }}""",
    )
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr or result.stdout
    assert ("DeveloperSeed: " in result.stdout) == seed_present
    assert _public_requests(trace) == [CATALOG_TEMPLATE.format(v) for v in ("55", family)]
    assert "Selected product: 142-23719" in result.stdout
    assert ("AppleKIS URL:" in result.stdout) == (family in ("15", "43"))


def test_global_discovery_keeps_a_newer_compatible_seed_on_apple_silicon(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    older = _write_catalog(tmp_path / "public.plist", {"older": _fixture_product("older", _utc(2024, 1, 1))})
    trace = tmp_path / "seed.trace"
    body = _main_body(fixture, trace, ("--dry-run",), host_version="26.1", hardware_architecture="arm64",
                      public_catalogs={"26": older})
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert "Selected product: 142-23719" in result.stdout and "AppleKIS URL:" in result.stdout
    assert _public_requests(trace) == [CATALOG_TEMPLATE.format("26")]


@pytest.mark.parametrize("args", ((), ("--download-only",), ("--dry-run",)))
def test_global_discovery_never_bypasses_host_eligibility(tmp_path: Path, args: tuple[str, ...]):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "blocked.trace"
    product = _fixture_product("legacy", _utc(2026, 9, 1))
    legacy = _write_catalog(tmp_path / "legacy.plist", {"legacy": product})
    (tmp_path / "legacy-legacy.dist").write_text(_distribution(product["Packages"], maximum="10.12.6"))
    body = _main_body(fixture, trace, args, releases=_release_list("10.12.6"),
                      public_catalogs={"10.12": legacy, "11": _write_catalog(tmp_path / "empty.plist")},
                      seed_root=tmp_path / "missing", extra_mocks="get_compat_version() { print 10.12.6; }")
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode != 0 and "Incompatible macOS 11.7.11" in result.stderr
    assert not any(line.startswith(("curl|", "install|", "restart", "sudo|")) for line in _trace_lines(trace))
    assert not (tmp_path / "home/Downloads").exists()


@pytest.mark.parametrize("mock", (
    "get_kernel_name() { print Linux; }",
    "get_kernel_name() { print Darwin; return 1; }",
    "get_macos_name() { print iOS; }",
    "get_macos_name() { return 1; }",
    "get_macos_version() { print 10.012; }",
    "get_macos_version() { print 10.9.5; }",
    "get_macos_version() { print 10.15.7; }\nget_hardware_architecture() { print arm64; }",
))
def test_global_discovery_rejects_unknown_or_inconsistent_hosts_before_fetch(tmp_path: Path, mock: str):
    trace = tmp_path / "bad-host.trace"
    result = _run_zsh(_main_body(_main_fixture(tmp_path), trace, extra_mocks=mock), cwd=tmp_path)
    assert result.returncode != 0 and not trace.exists()
    assert not (tmp_path / "home/Downloads").exists()


def test_public_keys_bound_unique_numeric_families_and_keep_host_and_alias(tmp_path: Path):
    lookup = tmp_path / "releases.json"
    data = json.loads(_release_list(*(f"{i}.1" for i in range(90, 105)), "104.2"))
    data["PublicAssetSets"]["macOS"].extend([
        None, {}, {"ProductVersion": 123}, {"ProductVersion": "110.1/../../bad"},
        {"ProductVersion": "112\n115"}, {"ProductVersion": "119.01"}, {"ProductVersion": "10"},
        {"ProductVersion": "https://example.invalid/200.0"},
    ])
    data["AssetSets"] = {"macOS": [{"ProductVersion": "222.0"}]}
    data["PublicAssetSets"]["iOS"] = [{"ProductVersion": "333.0"}]
    lookup.write_text(json.dumps(data), encoding="utf-8")
    result = _run_zsh(f"read_catalog_data public-keys {_shell_quote(lookup)} 11.7.11 10.16", cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [str(i) for i in range(104, 92, -1)] + ["11", "10.16"]
    assert "malformed" in result.stderr and "Limiting" in result.stderr


def test_installer_failure_stops_before_service_restart(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "installer-failure.trace"
    home = tmp_path / "home"
    home.mkdir()
    result = _run_zsh(
        _main_body(
            fixture,
            trace,
            fail_install_basename="CoreTypes.pkg",
        ),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode != 0
    lines = _trace_lines(trace)
    assert sum(line.startswith("curl|") for line in lines) == 3
    assert [Path(line.split("|", 1)[1]).name for line in lines if line.startswith("install|")] == [
        "CoreTypes.pkg"
    ]
    assert not any(line.startswith(("restart", "sudo|")) for line in lines)
    assert (home / "Downloads/CoreTypes.pkg").is_file()
    assert (home / "Downloads/MobileDeviceOnDemandPackage.pkg").is_file()


@pytest.mark.parametrize(
    "sysctl_result, sysctl_status, translation_result, translation_status, uname_result, expected",
    (
        ("1", 0, "", 99, "x86_64", "arm64"),
        ("0", 0, "1", 0, "x86_64", "arm64"),
        ("", 1, "1", 0, "x86_64", "arm64"),
        ("", 1, "", 1, "arm64e", "arm64"),
        ("", 1, "", 1, "x86_64", "x86_64"),
    ),
)
def test_hardware_architecture_prefers_arm_capability_and_normalizes_fallback(
    tmp_path: Path,
    sysctl_result: str,
    sysctl_status: int,
    translation_result: str,
    translation_status: int,
    uname_result: str,
    expected: str,
):
    body = f"""
read_arm64_capability() {{ print -r -- {_shell_quote(sysctl_result)}; return {sysctl_status}; }}
read_rosetta_translation() {{ print -r -- {_shell_quote(translation_result)}; return {translation_status}; }}
read_uname_architecture() {{ print -r -- {_shell_quote(uname_result)}; return 0; }}
get_hardware_architecture
"""
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout == f"{expected}\n"


def test_hardware_architecture_rejects_unsupported_uname(tmp_path: Path):
    body = """
read_arm64_capability() { print -r -- 0; return 0; }
read_rosetta_translation() { print -r -- unknown; return 0; }
read_uname_architecture() { print -r -- riscv64; return 0; }
get_hardware_architecture
"""
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode != 0
    assert "Unsupported hardware architecture" in result.stderr


def test_hardware_architecture_observation_failure_is_non_success(tmp_path: Path):
    body = """
read_arm64_capability() { return 1; }
read_rosetta_translation() { return 2; }
read_uname_architecture() { return 2; }
get_hardware_architecture
"""
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode != 0
    assert "Failed to determine the hardware architecture" in result.stderr


@pytest.mark.parametrize("readable_case", ("first", "current", "versioned", "missing"))
def test_seed_catalog_locator_uses_readable_paths_in_order(tmp_path: Path, readable_case: str):
    trace = tmp_path / "seed-locator.trace"
    root = tmp_path / "Seeding.framework"
    first_path = str(root / "Resources/SeedCatalogs.plist")
    current_path = str(root / "Versions/Current/Resources/SeedCatalogs.plist")
    versioned_path = str(root / "Versions/A/Resources/SeedCatalogs.plist")
    # Keep the ordering check independent of the test runner's real framework.
    for seed in (first_path, current_path, versioned_path):
        Path(seed).parent.mkdir(parents=True)
        Path(seed).touch()
    body = f"""
TRACE={_shell_quote(trace)}
seed_catalog_root() {{ print -r -- {_shell_quote(root)}; }}
seed_catalog_readable() {{
  print -r -- "check|$1" >> "$TRACE"
  case "{readable_case}:$1" in
    first:*/Seeding.framework/Resources/*) return 0 ;;
    current:*/Seeding.framework/Versions/Current/*) return 0 ;;
    versioned:*/Seeding.framework/Versions/A/*) return 0 ;;
    *) return 1 ;;
  esac
}}
read_catalog_data() {{ print -r -- "selected|$2"; }}
get_catalog_url
"""
    result = _run_zsh(body, cwd=tmp_path)
    lines = _trace_lines(trace)
    paths = [line.split("|", 1)[1] for line in lines]
    if readable_case == "missing":
        assert result.returncode != 0
        assert result.stdout == result.stderr == ""
        assert paths == [first_path, current_path, versioned_path]
    else:
        assert result.returncode == 0, result.stderr
        expected_path = {"first": first_path, "current": current_path, "versioned": versioned_path}[readable_case]
        assert result.stdout == f"selected|{expected_path}\n"
        assert paths[-1] == expected_path
        assert paths == [first_path, current_path, versioned_path][: paths.index(expected_path) + 1]


def test_seed_catalog_readable_requires_regular_file_and_accepts_symlink(tmp_path: Path):
    regular = tmp_path / "SeedCatalogs.plist"
    regular.write_bytes(b"plist")
    directory = tmp_path / "directory"
    directory.mkdir()
    link = tmp_path / "SeedCatalogs-link.plist"
    link.symlink_to(regular)
    body = f"""
for candidate in {_shell_quote(regular)} {_shell_quote(directory)} {_shell_quote(link)}; do
  if seed_catalog_readable "$candidate"; then
    print -r -- "yes|$candidate"
  else
    print -r -- "no|$candidate"
  fi
done
"""
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        f"yes|{regular}",
        f"no|{directory}",
        f"yes|{link}",
    ]


@pytest.mark.parametrize(
    "version,arch",
    (("10.10.5", "x86_64"), ("11.7.11", "x86_64"), ("14.3", "arm64"),
     ("14.4", "x86_64"), ("15.8", "arm64"), ("26.1", "arm64"), ("38.0", "arm64")),
)
def test_restart_requests_graceful_replacement_by_system_label(tmp_path: Path, version: str, arch: str):
    result, lines = _run_restart(tmp_path, ("123", "123", "456"), version=version, arch=arch)
    assert result.returncode == 0, result.stderr
    assert _service_changes(lines) == ["kill SIGTERM system/com.apple.usbmuxd"]
    assert "usbmuxd RESTARTED with PID: 456" in result.stdout
    assert "No packages will be downloaded or installed" in result.stdout
    assert "[debug]" not in result.stderr and not any(s.startswith("plist|") for s in lines)
    calls = [line for line in lines if line.startswith("command|")]
    if os.geteuid() == 0:
        assert all(line.startswith("command|/bin/launchctl|") for line in calls)
    else:
        assert "Password is invisible as you type." in result.stdout
        assert calls[0] == "command|sudo /bin/launchctl|list"
        assert all(line.startswith("command|sudo -n /bin/launchctl|") for line in calls[1:])


def test_restart_checks_installed_command_help_without_contacting_service(tmp_path: Path):
    result = _run_zsh("""
# Only the unprivileged local help text is read here. No service target is supplied.
usbmuxd_has_command kickstart && usbmuxd_has_command kill || exit 1
usbmuxd_has_command no-such-command && exit 2
exit 0
""", cwd=tmp_path)
    assert result.returncode == 0, result.stderr


def test_restart_waits_for_delayed_replacement_without_stopping_twice(tmp_path: Path):
    result, lines = _run_restart(tmp_path, ("123", "123", "123", "-", "456"))
    assert result.returncode == 0, result.stderr
    assert lines.count("sleep|1") == 2
    assert _service_changes(lines) == ["kill SIGTERM system/com.apple.usbmuxd"]


def test_restart_does_not_stop_a_replacement_seen_after_authorization(tmp_path: Path):
    result, lines = _run_restart(tmp_path, ("123", "456"))
    assert result.returncode == 0 and "RESTARTED with PID: 456" in result.stdout
    assert _service_changes(lines) == []


@pytest.mark.parametrize("args", (("--restart", "--debug"), ("--debug", "service log.txt", "--restart")))
def test_restart_starts_idle_job_and_traces_only_recovery(tmp_path: Path, args: tuple[str, ...]):
    log = tmp_path / "service log.txt"
    if len(args) == 3:
        log.write_text("previous run")
    result, lines = _run_restart(tmp_path, ("-", "-", "456"), args=args)
    assert result.returncode == 0 and "STARTED with PID: 456" in result.stdout
    assert _service_changes(lines) == ["kickstart system/com.apple.usbmuxd"]
    assert "[debug] Requesting launchctl kickstart system/com.apple.usbmuxd" in result.stderr
    assert "Confirmed usbmuxd PID 456" in result.stderr and "987" not in result.stderr
    assert "catalog" not in result.stderr.lower() and "[debug]" not in result.stdout
    if len(args) == 3:
        assert log.stat().st_mode & 0o777 == 0o600
        assert log.read_text().splitlines() == [s for s in result.stderr.splitlines() if s.startswith("[debug]")]
    else:
        assert not log.exists()


def test_restart_stopped_job_gets_nonforcing_start_only_after_grace_period(tmp_path: Path):
    result, lines = _run_restart(tmp_path, ("123", "123") + ("-",) * 11 + ("456",))
    assert result.returncode == 0 and "RESTARTED with PID: 456" in result.stdout
    assert lines.count("sleep|1") == 10
    assert _service_changes(lines) == ["kill SIGTERM system/com.apple.usbmuxd", "kickstart system/com.apple.usbmuxd"]


def test_restart_legacy_uses_supported_stop_and_start_by_label(tmp_path: Path):
    result, lines = _run_restart(
        tmp_path, ("123", "123") + ("-",) * 11 + ("456",),
        version="10.10.5", arch="x86_64", verbs="stop start load",
    )
    assert result.returncode == 0, result.stderr
    assert _service_changes(lines) == ["stop com.apple.usbmuxd", "start com.apple.usbmuxd"]


@pytest.mark.parametrize("plist,base", (("old", "/System"), ("both", "/Library/Apple/System")))
def test_restart_legacy_loads_only_a_missing_job_from_trusted_plist(tmp_path: Path, plist: str, base: str):
    result, lines = _run_restart(
        tmp_path, ("missing", "missing", "-", "456"),
        version="10.11.6", arch="x86_64", verbs="start stop load", plist=plist,
    )
    assert result.returncode == 0, result.stderr
    assert _service_changes(lines) == [
        f"load {base}/Library/LaunchDaemons/com.apple.usbmuxd.plist", "start com.apple.usbmuxd",
    ]
    assert lines.count("plist|/System/Library/LaunchDaemons/com.apple.usbmuxd.plist") == (plist == "old")


@pytest.mark.parametrize("plist", ("untrusted", "absent"))
def test_restart_legacy_refuses_untrusted_or_absent_configuration(tmp_path: Path, plist: str):
    result, lines = _run_restart(
        tmp_path, ("missing",), version="10.15.7", arch="x86_64", verbs="start stop load", plist=plist,
    )
    assert result.returncode == 1 and "No trusted Apple" in result.stderr
    assert _service_changes(lines) == []
    if plist == "untrusted":
        assert not any(line.startswith("plist|/System/") for line in lines)


def test_restart_legacy_rechecks_registration_and_verifies_load_result(tmp_path: Path):
    result, lines = _run_restart(
        tmp_path, ("missing", "456"), version="10.10.5", arch="x86_64", verbs="start load", plist="both",
    )
    assert result.returncode == 0 and _service_changes(lines) == []
    second = tmp_path / "still-missing"
    second.mkdir()
    result, lines = _run_restart(
        second, ("missing",), version="10.10.5", arch="x86_64", verbs="start load", plist="both",
    )
    assert result.returncode == 1 and "Could not confirm" in result.stderr
    assert _service_changes(lines) == ["load /Library/Apple/System/Library/LaunchDaemons/com.apple.usbmuxd.plist"]


def test_restart_rejects_unsafe_plist_paths_before_loading(tmp_path: Path):
    config = tmp_path / "other.plist"
    config.write_bytes(plistlib.dumps({"Label": "com.example.unrelated"}))
    (tmp_path / "alias").symlink_to(config)
    result = _run_zsh("""
usbmux_label=com.apple.usbmuxd
for item in other.plist alias . absent; do
  usbmuxd_plist_status "$item"
  print -r -- "$item|$?"
done
""", cwd=tmp_path)
    assert result.stdout.splitlines() == ["other.plist|2", "alias|2", ".|2", "absent|1"]


@pytest.mark.parametrize("state", (
    "0", "1", "oops", "error", "duplicate", "empty", "bad-header", "truncated", "bad-status", "malformed",
))
def test_restart_failed_or_ambiguous_observation_is_never_absence(tmp_path: Path, state: str):
    result, lines = _run_restart(
        tmp_path, (state,), version="10.12.6", arch="x86_64", verbs="kill kickstart load", plist="both",
    )
    assert result.returncode == 1 and "Could not verify" in result.stderr
    assert _service_changes(lines) == [] and not any(line.startswith("plist|") for line in lines)


@pytest.mark.parametrize("states,actions", (
    (("123", "error"), []),
    (("123", "123", "-", "error"), ["kill SIGTERM system/com.apple.usbmuxd"]),
    (("123",), ["kill SIGTERM system/com.apple.usbmuxd"]),
    (("-",), ["kickstart system/com.apple.usbmuxd"]),
    (("missing",), []),
))
def test_restart_does_not_claim_success_or_escalate_after_failure(
    tmp_path: Path, states: tuple[str, ...], actions: list[str],
):
    result, lines = _run_restart(tmp_path, states, verbs="kill kickstart stop start load", plist="both")
    assert result.returncode == 1
    assert "RESTARTED" not in result.stdout and "STARTED" not in result.stdout
    assert _service_changes(lines) == actions and not any(line.startswith("plist|") for line in lines)


@pytest.mark.parametrize("verbs", ("start stop load", "kill", "kickstart", ""))
def test_restart_modern_host_refuses_unsupported_commands_before_stopping(tmp_path: Path, verbs: str):
    result, lines = _run_restart(tmp_path, ("123",), verbs=verbs)
    assert result.returncode == 1 and "Leaving usbmuxd unchanged" in result.stderr
    assert _service_changes(lines) == []


@pytest.mark.parametrize("state,verb", (("123", "kill"), ("-", "kickstart")))
def test_restart_denial_never_triggers_a_forceful_fallback(tmp_path: Path, state: str, verb: str):
    result, lines = _run_restart(tmp_path, (state,), verbs="kill kickstart load", fail=verb)
    assert result.returncode == 1 and "No further service changes" in result.stderr
    assert len(_service_changes(lines)) == 1 and not any(line.startswith("sleep|") for line in lines)


def test_restart_respects_existing_install_lock_and_never_removes_it(tmp_path: Path):
    lock = tmp_path / "tmp/installation.lock"
    lock.mkdir(parents=True)
    (lock / ".DS_Store").write_bytes(b"other run")
    result = _run_zsh('usbmuxd_launchctl() { print touched; }; fetch_ios_pkgs_main --restart', cwd=tmp_path)
    assert result.returncode == 1 and "another installation or restart" in result.stderr
    assert "touched" not in result.stdout and (lock / ".DS_Store").read_bytes() == b"other run"
    assert not (tmp_path / "home/Downloads").exists()


def test_restart_releases_lock_with_metadata_even_after_failure(tmp_path: Path):
    result = _run_zsh(r'''
restart_mobile_services() {
  print -r -- finder > "$TMPDIR/installation.lock/.DS_Store" || return 99
  print -r -- sidecar > "$TMPDIR/installation.lock/._service" || return 99
  print -r -- attempted
  return 1
}
fetch_ios_pkgs_main --restart
''', cwd=tmp_path)
    assert result.returncode == 1 and "attempted" in result.stdout
    assert not (tmp_path / "tmp/installation.lock").exists()


def test_restart_warns_if_lock_removal_fails_without_masking_success(tmp_path: Path):
    result = _run_zsh(r'''
restart_mobile_services() {
  functions[/bin/rmdir]='return 1'
  return 0
}
fetch_ios_pkgs_main --restart
''', cwd=tmp_path)
    assert result.returncode == 0 and "could not remove lock" in result.stderr
    assert (tmp_path / "tmp/installation.lock").is_dir()


@pytest.mark.parametrize("swap_at", ("checked", "pinned"))
def test_lock_cleanup_cannot_follow_a_late_directory_swap(tmp_path: Path, swap_at: str):
    body = f'SWAP_AT={swap_at}\n' + r'''
swap_lock() {
  local folder="$TMPDIR/installation.lock"
  /bin/mv "$folder" "$TMPDIR/original" || return 1
  /bin/mkdir -p "$folder/save.other/previous" || return 1
  print -rn -- untouched > "$folder/save.other/previous/CoreTypes.pkg"
}
restart_mobile_services() {
  print -rn -- finder > "$TMPDIR/installation.lock/.DS_Store" || return 1
  if [[ "$SWAP_AT" == checked ]]; then
    functions[original_check]=$functions[check_package_lock]
    functions[check_package_lock]='original_check "$@" || return 1; swap_lock'
  else
    functions[/usr/bin/find]='swap_lock || return 1; command /usr/bin/find "$@"'
  fi
}
fetch_ios_pkgs_main --restart
'''
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    original = tmp_path / "tmp/original"
    assert original.is_dir()
    assert (tmp_path / "tmp/installation.lock/save.other/previous/CoreTypes.pkg").read_bytes() == b"untouched"
    assert (original / ".DS_Store").exists() == (swap_at == "checked")
    assert "Warning:" in result.stderr


def test_restart_cannot_use_an_unverifiable_new_lock(tmp_path: Path):
    result = _run_zsh(r'''
package_lock_id() { return 1; }
restart_mobile_services() { print touched; }
fetch_ios_pkgs_main --restart
''', cwd=tmp_path)
    assert result.returncode == 1 and "Cannot verify the new lock" in result.stderr
    assert "touched" not in result.stdout and (tmp_path / "tmp/installation.lock").is_dir()


@pytest.mark.parametrize("version,arch", (("10.9.5", "x86_64"), ("10.15", "arm64"), ("15.0", "unknown")))
def test_restart_refuses_unsupported_host_before_privileged_access(tmp_path: Path, version: str, arch: str):
    result, lines = _run_restart(tmp_path, ("123",), version=version, arch=arch)
    assert result.returncode == 1 and not lines


def test_restart_after_install_uses_same_recovery_and_holds_lock(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "postinstall.trace"
    mocks = r"""
functions[restart_mobile_services]=$functions[saved_restart]
usbmuxd_has_command() { [[ "$1" == (kill|kickstart) ]]; }
usbmuxd_launchctl() {
  [[ -d "$TMPDIR/installation.lock" ]] || return 99
  if [[ "$1" == list ]]; then
    print -r -- 'PID Status Label'
    local pid=123
    [[ ! -f "$TMPDIR/changed" ]] || pid=456
    print -r -- "$pid 0 com.apple.usbmuxd"
  else
    print -r -- "change|$*" >> "$TRACE"
    print -r -- yes > "$TMPDIR/changed"
  fi
}
usbmuxd_sleep() { return 1; }
"""
    body = "functions[saved_restart]=$functions[restart_mobile_services]\n" + _main_body(
        fixture, trace, ("--debug", "install.log"), extra_mocks=mocks,
    )
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0 and "RESTARTED with PID: 456" in result.stdout, result.stderr
    lines = _trace_lines(trace)
    assert lines[-2].startswith("install|") and lines[-1] == "change|kill SIGTERM system/com.apple.usbmuxd"
    log = (tmp_path / "install.log").read_text()
    assert "Checking usbmuxd on macOS 11.7.11" in log and "Confirmed usbmuxd PID 456" in log
    assert not (tmp_path / "tmp/installation.lock").exists()


def test_normal_mode_service_warning_is_nonfatal_and_reconnect_advice_is_explicit(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "service-warning.trace"
    home = tmp_path / "home"
    home.mkdir()
    result = _run_zsh(
        _main_body(fixture, trace, fail_restart=True),
        cwd=tmp_path,
        home=home,
    )
    assert result.returncode == 0, result.stderr
    assert "Mobile device services restart could not be confirmed." in result.stdout
    assert "If the device does not reappear, unlock it and reconnect its cable." in result.stdout
    assert (home / "Downloads/CoreTypes.pkg").is_file()
    assert (home / "Downloads/MobileDeviceOnDemandPackage.pkg").is_file()


@pytest.mark.parametrize("fault", ("none", "missing", "repeat", "list-error", "query-error"))
def test_batched_receipt_query_checks_the_complete_inventory(tmp_path: Path, fault: str):
    first = "com.apple.pkg.MobileDeviceOnDemand.2000A47"
    second = "com.apple.pkg.CoreTypes.1940D10"
    ids = [first, second]
    if fault == "missing":
        ids.pop()
    if fault == "repeat":
        ids[1] = first
    response = tmp_path / "pkgutil-response"
    response.write_bytes(b"\n\n".join(
        plistlib.dumps({"pkgid": key, "pkg-version": "1.0.0.0.1792217672"}) for key in ids
    ))
    body = f'''
receipt_database() {{
  if [[ "$1" == --pkgs ]]; then
    print -rl -- {first} {second} com.apple.pkg.MobileDeviceDevelopment
    return {int(fault == "list-error")}
  fi
  [[ "$1" == --regexp && "$2" == --pkg-info-plist ]] || return 97
  cat {_shell_quote(response)}
  return {int(fault == "query-error")}
}}
snapshot_receipts "$PWD/snapshot"
'''
    result = _run_zsh(body, cwd=tmp_path)
    assert (result.returncode == 0) is (fault == "none"), result.stderr
    if fault == "none":
        assert sorted(p.stem for p in (tmp_path / "snapshot").iterdir()) == sorted(ids)


def test_extract_package_info_with_native_xar_and_local_array(tmp_path: Path):
    # Main-mode fixtures replace the archive reader. Exercise its actual Zsh
    # array handling on an inert two-entry XAR, without running an installer.
    (tmp_path / "PackageInfo").write_text("<pkg-info/>")
    (tmp_path / "Payload").write_bytes(b"fixture")
    staging = tmp_path / "staged"
    staging.mkdir()
    result = _run_zsh(
        '/usr/bin/xar -cf fixture.xar PackageInfo Payload && extract_package_info "$PWD/fixture.xar" "$PWD/staged"',
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    assert (staging / "PackageInfo").read_text() == "<pkg-info/>"
    assert not (staging / "Payload").exists()


def test_download_transport_rejects_other_origins_and_sets_bounded_https_options(tmp_path: Path):
    result = _run_zsh(
        r'''
curl() { print -rl -- "$@"; }
fetch_apple_file https://swcdn.apple.com.example.invalid/a.pkg rejected && exit 92
fetch_apple_file http://swcdn.apple.com/a.pkg rejected && exit 93
fetch_apple_file https://gdmf.apple.com/v2/pmv/other rejected && exit 94
fetch_apple_file https://gdmf.apple.com/v2/pmv rejected 42 && exit 95
fetch_apple_file https://gdmf.apple.com/a.pkg rejected && exit 96
fetch_apple_file https://swcdn.apple.com/a.pkg staged 42
''', cwd=tmp_path,
    )
    assert result.returncode == 0
    args = result.stdout.splitlines()
    assert args[0] == "-q" and "--globoff" in args and "rejected" not in args
    assert args[args.index("--proto") + 1] == "=https"
    assert args[args.index("--max-redirs") + 1] == "0"
    assert args[args.index("--max-filesize") + 1] == "42"
    assert 0 < int(args[args.index("--retry") + 1]) <= 3


def test_existing_install_lock_is_not_removed_or_bypassed(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    lock = tmp_path / "tmp/installation.lock"
    lock.mkdir(parents=True)
    trace = tmp_path / "blocked.trace"
    result = _run_zsh(_main_body(fixture, trace), cwd=tmp_path)
    assert result.returncode != 0 and "another installation" in result.stderr
    assert lock.is_dir()
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))


def test_existing_download_lock_is_preserved_even_with_only_metadata(tmp_path: Path):
    lock = tmp_path / "home/Downloads/.fetch-ios-pkgs.lock"
    lock.mkdir(parents=True)
    (lock / "._other").write_bytes(b"other run")
    trace = tmp_path / "blocked.trace"
    result = _run_zsh(_main_body(_main_fixture(tmp_path), trace, ("--download-only",)), cwd=tmp_path)
    assert result.returncode == 1 and "another active download" in result.stderr
    assert (lock / "._other").read_bytes() == b"other run"
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))


def test_lock_cleanup_removes_metadata_and_allows_immediate_retry(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    downloads = tmp_path / "home/Downloads"
    downloads.mkdir(parents=True)
    (downloads / ".DS_Store").write_bytes(b"outside lock")
    mock = r'''
functions[real_save_downloads]=$functions[save_downloads]
save_downloads() {
  local folder
  for folder in "$HOME/Downloads/.fetch-ios-pkgs.lock" "$TMPDIR/installation.lock"; do
    [[ -d "$folder" ]] || return 1
    print -r -- finder > "$folder/.DS_Store" || return 1
    print -r -- sidecar > "$folder/._CoreTypes.pkg" || return 1
    /bin/mkdir -p "$folder/.Spotlight-V100/nested" || return 1
    print -r -- unknown > "$folder/.Spotlight-V100/nested/future metadata" || return 1
    /bin/ln -s "$HOME/Downloads" "$folder/.link" || return 1
  done
  real_save_downloads
}
'''
    result = _run_zsh(_main_body(fixture, tmp_path / "first.trace", extra_mocks=mock), cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert not (downloads / ".fetch-ios-pkgs.lock").exists()
    assert not (tmp_path / "tmp/installation.lock").exists()
    assert (downloads / ".DS_Store").read_bytes() == b"outside lock"
    assert (downloads / "CoreTypes.pkg").read_bytes() == b"core package"
    retry = _run_zsh(_main_body(fixture, tmp_path / "retry.trace"), cwd=tmp_path)
    assert retry.returncode == 0, retry.stderr


def test_lock_replaced_during_transfer_stops_before_saving_or_installing(tmp_path: Path):
    mock = r'''
functions[real_verify_package]=$functions[verify_package]
verify_package() {
  real_verify_package "$@" || return 1
  if [[ "$1" == */CoreTypes.pkg ]]; then
    /bin/mv "$HOME/Downloads/.fetch-ios-pkgs.lock" "$HOME/original" || return 1
    /bin/ln -s "$HOME/other" "$HOME/Downloads/.fetch-ios-pkgs.lock" || return 1
  fi
  return 0
}
'''
    other = tmp_path / "home/other"
    other.mkdir(parents=True)
    trace = tmp_path / "swap.trace"
    result = _run_zsh(_main_body(_main_fixture(tmp_path), trace, extra_mocks=mock), cwd=tmp_path)
    assert result.returncode == 1 and "lock changed" in result.stderr
    downloads = tmp_path / "home/Downloads"
    assert (downloads / ".fetch-ios-pkgs.lock").is_symlink()
    assert not list(other.iterdir()) and not list(downloads.glob("*.pkg"))
    assert not (tmp_path / "tmp/installation.lock").exists()
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))


def test_lock_cleanup_leaves_replacement_directory_and_symlink_alone(tmp_path: Path):
    mock = r'''
restart_mobile_services() {
  local folder="$HOME/Downloads/.fetch-ios-pkgs.lock"
  /bin/mv "$folder" "$HOME/original" || return 1
  /bin/mkdir "$folder" || return 1
  print -r -- other > "$folder/.DS_Store" || return 1
  /bin/mv "$TMPDIR/installation.lock" "$TMPDIR/original" || return 1
  /bin/ln -s "$folder" "$TMPDIR/installation.lock" || return 1
}
'''
    result = _run_zsh(_main_body(_main_fixture(tmp_path), tmp_path / "swap.trace", extra_mocks=mock),
                      cwd=tmp_path)
    assert result.returncode == 0, result.stderr
    assert (tmp_path / "home/Downloads/.fetch-ios-pkgs.lock/.DS_Store").read_text() == "other\n"
    assert (tmp_path / "tmp/installation.lock").is_symlink()
    assert result.stderr.count("lock changed") == 2


def test_signed_metadata_with_a_changed_child_framework_is_rejected(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "bundle-mismatch.trace"
    # Only the extracted PackageInfo differs. Its package ID and version still match.
    embedded = tmp_path / "PackageInfo"
    embedded.write_text(_metadata("MobileDeviceOnDemand").replace("4026.110.1", "4026.110.2"))
    body = _main_body(fixture, trace, embedded_mobile=embedded)
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode != 0 and "Bundle metadata mismatch" in result.stderr
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))


def test_seed_lookup_continues_past_an_unusable_readable_plist(tmp_path: Path):
    first = tmp_path / "Resources/SeedCatalogs.plist"
    current = tmp_path / "Versions/Current/Resources/SeedCatalogs.plist"
    first.parent.mkdir()
    current.parent.mkdir(parents=True)
    first.write_bytes(plistlib.dumps({"OtherSeed": "unused"}))
    current.write_bytes(plistlib.dumps({"DeveloperSeed": "https://swscan.apple.com/secondary.sucatalog"}))
    body = 'seed_catalog_root() { print -r -- "$PWD"; }\nget_catalog_url'
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == 0
    assert result.stdout.strip() == "https://swscan.apple.com/secondary.sucatalog"


def test_default_reinstalls_equal_builds_with_older_receipts_present(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    trace = tmp_path / "reinstall.trace"
    history = tmp_path / "history"
    history.mkdir()
    for family in ("CoreTypes", "MobileDeviceOnDemand", "AppleKIS"):
        for build, version in (("1940D10", "1.0.0.0.1.1772003596"), ("2000A47", "1.0.0.0.1792217672")):
            receipt_id = f"com.apple.pkg.{family}.{build}"
            (history / f"{receipt_id}.plist").write_bytes(
                plistlib.dumps({"pkgid": receipt_id, "pkg-version": version})
            )
    mocks = f'snapshot_receipts() {{ cp -R {_shell_quote(history)} "$1"; }}'
    result = _run_zsh(
        _main_body(fixture, trace, host_version="14.7", hardware_architecture="arm64", extra_mocks=mocks),
        cwd=tmp_path,
    )
    assert result.returncode == 0, result.stderr
    for role in ("CoreTypes", "MobileDevice", "AppleKIS"):
        assert f"{role}: reinstall" in result.stdout
    lines = _trace_lines(trace)
    assert [Path(line.split("|")[1]).name for line in lines if line.startswith("install|")] == [
        "CoreTypes.pkg", "MobileDeviceOnDemandPackage.pkg", "AppleKIS.pkg",
    ]
    assert lines[-1] == "restart"
    assert not (tmp_path / "tmp/installation.lock").exists()


def test_conflicting_primary_framework_version_is_not_used_for_a_dry_run(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    key = hashlib.sha1(str(fixture["mobile_url"]).encode()).hexdigest()
    pkm = tmp_path / f"{key}.pkm"
    extra = ('<bundle path="./System/Library/PrivateFrameworks/MobileDevice.framework/Versions/A" '
             'id="com.apple.mobiledevice" CFBundleVersion="9999.0"/>')
    pkm.write_text(pkm.read_text().replace("</bundle-version>", extra + "</bundle-version>"))
    trace = tmp_path / "conflict.trace"
    result = _run_zsh(_main_body(fixture, trace, ("--dry-run",)), cwd=tmp_path)
    assert result.returncode == 1
    assert "Conflicting MobileDevice versions" in result.stderr
    assert "execution error" not in result.stderr
    assert not (tmp_path / "home/Downloads").exists()


@pytest.mark.parametrize("failure", ("copy", "move", "INT", "TERM", "HUP", "conflict", "directory", "lock"))
def test_incomplete_publication_restores_only_our_files(tmp_path: Path, failure: str):
    fixture = _main_fixture(tmp_path)
    downloads = tmp_path / "home/Downloads"
    downloads.mkdir(parents=True)
    core = downloads / "CoreTypes.pkg"
    mobile = downloads / "MobileDeviceOnDemandPackage.pkg"
    kis = downloads / "AppleKIS.pkg"
    core.write_bytes(b"original core")
    kis.write_bytes(b"original KIS")
    trace = tmp_path / "save.trace"
    # Exercise a failed third move and signals after the second rename, when
    # the old CoreTypes needs restoring and the new MobileDevice needs removal.
    mock = f'FAIL_SAVE={failure}\n' + r'''
copy_download() {
  print -r -- finder > "$HOME/Downloads/.fetch-ios-pkgs.lock/.DS_Store" || return 1
  /bin/cp "$1" "$2" || return 1
  if [[ "$FAIL_SAVE" == copy && "$2" == */AppleKIS.pkg ]]; then
    print -rn -- truncated > "$2"
    print -r -- "fault|copy" >> "$TRACE"
  fi
}
functions[real_replace_file]=$functions[replace_file]
replace_file() {
  if [[ "$1" == */previous/* ]]; then
    real_replace_file "$@"
    return $?
  fi
  if [[ "$FAIL_SAVE" == move && "$2" == */AppleKIS.pkg ]]; then
    print -r -- "fault|move" >> "$TRACE"
    return 1
  fi
  if [[ "$FAIL_SAVE" == directory && "$2" == */AppleKIS.pkg ]]; then
    /bin/mv "$2" "$HOME/old-kis" || return 1
    /bin/mkdir "$2" || return 1
    print -rn -- unrelated > "$2/AppleKIS.pkg"
    print -r -- "fault|directory" >> "$TRACE"
  fi
  real_replace_file "$@" || return 1
  print -r -- "moved|${2:t}" >> "$TRACE"
  if [[ "$2" == */MobileDeviceOnDemandPackage.pkg ]]; then
    case "$FAIL_SAVE" in
      INT|TERM|HUP)
        print -r -- "fault|$FAIL_SAVE" >> "$TRACE"
        /bin/kill -s "$FAIL_SAVE" "$$"
        ;;
      conflict)
        print -rn -- unrelated > "$HOME/other"
        /bin/mv -f "$HOME/other" "$HOME/Downloads/CoreTypes.pkg" || return 1
        print -r -- "fault|conflict" >> "$TRACE"
        return 1
        ;;
      lock)
        /bin/mv "$HOME/Downloads/.fetch-ios-pkgs.lock" "$HOME/original-lock" || return 1
        /bin/mkdir "$HOME/Downloads/.fetch-ios-pkgs.lock" || return 1
        print -r -- "fault|lock" >> "$TRACE"
        return 1
        ;;
    esac
  fi
  return 0
}
'''
    args = ("--download-only",) if failure in ("TERM", "copy") else ()
    body = _main_body(fixture, trace, args, host_version="14.6.1", extra_mocks=mock)
    result = _run_zsh(body, cwd=tmp_path)
    assert result.returncode == {"INT": 130, "TERM": 143, "HUP": 129}.get(failure, 1), result.stderr
    lines = _trace_lines(trace)
    assert f"fault|{failure}" in lines
    assert [line for line in lines if line.startswith("moved|")] == (
        [] if failure == "copy" else ["moved|CoreTypes.pkg", "moved|MobileDeviceOnDemandPackage.pkg"]
    )
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in lines)
    assert not (tmp_path / "tmp/installation.lock").exists()
    _assert_private_staging_cleaned(lines)
    if failure == "lock":
        assert "Cannot safely restore Downloads" in result.stderr
        assert (downloads / ".fetch-ios-pkgs.lock").is_dir()
        assert mobile.read_bytes() == b"mobile package" and core.read_bytes() == b"core package"
        backups = list(downloads.parent.glob("original-lock/save.*/previous/CoreTypes.pkg"))
        assert len(backups) == 1 and backups[0].read_bytes() == b"original core"
        return
    assert not mobile.exists()
    if failure == "directory":
        assert (kis / "AppleKIS.pkg").read_bytes() == b"unrelated"
        assert (downloads.parent / "old-kis").read_bytes() == b"original KIS"
    else:
        assert kis.read_bytes() == b"original KIS"
    if failure == "conflict":
        assert "Could not fully restore" in result.stderr and core.read_bytes() == b"unrelated"
        backups = list(downloads.glob(".fetch-ios-pkgs.lock/save.*/previous/CoreTypes.pkg"))
        assert len(backups) == 1 and backups[0].read_bytes() == b"original core"
    else:
        assert core.read_bytes() == b"original core"
        assert set(downloads.iterdir()) == {core, kis}


def test_publication_refuses_symlinks_before_replacing_an_existing_file(tmp_path: Path):
    fixture = _main_fixture(tmp_path)
    downloads = tmp_path / "home/Downloads"
    downloads.mkdir(parents=True)
    existing = downloads / "CoreTypes.pkg"
    existing.write_bytes(b"previous core")
    other = tmp_path / "other.pkg"
    other.write_bytes(b"unrelated")
    link = downloads / "MobileDeviceOnDemandPackage.pkg"
    link.symlink_to(other)
    trace = tmp_path / "symlink.trace"
    result = _run_zsh(_main_body(fixture, trace), cwd=tmp_path)
    assert result.returncode == 1 and "symbolic link" in result.stderr
    assert link.is_symlink() and other.read_bytes() == b"unrelated"
    assert existing.read_bytes() == b"previous core"
    assert not any(line.startswith(("install|", "restart", "sudo|")) for line in _trace_lines(trace))
    assert not (tmp_path / "tmp/installation.lock").exists()
    assert not list(downloads.glob(".fetch-ios-pkgs.*"))


@pytest.mark.parametrize(
    ("original", "changed", "reason"),
    [
        ("return true;", "return\n true;", "line break after return"),
        ("SystemVersion.plist", "System Version.plist", "Unrecognised volume check"),
        ('minSpecVersion="1"', 'minSpecVersion="2"', "Unknown distribution specification"),
        ('client arch="i386"', 'client arch="arm64"', "Unknown platform requirement"),
        ("ProductVersion, 13.0)", "ProductVersion, 13.0.1)", "Unrecognised component predicate"),
        ("ProductVersion, 13.0)", "ProductVersion, 13 . 0)", "Unrecognised component predicate"),
        ("&gt;= 0", "&gt; = 0", "Unrecognised framework visibility check"),
        ("systemVersion ||", "systemVersion | |", "Unrecognised volume check"),
        ("<script>", '<script src="extra.js">', "Unknown distribution attribute"),
    ],
)
def test_unfamiliar_eligibility_cannot_be_normalized_away(
    tmp_path: Path, original: str, changed: str, reason: str
):
    fixture = _fixture_product("gated", _utc(2026, 11, 5))
    catalog = _write_catalog(tmp_path / "catalog.plist", {"gated": fixture})
    dist = tmp_path / "catalog-gated.dist"
    xml = dist.read_text()
    assert original in xml
    dist.write_text(xml.replace(original, changed, 1))
    result = _select(catalog, cwd=tmp_path, architecture="arm64", host_version="14.7")
    assert result.returncode == 1 and reason in result.stderr
    assert not (tmp_path / "selection.json").exists()
