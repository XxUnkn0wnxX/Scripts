from __future__ import annotations

import errno
import fcntl
import json
import os
import pty
import select
import shlex
import shutil
import signal
import struct
import subprocess
import termios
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

    def terminal(self, command: str, reply: str = "") -> subprocess.CompletedProcess[str]:
        master, slave = pty.openpty()
        try:
            fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 100, 0, 0))
            with subprocess.Popen(
                [ZSH, "-fc", command],
                cwd=self.root,
                env=self.env,
                stdin=slave,
                stdout=subprocess.PIPE,
                stderr=slave,
                text=True,
                start_new_session=True,
                preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
            ) as process:
                transcript = bytearray()
                sent = False
                cursor_reports = 0
                deadline = time.monotonic() + 10
                while time.monotonic() < deadline:
                    ready, _, _ = select.select([master], [], [], 0.05)
                    if ready:
                        try:
                            chunk = os.read(master, 4096)
                        except OSError as error:
                            if error.errno != errno.EIO:
                                raise
                            break
                        if not chunk:
                            break
                        transcript.extend(chunk)
                        # fzf's inline layout asks the terminal for its cursor position.
                        while cursor_reports < transcript.count(b"\x1b[6n"):
                            os.write(master, b"\x1b[1;1R")
                            cursor_reports += 1
                        if reply and not sent and b"Project>" in transcript:
                            os.write(master, reply.encode())
                            sent = True
                    elif process.poll() is not None:
                        break
                else:
                    if process.poll() is None:
                        os.killpg(process.pid, signal.SIGTERM)
                    raise subprocess.TimeoutExpired(process.args, 10, stderr=transcript.decode())
                stdout, _ = process.communicate(timeout=1)
                return subprocess.CompletedProcess(process.args, process.returncode, stdout, transcript.decode())
        finally:
            os.close(slave)
            os.close(master)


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
    env["TERM"] = "xterm-256color"
    env["MODELER_TEST_UPDATE"] = str(tmp_path / "updater-called")
    return Installation(tmp_path, launcher, app, env)


@pytest.fixture
def installed_fzf(installation: Installation) -> None:
    fzf = shutil.which("fzf")
    if fzf is None:
        pytest.skip("fzf is required for interactive picker tests")
    (installation.root / "bin/fzf").symlink_to(fzf)


def assert_success(result: subprocess.CompletedProcess[str]) -> None:
    assert result.returncode == 0, result.stdout + result.stderr


@pytest.mark.usefixtures("installed_fzf")
def test_terminal_alias_picker_filters_top_level_files(installation: Installation) -> None:
    installation.env["FZF_DEFAULT_OPTS"] = "--filter unrelated --print-query"
    app = installation.app
    (app / "Alpha Factory.sfmd").write_bytes(b"first project")
    (app / "Beta.SFMD").write_bytes(b"second project")
    (app / "Unrelated.txt").touch()
    (app / "temp_save.sfmd").touch()
    (app / "sync_save.sfmd").touch()
    (app / "Directory.sfmd").mkdir()
    backups = app / "backup_saves"
    backups.mkdir()
    (backups / "Old Backup.sfmd").touch()
    subfolder = app / "subfolder"
    subfolder.mkdir()
    (subfolder / "Nested Export.sfmd").touch()

    alias_target = shlex.quote(str(installation.script))
    result = installation.terminal(f"alias smod={shlex.quote(alias_target)}\neval smod", "\x1b[A\r")
    assert_success(result)
    assert "Alpha Factory.sfmd" in result.stderr
    assert "Beta.SFMD" in result.stderr
    for excluded in (
        "Unrelated.txt", "Directory.sfmd", "Old Backup.sfmd", "Nested Export.sfmd",
        "temp_save.sfmd", "sync_save.sfmd",
    ):
        assert excluded not in result.stderr
    assert (app / ".Beta/save.sfmd").read_bytes() == b"second project"
    assert not (app / ".Alpha Factory").exists()
    assert not (installation.root / "updater-called").exists()


@pytest.mark.usefixtures("installed_fzf")
@pytest.mark.parametrize(
    ("keys", "project_name"),
    [
        ("\t\t\r", "Alpha [North]"),
        ("\x1b[B\x1b[B\x1b[B\x1b[A\r", "Alpha [North]"),
        ("\x1b[A\r", "Beta Factory"),
    ],
)
def test_terminal_keys_select_existing_project(
    installation: Installation, keys: str, project_name: str,
) -> None:
    for name in ("Alpha [North]", "Beta Factory"):
        (installation.app / f"{name}.sfmd").write_text(name)

    command = f"{shlex.quote(str(installation.script))} --debug"
    result = installation.terminal(command, keys)
    assert_success(result)
    assert "Tab or Up/Down" in result.stderr
    assert (installation.app / f".{project_name}/save.sfmd").read_text() == project_name


@pytest.mark.usefixtures("installed_fzf")
def test_terminal_picker_scrolls_past_the_initial_screen(installation: Installation) -> None:
    for index in range(1, 21):
        (installation.app / f"Factory {index:02d}.sfmd").write_text(str(index))

    command = f"{shlex.quote(str(installation.script))} --debug"
    result = installation.terminal(command, "\x1b[B" * 21 + "\r")
    assert_success(result)
    assert "Factory 20.sfmd" in result.stderr
    assert (installation.app / ".Factory 20/save.sfmd").read_text() == "20"


@pytest.mark.usefixtures("installed_fzf")
def test_terminal_picker_cancels_open_project_and_launches_another(installation: Installation) -> None:
    first = installation.app / "Alpha Factory.sfmd"
    second = installation.app / "Beta Factory.sfmd"
    first.write_bytes(b"first project")
    second.write_bytes(b"second project")
    first_dir = installation.app / ".Alpha Factory"
    second_dir = installation.app / ".Beta Factory"
    launcher = shlex.quote(str(installation.script))
    command = f"alias smod={shlex.quote(launcher)}\neval smod"
    assert_success(installation.shell(f"MODELER_TEST_HOLD=1 {launcher} {shlex.quote(first.name)}"))
    first_pid_file = first_dir / "Alpha Factory.pid"
    first_pid = int(first_pid_file.read_text())
    try:
        duplicate = installation.terminal(command, "\x1b[B\x1b[B\r")
        assert duplicate.returncode == 1
        assert "Project already open: Alpha Factory. Launch canceled." in duplicate.stderr
        assert int(first_pid_file.read_text()) == first_pid
        assert not second_dir.exists()

        another = installation.terminal(command, "\x1b[A\r")
        assert_success(another)
        assert (second_dir / "save.sfmd").read_bytes() == b"second project"
        assert int((second_dir / "Beta Factory.pid").read_text()) != first_pid
        assert (first_dir / "save.sfmd").read_bytes() == b"first project"
        assert not (installation.root / "updater-called").exists()
    finally:
        os.kill(first_pid, signal.SIGTERM)


@pytest.mark.usefixtures("installed_fzf")
def test_terminal_enter_resumes_most_recent_session_with_missing_export(installation: Installation) -> None:
    external_dir = installation.root / "External saves"
    external_dir.mkdir()
    source = external_dir / "Vanishing Factory.sfmd"
    source.write_bytes(b"previous export")
    assert_success(installation.run("--debug", source))
    assert_success(installation.run("--debug", "Older Factory.sfmd"))

    project = installation.app / ".Vanishing Factory"
    working_save = project / "save.sfmd"
    working_save.write_bytes(b"latest working autosave")
    external_dir.rename(installation.root / "Moved saves")
    os.utime(installation.app / "modeler.pid", (1000, 1000))
    os.utime(installation.app / ".Older Factory/Older Factory.pid", (1001, 1001))
    os.utime(project / "Vanishing Factory.pid", (1002, 1002))

    command = f"{shlex.quote(str(installation.script))} --debug"
    result = installation.terminal(command, "\r")
    assert_success(result)
    assert "Resume last session (Vanishing Factory.sfmd)" in result.stderr
    assert "Vanishing Factory" in result.stdout
    assert "DEBUG (attached, logging)" in result.stdout
    assert working_save.read_bytes() == b"latest working autosave"
    assert not (installation.root / "updater-called").exists()

    (installation.app / "modeler.pid").unlink()
    result = installation.terminal(command, "\t\x1b[Z\r")
    assert_success(result)
    assert "Resume last session (Vanishing Factory.sfmd)" in result.stderr
    assert "Vanishing Factory" in result.stdout

    # Selecting Default autosave opens the original session. Its launch timestamp
    # makes it the next blank selection even with named autosaves available.
    result = installation.terminal(command, "\x1b[B\r")
    assert_success(result)
    assert (installation.root / "updater-called").exists()
    result = installation.terminal(command, "\r")
    assert_success(result)
    assert "Resume last session (default autosave)" in result.stderr
    assert Path((installation.app / ".test-cwd").read_text().strip()) == installation.app.resolve()


@pytest.mark.usefixtures("installed_fzf")
def test_terminal_no_history_uses_default_and_keeps_flag_behavior(installation: Installation) -> None:
    launcher = shlex.quote(str(installation.script))
    result = installation.terminal(f"{launcher} --debug", "Fresh Factory.sfmd\x1b")
    assert_success(result)
    assert not (installation.app / ".test-java-pid").exists()
    assert not (installation.app / ".Fresh Factory").exists()

    help_result = installation.terminal(f"{launcher} --help")
    assert_success(help_result)
    assert "Project>" not in help_result.stderr
    assert not (installation.root / "updater-called").exists()

    result = installation.terminal(f"{launcher} --debug", "\r")
    assert_success(result)
    assert "Resume last session (default autosave)" in result.stderr
    assert (installation.app / "save.sfmd").read_bytes() == b"main autosave"
    (installation.root / "updater-called").unlink()

    source = installation.root / "Project outside Modeler.sfmd"
    source.write_bytes(b"project outside the installation")
    result = installation.terminal(f"{launcher} --debug {shlex.quote(str(source))}")
    assert_success(result)
    assert "Project>" not in result.stderr
    assert not (installation.root / "updater-called").exists()

    result = installation.terminal(f"{launcher} --debug --fupdate")
    assert_success(result)
    assert "Project>" not in result.stderr
    assert "Force update: yes" in result.stdout
    assert (installation.root / "updater-called").exists()


def test_missing_fzf_only_blocks_the_interactive_picker(installation: Installation) -> None:
    bin_dir = installation.root / "bin"
    (bin_dir / "zsh").symlink_to(ZSH)
    installation.env["PATH"] = f"{bin_dir}:/usr/bin:/bin"
    launcher = shlex.quote(str(installation.script))
    result = installation.terminal(launcher)
    assert result.returncode == 1
    assert "fzf is required for the project picker" in result.stderr
    assert not (installation.root / "updater-called").exists()

    result = installation.terminal(f"{launcher} --debug somefile")
    assert_success(result)
    assert (installation.app / ".somefile").is_dir()


def test_extensionless_argument_opens_existing_or_starts_blank(installation: Installation) -> None:
    launcher = shlex.quote(str(installation.script))
    source = installation.app / "My Cool Factory.sfmd"
    source.write_bytes(b"existing project")

    assert_success(installation.shell(f"{launcher} --debug " + r"My\ Cool\ Factory"))
    project = installation.app / ".My Cool Factory"
    assert (project / "save.sfmd").read_bytes() == b"existing project"
    assert (project / ".project-source").read_text().strip() == str(source.resolve())
    assert_success(installation.run("--debug", source.name))
    assert not (installation.app / ".My Cool Factory.sfmd").exists()
    assert not (installation.app / "My Cool Factory.sfmd.sfmd").exists()

    drafts = installation.root / "My Drafts"
    drafts.mkdir()
    assert_success(installation.shell(f"{launcher} --debug " + r"./My\ Drafts/New\ Factory"))
    blank = installation.app / ".New Factory"
    assert blank.is_dir()
    assert not (blank / "save.sfmd").exists()
    assert (blank / ".project-source").read_text().strip() == str(drafts.resolve() / "New Factory.sfmd")


def test_default_debug_java_flags_and_exit_status(installation: Installation) -> None:
    help_result = installation.run("--help")
    assert_success(help_result)
    assert [line for line in help_result.stdout.splitlines() if line.endswith(":")] == ["Usage:", "Options:"]
    assert "Example: ./satisfactory-modeler.zsh somefile\n" in help_result.stdout
    assert "Run without arguments to open the project picker in Terminal." in help_result.stdout
    assert "--debug" in help_result.stdout and "--fupdate" in help_result.stdout
    assert "--newin" not in help_result.stdout
    assert help_result.stdout.count("--help") == 1
    assert all(not line.lstrip().startswith("-h ") for line in help_result.stdout.splitlines())
    short_help = installation.run("-h")
    assert_success(short_help)
    assert short_help.stdout == help_result.stdout
    for option in ("--unknown", "--newin"):
        unknown = installation.run(option)
        assert unknown.returncode != 0
        assert f"Unknown argument: {option}" in unknown.stderr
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


@pytest.mark.usefixtures("installed_fzf")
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

    installation.app.rename(installation.root / "original fixture")
    jar = installation.app / "modeler.jar"
    initial = installation.terminal(f"{shlex.quote(str(installation.script))} --debug", "\r")
    assert_success(initial)
    assert "Resume last session (default autosave)" in initial.stderr
    assert "Forcing a fresh updater download" in initial.stderr
    assert request_log.read_text().splitlines() == ["page", "metadata", "probe", "download"]
    assert jar.read_bytes() == b"downloaded fixture JAR"
    assert (installation.app / "updater/satisfactory-modeler.zip").is_file()
    assert (installation.app / ".SMU_conf").is_file()
    (installation.app / "save.sfmd").write_bytes(b"main autosave")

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
    assert_success(installation.run("--debug", source.name))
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
        f"MODELER_TEST_HOLD=1 {shlex.quote(str(installation.script))} "
        r"Storage\ HD/modeler/Main\ Factory\ -\ BioPower\ Old.sfmd"
    )
    assert_success(installation.shell(command))
    first_pid = int((first_dir / f"{name}.pid").read_text())
    try:
        assert (first_dir / "save.sfmd").read_bytes() == b"first project"
        duplicate = installation.run("--debug", f"{name}.sfmd")
        assert duplicate.returncode != 0
        assert "Project already open" in duplicate.stderr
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
        assert "Project already open" in reopen.stderr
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

    forced = installation.run("--fupdate", "Start.sfmd")
    assert forced.returncode != 0
    assert not (installation.root / "updater-called").exists()
