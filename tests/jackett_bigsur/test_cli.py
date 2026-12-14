"""Isolated fixtures; never run Jackett, use actual GitHub, or manage real agents."""
from __future__ import annotations

import hashlib
import json
import os
import plistlib
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "shell/jackett_bigsur.zsh"

# All external state-changing commands are mocked; actual zsh, jq, tar, gzip,
# diff, shasum, stat and macOS plist parsing exercise the real updater paths.
FAKE = r'''
import json, os, shutil, signal, sys
from pathlib import Path
name=Path(sys.argv[0]).name
args=sys.argv[1:]
r=Path(os.environ['FIXTURE_ROOT']); state=r/'state'; log=r/'commands.log'
def record(line):
    with log.open('a') as f: f.write(line+'\n')
if name=='curl':
    out=Path(args[args.index('-o')+1]); auth='@-' in args
    assert '--disable' in args and '--proto' in args
    assert not any('fixture-token' in a for a in args)
    if any(a.startswith('https://api.github.com/') for a in args):
        record('metadata auth' if auth else 'metadata anonymous')
        if auth:
            assert sys.stdin.read().strip()=='Authorization: Bearer fixture-token'
            if os.environ.get('REJECT_TOKEN'): sys.exit(22)
        shutil.copyfile(r/'release.json',out)
    else:
        assert not auth and '--proto-redir' in args
        assert any(a.startswith('https://github.com/Jackett/Jackett/releases/download/') for a in args)
        record('download'); shutil.copyfile(r/'release.tar.gz',out)
elif name=='monodis':
    assert args[0]=='--assembly'
    p=Path(args[1]); print('Name: '+p.stem); print('Version: '+p.read_text().strip()+'.0')
elif name=='mono':
    raise AssertionError('Do not run Mono/Jackett in the fixtures')
elif name=='launchctl':
    action,spec=args[:2]; record(action+' '+spec+(' '+args[2] if action=='bootstrap' else ''))
    job=json.loads(state.read_text())
    if action=='print':
        if not spec.startswith('gui/') or job=='unloaded': print('Could not find service'); sys.exit(113)
        target=os.environ['JACKETT_INSTALL_DIR']; mono=str(r/'bin'/'mono')
        assembly=target+'/JackettConsole.exe' if job!='foreign' else '/other/JackettConsole.exe'
        print('Jackett = {\n\tstate = '+('waiting' if job=='idle' else 'running'))
        print('\tprogram = '+mono+'\n\targuments = {\n\t\t'+mono+'\n\t\t'+assembly+'\n\t\t--NoUpdates\n\t}')
        print('\tworking directory = '+target+'\n\tenvironment = {\n\t\tXDG_CONFIG_HOME => '+os.environ['JACKETT_XDG_CONFIG_HOME']+'\n\t}')
        if job!='idle': print('\tpid = 999999')
        print('}')
    elif action=='bootout': state.write_text('"unloaded"')
    elif action=='bootstrap':
        if os.environ.get('FAIL_BOOTSTRAP'): sys.exit(1)
        state.write_text('"running"')
    else: raise AssertionError(args)
elif name=='lsof':
    if '-d' in args:
        print('p999998\nfcwd\nn'+os.environ['JACKETT_INSTALL_DIR'])
    elif os.environ.get('MANUAL_USERS'): print('999998')
    else: sys.exit(1)
elif name=='ps':
    if os.environ.get('RELATIVE_MANUAL'): print('999998 '+os.environ.get('MONO_PROCESS_NAME','mono')+' ./JackettConsole.exe --NoUpdates')
elif name=='sleep': pass
elif name=='osascript':
    src,dst=map(Path,args[-2:]); exclusive='args[1], 4)' in args[-3]
    record(('rename ' if exclusive else 'publish ')+src.name+' -> '+dst.name)
    if exclusive:
        count=sum(s.startswith('rename ') for s in log.read_text().splitlines())
        if os.environ.get('FAIL_RENAME_AT')==str(count): sys.exit(1)
        if os.path.lexists(dst): sys.exit(1)
        os.rename(src,dst)
        if os.environ.get('INTERRUPT_AFTER_RENAME_AT')==str(count):
            os.kill(os.getppid(),signal.SIGINT); sys.exit(1)
    else:
        if os.environ.get('FAIL_PUBLISH'): sys.exit(1)
        os.replace(src,dst)
elif name=='PlistBuddy':
    import plistlib
    try:
        obj=plistlib.loads(Path(args[-1]).read_bytes())
        for key in args[1].removeprefix('Print :').split(':'):
            obj=obj[int(key)] if isinstance(obj,list) else obj[key]
        print(obj)
    except (KeyError,IndexError): sys.exit(1)
else: raise AssertionError(name)
'''


HTML_PREFIX = '<div id="warning-external-access" hidden>Security Risk</div>\n'
PROMOTION = ('    <div id="can-upgrade-from-mono" hidden class="alert alert-info" role="alert">\n'
             '        <strong>Standalone version of Jackett is now available - Mono not required</strong>\n'
             '        To upgrade to the standalone version of Jackett, click here.\n'
             '    </div>\n')
HTML_SUFFIX = '<div id="unrelated-notice">Another notice</div>\n'
HTML_ORIGINAL = HTML_PREFIX + PROMOTION + HTML_SUFFIX
HTML_PATCHED = HTML_PREFIX + HTML_SUFFIX
NOTICE_LOG = "Removed the dashboard notice about switching from Mono to standalone Jackett (staged copy)"


def bundle(directory: Path, version: str, marker: str):
    directory.mkdir(parents=True)
    for name in ("JackettConsole.exe", "JackettUpdater.exe", "Jackett.Common.dll"):
        (directory / name).write_text(version)
    (directory / "Content").mkdir()
    (directory / "Content/index.html").write_text(HTML_ORIGINAL)
    (directory / "Content/custom.js").write_text(marker)
    (directory / "Definitions").mkdir()
    (directory / "Definitions/upstream.yml").write_text("id: upstream\n")


class Fixture:
    def __init__(self, root: Path):
        self.root = root
        self.home = root / "home"
        self.target = self.home / "Apps/Jackett-Mono"
        self.config_home = self.home / "Library/Application Support"
        self.config = self.config_home / "Jackett"
        self.backup = self.target.with_name("Jackett-Mono.backup.tar.gz")
        self.plist = self.home / "Library/LaunchAgents/Jackett.plist"
        self.bin = root / "bin"
        self.bin.mkdir()
        fake = self.bin / "dispatcher"
        fake.write_text(f"#!{sys.executable}\n" + FAKE)
        fake.chmod(0o755)
        for name in ("curl", "monodis", "mono", "launchctl", "lsof", "ps", "sleep", "osascript", "PlistBuddy"):
            # Copies rather than symlinks, so canonical mono and plist agree.
            tool = self.bin / name
            tool.write_bytes(fake.read_bytes())
            tool.chmod(0o755)
        bundle(self.target, "0.25.117", "old")
        (self.target / "Definitions/stale.yml").write_text("id: obsolete\n")
        (self.config / "Indexers").mkdir(parents=True)
        (self.config / "DataProtection").mkdir()
        (self.config / "ServerConfig.json").write_text('{"APIKey":"fixture-secret","Port":8083}')
        (self.config / "Indexers/current.json").write_text("fixture configuration")
        (self.config / "Indexers/current.json.bak").write_text("fixture backup")
        (self.config / "DataProtection/key.xml").write_text("fixture key")
        self.plist.parent.mkdir(parents=True)
        self.plist.write_bytes(plistlib.dumps({"Label":"Jackett", "ProgramArguments":[str(self.bin/"mono"),str(self.target/"JackettConsole.exe"),"--NoUpdates"],"WorkingDirectory":str(self.target),"EnvironmentVariables":{"XDG_CONFIG_HOME":str(self.config_home)}}))
        self.state = root / "state"
        self.set_state("unloaded")
        self.release("0.25.118")

    def release(self, version, unsafe=None):
        stage=self.root/"upstream"
        if not stage.exists(): bundle(stage, version, "vanilla")
        archive=self.root/"release.tar.gz"
        with tarfile.open(archive,"w:gz") as tf:
            tf.add(stage, arcname="Jackett")
            if unsafe:
                member=tarfile.TarInfo(unsafe); member.type=tarfile.SYMTYPE; member.linkname="../../outside"; tf.addfile(member)
        self.metadata={"tag_name":"v"+version,"draft":False,"prerelease":False,"assets":[{"name":"Jackett.Binaries.Mono.tar.gz","browser_download_url":f"https://github.com/Jackett/Jackett/releases/download/v{version}/Jackett.Binaries.Mono.tar.gz","digest":"sha256:"+hashlib.sha256(archive.read_bytes()).hexdigest(),"size":archive.stat().st_size}]}
        self.save_metadata()

    def save_metadata(self): (self.root/"release.json").write_text(json.dumps(self.metadata))
    def set_state(self, state): self.state.write_text(json.dumps(state))
    def calls(self): return (self.root/"commands.log").read_text().splitlines()
    def service_actions(self): return [c for c in self.calls() if c.startswith(("bootout ","bootstrap "))]
    def run(self, **extra):
        env=os.environ.copy()
        env.pop("HOMEBREW_GITHUB_API_TOKEN",None)
        env.update({"HOME":str(self.home),"PATH":f"{self.bin}:{env['PATH']}","FIXTURE_ROOT":str(self.root),"JACKETT_INSTALL_DIR":str(self.target),"JACKETT_XDG_CONFIG_HOME":str(self.config_home),"JACKETT_BACKUP_ARCHIVE":str(self.backup),"JACKETT_MANAGE_LAUNCH_AGENT":"true","JACKETT_LAUNCH_AGENT_DIR":str(self.plist.parent),"JACKETT_LAUNCH_AGENT":"Jackett"})
        env.update(extra)
        assert self.target.is_relative_to(self.root) and self.config.is_relative_to(self.root)
        return subprocess.run(["zsh","-f",str(SCRIPT)],env=env,cwd=self.root,text=True,capture_output=True,timeout=30)
    def old_is_intact(self):
        assert (self.target/"Content/custom.js").read_text()=="old"
        assert (self.target/"Definitions/stale.yml").exists()
    def assert_installed(self):
        assert (self.target/"Content/custom.js").read_text()=="vanilla"
        assert (self.target/"Content/index.html").read_text()==HTML_PATCHED
        assert not (self.target/"Definitions/stale.yml").exists()
        assert (self.target/"JackettConsole.exe").read_text()=="0.25.118"
        assert self.backup.stat().st_mode & 0o777 == 0o600
        with tarfile.open(self.backup) as tf:
            assert tf.extractfile("Jackett-Mono/Content/custom.js").read()==b"old"
            assert tf.extractfile("Jackett/ServerConfig.json").read()==(self.config/"ServerConfig.json").read_bytes()
            assert tf.extractfile("Jackett/Indexers/current.json.bak").read()==b"fixture backup"
            assert tf.extractfile("Jackett/DataProtection/key.xml").read()==b"fixture key"
        assert (self.config/"Indexers/current.json").read_text()=="fixture configuration"
        assert not list(self.target.parent.glob(".Jackett-Mono.txn.*"))


@pytest.fixture
def f(tmp_path): return Fixture(tmp_path)


@pytest.mark.parametrize("state", ["running", "unloaded", "missing"])
def test_full_replacement_and_state(f, state):
    if state=="missing": f.plist.unlink()
    else: f.set_state(state)
    f.backup.write_text("previous backup")
    result=f.run(HOMEBREW_GITHUB_API_TOKEN="fixture-token")
    assert result.returncode==0, result.stdout+result.stderr
    assert NOTICE_LOG in result.stdout
    f.assert_installed()
    assert f.calls()[:2]==["metadata auth","download"]
    actions=f.service_actions()
    if state=="running":
        assert len(actions)==2 and actions[0].startswith("bootout") and actions[1].startswith("bootstrap")
        assert "Unloading launch agent Jackett" in result.stdout and "Reloading launch agent Jackett" in result.stdout
    else: assert not actions and "Unloading launch agent" not in result.stdout and "Reloading launch agent" not in result.stdout
    assert "fixture-token" not in result.stdout+result.stderr


@pytest.mark.parametrize("leftover", ["metadata", "unexpected", "replacement"])
def test_finder_metadata_during_cleanup(f, leftover):
    # Simulate Finder writing after rm has enumerated the transaction contents.
    shim = f.bin / "rm"
    shim.write_text(r'''#!/usr/bin/env zsh
dir=${argv[-1]}
if [[ ${dir:h} == "$HOME/Apps" && ${dir:t} == .Jackett-Mono.txn.* && -f "$dir/release.json" ]]; then
  /bin/rm -rf -- "$dir"/*(DN) || exit 1
  if [[ $LEFTOVER == replacement ]]; then
    mv "$dir" "$FIXTURE_ROOT/retired" && mkdir "$dir" || exit 1
  fi
  : > "$dir/.DS_Store"
  : > "$HOME/Apps/.Jackett-Mono.jackett-lock/.DS_Store"
  [[ $LEFTOVER == unexpected ]] && print keep > "$dir/unexpected"
  : > "$FIXTURE_ROOT/injected"
  exec /bin/rmdir "$dir"
fi
exec /bin/rm "$@"
''')
    shim.chmod(0o755)
    result = f.run(LEFTOVER=leftover, JACKETT_MANAGE_LAUNCH_AGENT="false")
    assert result.returncode == 0, result.stdout + result.stderr
    assert (f.root / "injected").exists()
    assert not (f.target.parent / ".Jackett-Mono.jackett-lock").exists()
    if leftover == "metadata":
        assert not result.stderr
        f.assert_installed()
        return
    txn, = f.target.parent.glob(".Jackett-Mono.txn.*")
    assert "WARNING" in result.stderr and str(txn) in result.stderr
    if leftover == "replacement":
        assert "identity changed" in result.stderr and (txn / ".DS_Store").exists()
    else:
        assert (txn / "unexpected").read_text() == "keep\n"


def test_auth_rejected_then_anonymous(f):
    result=f.run(HOMEBREW_GITHUB_API_TOKEN="fixture-token",REJECT_TOKEN="1")
    assert result.returncode==0, result.stdout+result.stderr
    assert f.calls()[:3]==["metadata auth","metadata anonymous","download"]
    f.assert_installed()


def test_custom_agent_directory_and_filename(f):
    custom_dir=f.home/"Library/Custom LaunchAgents"; custom_dir.mkdir()
    custom=custom_dir/"MyJackett.plist"; f.plist.rename(custom)
    before=custom.read_bytes(); f.set_state("running")
    result=f.run(JACKETT_LAUNCH_AGENT_DIR=str(custom_dir),JACKETT_LAUNCH_AGENT="MyJackett")
    assert result.returncode==0, result.stdout+result.stderr
    assert len(f.service_actions())==2 and str(custom) in f.service_actions()[1]
    assert custom.read_bytes()==before and not f.plist.exists()
    f.assert_installed()


def test_anonymous_noop_then_same_version_drift(f):
    for p in (f.target/"JackettConsole.exe",f.target/"JackettUpdater.exe",f.target/"Jackett.Common.dll"): p.write_text("0.25.118")
    (f.target/"Content/custom.js").write_text("vanilla")
    (f.target/"Content/index.html").write_text(HTML_PATCHED)
    (f.target/"Definitions/stale.yml").unlink()
    f.set_state("running")
    result=f.run()
    assert result.returncode==0, result.stdout+result.stderr
    assert "already matches the staged release" in result.stdout and f.calls()==["metadata anonymous","download"] and not f.backup.exists()
    (f.target/"Content/custom.js").write_text("old")
    (f.target/"Definitions/stale.yml").write_text("obsolete")
    result=f.run()
    assert result.returncode==0, result.stdout+result.stderr
    f.assert_installed()


def test_same_version_promotion_only_drift_replaces_then_noop(f):
    for p in (f.target/"JackettConsole.exe", f.target/"JackettUpdater.exe", f.target/"Jackett.Common.dll"):
        p.write_text("0.25.118")
    (f.target/"Content/custom.js").write_text("vanilla")
    (f.target/"Definitions/stale.yml").unlink()
    f.set_state("running")
    result=f.run()
    assert result.returncode==0, result.stdout+result.stderr
    assert (f.target/"Content/index.html").read_text()==HTML_PATCHED
    assert [c.split()[0] for c in f.service_actions()]==["bootout","bootstrap"]
    with tarfile.open(f.backup) as tf:
        assert tf.extractfile("Jackett-Mono/Content/index.html").read()==HTML_ORIGINAL.encode()
    backup_before=f.backup.read_bytes()
    result=f.run()
    assert result.returncode==0 and "already matches the staged release" in result.stdout
    assert [c.split()[0] for c in f.service_actions()]==["bootout","bootstrap"]
    assert f.backup.read_bytes()==backup_before


@pytest.mark.parametrize("markup", [HTML_PATCHED, HTML_PREFIX + PROMOTION.replace("<strong>", "<div><strong>").replace("</strong>", "</strong></div>") + HTML_SUFFIX])
def test_absent_or_changed_promotion_is_not_broadly_removed(f, markup):
    (f.root/"upstream/Content/index.html").write_text(markup)
    f.release("0.25.118")
    result=f.run()
    assert result.returncode==0, result.stdout+result.stderr
    assert (f.target/"Content/index.html").read_text()==markup
    assert NOTICE_LOG not in result.stdout
    assert ("markup changed" in result.stdout)==(markup!=HTML_PATCHED)


@pytest.mark.parametrize("case", ["digest", "duplicate_asset", "symlink", "traversal", "wrong_version"])
def test_bad_release_before_service_changes(f, case):
    f.set_state("running")
    if case=="digest": f.metadata["assets"][0]["digest"]="sha256:"+"0"*64
    elif case=="duplicate_asset": f.metadata["assets"].append(f.metadata["assets"][0])
    elif case=="symlink": f.release("0.25.118",unsafe="Jackett/link")
    elif case=="traversal": f.release("0.25.118",unsafe="Jackett/../link")
    else: f.release("0.25.119")  # metadata tag differs from assembly contents
    f.save_metadata()
    result=f.run()
    assert result.returncode!=0
    f.old_is_intact(); assert not f.service_actions() and not f.backup.exists()


@pytest.mark.parametrize("case", ["idle", "foreign", "manual", "relative", "relative-sgen64"])
def test_in_use_or_mismatched_is_refused(f, case):
    extra={}
    if case in ("idle","foreign"): f.set_state(case)
    elif case=="manual": extra["MANUAL_USERS"]="1"
    else:
        extra["RELATIVE_MANUAL"]="1"
        if case=="relative-sgen64": extra["MONO_PROCESS_NAME"]="/Library/Frameworks/Mono.framework/Versions/Current/bin/mono-sgen64"
    result=f.run(**extra)
    assert result.returncode!=0, result.stdout+result.stderr
    f.old_is_intact(); assert not f.service_actions() and not f.backup.exists()


@pytest.mark.parametrize("failure", ["FAIL_RENAME_AT", "FAIL_PUBLISH"])
def test_recovery_before_startup(f, failure):
    f.set_state("running"); f.backup.write_text("previous backup")
    result=f.run(**{failure:"2" if failure=="FAIL_RENAME_AT" else "1"})
    assert result.returncode!=0
    f.old_is_intact(); assert f.backup.read_text()=="previous backup"
    assert [c.split()[0] for c in f.service_actions()]==["bootout","bootstrap"]


def test_bootstrap_failure_retains_candidate_and_backup(f):
    f.set_state("running")
    result=f.run(FAIL_BOOTSTRAP="1")
    assert result.returncode!=0
    f.assert_installed()
    assert [c.split()[0] for c in f.service_actions()]==["bootout","bootstrap"]


@pytest.mark.parametrize("rename", ["1", "2"])
def test_interrupt_during_swap_restores_old_and_running_state(f, rename):
    f.set_state("running"); f.backup.write_text("previous backup")
    result=f.run(INTERRUPT_AFTER_RENAME_AT=rename)
    assert result.returncode!=0, result.stdout+result.stderr
    f.old_is_intact(); assert f.backup.read_text()=="previous backup"
    assert [c.split()[0] for c in f.service_actions()]==["bootout","bootstrap"]


def test_lock_refuses_without_side_effects(f):
    lock = f.target.parent / ".Jackett-Mono.jackett-lock"
    lock.mkdir()
    (lock / ".DS_Store").touch()
    result=f.run()
    assert result.returncode!=0 and "Update lock exists" in result.stderr
    assert (lock / ".DS_Store").exists()
    f.old_is_intact(); assert not f.backup.exists() and not (f.root/"commands.log").exists()
