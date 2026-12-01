from __future__ import annotations

import json
import os
import shlex
import shutil
import signal
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from zipfile import ZipFile

import pytest


LAUNCHER = Path(__file__).resolve().parents[2] / "shell/satisfactory-modeler.zsh"
ZSH = os.environ.get("TEST_ZSH") or shutil.which("zsh")

if ZSH is None:
    pytest.skip("zsh is required", allow_module_level=True)


@dataclass
class Installation:
    root: Path
    script: Path
    app: Path
    env: dict[str, str]

    def run(self, *args: str | Path) -> subprocess.CompletedProcess[str]:
        return self.shell(" ".join(shlex.quote(str(arg)) for arg in (self.script, *args)))

    def shell(self, command: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [ZSH, "-fc", command],
            cwd=self.root,
            env=self.env,
            capture_output=True,
            text=True,
            timeout=10,
        )


@pytest.fixture
def installation(tmp_path: Path) -> Installation:
    launcher = tmp_path / "Storage HD" / "satisfactory-modeler.zsh"
    app = launcher.parent / "modeler"
    (app / "game_data").mkdir(parents=True)
    (app / "images").mkdir()
    translations = app / "languages/translations"
    translations.mkdir(parents=True)
    (app / "languages/languages.json").write_text('{"en-AU":"English (Australia)"}')
    (translations / "en-AU.json").write_text('{"APP_NAME":"Satisfactory Modeler","OTHER":"kept"}')
    (app / "modeler.jar").touch()
    (app / "settings.json").write_text("{}")
    (app / "save.sfmd").write_bytes(b"main autosave")
    (app / "modeler.pid").write_text("original PID")
    launcher.symlink_to(LAUNCHER)

    java = tmp_path / "fake java/bin/java"
    java.parent.mkdir(parents=True)
    java.write_text(
        "#!/bin/sh\n"
        "pwd -P > .test-cwd\n"
        "printf '%s\\n' \"$@\" > .test-argv\n"
        "if [ \"${MODELER_TEST_HOLD:-0}\" = 1 ]; then\n"
        "    exec /bin/sleep 20\n"
        "fi\n"
        "printf 'fixture JVM stdout\\n'\n"
        "printf 'fixture JVM stderr\\n' >&2\n"
        "printf '%s\\n' \"$$\" > .test-java-pid\n"
        "exit \"${MODELER_TEST_JAVA_EXIT:-0}\"\n"
    )
    java.chmod(0o755)

    curl = tmp_path / "bin/curl"
    curl.parent.mkdir()
    curl.write_text('#!/bin/sh\nprintf update > "$MODELER_TEST_UPDATE"\nexit 1\n')
    curl.chmod(0o755)
    env = dict(os.environ)
    env["PATH"] = f"{curl.parent}:{Path(ZSH).parent}:/usr/bin:/bin"
    env["JAVA_HOME"] = str(java.parent.parent)
    env["MODELER_TEST_UPDATE"] = str(tmp_path / "updater-called")
    return Installation(tmp_path, launcher, app, env)


def assert_success(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stdout + result.stderr


def test_default_debug_java_flags_and_exit_status(installation: Installation) -> None:
    help_result = installation.run("--help")
    assert_success(help_result)
    assert "--debug" in help_result.stdout and "--fupdate" in help_result.stdout
    unknown = installation.run("--unknown")
    assert unknown.returncode != 0
    assert "Unknown argument" in unknown.stderr
    assert not (installation.root / "updater-called").exists()

    installation.env.update(
        MODEL_HEAP_MIN="128m",
        MODEL_HEAP_MAX="512m",
        MODEL_CPU_LIMIT="2",
        MODELER_TEST_JAVA_EXIT="37",
    )
    result = installation.run("--debug")
    assert result.returncode == 37
    assert "fixture JVM stdout" in result.stdout
    assert "fixture JVM stderr" in result.stderr
    assert "exited with code 37" in result.stdout
    assert (installation.root / "updater-called").is_file()
    app = installation.app
    assert Path((app / ".test-cwd").read_text().strip()) == app.resolve()
    assert (app / "modeler.pid").read_text() == (app / ".test-java-pid").read_text()
    assert (app / ".test-argv").read_text().splitlines() == [
        "-Xms128m",
        "-Xmx512m",
        "-XX:ActiveProcessorCount=2",
        "-Djava.util.concurrent.ForkJoinPool.common.parallelism=2",
        "-Dapple.awt.application.name=Satisfactory Modeler",
        "-Xdock:name=Satisfactory Modeler",
        "-jar",
        "modeler.jar",
    ]
    assert (app / "save.sfmd").read_bytes() == b"main autosave"


def test_default_detached_launch_continues_when_updater_is_unavailable(installation: Installation) -> None:
    result = installation.run()
    assert_success(result)
    assert "Skipping updater for this launch" in result.stderr
    assert "detached mode" in result.stdout
    assert "fixture JVM" not in result.stdout + result.stderr

    java_pid = installation.app / ".test-java-pid"
    for _ in range(40):
        if java_pid.exists() and java_pid.stat().st_size:
            break
        time.sleep(0.05)
    pid = java_pid.read_text().strip()
    assert pid.isdigit()
    assert (installation.app / "modeler.pid").read_text().strip() == pid
    assert f"(PID {pid})" in result.stdout


def write_modeler_zip(path: Path, jar_contents: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with ZipFile(path, "w") as archive:
        archive.writestr("modeler.jar", jar_contents)


def test_default_recovers_missing_jar_from_cached_zip(installation: Installation) -> None:
    jar = installation.app / "modeler.jar"
    jar.unlink()
    write_modeler_zip(installation.app / "updater/satisfactory-modeler.zip", b"cached fixture JAR")

    result = installation.run("--debug")
    assert_success(result)
    assert "Restored modeler.jar from cached" in result.stderr
    assert "Skipping updater for this launch" in result.stderr
    assert jar.read_bytes() == b"cached fixture JAR"


def test_update_download_and_extraction_shortcuts_and_force(installation: Installation) -> None:
    archive_path = installation.root / "remote.zip"
    request_log = installation.root / "update-requests"
    write_modeler_zip(archive_path, b"downloaded fixture JAR")
    installation.env.update(
        MODEL_UPDATE_PAGE_URL="https://updates.example.invalid/modeler",
        MODELER_TEST_REQUESTS=str(request_log),
        MODELER_TEST_ARCHIVE=str(archive_path),
        MODELER_TEST_ETAG="fixture-v1",
    )
    curl = installation.root / "bin/curl"
    curl.write_text(
        """#!/bin/sh
set -eu
headers=''
while [ "$#" -gt 0 ]; do
    case "$1" in
        -o) destination="$2"; shift ;;
        -D) headers="$2"; shift ;;
        https://updates.example.invalid/*) url="$1" ;;
    esac
    shift
done

case "$url" in
    https://updates.example.invalid/modeler)
        printf 'page\\n' >> "$MODELER_TEST_REQUESTS"
        cat > "$destination" <<'HTML'
<meta name="csrf_token" value="fake-token">
<div class="upload"><a title="satisfactory-modeler.zip" data-upload_id="42"></a></div></div></div>
HTML
        ;;
    'https://updates.example.invalid/modeler/file/42?source=view_game&as_props=1')
        printf 'metadata\\n' >> "$MODELER_TEST_REQUESTS"
        printf '%s\\n' '{"url":"https://updates.example.invalid/payload.zip"}' > "$destination"
        ;;
    https://updates.example.invalid/payload.zip)
        if [ -n "$headers" ]; then
            printf 'probe\\n' >> "$MODELER_TEST_REQUESTS"
            printf 'ETag: "%s"\\r\\nContent-Range: bytes 0-0/150\\r\\n' "$MODELER_TEST_ETAG" > "$headers"
        else
            printf 'download\\n' >> "$MODELER_TEST_REQUESTS"
            cp "$MODELER_TEST_ARCHIVE" "$destination"
        fi
        ;;
    *) exit 1 ;;
esac
"""
    )

    jar = installation.app / "modeler.jar"
    jar.unlink()
    initial = installation.run("--debug")
    assert_success(initial)
    assert "Forcing a fresh updater download" in initial.stderr
    assert request_log.read_text().splitlines() == ["page", "metadata", "probe", "download"]
    assert jar.read_bytes() == b"downloaded fixture JAR"

    jar.write_bytes(b"local replacement")
    request_log.write_text("")
    same_etag = installation.run("--debug")
    assert_success(same_etag)
    assert "ETag unchanged" in same_etag.stdout
    assert request_log.read_text().splitlines() == ["page", "metadata", "probe"]
    assert jar.read_bytes() == b"local replacement"

    installation.env["MODELER_TEST_ETAG"] = "fixture-v2"
    request_log.write_text("")
    same_zip = installation.run("--debug")
    assert_success(same_zip)
    assert "ZIP hash unchanged" in same_zip.stdout
    assert request_log.read_text().splitlines() == ["page", "metadata", "probe", "download"]
    assert jar.read_bytes() == b"local replacement"

    request_log.write_text("")
    forced = installation.run("--debug", "--fupdate")
    assert_success(forced)
    assert "local files refreshed" in forced.stdout
    assert request_log.read_text().splitlines() == ["page", "metadata", "probe", "download"]
    assert jar.read_bytes() == b"downloaded fixture JAR"
    assert (installation.app / "save.sfmd").read_bytes() == b"main autosave"


def test_project_seed_title_resume_and_recovery(installation: Installation) -> None:
    name = 'Factory "Été"'
    source = installation.app / f"{name}.sfmd"
    project = installation.app / f".{name}"
    source.write_bytes(b"original export")

    assert_success(installation.run("--debug", source))
    assert (project / "save.sfmd").read_bytes() == b"original export"
    assert (project / f"{name}.pid").read_text().strip().isdigit()
    assert Path((project / ".test-cwd").read_text().strip()) == project.resolve()
    assert (project / ".test-argv").read_text().splitlines()[-2:] == [
        "-jar",
        str(installation.app / "modeler.jar"),
    ]
    title_data = json.loads((project / "languages/translations/en-AU.json").read_text())
    assert title_data == {"APP_NAME": f"Satisfactory Modeler - {name}", "OTHER": "kept"}
    main_title = json.loads((installation.app / "languages/translations/en-AU.json").read_text())
    assert main_title["APP_NAME"] == "Satisfactory Modeler"

    autosave = project / "save.sfmd"
    autosave.write_bytes(b"newer working model")
    assert_success(installation.run("--newin", "--debug", source.name))
    assert autosave.read_bytes() == b"newer working model"
    recovery = project / "temp_save.sfmd"
    autosave.rename(recovery)
    assert_success(installation.run("--debug", source.name))
    assert not autosave.exists()
    assert recovery.read_bytes() == b"newer working model"
    assert source.read_bytes() == b"original export"
    assert not (installation.root / "updater-called").exists()


def test_dragged_paths_concurrent_projects_and_pid_isolation(installation: Installation) -> None:
    name = "Main Factory - BioPower Old"
    first_dir = installation.app / f".{name}"
    second_dir = installation.app / ".New Factory"
    (installation.app / f"{name}.sfmd").write_bytes(b"first project")
    command = (
        f"MODELER_TEST_HOLD=1 {shlex.quote(str(installation.script))} --newin "
        r"Storage\ HD/modeler/Main\ Factory\ -\ BioPower\ Old.sfmd"
    )
    assert_success(installation.shell(command))
    first_pid = int((first_dir / f"{name}.pid").read_text())
    try:
        assert (first_dir / "save.sfmd").read_bytes() == b"first project"
        duplicate = installation.run("--debug", f"{name}.sfmd")
        assert duplicate.returncode != 0
        assert "autosave folder is locked" in duplicate.stderr
        assert int((first_dir / f"{name}.pid").read_text()) == first_pid
        assert_success(installation.run("--debug", "New Factory.sfmd"))
        assert int((second_dir / "New Factory.pid").read_text()) != first_pid
        assert not (second_dir / "save.sfmd").exists()
        assert not (installation.app / "New Factory.sfmd").exists()
        assert (installation.app / "modeler.pid").read_text() == "original PID"
    finally:
        os.kill(first_pid, signal.SIGTERM)

    for _ in range(30):
        reopen = installation.run("--debug", f"{name}.sfmd")
        if reopen.returncode == 0:
            break
        assert "autosave folder is locked" in reopen.stderr
        time.sleep(0.05)
    assert_success(reopen)


def test_workspace_collisions_and_invalid_arguments(installation: Installation) -> None:
    assert_success(installation.run("--debug", "Start.sfmd"))
    other_dir = installation.root / "another location"
    other_dir.mkdir()
    other_file = other_dir / "Start.sfmd"
    other_file.write_bytes(b"another project with the same name")
    collision = installation.run("--debug", other_file)
    assert collision.returncode != 0
    assert "belongs to a different .sfmd file" in collision.stderr

    unrelated = installation.app / ".Unrelated"
    unrelated.mkdir()
    (unrelated / "existing").touch()
    collision = installation.run("--debug", "Unrelated.sfmd")
    assert collision.returncode != 0
    assert list(unrelated.iterdir()) == [unrelated / "existing"]

    no_file = installation.run("--newin")
    assert no_file.returncode != 0
    assert "requires a .sfmd filename" in no_file.stderr
    forced = installation.run("--fupdate", "Start.sfmd")
    assert forced.returncode != 0
    assert not (installation.root / "updater-called").exists()
