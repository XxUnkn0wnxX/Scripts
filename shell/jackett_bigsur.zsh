#!/usr/bin/env zsh
set -euo pipefail
unsetopt xtrace
umask 077

# Update the official Jackett Mono release on older macOS.
# Editable defaults; exported values are optional overrides.
JACKETT_INSTALL_DIR="${JACKETT_INSTALL_DIR:-$HOME/Apps/Jackett-Mono}"
JACKETT_XDG_CONFIG_HOME="${JACKETT_XDG_CONFIG_HOME:-$HOME/Library/Application Support}"
JACKETT_MANAGE_LAUNCH_AGENT="${JACKETT_MANAGE_LAUNCH_AGENT:-true}"
JACKETT_LAUNCH_AGENT_DIR="${JACKETT_LAUNCH_AGENT_DIR:-$HOME/Library/LaunchAgents}"
JACKETT_LAUNCH_AGENT="${JACKETT_LAUNCH_AGENT:-Jackett}"
JACKETT_BACKUP_ARCHIVE="${JACKETT_BACKUP_ARCHIVE:-$JACKETT_INSTALL_DIR.backup.tar.gz}"

usage() {
  cat <<'HELP'
Usage: jackett_bigsur.zsh [--help]
Download and verify the latest stable, complete official Jackett Mono release.
Hide only the dashboard notice about switching from Mono to standalone Jackett.
Unchanged bundles are a no-op; same-version modified bundles are replaced.
The matching running LaunchAgent is stopped and restored. Missing/unloaded
agents stay unloaded; a registered idle agent must be unloaded manually.

Editable defaults (optional environment overrides):
  JACKETT_INSTALL_DIR           ~/Apps/Jackett-Mono
  JACKETT_XDG_CONFIG_HOME       ~/Library/Application Support
  JACKETT_MANAGE_LAUNCH_AGENT   true (false skips agent handling)
  JACKETT_LAUNCH_AGENT_DIR      ~/Library/LaunchAgents
  JACKETT_LAUNCH_AGENT          Jackett (plist filename, suffix optional)
  JACKETT_BACKUP_ARCHIVE        <installation>.backup.tar.gz
  HOMEBREW_GITHUB_API_TOKEN      optional GitHub metadata authentication;
                               anonymous fallback, no token on downloads
The single private rotating backup includes the previous bundle and config.
HELP
}
log() { printf '%s | %s\n' "$(date '+%Y-%m-%d %H:%M:%S')" "$*"; }
error() { print -u2 -- "ERROR: $*"; }
die() { error "$*"; exit 1; }
if (( $# )); then
  if (( $# == 1 )) && [[ "$1" == -h || "$1" == --help ]]; then usage; exit 0; fi
  usage >&2; exit 2
fi
[[ "$JACKETT_MANAGE_LAUNCH_AGENT" == true || "$JACKETT_MANAGE_LAUNCH_AGENT" == false ]] || die 'JACKETT_MANAGE_LAUNCH_AGENT must be true or false'
for tool in curl jq mono monodis tar gzip shasum diff lsof ps osascript perl; do
  command -v "$tool" >/dev/null 2>&1 || die "Required command not found: $tool"
done
[[ "$JACKETT_MANAGE_LAUNCH_AGENT" == false ]] || command -v launchctl >/dev/null 2>&1 || die 'launchctl not found'
[[ -d "$JACKETT_INSTALL_DIR" && ! -L "$JACKETT_INSTALL_DIR" ]] || die 'An existing, non-symlink Mono installation is required'
[[ -d "$JACKETT_XDG_CONFIG_HOME/Jackett" && ! -L "$JACKETT_XDG_CONFIG_HOME/Jackett" && -f "$JACKETT_XDG_CONFIG_HOME/Jackett/ServerConfig.json" ]] || die 'Existing Jackett configuration not found; refusing to update without a backup'
target="${JACKETT_INSTALL_DIR:A}"
parent="${target:h}"
base="${target:t}"
config_home="${JACKETT_XDG_CONFIG_HOME:A}"
config="$config_home/Jackett"
backup_path="${JACKETT_BACKUP_ARCHIVE:a}"
backup_path="${${backup_path:h}:A}/${backup_path:t}"
[[ "$base" != Jackett && "$target" != "$config" && "$target" != "$config"/* && "$config" != "$target"/* ]] || die 'Bundle and configuration must be separate directories (bundle name must not be Jackett)'
[[ "$backup_path" == *.tar.gz && -d "${backup_path:h}" && "$backup_path" != "$target"/* && "$backup_path" != "$config"/* && ! -L "$backup_path" ]] || die 'Invalid backup archive location'
[[ ! -e "$backup_path" || -f "$backup_path" ]] || die 'Backup path is not a regular file'
mono_path="$(command -v mono)"
mono_path="${mono_path:A}"
lock="$parent/.${base}.jackett-lock"
mkdir "$lock" 2>/dev/null || die "Update lock exists: $lock"

txn='' txn_id='' lock_id='' candidate='' original='' backup_temp='' original_id='' candidate_id=''
plist='' plist_hash='' label='' domain='' initial_pid='' REPLY='' job_pid=''
restore_required=0 startup_possible=0 preserve_txn=0 swap_started=0 backup_published=0

identity() { /usr/bin/stat -f '%d:%i' "$1"; }
sha256_file() {
  local output
  output="$(shasum -a 256 "$1")" || return 1
  print -r -- "${output%% *}"
}
exclusive_rename() {
  osascript -l JavaScript -e 'ObjC.import("Foundation"); ObjC.bindFunction("renamex_np", ["int", ["string", "string", "unsigned int"]]); function run(args) { if ($.renamex_np(args[0], args[1], 4) !== 0) { throw new Error("exclusive rename failed"); } }' "$1" "$2"
}
atomic_replace() {
  osascript -l JavaScript -e 'ObjC.import("Foundation"); ObjC.bindFunction("renamex_np", ["int", ["string", "string", "unsigned int"]]); function run(args) { if ($.renamex_np(args[0], args[1], 0) !== 0) { throw new Error("atomic rename failed"); } }' "$1" "$2"
}
plist_get() {
  local buddy="$(command -v PlistBuddy 2>/dev/null || print /usr/libexec/PlistBuddy)"
  "$buddy" -c "Print :$2" "$1" 2>/dev/null
}

# Compare all three managed assemblies to the release version without running Jackett.
assembly_version() {
  local root="$1" assembly="$2" expected_name="$3" metadata
  [[ -f "$root/$assembly" && ! -L "$root/$assembly" ]] || return 1
  metadata="$(monodis --assembly "$root/$assembly" 2>/dev/null)" || return 1
  awk -v name="$expected_name" '$1=="Name:"{if($2==name)n++} $1=="Version:"{v=$2;c++} END{if(n!=1||c!=1||v!~/^[0-9]+\.[0-9]+\.[0-9]+\.0$/)exit 1;sub(/\.0$/,"",v);print v}' <<< "$metadata"
}
validate_bundle() {
  local root="$1" ver updater common
  [[ -d "$root" && ! -L "$root" && -f "$root/Content/index.html" && -f "$root/Content/custom.js" && -d "$root/Definitions" ]] || return 1
  local -a definitions
  definitions=("$root"/Definitions/*.yml(N.))
  (( ${#definitions} > 0 )) || return 1
  ver="$(assembly_version "$root" JackettConsole.exe JackettConsole)" || return 1
  updater="$(assembly_version "$root" JackettUpdater.exe JackettUpdater)" || return 1
  common="$(assembly_version "$root" Jackett.Common.dll Jackett.Common)" || return 1
  [[ "$ver" == "$updater" && "$ver" == "$common" ]] || return 1
  REPLY="$ver"
}

# Remove only the informational, non-nested notice div. Do not hide other
# notices, alter JavaScript, or touch the live bundle during preparation.
patch_mono_promotion() {
  local html="$1/Content/index.html" filtered="$txn/index.patched.html"
  if ! perl -0777 -pe '
    my $id = qr/\s+id\s*=\s*(?:"can-upgrade-from-mono"|\x27can-upgrade-from-mono\x27)/i;
    my $count = () = /$id/g;
    if ($count) {
      die "Standalone Jackett notice markup changed\n" unless $count == 1 &&
        s{^[ \t]*<div\b(?=[^>]*$id)[^>]*>(?:(?!<div\b|</div\b).)*</div\s*>[ \t]*(?:\r?\n|$)}{}ims;
    }
  ' "$html" > "$filtered"; then
    log 'WARNING: Standalone Jackett notice markup changed. Leaving the dashboard unchanged.'
    return 0
  fi
  if ! cmp -s "$html" "$filtered"; then
    cat "$filtered" > "$html" || die 'Could not patch staged web interface'
    log 'Removed the dashboard notice about switching from Mono to standalone Jackett (staged copy)'
  fi
}

# A successful lookup of the wrong job is an error, not an unloaded service.
job_state() {
  local d="$1" output program args working configured
  if ! output="$(launchctl print "$d/$label" 2>&1)"; then
    [[ "$output" == *'Could not find service'* ]] || { error "Cannot determine LaunchAgent state in $d"; return 1; }
    REPLY=unloaded; job_pid=''; return 0
  fi
  program="$(awk '/^[[:space:]]*program = /{sub(/^[[:space:]]*program = /,"");print;n++} END{if(n!=1)exit 1}' <<< "$output")" || return 1
  args="$(awk '/^[[:space:]]*arguments = \{/{a=1;next} a&&/^[[:space:]]*\}/{exit} a{sub(/^[[:space:]]*/,"");print}' <<< "$output")"
  working="$(awk '/^[[:space:]]*working directory = /{sub(/^[[:space:]]*working directory = /,"");print}' <<< "$output")"
  configured="$(awk '/^[[:space:]]*XDG_CONFIG_HOME => /{sub(/^[[:space:]]*XDG_CONFIG_HOME => /,"");print}' <<< "$output")"
  local -a argv
  argv=("${(@f)args}")
  if [[ "${program:A}" != "$mono_path" || ${#argv} -lt 2 || "${argv[1]:A}" != "$mono_path" || "${argv[2]}" != "$target/JackettConsole.exe" || "$working" != "$target" || "$configured" != "$config_home" ]]; then
    error 'Loaded LaunchAgent does not match the Mono installation and configuration'; return 1
  fi
  job_pid="$(awk '/^[[:space:]]*pid = [0-9]+[[:space:]]*$/{print $3}' <<< "$output")"
  if [[ "$job_pid" =~ '^[1-9][0-9]*$' ]] && grep -Eq '^[[:space:]]*state = running[[:space:]]*$' <<< "$output"; then
    REPLY=running
  else
    REPLY=idle; job_pid=''
  fi
}
agent_snapshot() {
  [[ "$JACKETT_MANAGE_LAUNCH_AGENT" == true ]] || return 0
  local name="$JACKETT_LAUNCH_AGENT" program assembly working configured declared d found=0
  [[ -n "$name" && "$name" != */* && "$name" != *..* ]] || die 'Invalid LaunchAgent filename'
  [[ "$JACKETT_LAUNCH_AGENT_DIR" == /* && ( ! -e "$JACKETT_LAUNCH_AGENT_DIR" || -d "$JACKETT_LAUNCH_AGENT_DIR" ) ]] || die 'LaunchAgent directory must be an absolute directory path'
  [[ "$name" == *.plist ]] || name+=".plist"
  plist="${JACKETT_LAUNCH_AGENT_DIR:A}/$name"
  [[ -e "$plist" || -L "$plist" ]] || return 0
  [[ -f "$plist" && ! -L "$plist" ]] || die 'Invalid LaunchAgent plist'
  plist_hash="$(sha256_file "$plist")" || die 'Unable to hash LaunchAgent'
  program="$(plist_get "$plist" ProgramArguments:0)" || die 'Missing LaunchAgent program'
  declared="$(plist_get "$plist" Program || true)"
  assembly="$(plist_get "$plist" ProgramArguments:1)" || die 'Missing LaunchAgent assembly'
  working="$(plist_get "$plist" WorkingDirectory)" || die 'Missing LaunchAgent working directory'
  configured="$(plist_get "$plist" EnvironmentVariables:XDG_CONFIG_HOME)" || die 'Missing XDG_CONFIG_HOME in LaunchAgent'
  label="$(plist_get "$plist" Label)" || die 'Missing LaunchAgent label'
  [[ "$label" != */* && -n "$label" && "${program:A}" == "$mono_path" && ( -z "$declared" || "${declared:A}" == "$mono_path" ) && "$assembly" == "$target/JackettConsole.exe" && "$working" == "$target" && "$configured" == "$config_home" ]] || die 'LaunchAgent does not match target Mono installation/configuration'
  for d in "gui/$(id -u)" "user/$(id -u)"; do
    job_state "$d" || die 'Unable to inspect LaunchAgent'
    [[ "$REPLY" != idle ]] || die 'LaunchAgent is registered but not running; unload it before updating'
    if [[ "$REPLY" == running ]]; then
      (( found += 1 )); domain="$d"; initial_pid="$job_pid"
    fi
  done
  (( found <= 1 )) || die 'LaunchAgent registered in multiple domains'
}
recheck_agent() {
  [[ "$JACKETT_MANAGE_LAUNCH_AGENT" == true ]] || return 0
  if [[ -z "$plist_hash" ]]; then
    [[ ! -e "$plist" ]] || return 1
    return 0
  fi
  [[ -f "$plist" && "$(sha256_file "$plist")" == "$plist_hash" ]] || return 1
  local d
  for d in "gui/$(id -u)" "user/$(id -u)"; do
    job_state "$d" || return 1
    if [[ "$d" == "$domain" ]]; then
      [[ "$REPLY" == running && "$job_pid" == "$initial_pid" ]] || return 1
    else
      [[ "$REPLY" == unloaded ]] || return 1
    fi
  done
}
recheck_quiescent() {
  [[ "$JACKETT_MANAGE_LAUNCH_AGENT" == true ]] || return 0
  if [[ -z "$plist_hash" ]]; then
    [[ ! -e "$plist" && ! -L "$plist" ]]
    return
  fi
  [[ -f "$plist" && "$(sha256_file "$plist")" == "$plist_hash" ]] || return 1
  local d
  for d in "gui/$(id -u)" "user/$(id -u)"; do
    job_state "$d" && [[ "$REPLY" == unloaded ]] || return 1
  done
}

# Mono can read assemblies rather than execute a Mach-O in the target folder.
# Inspect open assembly files and absolute/relative manual Mono invocations.
check_users() {
  local users rc=0 processes pid command_line cwd_output cwd relative_assembly
  users="$(lsof -t "$target/JackettConsole.exe" "$target/Jackett.Common.dll" 2>"$txn/lsof-error")" || rc=$?
  [[ ! -s "$txn/lsof-error" && ( $rc == 0 || $rc == 1 ) ]] || { error 'Unable to inspect assembly users'; return 2; }
  [[ -z "$users" ]] || return 1
  processes="$(ps -axo pid=,command=)" || return 2
  while IFS= read -r command_line; do
    [[ -n "$command_line" ]] || continue
    pid="${command_line%% *}"
    if [[ "$command_line" == *"$target/JackettConsole.exe"* ]]; then return 1; fi
    # A relative invocation (including ../Jackett-Mono/JackettConsole.exe)
    # uses its cwd. If inspection is ambiguous, refuse rather than race it.
    if [[ "$command_line" == *JackettConsole.exe* ]]; then
      cwd_output="$(lsof -a -p "$pid" -d cwd -Fn 2>/dev/null)" || return 1
      cwd="$(awk '/^n/{print substr($0,2)}' <<< "$cwd_output")"
      [[ -n "$cwd" ]] || return 1
      relative_assembly="$(awk '{for(i=3;i<=NF;i++)if($i~/JackettConsole\.exe$/){print $i;exit}}' <<< "$command_line")"
      if [[ -n "$relative_assembly" && "$relative_assembly" != /* ]]; then
        [[ "${${:-$cwd/$relative_assembly}:A}" != "$target/JackettConsole.exe" ]] || return 1
      elif [[ "$cwd" == "$target" ]]; then return 1
      fi
    fi
  done < <(awk '$2~/(^|\/)(mono|mono64|mono-sgen|mono-sgen64)$/{if(index($0,"JackettConsole.exe")){sub(/^[[:space:]]*/,"");print}}' <<< "$processes")
  return 0
}
wait_users() {
  local tries="$1" i rc
  for (( i=1; i<=tries; i++ )); do
    rc=0; check_users || rc=$?
    (( rc == 0 )) && return 0
    (( rc == 1 )) || return 1
    (( i == tries )) || sleep 1
  done
  error 'Jackett Mono is still in use; stop manually started instances first'; return 1
}
wait_unloaded() {
  local i
  for i in {1..20}; do
    job_state "$domain" || return 1
    [[ "$REPLY" == unloaded ]] && ! kill -0 "$initial_pid" 2>/dev/null && return 0
    (( i == 20 )) || sleep 1
  done
  error 'LaunchAgent did not stop'; return 1
}
restore_service() {
  (( restore_required && ! startup_possible )) || return 0
  [[ -f "$plist" && "$(sha256_file "$plist")" == "$plist_hash" ]] || { error 'LaunchAgent plist changed; not restoring'; return 1; }
  job_state "$domain" || return 1
  [[ "$REPLY" == running ]] && return 0
  [[ "$REPLY" == unloaded ]] || return 1
  wait_users 1 || return 1
  startup_possible=1
  log "Reloading launch agent $label"
  launchctl bootstrap "$domain" "$plist" || { error 'LaunchAgent bootstrap failed; inspect service state before manual recovery'; return 1; }
  restore_required=0
}

# Finder can write .DS_Store between the last directory scan and removal.
# Retry only that file and rmdir, never a second recursive delete.
remove_work_dir() {
  local dir="$1" expected="$2" attempt detail
  for attempt in 0 1 2; do
    if [[ -z "$expected" || -L "$dir" || "$(identity "$dir" 2>/dev/null)" != "$expected" ]]; then
      detail='Directory identity changed'
      break
    fi
    if (( attempt )); then
      [[ -f "$dir/.DS_Store" && ! -L "$dir/.DS_Store" ]] || break
      detail="$(rm -f "$dir/.DS_Store" 2>&1)" || break
    elif [[ "$dir" == "$txn" ]]; then
      detail="$(rm -rf "$dir" 2>&1)" && return 0
      continue
    fi
    detail="$(rmdir "$dir" 2>&1)" && return 0
  done
  print -ru2 -- "WARNING: Could not remove updater directory $dir ($detail)"
}

cleanup() {
  local rc=$?
  trap - EXIT
  trap '' HUP INT TERM
  unsetopt errexit
  if (( rc != 0 && ! startup_possible )); then
    if (( swap_started && ! preserve_txn )); then
      # Reconcile the actual objects, including interruption during rename.
      if [[ -d "$original" && "$(identity "$original" 2>/dev/null)" == "$original_id" ]]; then
        if [[ -e "$target" || -L "$target" ]]; then
          if [[ -d "$target" && ! -L "$target" && "$(identity "$target" 2>/dev/null)" == "$candidate_id" ]] && exclusive_rename "$target" "$txn/failed-candidate" && [[ "$(identity "$txn/failed-candidate" 2>/dev/null)" == "$candidate_id" ]]; then :
          else preserve_txn=1; fi
        fi
        if (( ! preserve_txn )); then
          exclusive_rename "$original" "$target" && [[ "$(identity "$target" 2>/dev/null)" == "$original_id" ]] || preserve_txn=1
        fi
      elif [[ -d "$target" && ! -L "$target" && "$(identity "$target" 2>/dev/null)" == "$original_id" ]]; then :
      else preserve_txn=1; fi
    fi
    if (( ! preserve_txn )); then restore_service || rc=1; fi
  fi
  # If new code could have run, never roll back a bundle alone.
  if (( swap_started && startup_possible && ! backup_published )); then preserve_txn=1; fi
  if [[ -n "$backup_temp" && -f "$backup_temp" ]]; then rm -f "$backup_temp"; fi
  if (( preserve_txn )); then
    error "Recovery material retained at $txn; inspect before another update"; rc=1
  elif [[ -n "$txn" && -d "$txn" ]]; then remove_work_dir "$txn" "$txn_id"; fi
  remove_work_dir "$lock" "$lock_id"
  exit "$rc"
}
trap cleanup EXIT
trap 'exit 129' HUP
trap 'exit 130' INT
trap 'exit 143' TERM

lock_id="$(identity "$lock")" || die 'Unable to identify update lock'
txn="$(mktemp -d "$parent/.${base}.txn.XXXXXXXX")" || die 'Unable to create transaction directory'
txn_id="$(identity "$txn")" || die 'Unable to identify transaction directory'
original="$txn/original"
candidate="$txn/unpack/Jackett"
validate_bundle "$target" || die 'Existing installation is not a complete Jackett Mono bundle'
installed="$REPLY"
original_id="$(identity "$target")" || die 'Unable to identify existing bundle'

# GitHub metadata auth mirrors the Prowlarr updater, but also retries anonymously.
api='https://api.github.com/repos/Jackett/Jackett/releases/latest'
metadata="$txn/release.json"
metadata_args=(--disable --proto '=https' --fail --silent --show-error --connect-timeout 15 --max-time 60 --header 'Accept: application/vnd.github+json')
token="${HOMEBREW_GITHUB_API_TOKEN:-}"
metadata_ok=0
if [[ -n "$token" ]]; then
  if [[ "$token" != *$'\n'* && "$token" != *$'\r'* ]] &&
      curl "${metadata_args[@]}" --header @- "$api" -o "$metadata" <<< "Authorization: Bearer $token"; then
    metadata_ok=1
  else
    log 'Authenticated GitHub metadata request failed; retrying anonymously'
  fi
fi
unset token
if (( ! metadata_ok )); then
  curl "${metadata_args[@]}" "$api" -o "$metadata" || die 'GitHub release metadata request failed'
fi
release_info="$(jq -er '
  select(.draft == false and .prerelease == false and (.tag_name | test("^v[0-9]+\\.[0-9]+\\.[0-9]+$")))
  | .tag_name as $tag
  | [.assets[] | select(.name == "Jackett.Binaries.Mono.tar.gz")] as $a
  | select(($a|length) == 1) | $a[0] as $asset
  | select(($asset.digest|type)=="string" and ($asset.digest|test("^sha256:[0-9a-f]{64}$")) and ($asset.size|type)=="number" and $asset.size>0 and ($asset.size|floor)==$asset.size)
  | select($asset.browser_download_url == ("https://github.com/Jackett/Jackett/releases/download/"+$tag+"/Jackett.Binaries.Mono.tar.gz"))
  | [$tag, $asset.browser_download_url, $asset.digest, ($asset.size|tostring)] | @tsv
' "$metadata")" || die 'No valid official stable Mono release with SHA-256 digest'
IFS=$'\t' read -r tag url digest bytes <<< "$release_info"
[[ -n "$tag" && -n "$url" && -n "$digest" && -n "$bytes" ]] || die 'Incomplete release metadata'
version="${tag#v}"
autoload -Uz is-at-least
is-at-least "$installed" "$version" || die "Installed Jackett $installed is newer than stable $version; refusing downgrade"
archive="$txn/Jackett.Binaries.Mono.tar.gz"
log "Downloading Jackett Mono $tag"
curl --disable --proto '=https' --proto-redir '=https' --fail --location --silent --show-error --connect-timeout 15 --max-time 900 "$url" -o "$archive" || die 'Release download failed'
[[ "$(/usr/bin/stat -f '%z' "$archive")" == "$bytes" && "$(sha256_file "$archive")" == "${digest#sha256:}" ]] || die 'Archive size or SHA-256 mismatch'
log 'Release archive SHA-256 verified'
# Reject unexpected roots, traversal, duplicate members, and links/devices.
tar -tzf "$archive" > "$txn/entries" || die 'Invalid release archive'
tar -tvzf "$archive" > "$txn/types" || die 'Invalid release archive listing'
awk 'BEGIN{bad=0} {p=$0;sub(/\/$/,"",p);if(p!~/^Jackett(\/|$)/ || p~/(^|\/)\.\.?($|\/)/ || p~/[[:cntrl:]]/ || seen[p]++)bad=1} END{if(NR==0||bad)exit 1}' "$txn/entries" || die 'Unsafe archive member names'
awk 'substr($1,1,1)!="-" && substr($1,1,1)!="d"{bad=1} END{if(NR==0||bad)exit 1}' "$txn/types" || die 'Archive contains non-regular members'
mkdir "$txn/unpack"
tar --no-same-owner --no-same-permissions -xzf "$archive" -C "$txn/unpack" || die 'Release extraction failed'
validate_bundle "$candidate" && [[ "$REPLY" == "$version" ]] || die 'Staged bundle is incomplete or version differs from release'
patch_mono_promotion "$candidate"
candidate_id="$(identity "$candidate")" || die 'Unable to identify staged bundle'
if [[ "$installed" == "$version" ]]; then
  diff_rc=0; diff -qr -x .DS_Store "$target" "$candidate" > "$txn/diff" || diff_rc=$?
  (( diff_rc <= 1 )) || die 'Unable to compare installed and upstream bundles'
  if (( diff_rc == 0 )); then log "Jackett Mono $tag already matches the staged release"; exit 0; fi
  log "Refreshing Jackett Mono $tag because the installed files differ from the staged release"
fi

agent_snapshot
recheck_agent || die 'LaunchAgent state changed during preparation'
if [[ -n "$domain" ]]; then
  restore_required=1
  log "Unloading launch agent $label"
  launchctl bootout "$domain/$label" || die 'LaunchAgent unload failed'
  wait_unloaded || die 'LaunchAgent did not unload'
  wait_users 20 || die 'Installation remains in use'
else
  wait_users 1 || die 'Installation remains in use'
fi
[[ "$(identity "$target")" == "$original_id" ]] || die 'Installed bundle changed during preparation'
# Back up both app and account/config data while Jackett is stopped. The archive
# is kept outside the installation, protected by mode 0600, and rotated once.
backup_temp="$(mktemp "${backup_path:h}/.${base}.backup.XXXXXXXX")" || die 'Could not create backup file'
log "Creating backup at $backup_path"
tar -czf "$backup_temp" -C "$parent" "$base" -C "$config_home" Jackett || die 'Could not archive previous bundle and configuration'
gzip -t "$backup_temp" || die 'Backup gzip validation failed'
tar -tzf "$backup_temp" > "$txn/backup-entries" || die 'Backup tar validation failed'
grep -Fxq "$base/JackettConsole.exe" "$txn/backup-entries" && grep -Fxq 'Jackett/ServerConfig.json' "$txn/backup-entries" || die 'Backup missing required members'
chmod 600 "$backup_temp" || die 'Could not protect backup permissions'
[[ "$(identity "$target")" == "$original_id" ]] || die 'Original bundle changed before replacement'
wait_users 1 || die 'Installation came into use before replacement'
recheck_quiescent || die 'LaunchAgent state changed during backup'
swap_started=1
exclusive_rename "$target" "$original" || die 'Could not move original bundle'
[[ "$(identity "$original")" == "$original_id" ]] || die 'Original identity changed during move'
exclusive_rename "$candidate" "$target" || die 'Could not install candidate'
[[ "$(identity "$target")" == "$candidate_id" ]] && validate_bundle "$target" && [[ "$REPLY" == "$version" ]] || die 'Installed bundle verification failed'
[[ ! -L "$backup_path" && ( ! -e "$backup_path" || -f "$backup_path" ) ]] || die 'Backup destination changed'
backup_id="$(identity "$backup_temp")" || die 'Unable to identify verified backup'
atomic_replace "$backup_temp" "$backup_path" || die 'Could not rotate verified backup'
backup_temp=''
[[ "$(identity "$backup_path")" == "$backup_id" ]] || { preserve_txn=1; die 'Published backup identity changed'; }
backup_published=1
restore_service || die 'Failed to restore previous running LaunchAgent; new bundle and backup retained if startup attempted'
log "Jackett Mono $tag installed; previous bundle and config backed up at $backup_path"
