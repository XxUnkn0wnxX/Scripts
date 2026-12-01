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


def test_workspace_collisions_and_default_launch(installation: Installation) -> None:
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

    assert_success(installation.run("--debug"))
    assert (installation.root / "updater-called").is_file()
    assert Path((installation.app / ".test-cwd").read_text().strip()) == installation.app.resolve()
    assert (installation.app / ".test-argv").read_text().splitlines()[-1] == "modeler.jar"
    assert (installation.app / "save.sfmd").read_bytes() == b"main autosave"
