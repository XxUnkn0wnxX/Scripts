<a id="mkv_muxzsh"></a>

# 🎬 mkv_mux.zsh

[← Back to the toolkit](../../README.md)

[`mkv_mux.zsh`](../../shell/mkv_mux.zsh) is an interactive Matroska helper for quick remuxing and audio-volume jobs. It is menu-driven, so you launch it, pick an option, then follow the prompts.

## What It Does

- Remux video files into MKV with `ffmpeg`
- Remux video files into MKV with `mkvmerge`
- Preserve supported video playback rotation by default; override it without re-encoding with `--rotate`
- Boost one audio track and mux the boosted versions back into the file
- Optionally apply a ceiling limiter during supported audio re-encode paths with `--climit`
- Uses `fzf` for interactive file picking
- Uses `jq` with `mkvmerge -J` to inspect audio-track metadata
- Creates backup originals in safe mode before writing changes

## Requirements

Install the tools used by this script:

```bash
brew install mkvtoolnix ffmpeg fzf jq rsync
```

## Basic Usage

Run in the current directory:

```bash
zsh shell/mkv_mux.zsh
```

Run in another directory:

```bash
zsh shell/mkv_mux.zsh /path/to/folder
```

Run in non-safe mode:

```bash
zsh shell/mkv_mux.zsh --nsafe /path/to/folder
```

Show help:

```bash
zsh shell/mkv_mux.zsh --help
```

Enable AAC encoder debug output:

```bash
zsh shell/mkv_mux.zsh --debug
```

Enable the extra limiter prompt for supported audio re-encode paths:

```bash
zsh shell/mkv_mux.zsh --climit
```

Use both a directory and `--climit`:

```bash
zsh shell/mkv_mux.zsh --climit /path/to/folder
```

Use both `--climit` and non-safe mode:

```bash
zsh shell/mkv_mux.zsh --climit --nsafe /path/to/folder
```

## Arguments

<table>
  <thead>
    <tr>
      <th>Argument</th>
      <th>Type</th>
      <th>Notes</th>
    </tr>
  </thead>
  <tbody>
    <tr>
      <td><nobr><code>working_directory</code></nobr></td>
      <td>Positional</td>
      <td>Optional folder path. If omitted, the script works in your current directory.</td>
    </tr>
    <tr>
      <td><nobr><code>--climit</code></nobr></td>
      <td>Flag</td>
      <td>Adds one extra prompt for supported audio re-encode paths so you can apply an <code>alimiter</code> ceiling filter.</td>
    </tr>
    <tr>
      <td><nobr><code>--debug</code></nobr></td>
      <td>Flag</td>
      <td>Prints the selected AAC encoder before each option 1 or option 3 encode batch.</td>
    </tr>
    <tr>
      <td><nobr><code>--nsafe</code></nobr></td>
      <td>Flag</td>
      <td>Turns off safe mode so the script can overwrite the normal target path instead of always creating a new filename.</td>
    </tr>
    <tr>
      <td><nobr><code>--rotate &lt;degrees&gt;</code></nobr></td>
      <td>Option</td>
      <td>Override the absolute playback rotation in Choices 1 and 2 without re-encoding video. Signed whole degrees from -360 to 360; 0 clears rotation.</td>
    </tr>
    <tr>
      <td><nobr><code>--help</code>, <code>-h</code></nobr></td>
      <td>Flag</td>
      <td>Prints the built-in help page and exits.</td>
    </tr>
  </tbody>
</table>

## Menu Options

### 1) Remux to MKV (ffmpeg)

<details>
<summary>🎬 Show ffmpeg remux details</summary>

What it does:

- Uses `ffmpeg` to put the selected file into an MKV container
- Copies the first video stream, including supported display rotation, even when audio is re-encoded
- Can keep the current audio as-is
- Can optionally re-encode incompatible audio tracks to AAC
- Uses the same cached AAC encoder selection used by option `3`.
- When available, picks `libfdk_aac` from `ffmpeg -hide_banner -encoders` and falls back to `-c:a aac -q:a 0`.
- When `libfdk_aac` is selected, uses:
  `-c:a libfdk_aac -profile:a aac_low -vbr 5 -afterburner 1`
- Preserves audio track order plus language/title/disposition metadata when it re-encodes those tracks
- With <code>--climit</code>, the replacement AAC encode path can also apply the limiter

Good for:

- MP4 to MKV remux jobs
- quick container changes without opening a GUI tool

Example:

```text
1) Remux to MKV (ffmpeg)
Do you wish to replace incompatible audio tracks (Y/N) [N]:
```

Simple example run:

```bash
zsh shell/mkv_mux.zsh /Volumes/Media/My Show
```

Then choose:

```text
1
N
```

If you choose to replace audio tracks and launch the script with `--climit`, it asks one extra limiter prompt before the AAC re-encode starts.

</details>

### 2) Remux to MKV (mkvmerge)

<details>
<summary>🎞️ Show mkvmerge remux details</summary>

What it does:

- Uses `mkvmerge` instead of `ffmpeg`
- Remuxes the selected file into MKV
- Preserves existing Matroska projection data; converts supported display matrices from other containers to Matroska projection metadata
- Does not use the ffmpeg audio-replace path from option `1`

Good for:

- simple MKV remux work
- users who want the `mkvmerge` path directly

Example:

```bash
zsh shell/mkv_mux.zsh /Volumes/Media/My Show
```

Then choose:

```text
2
```

</details>

### 3) Volume Boost

<details>
<summary>🔊 Show volume boost details</summary>

What it does:

- Lets you choose one audio track
- Extracts that track
- Creates one or more boosted AAC versions
- Muxes those boosted versions back into the Matroska file
- Uses the same AAC encoder selection policy as option `1` for boost outputs.

Good for:

- making quiet audio tracks louder
- generating multiple boosted versions in one run

Example:

```text
3
Enter the amount of dB to change (e.g., 2dB,3.5dB,-5dB):
```

Example input:

```text
2dB,3.5dB
```

That creates two boosted tracks, one at `2dB` and one at `3.5dB`.

</details>

## Video Rotation

Choices **1 and 2** preserve the input video's playback orientation by default, including rotation stored in a MOV or MP4 display matrix. Detection uses the actual stream data reported by `ffprobe`, regardless of the filename extension. Choice 1 relies on FFmpeg's Matroska display-matrix support; Choice 2 uses the native Matroska projection metadata or sets the matching video track's projection roll when needed.

| Argument | Effect |
| --- | --- |
| No rotation argument | Keep the source rotation. |
| `--rotate 90` or `--rotate -270` | Set 90° counter-clockwise. |
| `--rotate -90` or `--rotate 270` | Set 90° clockwise. |
| `--rotate 180` or `--rotate -180` | Set 180°. |
| `--rotate 0`, `--rotate 360` or `--rotate -360` | Clear the rotation. |

Whole-degree fine adjustments are supported within the same range; playback support varies by player. Angles are absolute, not relative to the source angle. The override applies to the first video stream in Choice 1 and all video tracks in Choice 2. Each selected file is handled independently: there is no requirement for the files in the queue to have matching original rotations. Volume Boost (Choice 3) retains native Matroska rotation but does not accept the override. Safe mode and `--nsafe` use the same rotation handling.

<details>
<summary>Examples</summary>

```zsh
# Preserve rotation (choose 1 or 2)
zsh shell/mkv_mux.zsh "/path/to/videos"

# Set 90 degrees clockwise
zsh shell/mkv_mux.zsh --rotate -90 "/path/to/videos"

# Clear rotation with non-safe output naming
zsh shell/mkv_mux.zsh --nsafe --rotate 0 "/path/to/videos"
```

</details>

The video packets are copied, not encoded; optional AAC processing still affects audio only. Choices 1 and 2 verify detected display rotation and explicit overrides on the temporary output before publishing it. On Matroska inputs, Choice 1 also checks native projection properties that FFmpeg may not expose as display matrices; use Choice 2 if FFmpeg cannot retain them. Unsupported transformations or ambiguous rotated-track mappings are reported rather than guessing; explicit overrides are for ordinary flat video, not mirrored or spherical projections. A player must support Matroska playback rotation for the orientation to be visible. Tested with FFmpeg 8.0.1 and MKVToolNix 93.0; no additional tools are required.

## How `--climit` Works

Without `--climit`:

- option `1` re-encodes replacement audio without the limiter
- option `3` applies only the volume filter

With `--climit`:

- option `1` asks one extra limiter prompt if you choose to replace audio tracks
- option `3` asks one extra limiter prompt after the dB prompt
- pressing `Enter` uses the default limiter:

```text
alimiter=limit=0.99:attack=20:release=20
```

- you can also enter a custom limiter such as:

```text
alimiter=limit=0.90:attack=35:release=50
```

The script always appends `:level=0` itself.

Example:

```bash
zsh shell/mkv_mux.zsh --climit /Volumes/Media/My Show
```

Option `1` example:

```text
1
Y
<press Enter for default limiter>
```

Option `3` example:

Then choose:

```text
3
2dB
<press Enter for default limiter>
```

## Prompt Behavior

Important basics:

- invalid menu input is rejected and reprompted
- invalid `Y/N` input is rejected and reprompted
- invalid dB syntax is rejected and reprompted
- invalid limiter syntax is rejected and reprompted

Examples of valid dB input:

- `2dB`
- `3.5dB`
- `-5dB`
- `2dB,3.5dB,-5dB`

Examples of invalid dB input:

- `abc`
- `1dB,`
- `,2dB`

## Safe Mode Note

This script has a safe-mode path built in.

- Safe mode is the default behavior.
- In safe mode, it writes new filenames instead of overwriting the original file.
- Use `--nsafe` if you want the non-safe path.
- In non-safe mode, it can prompt before overwriting an existing MKV target.

If you decline an overwrite prompt, that file is skipped and the batch moves on to the next selected file.

## Quick Examples

<details>
<summary>🧪 Show command examples</summary>

Remux an MP4 to MKV with `ffmpeg`:

```bash
zsh shell/mkv_mux.zsh /Volumes/Media/My Show
```

Then pick:

```text
1
N
```

Boost one track by `2dB` and `3.5dB`:

```bash
zsh shell/mkv_mux.zsh /Volumes/Media/My Show
```

Then pick:

```text
3
2dB,3.5dB
```

Boost one track and apply the default ceiling limiter:

```bash
zsh shell/mkv_mux.zsh --climit /Volumes/Media/My Show
```

Then pick:

```text
3
2dB
<press Enter>
```

</details>

## Testing Notes

<details>
<summary>🧪 Show test commands and coverage</summary>

From the repository root, create and activate the required virtual environment, then install the dependencies:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Run the focused Python test matrix for this script with:

```bash
python -m pytest --disable-plugin-autoload tests/mkv_tools/test_mkv_mux.py
```

Run both Matroska script matrices with:

```bash
python -m pytest --disable-plugin-autoload tests/mkv_tools
```

Compile-check the test sources with:

```bash
python -m compileall tests/mkv_tools
```

Run the complete repository test suite with:

```bash
python -m pytest --disable-plugin-autoload
```

The `mkv_mux` matrix runs a temporary copy of the script through its real interactive entry point. Controllable fake `ffmpeg`, `ffprobe`, `mkvmerge`, `mkvextract`, `fzf`, `jq`, and `rsync` commands isolate the tests from live media while recording command arguments and creating only temporary fixture outputs. The harness verifies that every required fake resolves ahead of any installed media tool.

The matrix covers command-line guards and help output; automatic FDK/native AAC selection and `--debug` output; option `1` copy and AAC replacement paths; audio mapping, metadata, dispositions, limiter validation and arguments, safe output naming, non-safe overwrite refusal, filenames with spaces, and encode-failure cleanup; option `2` remux and non-video handling; and option `3` extraction, boost filters, track naming/order, safe-mode sorting, backup restoration, and controlled failure cleanup.

</details>

## Troubleshooting

- `No files selected. Exiting.`
  Pick at least one file in the `fzf` selector.

- `Invalid dB input.`
  Use values like `2dB,3.5dB,-5dB`.

- `Invalid limiter.`
  Use the full format `alimiter=limit=0.99:attack=20:release=20` or just press `Enter` for the default.

- `Error: Working directory not found`
  Check the path you passed to the script.
