#!/usr/bin/env zsh

 # Required third-party tools:
 # - mkvmerge, mkvextract: for remuxing and extracting tracks in Matroska files
 # - ffmpeg (and ffprobe): for multimedia processing, such as boosting audio volume and verifying video streams
 # - fzf: for interactive file selection via fuzzy finding
 # - jq: for processing JSON output (mkvmerge -J)
 # - rsync: for creating backups in safe mode

# Install these tools using Homebrew with the following command:
# brew install mkvtoolnix ffmpeg fzf jq rsync

SCRIPT_NAME="${0:t}"

# Global variables for signal handling
CHOICE=""
SOURCE_FILE=""
BACKUP_FILE=""
WORK_DIR=""
MKVMERGE_RUNNING=false
MKVMERGE_PID=""
RSYNC_PID=""
FFMPEG_PID=""
TEMP_FILE=""

# Handler for Ctrl+C
handle_ctrl_c() {
  trap '' INT
  echo
  case "$CHOICE" in
    1)
      # Cancel FFmpeg remux: kill ffmpeg, remove temp file, and clean up WORK_DIR
      if [ -n "$FFMPEG_PID" ]; then
        kill -9 $FFMPEG_PID 2>/dev/null
      fi
      if [ -n "$TEMP_FILE" ] && [ -f "$TEMP_FILE" ]; then
        rm -f "$TEMP_FILE"
      fi
      if [ -n "$WORK_DIR" ] && [ -d "$WORK_DIR" ]; then
        echo "Removing temporary directory: $WORK_DIR"
        rm -rf "$WORK_DIR"
      fi
      exit 0
      ;;
    2)
      # Cancel mkvmerge remux operations: kill mkvmerge, remove temp file, and cleanup backup
      if [ -n "$MKVMERGE_PID" ]; then
        kill -9 $MKVMERGE_PID 2>/dev/null
      fi
      if [ -n "$TEMP_FILE" ] && [ -f "$TEMP_FILE" ]; then
        rm -f "$TEMP_FILE"
      fi
      # If safe mode was used to create a backup, delete the original backup file
      if [ "$safe_mode_write" = true ] && [ -n "$BACKUP_FILE" ] && [ -f "$BACKUP_FILE" ]; then
        echo "Deleting backup file: $BACKUP_FILE"
        rm -f "$BACKUP_FILE"
      fi
      exit 0
      ;;
    3)
      # If in-progress, wait for mkvmerge or rsync accordingly
      if [ "$safe_mode_write" != true ] && [ "$MKVMERGE_RUNNING" = true ]; then
        echo "Ctrl+C detected: waiting for mkvmerge to finish..."
        return
      fi
      # Kill any ongoing mkvmerge to prevent sanitize warnings
      if [ -n "$MKVMERGE_PID" ]; then
        kill -9 $MKVMERGE_PID 2>/dev/null
      fi
      # Kill any ongoing rsync during backup
      if [ -n "$RSYNC_PID" ]; then
        kill -9 $RSYNC_PID 2>/dev/null
      fi
      # Restore backup in safe mode
      if [ "$safe_mode_write" = true ] && [ -n "$BACKUP_FILE" ] && [ -f "$BACKUP_FILE" ]; then
        echo "Restoring backup: $BACKUP_FILE -> $SOURCE_FILE"
        mv "$BACKUP_FILE" "$SOURCE_FILE"
      fi
      # Cleanup working directory
      if [ -n "$WORK_DIR" ] && [ -d "$WORK_DIR" ]; then
        echo "Removing temporary directory: $WORK_DIR"
        rm -rf "$WORK_DIR"
      fi
      exit 0
      ;;
    *)
      exit 1
      ;;
  esac
}
trap 'handle_ctrl_c' INT

# Global variable for safe mode
safe_mode_write=true
thread_count=8  # Hard-coded to use 8 threads
max_concurrent_jobs=4  # Hard-coded max concurrent ffmpeg jobs for volume boost
ceiling_limiter_default="alimiter=limit=0.99:attack=20:release=20"
use_debug=false
rotate_override=""
selected_aac_encoder=""
typeset -a selected_aac_encoder_args=()
# ——————————————————————————————
# Extension overrides for Plex/VLC (audio only)
typeset -A ext_override=(
  ["A_AAC"]="aac"                # AAC audio → .aac
  ["A_AC3"]="ac3"                # AC-3 (Dolby Digital) → .ac3
  ["A_DTS"]="dts"                # DTS audio → .dts
  ["A_PCM/INT/LIT"]="pcm"        # PCM → .pcm
  ["A_OPUS"]="opus"              # Opus → .opus
  ["A_MPEG/L3"]="mp3"            # MPEG-1/2 Layer III → .mp3
)
# ——————————————————————————————

# Open file descriptor 3 for the controlling terminal (used to flush input)
# Try to attach FD3 to /dev/tty (suppress errors for this attempt only)
{ exec 3</dev/tty; } 2>/dev/null || true
# Function to flush pending terminal input (ignore keystrokes during external commands)
flush_input() {
  local _c
  # Read and discard any pending characters from FD3 (/dev/tty)
  while read -u 3 -t 0 -k 1 _c; do :; done
}

prompt_yes_no() {
  local prompt_text="$1"
  local default_choice="$2"
  local response=""

  while true; do
    printf "%s" "$prompt_text" >&2
    flush_input
    read response
    if [[ -z "$response" && -n "$default_choice" ]]; then
      response="$default_choice"
    fi

    case "$response" in
      Y|y) print -r -- "Y"; return 0 ;;
      N|n) print -r -- "N"; return 0 ;;
      *) echo "Invalid choice. Please enter Y or N." >&2 ;;
    esac
  done
}

collect_audio_stream_metadata() {
  local source_file="$1"
  ffprobe -v error \
    -show_entries stream=index,codec_type:stream_tags=language,title:stream_disposition \
    -of json \
    "$source_file" \
    | jq -c '
        .streams[]
        | select(.codec_type == "audio")
        | {
            index: .index,
            language: ((.tags.language // "") | if . == "" then "und" else . end),
            title: (.tags.title // ""),
            disposition: (
              [(.disposition // {}) | to_entries[]? | select(.value == 1) | .key]
              | if length == 0 then "0" else join("+") end
            )
          }
      '
}

resolve_aac_encoder_selection() {
  if [[ -n "$selected_aac_encoder" ]]; then
    return 0
  fi

  if ffmpeg -hide_banner -encoders 2>/dev/null \
    | awk '$2 == "libfdk_aac" { found=1 } END { exit !found }'; then
    selected_aac_encoder=libfdk_aac
    selected_aac_encoder_args=(-c:a libfdk_aac -profile:a aac_low -vbr 5 -afterburner 1)
  else
    selected_aac_encoder=native_aac
    selected_aac_encoder_args=(-c:a aac -q:a 0)
  fi
}

log_aac_encoder_selection() {
  if [[ "$use_debug" != true ]]; then
    return 0
  fi

  if [[ "$selected_aac_encoder" == libfdk_aac ]]; then
    echo "Debug: AAC encoder selected: libfdk_aac"
  else
    echo "Debug: AAC encoder selected: FFmpeg native AAC"
  fi
}

# Function to remove the temporary directory
remove_temp_dir() {
  local temp_dir="$1"
  rm -rf "$temp_dir"
}

# A rotation override is an absolute display angle, not a video filter.
normalize_rotation() {
  local value="$1" magnitude="" angle=0
  [[ "$value" =~ '^[+-]?[0-9]{1,3}$' ]] || return 1
  magnitude="${value#[+-]}"
  (( angle = 10#$magnitude, angle <= 360 )) || return 1
  [[ "$value" != -* ]] || (( angle = -angle ))
  (( angle <= 180 )) || (( angle -= 360 ))
  (( angle >= -180 )) || (( angle += 360 ))
  print -r -- "$angle"
}

# Read actual display-matrix side data for any supported container. The
# integer rotation reported by ffprobe truncates fractional angles; the
# matrix itself also distinguishes a reflection from a pure rotation.
probe_display_rotation() {
  local raw=""
  raw="$(ffprobe -v error -select_streams v \
    -show_entries 'format=format_name:stream=id,width,height:stream_disposition=attached_pic:stream_side_data=side_data_type,displaymatrix,rotation' \
    -of json "$1" < /dev/null)" || return 1
  jq -ce '
    def orientation:
      [.side_data_list[]? | select(has("displaymatrix") or has("rotation"))] as $matrices |
      if ($matrices|length)==0 then {roll:0,yaw:0,complex:false}
      elif ($matrices|length)!=1 or ($matrices[0].displaymatrix|type)!="string" then
        {roll:0,yaw:0,complex:true}
      else ($matrices[0].displaymatrix|split("\n")|map(select(contains(":")) |
        sub("^[^:]*:";"")|[scan("-?[0-9]+")|tonumber])|add) as $m |
        if ($m|length)!=9 or $m[2]!=0 or $m[5]!=0 or ($m[0]==0 and $m[1]==0) then
          {roll:0,yaw:0,complex:true}
        elif ($m[0]==$m[4] and -$m[1]==$m[3]) or (-$m[0]==$m[4] and $m[1]==$m[3]) then
          {roll:(atan2($m[3];$m[4])*180/3.141592653589793),
           yaw:(if $m[0]==$m[4] and -$m[1]==$m[3] then 0 else 180 end),complex:false}
        else {roll:0,yaw:0,complex:true} end
      end;
    if (.streams|type)!="array" or (.format.format_name|type)!="string" then error("invalid rotation probe") else . end |
    {format:.format.format_name, videos:[.streams|to_entries[] | .key as $ordinal | .value | . as $s | orientation +
      {id:($s.id // ""),dimensions:("\($s.width)x\($s.height)"),attached:($s.disposition.attached_pic==1),
       ordinal:$ordinal,spherical:any($s.side_data_list[]?; (.side_data_type // "" | test("spherical";"i")))}]}
  ' <<< "$raw"
}

# Selection differs intentionally: FFmpeg maps v:0, mkvmerge keeps all video
# tracks. Cover-art streams are not mkvmerge video tracks.
rotation_expectation() {
  local probe="$1" tool="$2"
  jq -ce --arg tool "$tool" --arg override "$rotate_override" '
    . as $probe |
    (.videos | if $tool=="ffmpeg" then .[:1] else map(select(.attached|not)) end) |
    # Choice 2 historically accepted audio files with attached cover art.
    # Preserve that native remux path, but never pretend there is a target
    # video track when an override was requested.
    if length==0 and ($tool!="mkvmerge" or $override!="" or ($probe.videos|length)==0)
    then error("no video to rotate") else . end |
    if $override!="" then
      if any(.[]; .spherical or .complex or .yaw!=0) then error("rotation override requires ordinary flat video")
      else map(.roll=($override|tonumber)|.yaw=0) end
    elif any(.[]; .complex) then error("unsupported display transformation")
    else . end
  ' <<< "$probe"
}

verify_display_rotation() {
  local candidate="$1" expected="$2" tool="$3" actual="" rotated=""
  # Ordinary unrotated files retain the existing fast path. Always verify
  # explicitly requested zero as well, since it must clear old rotation.
  rotated="$(jq -r 'any(.[]; .roll!=0 or .yaw!=0)' <<< "$expected")" || return 1
  [[ -n "$rotate_override" || "$rotated" == true ]] || return 0
  actual="$(probe_display_rotation "$candidate")" || return 1
  jq -e --argjson expected "$expected" --arg tool "$tool" '
    def absval: if .<0 then -. else . end;
    (.videos | if $tool=="ffmpeg" then .[:1] else map(select(.attached|not)) end) as $actual |
    ($actual|length)==($expected|length) and
    all(range(0; $expected|length); . as $i |
      (($actual[$i].roll-$expected[$i].roll)|absval) as $delta |
      ($actual[$i].complex|not) and $actual[$i].yaw==$expected[$i].yaw and
      (($actual[$i].roll==0)==($expected[$i].roll==0)) and
      ($delta<0.01 or (($delta-360)|absval)<0.01))
  ' <<< "$actual" >/dev/null
}

# mkvmerge IDs are not FFmpeg stream indexes. For QuickTime/MP4, identify
# videos by the container track number; for other formats use a unique
# dimension match (or a single video). Refuse ambiguous differing rotations.
build_merge_rotation_args() {
  local source_file="$1" probe="$2" expected="$3" raw="" rows="" mapped="" tid="" roll="" yaw="" rotated="" container=""
  merge_rotation_args=()
  rotated="$(jq -r 'any(.[]; .roll!=0 or .yaw!=0)' <<< "$expected")" || return 1
  [[ -n "$rotate_override" || "$rotated" == true ]] || return 0
  raw="$(mkvmerge -J "$source_file" < /dev/null)" || return 1
  # Matroska-to-Matroska remuxing preserves its native projection elements.
  container="$(jq -er '.container.type' <<< "$raw")" || return 1
  [[ -n "$rotate_override" || "$container" != Matroska ]] || return 0
  mapped="$(jq -ce --argjson probe "$probe" --argjson expected "$expected" --arg override "$rotate_override" '
    def hex_id:
      if type=="string" and test("^0x[0-9a-fA-F]+$") then
        sub("^0x";"")|ascii_downcase|explode|reduce .[] as $n (0; . * 16 + (if $n<58 then $n-48 else $n-87 end))
      elif type=="string" and test("^[0-9]+$") then tonumber else null end;
    [.tracks[]|select(.type=="video")] as $tracks |
    if ($tracks|length)!=($expected|length) or ($tracks|length)==0 then error("video track count differs") else . end |
    if any($expected[]; .spherical) then error("cannot set flat rotation on spherical video") else . end |
    if any($tracks[]; (.properties.projection_type // 0)!=0 or
                      (.properties.projection_pose_pitch // 0)!=0 or
                      (.properties.projection_private // "")!="")
    then error("cannot flatten an existing native projection") else . end |
    if $override!="" then
      if any($tracks[]; (.properties.projection_pose_yaw // 0)!=0)
      then error("rotation override requires ordinary flat video") else
        [$tracks[]|{id:.id,roll:($override|tonumber),yaw:0}] end
    else
      [ $tracks[] | . as $track |
        (if ($expected|length)==1 then $expected
         elif ($probe.format|split(",")|index("mov"))!=null then
           [$expected[]|select((.id|hex_id)==$track.properties.number)]
         else [$expected[]|select(.dimensions==$track.properties.pixel_dimensions)] end) as $matches |
        if ($matches|length)==0 or ([$matches[]|[.roll,.yaw]]|unique|length)!=1 then
          error("ambiguous video track rotation")
        else {id:$track.id,angle:$matches[0],matches:($matches|length)} end
      ] as $mapped |
      if ($mapped|map(.angle.ordinal)|unique|length)!=($expected|length) then
        # Without usable track numbers, only identical transforms on all
        # videos can be assigned without guessing their correspondence.
        if ([$expected[]|[.roll,.yaw]]|unique|length)!=1 then error("ambiguous video track mapping") else . end
      else . end |
      [$mapped[] | {id:.id,roll:.angle.roll,yaw:.angle.yaw}]
    end
  ' <<< "$raw")" || return 1
  rows="$(jq -er '.[]|[.id,.roll,.yaw]|@tsv' <<< "$mapped")" || return 1
  while IFS=$'\t' read -r tid roll yaw; do
    [[ -n "$tid" && -n "$roll" && -n "$yaw" ]] || return 1
    merge_rotation_args+=(--projection-type "$tid:0" --projection-pose-roll "$tid:$roll")
    [[ "$yaw" == 0 ]] || merge_rotation_args+=(--projection-pose-yaw "$tid:$yaw")
  done <<< "$rows"
  # Native output uses mkvmerge's video listing order, not ffprobe's
  # global stream indexes; validate the same assignment that was requested.
  expected_rotation="$mapped"
}

# FFprobe cannot expose every native Matroska projection as a display matrix
# (e.g. rectangular projection with nonzero pitch). Protect those fields too;
# a successful FFmpeg exit alone is not proof that the projection survived.
native_video_projection() {
  local raw=""
  raw="$(mkvmerge -J "$1" < /dev/null)" || return 1
  jq -ce '[.tracks[]|select(.type=="video")]|first|.properties |
    if type!="object" then error("missing native video projection") else
    {type:(.projection_type // 0),private:(.projection_private // ""),yaw:(.projection_pose_yaw // 0),
     pitch:(.projection_pose_pitch // 0),roll:(.projection_pose_roll // 0)} end |
    if (.type|type)=="number" and (.private|type)=="string" and
      all(.yaw,.pitch,.roll; type=="number") then . else error("invalid native projection") end' <<< "$raw"
}

prepare_ffmpeg_native_projection() {
  local source_file="$1" probe="$2" native="" matroska="" attached="" has_projection=""
  expected_native_projection=""
  attached="$(jq -r '.videos[0].attached' <<< "$probe")" || return 1
  if [[ "$attached" == true ]]; then
    [[ -z "$rotate_override" ]]
    return $?
  fi
  matroska="$(jq -r '.format|split(",")|index("matroska")!=null' <<< "$probe")" || return 1
  [[ "$matroska" == true ]] || return 0
  native="$(native_video_projection "$source_file")" || return 1
  if [[ -n "$rotate_override" ]]; then
    jq -e '.type==0 and .yaw==0 and .pitch==0 and .private==""' <<< "$native" >/dev/null || return 1
    native="$(jq -ce --arg angle "$rotate_override" '.roll=($angle|tonumber)' <<< "$native")" || return 1
    expected_native_projection="$native"
  else
    has_projection="$(jq -r '.type!=0 or .private!="" or .yaw!=0 or .pitch!=0 or .roll!=0' <<< "$native")" || return 1
    [[ "$has_projection" != true ]] || expected_native_projection="$native"
  fi
}

verify_ffmpeg_native_projection() {
  local candidate="$1" expected="$2" actual=""
  [[ -n "$expected" ]] || return 0
  actual="$(native_video_projection "$candidate")" || return 1
  printf '%s\n' "$expected" "$actual" | jq -es '
    .[0] as $expected | .[1] as $actual |
    def close_angle($a;$b;$epsilon):
      ($a-$b) as $d | (($a==0)==($b==0)) and (($d - (($d/360)|round)*360)|fabs)<$epsilon;
    # Rectangular display matrices quantize the angle via 16.16 coefficients.
    # Spherical/non-planar native angles do not use that representation.
    (if $expected.type==0 and $expected.pitch==0 and
      ($expected.yaw==0 or ($expected.yaw|fabs)==180) then 0.002 else 0.00005 end) as $roll_epsilon |
    $expected.type==$actual.type and $expected.private==$actual.private and
    close_angle($expected.yaw;$actual.yaw;0.00005) and close_angle($expected.pitch;$actual.pitch;0.00005) and
    close_angle($expected.roll;$actual.roll;$roll_epsilon)
  ' >/dev/null
}

# Function to remux a video file to MKV, replacing the original file
remux_to_mkv() {
  local source_file="$1"
  local temp_file="${source_file%.*}_temp.mkv"
  local output_file rotation_probe="" expected_rotation=""
  local -a merge_rotation_args=()

  if [ "$safe_mode_write" = true ]; then
    # In safe mode, generate a new output file name to avoid overwriting
    local base_name="${source_file%.*}_remuxed"
    local i=1
    output_file="${base_name} (${i}).mkv"
    while [ -f "$output_file" ]; do
      ((i++))
      output_file="${base_name} (${i}).mkv"
    done
  else
    output_file="${source_file%.*}.mkv"
  fi

  if [ -f "$output_file" ] && [ "$safe_mode_write" != true ]; then
    local overwrite_choice
    overwrite_choice=$(prompt_yes_no "Warning: File $output_file already exists. Overwrite? (Y/N): " "")
    case "$overwrite_choice" in
      Y)
        echo "Overwriting existing file: $output_file"
        ;;
      N)
        echo "Skipped; $output_file unchanged."
        return 2
        ;;
    esac
  fi

  if ! rotation_probe="$(probe_display_rotation "$source_file")" ||
     ! expected_rotation="$(rotation_expectation "$rotation_probe" mkvmerge)" ||
     ! build_merge_rotation_args "$source_file" "$rotation_probe" "$expected_rotation"; then
    echo "Error: Cannot safely determine video rotation for $source_file." >&2
    return 1
  fi

  echo "Remuxing $source_file to $temp_file..."
  # In non-safe mode, disable Ctrl+C so mkvmerge can't be interrupted (no sanitize warnings)
  TEMP_FILE="$temp_file"
  MKVMERGE_RUNNING=true
  if [ "$safe_mode_write" != true ]; then
    stty intr ''
    mkvmerge -o "$temp_file" "${merge_rotation_args[@]}" "$source_file" < /dev/null &
    MKVMERGE_PID=$!
    wait $MKVMERGE_PID
    ret=$?
    stty intr ^C
  else
    mkvmerge -o "$temp_file" "${merge_rotation_args[@]}" "$source_file" < /dev/null &
    MKVMERGE_PID=$!
    wait $MKVMERGE_PID
    ret=$?
  fi
  MKVMERGE_PID=""
  MKVMERGE_RUNNING=false
  if [ $ret -gt 1 ]; then
    [ -f "$TEMP_FILE" ] && rm -f "$TEMP_FILE"
    return 1
  fi
  if [ $ret -eq 1 ]; then
    echo "Warning: mkvmerge completed with warnings."
  fi
  if ! verify_display_rotation "$temp_file" "$expected_rotation" mkvmerge; then
    echo "Error: Output rotation differs; target unchanged." >&2
    rm -f "$temp_file"
    TEMP_FILE=""
    return 1
  fi
  echo "Remuxing completed: $temp_file"

  # Replace the original file with the remuxed file
  mv "$temp_file" "$output_file"
  TEMP_FILE=""
  echo "Replaced the original file with the remuxed file: $output_file"
}

# Remux via ffmpeg with ffprobe-based stream detection and mapping
remux_to_mkv_ffmpeg() {
  local source_file="$1"
  local replace_audio_tracks="${2:-N}"
  local ceiling_limiter="$3"
  local base="${source_file%.*}"
  local temp_file="${base}_temp.mkv"
  local output_file rotation_probe="" expected_rotation="" expected_native_projection=""
  local -a rotation_input_args=()

  # ——————————————————————— output filename logic ———————————————————————
  if [[ "$safe_mode_write" == "true" ]]; then
    local i=1
    output_file="${base}_remuxed (${i}).mkv"
    while [[ -f "$output_file" ]]; do
      ((i++))
      output_file="${base}_remuxed (${i}).mkv"
    done
  else
    output_file="${base}.mkv"
  fi

  # ——————— prompt to overwrite if not safe-mode ———————
  if [[ "$safe_mode_write" != "true" && -f "$output_file" ]]; then
    local resp
    resp=$(prompt_yes_no "Warning: File ${output_file} already exists. Overwrite? (Y/N) [N]: " "N")
    case "$resp" in
      Y) echo "Overwriting $output_file..." ;;
      N) echo "Skipped; $output_file unchanged."; return 2 ;;
    esac
  fi

  if ! rotation_probe="$(probe_display_rotation "$source_file")" ||
     ! expected_rotation="$(rotation_expectation "$rotation_probe" ffmpeg)" ||
     ! prepare_ffmpeg_native_projection "$source_file" "$rotation_probe"; then
    echo "Error: Cannot safely determine video rotation for $source_file." >&2
    return 1
  fi
  [[ -z "$rotate_override" ]] || rotation_input_args=(-display_rotation:v:0 "$rotate_override")

  TEMP_FILE="$temp_file"
  WORK_DIR=""

  # ——————— copy-only if user chose not to re-encode audio ———————
  if [[ ! "$replace_audio_tracks" =~ ^[Yy]$ ]]; then
    ffmpeg -nostdin -y "${rotation_input_args[@]}" -i "$source_file" \
      -map "0:v:0" \
      -map "0:a?" \
      -map "0:s?" \
      -map "0:t?" \
      -c copy \
      -dn \
      -disposition:v:0 default \
      -map_metadata 0 \
      -map_chapters 0 \
      "$temp_file" &
    FFMPEG_PID=$!
    wait $FFMPEG_PID
    ret=$?
    FFMPEG_PID=""
    [[ $ret -ne 0 ]] && { rm -f "$temp_file"; TEMP_FILE=""; WORK_DIR=""; return $ret; }
  else
    # ——————— re-encode all audio → AAC (.m4a) ———————
    echo "Re-encoding all audio to AAC & muxing → $output_file"
    WORK_DIR="${base}_temp"
    rm -rf "$WORK_DIR" && mkdir -p "$WORK_DIR"
    local -a ffmpeg_inputs=() ffmpeg_maps=() audio_metadata_lines=() audio_metadata_opts=()
    audio_metadata_lines=(${(@f)$(collect_audio_stream_metadata "$source_file")})
    local any_explicit_audio_disposition=false
    local metadata_line=""
    for metadata_line in "${audio_metadata_lines[@]}"; do
      local metadata_disposition="0"
      metadata_disposition=$(printf '%s\n' "$metadata_line" | jq -r '.disposition // "0"')
      if [[ "$metadata_disposition" != "0" ]]; then
        any_explicit_audio_disposition=true
        break
      fi
    done
    local ai=0

    # Extract & re-encode each audio track
    local seen_aac_encoder_debug=false
    while IFS= read -r idx; do
      local out_audio="${WORK_DIR}/${base}_a${idx}.m4a"
      local audio_language="und"
      local audio_title=""
      local audio_disposition="0"
      local audio_metadata_index=$((ai + 1))
      if (( audio_metadata_index <= ${#audio_metadata_lines[@]} )); then
        audio_language=$(printf '%s\n' "${audio_metadata_lines[$audio_metadata_index]}" | jq -r '.language // "und"')
        audio_title=$(printf '%s\n' "${audio_metadata_lines[$audio_metadata_index]}" | jq -r '.title // ""')
        audio_disposition=$(printf '%s\n' "${audio_metadata_lines[$audio_metadata_index]}" | jq -r '.disposition // "0"')
      fi
      if [[ -z "$audio_language" ]]; then
        audio_language="und"
      fi
      if [[ "$audio_disposition" == "0" && "$any_explicit_audio_disposition" != true && "$ai" -eq 0 ]]; then
        audio_disposition="default"
      fi

      local -a ffmpeg_reencode_cmd
      ffmpeg_reencode_cmd=(
        ffmpeg -nostdin -y -i "$source_file"
        -vn
        -map "0:a:${ai}"
      )
      if [[ -n "$ceiling_limiter" ]]; then
        ffmpeg_reencode_cmd+=(-filter:a "${ceiling_limiter}:level=0")
      fi
      resolve_aac_encoder_selection
      if [[ "$seen_aac_encoder_debug" != true ]]; then
        log_aac_encoder_selection
        seen_aac_encoder_debug=true
      fi
      ffmpeg_reencode_cmd+=("${selected_aac_encoder_args[@]}")
      ffmpeg_reencode_cmd+=(-threads "$thread_count" "$out_audio")
      "${ffmpeg_reencode_cmd[@]}" &
      FFMPEG_PID=$!
      wait $FFMPEG_PID
      ret=$?
      FFMPEG_PID=""
      [[ $ret -ne 0 ]] && { rm -rf "$WORK_DIR"; TEMP_FILE=""; WORK_DIR=""; return 1; }
      ffmpeg_inputs+=("-i" "$out_audio")
      ffmpeg_maps+=("-map" "$((ai+1)):a:0")
      audio_metadata_opts+=("-metadata:s:a:${ai}" "language=${audio_language}")
      if [[ -n "$audio_title" ]]; then
        audio_metadata_opts+=("-metadata:s:a:${ai}" "title=${audio_title}")
      fi
      audio_metadata_opts+=("-disposition:a:${ai}" "$audio_disposition")
      ((ai++))
    done < <(
      ffprobe -v error \
        -select_streams a \
        -show_entries stream=index \
        -of csv=p=0 \
        "$source_file"
    )

    # Final merge
    ffmpeg -nostdin -y \
      "${rotation_input_args[@]}" \
      -i "$source_file" \
      "${ffmpeg_inputs[@]}" \
      -map "0:v:0" \
      -map "0:t?" \
      -map "0:s?" \
      "${ffmpeg_maps[@]}" \
      -c:v copy \
      -c:a copy \
      -c:s copy \
      -dn \
      -disposition:v:0 default \
      "${audio_metadata_opts[@]}" \
      -map_metadata 0 \
      -map_chapters 0 \
      "$temp_file" &
    FFMPEG_PID=$!
    wait $FFMPEG_PID
    ret=$?
    FFMPEG_PID=""
    rm -rf "$WORK_DIR"
    [[ $ret -ne 0 ]] && { rm -f "$temp_file"; TEMP_FILE=""; WORK_DIR=""; return $ret; }
  fi

  if ! verify_display_rotation "$temp_file" "$expected_rotation" ffmpeg; then
    echo "Error: Output rotation differs; target unchanged." >&2
    rm -f "$temp_file"
    TEMP_FILE=""
    WORK_DIR=""
    return 1
  fi
  if ! verify_ffmpeg_native_projection "$temp_file" "$expected_native_projection"; then
    echo "Error: Output projection differs; target unchanged. Use Choice 2 to preserve native Matroska projection." >&2
    rm -f "$temp_file"
    TEMP_FILE=""
    WORK_DIR=""
    return 1
  fi
  # Move temp to final output
  mv "$temp_file" "$output_file"
  echo "Created file: $output_file"
  TEMP_FILE=""
  WORK_DIR=""
  return 0
}

# Function to boost audio volume
boost_audio_volume() {
  local source_file="$1"
  local track_id="$2"
  local volume_changes="$3"
  local codec_extension="$4"
  local safe_mode_write="${5:-false}" # Default to false if not provided
  local ceiling_limiter="$6"
  # Determine output extension matching source (e.g., mkv, mka, mks, mk3d)
  local ext="${source_file##*.}"
  local output_file="${source_file%.*}.${ext}"
  local boost_success=true # Flag to check if boosting was successful

  # Create temporary working directory based on source file name
  local src_basename="${source_file##*/}"
  local base_name="${src_basename%.*}"
  local work_dir="${base_name}_temp"
  # Clean up any existing temp directory and create a fresh one
  rm -rf "$work_dir"
  mkdir -p "$work_dir"
  echo "Created temporary working directory: $work_dir"

  # Split volume_changes into an array
  local -a volume_change_array
  IFS=',' read -r -A volume_change_array <<< "$volume_changes"

  # Extract original audio track into a uniquely named file
  local extracted_file="${work_dir}/${base_name}_source-audio.${codec_extension}"
  echo "Extracting audio track ID $track_id from $source_file..."
  mkvextract tracks "$source_file" "${track_id}:${extracted_file}" < /dev/null
  echo "Extracted audio track to $extracted_file"

  # Prepare arrays for async encode and ordered mux
  local -a boosted_files track_names ffmpeg_pids
  # Ensure Ctrl+C kills all async ffmpeg processes before cleanup
  trap 'for pid in "${ffmpeg_pids[@]}"; do kill -9 "$pid" 2>/dev/null; done; handle_ctrl_c' INT
  local max_jobs="${max_concurrent_jobs:-1}"
  if [ "$max_jobs" -lt 1 ]; then
    max_jobs=1
  fi
  local seen_aac_encoder_debug=false
  for volume_change in "${volume_change_array[@]}"; do
    while true; do
      local running_jobs=0
      for pid in "${ffmpeg_pids[@]}"; do
        if kill -0 "$pid" 2>/dev/null; then
          running_jobs=$((running_jobs + 1))
        fi
      done
      if [ "$running_jobs" -lt "$max_jobs" ]; then
        break
      fi
      sleep 0.2
    done

    # Ensure the volume_change doesn't already include "dB"
    local clean_volume_change="${volume_change//dB/}"
    # Name boosted audio files based on source filename and dB change
    local boosted_file="${work_dir}/${base_name}_${clean_volume_change}dB.aac"
    local track_name="${clean_volume_change}dB"
    boosted_files+=("$boosted_file")
    track_names+=("$track_name")

    echo "Boosting volume by ${clean_volume_change}dB..."
    local audio_filter="volume=${clean_volume_change}dB"
    if [[ -n "$ceiling_limiter" ]]; then
      audio_filter+=",${ceiling_limiter}:level=0"
    fi
    resolve_aac_encoder_selection
    if [[ "$seen_aac_encoder_debug" != true ]]; then
      log_aac_encoder_selection
      seen_aac_encoder_debug=true
    fi
    ffmpeg -nostdin -y -i "$extracted_file" -filter:a "$audio_filter" "${selected_aac_encoder_args[@]}" -threads "$thread_count" "$boosted_file" &
    ffmpeg_pids+=($!)
  done

  # Wait for all encodes to finish (preserve input order for success list)
  local -a successful_files successful_track_names
  local idx=1
  for pid in "${ffmpeg_pids[@]}"; do
    wait "$pid"
    ret=$?
    local track_label="${track_names[$idx]}"
    local boosted_file="${boosted_files[$idx]}"
    if [ $ret -ne 0 ]; then
      echo "Error: Boosting volume failed for ${track_label}."
      boost_success=false
    else
      echo "Boosted audio saved to $boosted_file"
      successful_files+=("$boosted_file")
      successful_track_names+=("$track_label")
    fi
    idx=$((idx + 1))
  done

  # Restore the global Ctrl+C handler
  trap 'handle_ctrl_c' INT

  if [ "$boost_success" != true ]; then
    echo "Error: One or more volume boosts failed. Aborting."
    for boosted_file in "${boosted_files[@]}"; do
      rm -f "$boosted_file"
    done
    rm -f "$extracted_file"
    remove_temp_dir "$work_dir"
    if [ "$safe_mode_write" = true ] && [ -n "$BACKUP_FILE" ] && [ -f "$BACKUP_FILE" ]; then
      echo "Restoring backup: $BACKUP_FILE -> $source_file"
      mv "$BACKUP_FILE" "$source_file"
    fi
    return 1
  fi

  # Remux all boosted audio tracks into the container in one go (reverse order)
  local temp_file="${work_dir}/${base_name}_boosted_temp.${ext}"
  echo "Remuxing the boosted audio back to $temp_file..."
  TEMP_FILE="$temp_file"
  MKVMERGE_RUNNING=true
  local -a mkvmerge_cmd
  mkvmerge_cmd=(mkvmerge -o "$temp_file")
  for ((idx=${#successful_files[@]}; idx>=1; idx--)); do
    mkvmerge_cmd+=(--track-name "0:${successful_track_names[$idx]}" "${successful_files[$idx]}")
  done
  mkvmerge_cmd+=("$source_file")

  if [ "$safe_mode_write" != true ]; then
    # Non-safe: disable Ctrl+C so mkvmerge runs uninterrupted, then restore
    stty intr ''
    "${mkvmerge_cmd[@]}" < /dev/null &
    MKVMERGE_PID=$!
    wait $MKVMERGE_PID
    ret=$?
    stty intr ^C
  else
    # Safe mode: allow immediate interrupt
    "${mkvmerge_cmd[@]}" < /dev/null &
    MKVMERGE_PID=$!
    wait $MKVMERGE_PID
    ret=$?
  fi
  MKVMERGE_PID=""
  MKVMERGE_RUNNING=false
  if [ $ret -gt 1 ]; then
    # Cleanup partial file and abort
    [ -f "$TEMP_FILE" ] && rm -f "$TEMP_FILE"
    exit 0
  fi
  if [ $ret -eq 1 ]; then
    echo "Warning: mkvmerge completed with warnings."
  fi

  if [ -f "$temp_file" ]; then
    mv "$temp_file" "$output_file"
    echo "New file with boosted audio: $output_file"
  else
    echo "Error: Remuxing failed, temporary file not found."
    boost_success=false
  fi

  # Clean up
  for boosted_file in "${boosted_files[@]}"; do
    rm -f "$boosted_file"
  done
  rm -f "$extracted_file"
  echo "Temporary files removed."

  # Clean up temporary working directory
  remove_temp_dir "$work_dir"
  echo "Removed temporary working directory: $work_dir"

  # Return status of the function
  if [ "$boost_success" = true ]; then
    return 0
  else
    return 1
  fi
}

# Function to handle file movements in safe mode
boost_audio_volume_safe_sorting() {
  local source_file="$1"
  local safe_mode_write="$2"

  # Only proceed if safe_mode_write is true
  if [ "$safe_mode_write" = true ]; then
    # Determine extension for boosted file, matching source
    local ext="${source_file##*.}"
    local count=1
    local boosted_file_name="${source_file%.*}_boosted (${count}).${ext}"

    # Increment the number if the boosted file already exists
    while [ -f "$boosted_file_name" ]; do
      count=$((count + 1))
      boosted_file_name="${source_file%.*}_boosted (${count}).${ext}"
    done

    # Rename the source file to the boosted file name
    echo "Renaming original file to $boosted_file_name"
    mv "$source_file" "$boosted_file_name"
    if [ $? -ne 0 ]; then
      echo "Error: Failed to rename original file to $boosted_file_name"
      return 1
    fi

    # Restore the backup as the original source file
    local backup_file="${source_file%.*}_original.${ext}"
    if [ -f "$backup_file" ]; then
      echo "Restoring backup file $backup_file to $source_file"
      mv "$backup_file" "$source_file"
      if [ $? -ne 0 ]; then
        echo "Error: Failed to restore backup file $backup_file to $source_file"
        return 1
      fi
      echo "Backup restored successfully."
    else
      echo "Error: Backup file $backup_file not found. Exiting."
      return 1
    fi
  fi
}

# Function to create a backup of the original file
create_backup() {
  local source_file="$1"
  # Determine extension of source file
  local ext="${source_file##*.}"
  # Initial backup filename
  local backup_file="${source_file%.*}_original.${ext}"
  local count=2

  # Check if the backup file already exists and increment the count if it does
  while [ -f "$backup_file" ]; do
    backup_file="${source_file%.*}_original ${count}.${ext}"
    count=$((count + 1))
  done

  # Create the backup using rsync, showing progress
  echo "Creating a backup of the original file as $backup_file"
  echo "Rsync Copy"
  rsync -ah --info=progress2 "$source_file" "$backup_file" < /dev/null &
  RSYNC_PID=$!
  wait $RSYNC_PID
  ret=$?
  RSYNC_PID=""
  if [ $ret -eq 0 ]; then
    echo "\nBackup created successfully."
    BACKUP_FILE="$backup_file"
  else
    echo "\nError: Failed to create backup. Exiting."
    return 1
  fi
}


# Function to check if the file has a Matroska extension
validate_mkv_extension() {
  local filename="$1"
  case "${filename##*.}" in
    mkv|mka|mks|mk3d) return 0 ;;  # Supported Matroska containers
    *) return 1 ;;
  esac
}
# Function to collect audio tracks into $audio_tracks_arr safely
collect_audio_tracks() {
  local source_file="$1"

  echo "Identifying audio tracks in $source_file..."
  # Stream mkvmerge JSON straight into jq, selecting only audio tracks and
  # projecting id, codec_id, track_name, and language—any other properties
  # (including control-character ones) are ignored.
  mkvmerge -J "$source_file" < /dev/null \
    | jq -r '
        .tracks[]
        | select(.type=="audio")
        | {
            id:    .id,
            codec: .properties.codec_id,
            name:  (.properties.track_name // ""),
            lang:  (.properties.language // .properties.language_ietf // "")
          }
        | "Track ID \(.id): audio (\(.codec))"
          + (if .name != "" then " [\(.name)]" else "" end)
          + (if .lang != "" then " [\(.lang)]" else "" end)
      ' \
    | while IFS= read -r line; do
        audio_tracks_arr+=("$line")
      done
}

# Return the matching audio-track descriptor for a Track ID, if present.
get_audio_track_info_by_id() {
  local track_id="$1"
  shift

  local entry=""
  for entry in "$@"; do
    if [[ "$entry" == "Track ID $track_id:"* ]]; then
      print -r -- "$entry"
      return 0
    fi
  done

  return 1
}

# Prompt until the user selects a valid Track ID from the provided list.
prompt_for_audio_track_info() {
  local -a available_audio_tracks=("$@")
  local track_id=""
  local track_info=""

  while true; do
    printf "Enter the Track ID to extract: " >&2
    flush_input
    read track_id
    if [[ -z "$track_id" ]]; then
      echo "Track ID cannot be empty. Please enter a Track ID." >&2
      continue
    fi

    track_info=$(get_audio_track_info_by_id "$track_id" "${available_audio_tracks[@]}")
    if [[ -n "$track_info" ]]; then
      print -r -- "$track_info"
      return 0
    fi

    echo "Invalid Track ID \"$track_id\". Please choose from the list above." >&2
  done
}

normalize_ceiling_limiter() {
  local limiter_input="$1"
  limiter_input=$(printf '%s' "$limiter_input" | sed -E 's/^[[:space:]]+//; s/[[:space:]]+$//')
  limiter_input=${limiter_input%:level=*}
  printf '%s' "$limiter_input"
}

validate_ceiling_limiter() {
  local limiter_input="$1"
  if ! printf '%s' "$limiter_input" | grep -Eq '^alimiter=limit=[0-9]+([.][0-9]+)?:attack=[0-9]+([.][0-9]+)?:release=[0-9]+([.][0-9]+)?$'; then
    return 1
  fi

  local limit_value="${limiter_input#alimiter=limit=}"
  limit_value="${limit_value%%:*}"

  local attack_and_release="${limiter_input#*:attack=}"
  local attack_value="${attack_and_release%%:*}"
  local release_value="${limiter_input##*:release=}"

  awk -v limit="$limit_value" -v attack="$attack_value" -v release="$release_value" '
    BEGIN {
      exit !(limit > 0 && limit <= 1 && attack >= 0 && release >= 0)
    }
  '
}

prompt_for_ceiling_limiter() {
  local limiter_input=""

  while true; do
    printf "Enter ceiling limiter settings (e.g., %s) [default]: " "$ceiling_limiter_default" >&2
    flush_input
    read limiter_input
    if [[ -z "$limiter_input" ]]; then
      print -r -- "$ceiling_limiter_default"
      return 0
    fi

    limiter_input=$(normalize_ceiling_limiter "$limiter_input")
    if [[ -n "$limiter_input" ]] && validate_ceiling_limiter "$limiter_input"; then
      print -r -- "$limiter_input"
      return 0
    fi

    echo "Invalid limiter. Use alimiter=limit=0.99:attack=20:release=20 or press Enter for default." >&2
  done
}

normalize_volume_changes() {
  local volume_input="$1"
  volume_input=$(printf '%s' "$volume_input" | tr -d '[:space:]')
  printf '%s' "$volume_input"
}

validate_volume_changes() {
  local volume_input="$1"
  printf '%s' "$volume_input" | grep -Eq '^[-+]?[0-9]+([.][0-9]+)?(dB)?(,[-+]?[0-9]+([.][0-9]+)?(dB)?)*$'
}

canonicalize_volume_changes() {
  local volume_input="$1"
  local -a volume_parts canonical_parts
  IFS=',' read -r -A volume_parts <<< "$volume_input"

  local part=""
  for part in "${volume_parts[@]}"; do
    part="${part%dB}"
    canonical_parts+=("${part}dB")
  done

  local IFS=','
  print -r -- "${canonical_parts[*]}"
}

print_help() {
  cat <<EOF
Usage: ${SCRIPT_NAME} [--climit] [--nsafe] [--debug] [--rotate degrees] [working_directory]
       ${SCRIPT_NAME} --help

Interactive Matroska remux and audio volume tool.

Arguments:
  --debug               Print the selected AAC encoder before options 1 and 3 encode.
  --climit              Enable the extra ceiling limiter prompt for audio re-encode paths.
  --nsafe               Disable safe mode and allow in-place/non-safe writes.
  --rotate degrees      Override video display rotation for Choices 1 and 2.
                        Signed whole degrees (-360 to 360); positive is
                        counter-clockwise. 0 or +/-360 clears rotation;
                        90 = counter-clockwise, -90 or 270 = clockwise,
                        +/-180 = upside down, -270 = 90. Whole-degree
                        fine adjustments are accepted; playback support
                        depends on the player. No video encode.
  --help, -h            Show this help page and exit.
  working_directory     Directory to scan instead of the current directory.

Menu options:
  1) Remux to MKV (ffmpeg)
     Remux selected video files into MKV with ffmpeg.
     You can optionally re-encode incompatible audio tracks to AAC.
     The script prefers libfdk_aac when ffmpeg exposes the encoder.
     Fallback is ffmpeg's native AAC: -c:a aac -q:a 0.
     With --climit, those replacement AAC tracks can also apply an alimiter ceiling filter.

  2) Remux to MKV (mkvmerge)
     Remux selected video files into MKV with mkvmerge without ffmpeg stream remap logic.

  3) Volume Boost
     Extract one audio track, create one or more boosted AAC versions, then mux them back.
     Uses the same AAC encoder selection policy as option 1.
     With --climit, each boosted version can also apply an alimiter ceiling filter.

Notes:
  - With no working_directory argument, the script uses the current directory.
  - Safe mode is on by default and writes new filenames instead of overwriting originals.
  - Use --nsafe to allow non-safe writes and overwrite prompts when a target MKV already exists.
  - Choices 1 and 2 preserve supported source display rotation by default.
  - Rotation is playback metadata; the player must support Matroska rotation.
EOF
}

# Main script
use_ceiling_limiter=false
display_dir="$(pwd)"
working_dir_set=false

while [ $# -gt 0 ]; do
  case "$1" in
    --climit|-climit)
      use_ceiling_limiter=true
      ;;
    --debug)
      use_debug=true
      ;;
    --nsafe|-nsafe)
      safe_mode_write=false
      ;;
    --rotate)
      if (( $# < 2 )) || ! rotate_override="$(normalize_rotation "$2")"; then
        echo "Error: --rotate requires signed whole degrees between -360 and 360." >&2
        exit 1
      fi
      shift
      ;;
    --help|-h)
      print_help
      exit 0
      ;;
    -*)
      echo "Usage: ${SCRIPT_NAME} [--climit] [--nsafe] [--debug] [--rotate degrees] [working_directory]" >&2
      exit 1
      ;;
    *)
      if [ "$working_dir_set" = true ]; then
        echo "Usage: ${SCRIPT_NAME} [--climit] [--nsafe] [--debug] [--rotate degrees] [working_directory]" >&2
        exit 1
      fi
      display_dir="$1"
      working_dir_set=true
      ;;
  esac
  shift
done

current_dir="$display_dir"
if [ ! -d "$current_dir" ]; then
  echo "Error: Working directory not found: $current_dir" >&2
  exit 1
fi

cd "$current_dir" || exit 1
current_dir="$(pwd)"
echo "Current Work Dir: $display_dir"

# No arguments provided, ask for input via the menu
echo "Select an option:"
echo "1) Remux to MKV (ffmpeg)"
echo "2) Remux to MKV (mkvmerge)"
echo "3) Volume Boost"
while true; do
  printf "Enter choice: "
  flush_input
  read choice
  if [[ "$choice" =~ ^[123]$ ]]; then
    break
  fi
  echo "Invalid choice. Please enter 1, 2, or 3."
done
CHOICE="$choice"
if [[ "$choice" == 3 && -n "$rotate_override" ]]; then
  echo "Error: --rotate applies only to Choices 1 and 2." >&2
  exit 1
fi

if [ "$choice" -eq 1 ]; then
    echo "Select the source video files (use Tab or Shift+Tab to select multiple):"
    # Use fzf to select one or multiple files
    IFS=$'\n' video_files=($(find . -maxdepth 1 -type f | fzf --height 40% --reverse --border --multi))
    # Check if any files were selected
    if [ ${#video_files[@]} -eq 0 ]; then
      echo "No files selected. Exiting."
      exit 1
    fi

    # ASK FOR AUDIO RECODE PROMPT BEFORE THE QUEUE
    replace_audio_tracks=$(prompt_yes_no "Do you wish to replace incompatible audio tracks (Y/N) [N]: " "N")
    local remux_ceiling_limiter=""
    if [[ "$replace_audio_tracks" == "Y" && "$use_ceiling_limiter" == true ]]; then
      remux_ceiling_limiter=$(prompt_for_ceiling_limiter)
    fi
    echo

    # Now process each file, passing the answer as $3 to our remux function
    for source_file in "${video_files[@]}"; do
      source_file="${source_file#./}"   # strip leading ./
      remux_to_mkv_ffmpeg "$source_file" "$replace_audio_tracks" "$remux_ceiling_limiter"
      local remux_status=$?
      if [ $remux_status -eq 2 ]; then
        continue
      fi
      if [ $remux_status -ne 0 ]; then
        echo "Error processing \"$source_file\". Skipping."
      fi
    done
    
    exit 0
  
  elif [ "$choice" -eq 2 ]; then
    echo "Select the source video files (use Tab or Shift+Tab to select multiple):"
    
    # Use fzf to select one or multiple files
    IFS=$'\n' video_files=($(find . -maxdepth 1 -type f | fzf --height 40% --reverse --border --multi))
    
    # Check if any files were selected
    if [ ${#video_files[@]} -eq 0 ]; then
      echo "No files selected. Exiting."
      exit 1
    fi

    # Iterate over each selected file and pass it to the remux_to_mkv function
    for source_file in "${video_files[@]}"; do
      source_file="${source_file#./}"  # Remove leading ./ if present
      
      # Verify the file is a video file using ffprobe
      if ffprobe -v error -select_streams v:0 -show_entries stream=codec_type -of csv=p=0 "$source_file" < /dev/null 2>/dev/null | grep -q '^video'; then
        remux_to_mkv "$source_file"
        local remux_status=$?
        if [ $remux_status -eq 2 ]; then
          continue
        fi
        if [ $remux_status -ne 0 ]; then
          echo "Error processing \"$source_file\". Skipping."
        fi
      else
        echo "Warning: Skipping non-video file \"$source_file\"."
      fi
    done

  elif [ "$choice" -eq 3 ]; then
    printf "Select the source Matroska files (.mkv, .mka, .mks, .mk3d) (use Tab for multi-select):\n"
    IFS=$'\n' local -a selected_files=($(find . -maxdepth 1 -type f \( -name "*.mkv" -o -name "*.mka" -o -name "*.mks" -o -name "*.mk3d" \) | fzf --height 40% --reverse --border --multi))
    if [ ${#selected_files[@]} -eq 0 ]; then
      echo "No files selected. Exiting."
      exit 1
    fi

    local global_volume_changes=""
    local global_ceiling_limiter=""
    local is_first_file=true
    local batch_has_multiple_files=false
    local batch_track_prompted=false
    local batch_apply_track_id=false
    local batch_track_id=""

    if [ ${#selected_files[@]} -gt 1 ]; then
      batch_has_multiple_files=true
    fi

    for selected_path in "${selected_files[@]}"; do
      local source_file="${selected_path#./}"
      validate_mkv_extension "$source_file"
      if [ $? -ne 0 ]; then
        echo "Invalid input. Skipping \"$source_file\"."
        continue
      fi

      # Reset context for signal handler and shared state per file
      SOURCE_FILE="$source_file"
      WORK_DIR="${source_file%.*}_temp"
      BACKUP_FILE=""
      TEMP_FILE=""
      MKVMERGE_RUNNING=false
      MKVMERGE_PID=""
      RSYNC_PID=""
      FFMPEG_PID=""

      # Ensure backup is created if in safe mode
      if [ "$safe_mode_write" = true ]; then
        create_backup "$source_file"
        if [ $? -ne 0 ]; then
          echo "Error: Failed to create backup for \"$source_file\". Skipping."
          continue
        fi
      fi

      # Identify audio tracks via JSON and jq
      local -a audio_tracks_arr=()
      collect_audio_tracks "$source_file"
      local audio_count=${#audio_tracks_arr[@]}

      if [ "$audio_count" -eq 0 ]; then
        echo "No audio tracks found in \"$source_file\"."
        if [ "$safe_mode_write" = true ] && [ -n "$BACKUP_FILE" ] && [ -f "$BACKUP_FILE" ]; then
          echo "Removing backup created for \"$source_file\"."
          rm -f "$BACKUP_FILE"
          BACKUP_FILE=""
        fi
        continue
      fi

      # Print the audio tracks found
      echo "Audio tracks found:"
      for entry in "${audio_tracks_arr[@]}"; do
        echo "$entry"
      done

      # Prompt the user to select the Track ID if multiple
      local track_info=""
      local track_id=""
      if [ "$audio_count" -eq 1 ]; then
        track_info="${audio_tracks_arr[1]}"
      else
        if [ "$batch_apply_track_id" = true ] && [[ -n "$batch_track_id" ]]; then
          track_info=$(get_audio_track_info_by_id "$batch_track_id" "${audio_tracks_arr[@]}")
          if [[ -n "$track_info" ]]; then
            echo "Using saved batch Track ID $batch_track_id for \"$source_file\"."
          else
            echo "Warning: Saved batch Track ID $batch_track_id was not found in \"$source_file\"."
            echo "Please choose a Track ID for this file."
          fi
        fi

        if [[ -z "$track_info" ]]; then
          track_info=$(prompt_for_audio_track_info "${audio_tracks_arr[@]}")
          track_id=$(echo "$track_info" | awk '{print $3}' | tr -d ':')

          if [ "$batch_has_multiple_files" = true ] && [ "$batch_track_prompted" != true ]; then
            while true; do
              printf "Apply Track ID %s to the current batch? (Y/N) [N]: " "$track_id"
              flush_input
              read apply_track_id_choice
              apply_track_id_choice=${apply_track_id_choice:-N}

              case "$apply_track_id_choice" in
                Y|y)
                  batch_apply_track_id=true
                  batch_track_id="$track_id"
                  batch_track_prompted=true
                  break
                  ;;
                N|n)
                  batch_apply_track_id=false
                  batch_track_id=""
                  batch_track_prompted=true
                  break
                  ;;
                *)
                  echo "Invalid choice. Please enter Y or N."
                  ;;
              esac
            done
          fi
        fi
      fi

      if [ "$is_first_file" = true ]; then
        while true; do
          printf "Enter the amount of dB to change (e.g., 2dB,3.5dB,-5dB): "
          flush_input
          read global_volume_changes
          global_volume_changes=$(normalize_volume_changes "$global_volume_changes")
          if [[ -n "$global_volume_changes" ]] && validate_volume_changes "$global_volume_changes"; then
            global_volume_changes=$(canonicalize_volume_changes "$global_volume_changes")
            break
          fi
          echo "Invalid dB input. Use values like 2dB,3.5dB,-5dB."
        done
        if [ "$use_ceiling_limiter" = true ]; then
          global_ceiling_limiter=$(prompt_for_ceiling_limiter)
        fi
        is_first_file=false
      fi

      # Extract codec and track ID
      local codec=$(echo "$track_info" | awk '{print $5}' | tr -d '()')
      track_id=$(echo "$track_info" | awk '{print $3}' | tr -d ':')

      # Determine file extension via ext_override, or fall back to codec suffix
      local codec_extension=""
      if [[ -n "${ext_override[$codec]}" ]]; then
        codec_extension="${ext_override[$codec]}"
      else
        local key="${codec##*/}"
        codec_extension=${ext_override[$key]:-${key:l}}
      fi

      # Call the function to boost audio volume
      boost_audio_volume "$source_file" "$track_id" "$global_volume_changes" "$codec_extension" "$safe_mode_write" "$global_ceiling_limiter"
      local boost_status=$?

      # Check if boost_audio_volume completed successfully and safe_mode_write is true
      if [ $boost_status -eq 0 ] && [ "$safe_mode_write" = true ]; then
        boost_audio_volume_safe_sorting "$source_file" "$safe_mode_write"
      fi
    done


  else
    echo "Invalid choice."
    exit 1
  fi
