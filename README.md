# MediaScripts

A bunch of scripts I've found handy for working with media files and DaVinci on Linux.

A collection of Bash tools designed for KDE Plasma 6 on CachyOS/Arch Linux. Use them from the terminal, Dolphin's right-click menu, or the application launcher. No background services.

| Tool | Purpose | Typical output |
| --- | --- | --- |
| `media-tools-ai` | Optional local AI models, editable captions, stems, restoration and recoverable workflows | Subtitles, audio, images and video |
| `media-downloader` | Local yt-dlp Downloader workspace with persistent queue, format review and workflows | Video/audio bundles |
| `media-tools-web` | Local dashboard with queue, batch presets, audio and image tools | Video, audio or images |
| `framecut` | Preview and crop videos in a local browser | Cropped video |
| `frameconvert` | Convert video with selected or all audio tracks | MP4, MOV, MKV, WebM or AVI |
| `image-to-png` | Convert images (including GIMP XCF) to PNG | `photo.png` |
| `resolve-convert` | Convert audio and/or video to editing-friendly formats | MOV or MKV with PCM audio and/or DNxHR video |
| `video-remove-borders` | Detect, preview and remove black bars from video | Cropped video with audio/subtitles copied |
| `audio-extract-cover` | Extract embedded cover art from audio | PNG |
| `audio-extract-square-cover` | Extract square cover art from audio | JPEG |
| `image-remove-borders` | Trim uniform borders from images | Cropped image |
| `resolve-keyboard-fix` | Toggle KDE appmenu workaround for Resolve shortcuts | KDE module state |
| `resolve-discord-presence` | Share your current Resolve activity on Discord | Desktop controls and Discord Rich Presence |

The KDE application launcher groups the graphical shortcuts in a **Media Tools** folder. Dolphin right-click actions remain available on matching files.

## Installation

### Requirements

Arch/CachyOS:

```bash
sudo pacman -S --needed bash python ffmpeg imagemagick file kdialog konsole
```

Optional: `gimp` (GIMP 3 for XCF files), `libavif` and `libwebp` (dedicated AVIF/WebP decoders), `libva-mesa-driver` and `libva-utils` (AMD VA-API encoding). `video-remove-borders --encoder x264` or `x265` works without VA-API.

### One-command installer

Clone the repository and install as your **normal desktop user**, without `sudo`:

```bash
git clone https://github.com/isaacm0880/MediaScripts.git
cd MediaScripts
bash install.sh
```

The default destination is `~/.local/opt/media-tools`. To choose another directory:

```bash
bash install.sh --prefix ~/Custom/Scripts/media-tools
```

The installer copies the tools and example configuration, updates the absolute paths in KDE desktop entries, and installs:

| Component | Destination |
| --- | --- |
| Scripts and shared library | `~/.local/opt/media-tools/` (or your prefix) |
| Dolphin context menu entries | `~/.local/share/kio/servicemenus/` |
| Application launcher entries | `~/.local/share/applications/` |
| Backups of previously installed managed files | `<prefix>/.install-backups/<timestamp>/` |

Restart Dolphin if the context menu doesn't refresh immediately. The installed scripts can be invoked with their full paths, or you can add `<prefix>/bin` to your shell's PATH.

For Fish, with the default prefix:

```fish
fish_add_path ~/.local/opt/media-tools/bin
```

### Updating

Pull the latest repository changes and rerun the installer with **the same prefix**:

```bash
git pull --ff-only
bash install.sh
```

For a custom installation, use `bash install.sh --prefix /your/existing/path` again. The installer backs up files it replaces. It preserves user configuration and backs up superseded example files and old managed menu entries.

## Configuration

The three configurable tools load optional Bash configuration files from
`${XDG_CONFIG_HOME:-$HOME/.config}/media-tools/`. The examples are stored in
`config-examples/` and installed to `<prefix>/config-examples/`.

| Tool | Example | Active configuration |
| --- | --- | --- |
| `image-to-png` | `image-to-png.conf.example` | `~/.config/media-tools/image-to-png.conf` |
| `resolve-convert` | `resolve-convert.conf.example` | `~/.config/media-tools/resolve-convert.conf` |
| `video-remove-borders` | `video-remove-borders.conf.example` | `~/.config/media-tools/video-remove-borders.conf` |

Copy only the example you want to customise. For example:

```bash
mkdir -p ~/.config/media-tools
cp config-examples/video-remove-borders.conf.example ~/.config/media-tools/video-remove-borders.conf
```

The installer **does not overwrite active user configuration**. The old config filenames
(`img2png.conf`, `resolve-prep.conf`, `crop-bars.conf`) are not read by the
renamed tools; copy your settings into the corresponding new filenames if needed.
Environment variables and command-line options take precedence over the config file.

## Usage

### image-to-png — image to PNG

```bash
image-to-png "photo.webp"
image-to-png *.jpg *.xcf
image-to-png -o ~/Pictures/converted "image.avif"
image-to-png --skip-existing *.tif
image-to-png --pick
```

- Identifies images by content rather than trusting the filename extension.
- Uses GIMP 3 to export the visible composite of XCF projects.
- Prefers `avifdec` for AVIF and `dwebp` for WebP, falling back to ImageMagick when supported.
- Preserves transparency where supported; exports the first frame/page of animated or multipage formats.
- Doesn't overwrite existing output by default. Use `--overwrite` only when intentional.

### resolve-convert — DaVinci Resolve conversion

Choose what to convert. Codec analysis provides advice; it doesn't override your selected mode.

```bash
resolve-convert "video.mkv"                    # Interactive mode selection
resolve-convert --analyze "video.mkv"          # Inspect only
resolve-convert --audio-only "video.mkv"       # PCM audio, copy video
resolve-convert --video-only "video.mkv"       # DNxHR video, copy audio
resolve-convert --both "video.mkv"             # Convert both
resolve-convert --audio-only --dry-run "video.mkv"
resolve-convert --both --yes "video.mkv"       # Skip CLI confirmation
resolve-convert --prefer-lang eng,jpn --subs sidecar -o ~/Videos/out --audio-only "video.mkv"
```

| Mode | Video | Audio |
| --- | --- | --- |
| `--audio-only` | Stream copy | Convert non-PCM to PCM |
| `--video-only` | Convert to DNxHR | Stream copy |
| `--both` | Convert to DNxHR | Convert non-PCM to PCM |
| `--analyze` | No changes | No changes |

Running without a mode opens an interactive menu. The plan is displayed before conversion, and the confirmation **defaults to Yes**: `[Y/n/q]` (Enter to continue, `n` to cancel, `q` to quit). The `--yes` flag skips confirmation with an explicit CLI mode.

When you select several files in Dolphin or pass multiple paths without a
mode, confirm the first plan, then answer **Apply these same settings to the
remaining videos? [Y/n]**. Enter reuses the mode without further confirmation.
Each file is still checked separately. Auto container selection uses MKV if
MOV cannot hold a copied stream. An explicit MKV choice carries over.
Answer `n` to choose and confirm each remaining file individually.

The default container is MOV; if a copied stream is incompatible with MOV, the tool can offer MKV rather than silently re-encoding the stream. Text subtitles can be exported as SRT sidecars. Input files are not overwritten; output names are made unique.

**Important:** Resolve compatibility depends on codec, pixel format, hardware and Resolve version. The tool's assessment is guidance, not a guarantee. DNxHR output can be much larger than the source. See `--help` for all options.

### video-remove-borders — detect and remove black bars

```bash
video-remove-borders --analyze "film.mkv"                   # Detect only
video-remove-borders "film.mkv"                             # Preview, then confirm
video-remove-borders --yes "film.mkv"                       # Encode validated crop
video-remove-borders --crop 1920:800:0:140 "film.mkv"        # Manual W:H:X:Y
video-remove-borders --bars 0,140,0,140 "film.mkv"           # Manual L,T,R,B
video-remove-borders --encoder x265 --quality 20 "film.mkv" # CPU encoding
```

The detector samples multiple timestamps, compares bar measurements and independently validates the proposed crop. It uses a conservative safety margin and reports **VALIDATED**, **AMBIGUOUS**, or **NONE**. Preview images are saved under `~/.cache/media-tools/previews/`; review them before encoding.

Default encoding uses AMD HEVC VA-API at QP 18. CPU `x264` and `x265` are alternatives. Audio and subtitle streams are copied where supported. Hardware encoding may not preserve all HDR metadata.

## More handy scripts

### Extract embedded audio artwork

```bash
audio-extract-cover "album.flac"
audio-extract-cover *.mp3
audio-extract-square-cover "album.flac"
```

`audio-extract-cover` saves embedded cover artwork as a PNG next to the audio file. If an output exists, its KDE dialog asks whether to overwrite it; extraction uses a temporary file so a failed conversion does not delete the original output. It selects streams marked as attached pictures. `audio-extract-square-cover` selects an attached picture, centre-crops it to a square and saves a high-quality JPEG. It refuses to overwrite an existing thumbnail.

### Remove image borders

```bash
image-remove-borders "screenshot.png"
```

Trims uniform-colour borders using ImageMagick and saves a separate `-cropped` image. It never overwrites an existing output and reports when no border is detected. This is for **images**, unlike `video-remove-borders`, which handles **videos**. Inspect the result: `-trim` can remove intentional same-colour margins.

### Resolve keyboard shortcut workaround

Launch **DaVinci Resolve Keyboard Fix** from the application menu, or run:

```bash
resolve-keyboard-fix
```

This opens a KDE dialog to unload or reload the `appmenu` module. The script checks whether the D-Bus operation succeeds before reporting success. **This changes KDE's appmenu module for the desktop session, not only Resolve.** Requires `kdialog` and `qdbus6`.

### Resolve Discord Presence

Open **Media Tools → Resolve Discord Presence** in KDE, or run
`resolve-discord-presence`. In Resolve Studio enable **External scripting using → Local**
under **Preferences → System → General**. Open Discord Desktop with activity sharing enabled.
The GUI uses PySide6 or PyQt5. On Arch and CachyOS, install `pyside6` if neither is present.

Sharing starts when the app opens. Closing the window keeps it running in the system
tray. Use the tray menu to reopen the window, stop sharing, or quit. On desktops
without a system tray, closing the window quits the app. The app comes with a shared
Discord application ID. You can change the ID, toggle project-name sharing,
or set a **Large image key** and click **Save and start sharing**.

The image key is the name of an image uploaded under **Rich Presence → Art Assets**
in the Discord application whose ID you are using. Leave it blank to use Discord's
default artwork for the app.

## Testing

Run the bundled synthetic-media smoke tests:

```bash
bash lib/run-tests.sh
```

The suite checks representative conversion, output naming, validation and failure paths. It is **not** a substitute for testing GIMP XCF export, GPU VA-API encoding, Dolphin integration, or your installed DaVinci Resolve version with real files.

## Repository layout

```text
MediaScripts/
├── install.sh
├── bin/
│   ├── image-to-png
│   ├── resolve-convert
│   ├── video-remove-borders
│   ├── audio-extract-cover
│   ├── audio-extract-square-cover
│   ├── image-remove-borders
│   ├── resolve-keyboard-fix
│   └── resolve-discord-presence
├── lib/
│   ├── common.sh
│   ├── resolve_presence.py
│   └── run-tests.sh
├── config-examples/
│   ├── image-to-png.conf.example
│   ├── resolve-convert.conf.example
│   └── video-remove-borders.conf.example
├── desktops/             # Dolphin service menus (six entries)
└── launchers/             # Application menu launchers (four entries)
```

The previous commands (`img2png`, `resolve-prep`, `crop-bars`, `remove-black-bars`, `extract-audio-artwork`, and `extract-square-thumbnail`) remain available as compatibility aliases. The installer backs up and retires its older KDE menu entries to avoid duplicates.

## Notes and limitations

- These tools operate on local files; no daemons or watchers are installed.
- The original input is retained. Conversion outputs are written separately.
- Very dark scenes, subtitles in letterbox regions and unusual aspect ratios can make automatic cropping uncertain. Inspect previews.
- Temporary output and interruption handling should be verified before relying on the tools for important media; retain backups of irreplaceable files.
- Desktop launchers require KDE utilities, particularly Konsole and (for file selection) KDialog.

## Local video apps

Launch **Framecut** or **FrameConvert** from KDE’s Media Tools menu or run
`bin/framecut` or `bin/frameconvert` with Bash. Install Python 3, FFmpeg and
KDialog. Each app opens a loopback-only server on a random port. Keep its
terminal open during processing and press Ctrl+C there to stop it afterwards.

Browse or paste a path to process the file directly and save alongside it.
If dropping a file hides its path, the app makes a temporary copy under
`~/Downloads` and asks for an export folder. Allow space for the copy and output.

Framecut uses `video-remove-borders` for detection and export. Check the
preview before applying a ratio preset or editing the margins.
FrameConvert defaults to MP4 with H.264 and AAC stereo. Select MOV for
ProRes 422 with PCM audio or MKV for H.264 with FLAC. Those two presets
can preserve surround channels. Subtitles and attachments are omitted.
VA-API presets require a compatible GPU and driver.

### Resolve Converter Web

Start **Resolve Converter Web** from KDE's Media Tools menu or run
`bin/resolve-convert-web`. The existing `resolve-convert` terminal tool and
Dolphin action remain available. This browser version processes one video
at a time and opens FrameConvert with the **DaVinci Resolve** preset selected.
The preset selector switches between general conversion and all existing
Resolve settings, including shared CLI profiles.

- For missing sound, start with MOV, Keep original video and PCM 16-bit
  at 48 kHz. Select Stereo to downmix surround audio.
- For editing, choose DNxHR or ProRes and keep the source timing or
  choose a constant frame rate. These codecs can produce large files.
- Select Keep original separately for video or audio to copy that stream.
  The destination container must support the original codec. Try MKV if
  MOV rejects a copied track. Copying subtitles is optional in MKV.
- MP4 offers H.264 or HEVC with AAC, copied audio or no audio. Check the
  codec selections after changing containers. Unsupported choices reset
  to compatible defaults.

Outputs use a separate ` - Resolve` filename. Video encoding uses the CPU.

### MediaScripts Web dashboard

Run `bin/media-tools-web` or open **MediaScripts Web** in KDE's Media Tools
menu. One local server opens in your browser. Use the tool selector or click
MediaScripts to return home. Switching tools keeps open video forms and
progress in the current tab. Refreshing the page clears the forms.
Keep the terminal open and press Ctrl+C after exports finish to stop the server.

- **Video** — Framecut and FrameConvert share the dashboard. FrameConvert has
  a visible **DaVinci Resolve** preset. Separate launchers still work; the
  Resolve launcher opens that preset.
- **Images & artwork** — Image Converter offers PNG first, with the original
  content-aware converter for GIMP visible composites and specialised image
  decoders. Resizing, compression and metadata controls remain available.
  **Cover tools** extracts embedded artwork at original dimensions as PNG,
  or optionally centre-crops it to square JPEG. Preview the original and result
  before exporting. Browse, drop or enter one file path. Existing files are kept.
- **Resolve utilities** — one **Resolve desktop controls** page has separate
  labelled Discord Presence and Keyboard fix switches, polled from worker
  and KDE appmenu state. Action errors appear beside each switch; unavailable
  state disables the switch. The saved Discord application ID, image key and
  visibility settings remain shared with the desktop app. Keyboard fix affects
  all applications in the desktop session; switching off restores appmenu.
  These tools require the same local services as their standalone versions.

The dashboard binds to 127.0.0.1 on a random port. It requires no Python
packages beyond the standard library. Install FFmpeg, ImageMagick and KDialog
for media processing and the desktop picker.

### Tool registration and web availability (Phases 8A–8B)

The dashboard's tool IDs, names, categories, navigation, page routes, legacy
aliases, export-folder keys and dependency declarations come from the validated
shipped catalogue at `lib/dashboard/modules.json`. `GET /registry.json` exposes
definitions and read-only prerequisite availability; card tooltips show dependency
results. Missing dependencies leave tools visible and do not trigger downloads.
Availability is a prerequisite check, not a claim of working inference or GPU support.

New first-party workspaces can register a page and backend using the existing
queue/settings adapters without editing unrelated tools. See the
[developer guide](docs/tool-modules.md) for the format, contracts and tests.
Existing specialized processing remains in place.

**Settings → Modules** has labelled web enable/disable switches. All existing and
new tools default on when no preference exists. Disabled tools disappear from
navigation and handoff choices; direct dashboard links explain the state and
link to Modules settings. API submissions and retries are rejected. Settings,
queue/history and the dashboard remain accessible. Legacy entries have their own
switches and also require their main workspace; the status explains any parent
block even when the legacy entry's saved switch is on.

Disabling does not uninstall dependencies, stop existing work or remove projects,
configuration, history or presets. Running/queued jobs continue; existing download
pause/resume/cancel controls remain available in shared queue APIs. Re-enable a
tool to submit new work or retry. Preferences live in
`~/.config/media-tools/web-modules.json` (`XDG_CONFIG_HOME` respected) and survive
updates. Open tabs refresh availability within five seconds or on window focus.
Missing prerequisites are shown separately from the web switch.

These are unified-dashboard web controls. CLI/native desktop tools and independent
legacy converter servers remain unchanged; web launchers opening the unified
dashboard respect its switches. The switches are not a security sandbox and do
not disable processing helpers reused inside an already accepted workflow.
Installation/removal, external plugins and broader custom presets remain later
milestones. Colour-based background removal is available in Phase 8C.

### Shared settings

Discord Presence reads and writes the desktop app's
`~/.config/resolve-discord-presence/portable.json` (or the equivalent under
`XDG_CONFIG_HOME`). **Save settings** updates the application ID, image key
and project visibility without starting Discord activity. **Reload settings**
reads desktop changes. Restart an active worker to apply changes. The web
and tray controls each manage only the worker they started.

The web tools read the same trusted Bash configurations as the CLI.
They leave the files intact. Web form overrides apply to the current session.

- Framecut runs the existing detector and encoder, loading encoder, quality
  and output defaults when opening a video.
- Resolve Converter loads compatible defaults in Custom mode. For full CLI
  behaviour, including automatic codec choices and subtitle sidecars, choose
  a **Resolve CLI** mode under Settings. These modes use the CLI's noninteractive
  rules and show a busy indicator. Select MKV in the config if copying a stream
  incompatible with MOV.
- The **Use original PNG converter** option in Image Converter uses the
  installed CLI, including its GIMP and output settings.
  Selecting an export directory overrides a configured location for that job.

Old `#png`, `#resolve`, `#square` and `#keyboard` dashboard links open the
consolidated workflows. Utility paths such as `/png/` and `/square/` redirect
to their dashboard entries; `/resolve/` serves FrameConvert with Resolve
selected. Existing APIs, CLI commands, KDE launchers, Dolphin actions, saved
job presets and per-tool folder overrides remain available. Square exports
retain the old Square cover folder override. Native PNG conversion retains
the Image to PNG folder override; the standard Image Converter override
applies to other conversions.

Focused verification uses disposable generated media and offline desktop
fixtures (`python -m unittest tests.test_dashboard tests.test_resolve_web` and
`tests/browser_consolidation.py` with Playwright). Tests cover conversion,
cover previews, settings, errors and responsive layouts. Actual KDE appmenu
changes, Discord connectivity and a real GIMP 3 XCF composite still require
manual acceptance; automated tests do not alter the desktop or real media.

### Default export folders

Open **MediaScripts Web → Settings**. Browse to an existing writable folder
or type an absolute path or a path starting with `~/`. Click **Save folders**.
The dashboard and standalone web tools use the same saved locations, including
for dropped files. The terminal tools keep their existing configuration.

A one-off folder choice takes priority over a per-tool folder, then the
shared default. Clear a field and save to remove its override. With neither
default set, local inputs use the CLI output folder or the source directory.
Dropped files with hidden paths prompt for a folder in that case.

Settings persist in `$XDG_CONFIG_HOME/media-tools/web-folders.json`
(default `~/.config/media-tools/web-folders.json`). If a saved location
becomes unavailable, choose another folder or update Settings.

### Dashboard queue

Open **Queue** to monitor exports, cancel waiting or active jobs, retry errors
or clear finished records without deleting files. One dashboard owns the FIFO
worker at a time. Standalone launchers remain independent. The queue stores
paths, options and errors in `$XDG_STATE_HOME/media-tools/history.sqlite`
(default `~/.local/state/media-tools`). Stopped jobs require explicit retry.
Browser uploads stay in temporary storage for this session. Re-select them
after restart. Select a permanent writable output directory on a filesystem
supporting hard links. Publishing a finished file never replaces an existing name.

Use **Save preset** on a job, then select multiple files or paste one path per
line in Queue. Presets reuse exact stream indices and crop geometry. Check
that the inputs match. Saved output folders apply afresh. **Send to** loads
a completed file into another editor for review before exporting again.
**Settings → Dependencies & hardware** checks local tools, encoders, VA-API
profiles, home disk space and optional AI support. A listed encoder alone
does not confirm that a particular device can run it.

### Audio extractor

Browse, drop or paste an audio or video path. **Read tracks** lists streams
and **Preview 15s** auditions the selected input. Export MP3, PCM WAV, FLAC,
AAC in M4A, Opus or copy the selected stream unchanged. Copy chooses a
container by codec with Matroska audio as fallback. Transcoding supports
mono/stereo and sample rate selection, plus bitrate for lossy formats.
Preserving tags depends on muxer support. Use Queue presets for batches.
Utility controls persist beside the folder settings in `utility-settings.json`.

### Images and optional background removal

**Image converter** uses ImageMagick to read the first frame and write JPEG,
WebP, PNG, AVIF, TIFF, BMP or GIF where installed codecs allow. Set one
dimension to scale proportionally, two to fit a box, or unlock to stretch.
JPEG flattens transparency onto white. For JPEG, WebP and AVIF, a KiB limit
searches quality up to the selected ceiling. Impossible targets fail without
publishing a file. Preview renders a temporary export and shows its dimensions,
size and a before/after comparison at up to 900 pixels.

**Remove background** offers **Colour-based removal · no AI** and the existing
optional **AI · U²-Net** mode. Colour-based removal needs only ImageMagick and
works best with plain backgrounds:

1. Browse/drop an image, then choose **Load image / pick colour**. Click the
   Original image to select a background colour and starting point, or enter
   a `#RRGGBB` colour/use the colour picker.
2. Adjust tolerance (0–100%) and edge feathering (0–50 source pixels).
   **Contiguous** removes only matching pixels connected to the selected point;
   **Global** removes matching colours throughout the image, including any
   matching subject details. A nonmatching starting point reports an error.
3. Choose **Preview result** for the checkerboard Original/Result comparison.
   Fit/2×/4×/8× zoom and scrolling magnify the preview (capped at 900 pixels),
   while point sampling reads the oriented full-resolution source. Preview again
   after edits; **Reset colour controls** restores defaults and shows the original.
4. **Queue transparent PNG** uses the shared queue and Background export folder.
   Output keeps the oriented source dimensions; existing transparency is
   multiplied by the feathered mask, so transparent pixels stay transparent.
   Originals and existing exports are retained; name collisions get a new name.

Colour tolerance uses ImageMagick RGB fuzz matching; feathering blurs the
selection mask. This is not semantic subject detection or brush editing. Hair,
complex backgrounds, similarly coloured subjects and colour spill may need AI
or a dedicated editor. Multi-frame files use their first frame. Colour controls
are saved with utility preferences and existing queue presets; old jobs/presets
without a mode field retain AI behaviour. The existing Background module switch
controls both modes; missing AI weights do not make the colour mode unavailable.

The **AI** selection runs U²-Net locally on CPU and combines the predicted mask
with existing transparency. It still needs its optional model/runtime; selecting
it does not install anything. No model is downloaded. Supply trusted
`u2net.onnx` in `~/.u2net/` or `~/.u2net/models/u2net/`, or point
`U2NET_HOME` at the model directory. The optional interpreter needs NumPy,
Pillow and ONNX Runtime. For example, with uv in Fish:

```fish
uv venv ~/.local/share/media-tools/ai
uv pip install --python ~/.local/share/media-tools/ai/bin/python numpy pillow onnxruntime
```

Set `MEDIA_AI_PYTHON` to use another interpreter. Check Settings for runtime
and model detection. Both image tools accept Queue presets for batches.
Previews run on demand outside the export queue and may take a few seconds.

### Verification on pre

Run `python -m unittest discover -s tests` and `bash lib/run-tests.sh` from
the checkout. Set `MEDIA_TEST_VAAPI=1` for real H.264 and HEVC encode checks.
The image test also runs inference when the runtime and model are installed.
For optional browser checks, use a Python environment with Playwright and
Chromium installed and run `python tests/browser_smoke.py`. Set
`MEDIA_TEST_AI=1` to include U²-Net preview and export in that run.
Check native KDialog, Dolphin drag and drop, KDE launchers and Resolve import
on the desktop. Synthetic encode checks cannot assess those interactions.

### Audio Studio

Open **Audio → Audio Studio** in MediaScripts Web. Drop a file, browse
with KDE or paste a path and press **Open**. For video, choose a soundtrack
from the track menu. Opening a different source or track resets the session.

- Click to seek, drag a range or its end handles, or enter seconds in **In**
  and **Out**. Zoom and scroll to refine it. **Play selection** honours Loop.
- **Trim** keeps the selection. **Split** makes separate clips at the cursor.
  Click a clip to select it, remove a clip with ×, or **Append file** to join
  another file's first audio track. The first source sets channel layout and
  sample rate. Timeline edits reset silence suggestions and effect scope.
  Undo and redo restore edit history during this session.
- Load a preset or add effects. Use the arrows to change processing order.
  Select **Selection only** to restrict the chain. Fades apply at the ends
  of the complete edit. **Save as** stores a named effect chain alongside
  folder preferences in `studio-chains.json`. Queue presets retain effects,
  fades, format and track index but omit source clips, region and cuts.
- Speed uses a multiplier and pitch uses semitones. Keep pitch at zero for
  pitch-preserving speed changes. Both require FFmpeg's **rubberband** filter.
  Check Settings for support. Normalise uses single-pass FFmpeg loudnorm.
- **Find silence** scans the original timeline. Padding keeps audio on both
  sides. **Listen** plays the suggested interval. **Hear cut** auditions its
  join without approving it. Check only cuts you want. Scanning again clears
  approvals. Export asks for confirmation when cuts are selected.
- **Preview result** renders the full edit locally. Switch between Original
  and Processed during playback. Original plays the assembled clips without
  effects, fades or silence cuts. Editing invalidates the processed preview.
  Timing alignment is approximate with time stretching and echo tails.
- Queue a new audio file or choose **Replace audio · MKV**. This copies
  video streams with one new FLAC soundtrack and compatible subtitles.
  Check sync after cuts, joins and tempo changes. Metadata is copied where
  supported and MP3, FLAC and M4A exports request the first attached cover.

Previews and exports share the FFmpeg filter graph. Browser playback streams
temporary FLAC files with byte ranges and displays a reduced waveform.
Allow temporary disk space for both versions. Long fade-outs use FFmpeg
reverse buffering and can require substantial server memory. Lossy codecs
can differ from the preview. Studio supports mono, stereo, 5.1 and 7.1
source layouts. The editor uses no online service.

Run `python tests/browser_studio.py` with the same Playwright setup as
the dashboard checks. Set `MEDIA_TEST_DASHBOARD` to the installed launcher
to check a specific installation.

### Music Manager

Open **Audio → Music Manager**. Install the optional tagging dependency on
Arch with `sudo pacman -S python-mutagen`. FFmpeg verifies audio packets,
ImageMagick prepares artwork, and optional `chromaprint` supplies `fpcalc`.
Basic browsing and editing use local files and require no accounts.

Add multiple folders through **Library settings** or the KDE folder picker.
Scans run through Queue, recurse without following symlinks and update only
changed files. The SQLite index lives under
`$XDG_STATE_HOME/media-tools/music` (default `~/.local/state/media-tools/music`).
Unavailable folders retain indexed entries. Device changes stop a scan rather
than treating an unmounted NAS folder as an empty library. Preview renders
FLAC on disk and streams it through the existing Audio Studio endpoint.
Browse exact artist, album, genre and year values or descend through nested
folders. Category lists are searchable and paginated. Filters, view mode,
sorting and column preferences persist in the existing Music settings store.
Switch between paginated track tables and album cards; cards represent whole
albums across all pages, keeping release IDs/dates separate where present.
**Select page** adds visible tracks; **Select all matching** snapshots every
matching indexed path across pagination. Selection survives browsing, and the
editor computes common/mixed values over the entire selection. Album cards
select the full album even when a filename filter found only one track.
Batch review and confirmed writes cover the entire selection; later scans do
not silently add files to it. Table rendering remains limited to 200 rows and
album rendering to 60 cards per page; neither limits batch operations.
Review missing tags, missing covers or matching audio packet hashes.
Duplicate flags are suggestions for review and never delete media.

Select tracks and change only the fields you intend to write. Checkboxes
control which fields are staged, locks block changes, and mixed values remain
unchanged until edited. Use `|` for multiple values, `number/total` for track
and disc totals, and custom fields for additional text. Lyrics can include LRC
timestamps. Import/export LRC from the editor. Timestamped lyrics follow the
player. Space toggles playback and Ctrl+A selects the displayed page.

**Review changes** shows every source, destination and proposed field. Only
**Confirm write** queues the operation. Untouched frames and atoms are
preserved. Tagging writes a temporary copy with Mutagen, verifies compressed
audio packet hashes and creates a complete original-file backup. No audio is
re-encoded. Restoration history survives restart and refuses to overwrite
externally changed files. Backups default to the state directory and can use
another location configured in Library settings. Backups are retained until
removed manually. Interrupted operations retain their journal and backups.
The journal is per file, so a failed batch may have completed earlier files.
Rescan after writes or restoration to refresh the index.

Organisation templates are relative to the indexed library root. The preview
checks collisions. `{album_artist}/{album} ({year})/{track} - {title}` is an
example. Regex replacements apply to the generated path. Filename extraction
uses Python named groups, for example `(?P<artist>.+) - (?P<title>.+)`, on one
selected filename at a time. Preview and review the extracted fields before
writing. Presets store reusable templates.

**Artwork** opens a dedicated gallery and staged-image workspace. Inspect
embedded/folder artwork, compare replacements, zoom originals, and reorder,
replace, remove or extract individual images. Import through drops, clipboard,
local files or direct public HTTPS URLs. Optional CAA and Wikimedia Commons
discovery reuse cached/paced requests. Crop framing, size, compression and
format are configurable; untouched bytes/resolution are preserved by default.
Export folder.jpg, cover.jpg or custom names. Existing sidecars require
explicit backed-up replacement. M4A stores ordered JPEG/PNG covers without
type labels; unsupported type/format choices are rejected.

**Lyrics & timing** provides plain/LRC editors, Unicode TXT/LRC import/export,
embedded/sidecar sources and optional structured LRCLIB candidate comparison.
Use the shared audio preview/waveform to drag line markers, seek/follow lyrics,
timestamp-and-advance with a configurable shortcut (default F8), change offsets
and playback speed, loop lines and undo/redo. Invalid timestamps block saving.
Enhanced-LRC words are preserved, highlighted and seekable. Native ID3 SYLT is
read/preserved; synced writes use portable LRC tags or .lrc sidecars.

**Batch enrichment** queues read-only checks for missing/low/duplicate or
inconsistent artwork and missing plain/synchronised lyrics. Scan selected
tracks, a complete album or the entire indexed library. Local proposals work
offline; online candidates are opt-in. Reopen saved reports, stage individual
improvements and select drafts in **Review staged enrichment**. Only reviewed
**Confirm write** changes files. Sidecar backups/restoration share the existing
journal and refuse external modifications.

See [Music Manager 4C](docs/music-manager-4c.md) for artwork/lyrics workflows.
[Music Manager 4D](docs/music-manager-4d.md) adds named organisation presets,
full-library filename/folder previews, batch filename extraction and fallback
rules, no-overwrite collision handling, companion moves and explicit empty-folder
cleanup. **Library settings**, **Draft recovery** and **Recovery** provide
persistent preferences/drafts/undo, credential-free settings import/export,
preview cleanup, and inspected resume/restoration/revalidation of interrupted
operations. Lyrics timing now includes editable/draggable word markers and
optional individual native ID3 language frames. WAV/AIFF and WavPack have
additional metadata/artwork preservation tests.

The [final Phase 4 audit](docs/phase-4-final-audit.md) distinguishes delivered
features, practical limits and manual tests. Writes remain per-file; physical
NAS/exFAT power-loss semantics and third-party timed-lyrics support require
disposable-volume/player checks. Nothing from Phase 5, 6 or 7 is included.

**Find metadata** explicitly contacts MusicBrainz. Search relevance is shown
with each candidate. **Compare** aligns tracks one to one using title, track
artist, duration, track/disc numbers and existing recording IDs. Multi-disc
releases retain their medium and track positions, including bonus tracks;
compilations keep individual track artists separate from album artists.
Track confidence and overall release confidence are local heuristic scores,
separate from provider search relevance. Each suggestion explains its evidence.
Ambiguous matches and unmatched local tracks are highlighted; missing release
tracks are listed separately. Confidence penalises incomplete coverage.

Use **Release track assignment** to correct a match or leave a file unmatched.
Choosing an occupied track swaps assignments. Reassignment clears all accepted
fields. The comparison displays missing, conflicting and unchanged fields;
accept fields individually, edit a suggestion, or explicitly accept all unlocked
fields. Nothing is accepted by default, and a final reviewed **Confirm write**
is still required. Unmatched files have no suggested changes. Large comparisons
page their file list while acceptance and review cover the entire selection.
Rescanning changed files invalidates old match reviews; compare again.

The comparison's optional fingerprint checkbox sends each selected track's
fingerprint/duration to AcoustID, using the same paced, cached provider layer.
It is off by default and can be slow for many files. Lookup failures are shown
per file and leave local matching available. Preferred countries can be entered
one per line in settings.
Cover Art Archive image downloads and LRCLIB lyric searches are optional.
Requests identify MediaScripts, are paced and cached for seven days. Search
text leaves the machine only when requested. Fingerprinting sends a derived
fingerprint and duration to AcoustID. Set `MEDIA_ACOUSTID_CLIENT` and, when
required, `MEDIA_ACOUSTID_USER` in the server environment. Credentials stay out
of browser storage and job history. Provider failures leave manual editing
available. The legacy release-search thumbnail preference defaults to 500 pixels and
can be changed in settings. Artwork Manager imports retain original resolution. `scanMinutes` enables periodic queued scans when set to at least 1.

Music Manager is currently a single-user loopback workspace. Authenticated
hosting and user isolation remain part of the later hosting phase. Native NAS
write interruption and recovery, filesystem permissions and playback quality
need manual testing on the intended mount. No real music library is used by
automated tests. Run `python tests/browser_music.py` in the Playwright test
environment for disposable-library browser verification.

Set `retentionDays` to a positive number to identify expired backups. Use
**Restoration history → Review expired backups** to inspect and explicitly
confirm removal. The default of zero retains backups indefinitely. Deleting
backups removes their restoration capability and leaves music files intact.

Music Manager 4A/4B acceptance tests are in `tests/test_music_library.py`,
`tests/test_music_match.py`, `tests/browser_music_library.py` and
`tests/browser_music_matching.py`. Browser scripts use disposable local servers
and offline provider fixtures. See `docs/music-manager-4ab.md` for scoring,
selection semantics and remaining manual checks.

Phase 4D focused tests are in `tests/test_music_organisation.py`,
`tests/test_music_state.py`, `tests/test_music_compatibility.py` and
`tests/browser_music_manage.py`; artwork/lyrics coverage remains in
`tests/test_music_enrich.py` and `tests/browser_music_content.py`.
See [the final Phase 4 audit](docs/phase-4-final-audit.md) for exact regression
results, format limits and remaining manual acceptance.

### Scenepack Studio (Phase 5)

The dedicated Video workspace now supports persistent projects, disk-backed
presentation-frame indexing (including VFR), lightweight H.264/AAC proxies,
waveform/thumbnails, frame stepping, draggable/editable cut suggestions,
regions/loops, keyboard shortcuts, project undo/redo, explicit clip selection
and reviewed exports. FFmpeg cut/fade-to-black detection works without AI;
optional PySceneDetect requires installation. Manual character labels work
offline. Exports include original frame/PTS manifests, optional character
folders/combined clips, keyframe-snapped stream copy or accurate H.264/Resolve
DNxHR output. Sources stay unchanged. EDL/FCPXML are experimental integer-CFR
exports requiring Resolve validation.

See [Scenepack Studio](docs/scenepack-studio.md) and
[development status](DEVELOPMENT_STATUS.md) for exact milestone coverage,
verification and remaining manual acceptance. Phase 6/7 are not included.

Scenepack's optional [local character analysis](docs/scene-models.md) now includes
live-action YuNet/SFace and a separate anime-face/CCIP mode, explicit sized and
checksum-verified model downloads, reference images, sampled appearance groups,
uncertainty, merge/split/reassignment and manual labels that survive reanalysis.
`bin/media-tools-setup-scenes` installs optional CPU dependencies without
fetching models. Limited real model inference was tested with permitted fixtures;
production matching accuracy and AMD model acceleration are not claimed.

### Video Workbench

Phase 5 also adds reviewed target-size compression/upload presets, joining and
remuxing, audio/subtitle management, frames/GIF/WebP/contact sheets, speed/pitch,
stabilisation, diagnostics/recovery, proxies/CFR, LUT/aspect previews, beat/Resolve
markers, LRC-to-SRT and phone/social presets. The existing scene workspace supplies
the lossless/frame-accurate cutter. Queue, history, safe option presets, file
handoff and shared output settings are reused; every result is a new output.

See [Video Workbench](docs/video-workbench.md) and the
[Phase 5 audit](docs/phase-5-final-audit.md) for exact coverage and practical limits.

Phase 5 verification: one full regression ran 104 tests (101 passed; three
optional cases skipped), all 27 shell checks passed and all nine installed
browser scripts passed. Real local model tests were separately enabled and
passed with permitted fixtures; the installed optional-runtime queue path also
passed. See [the final audit](docs/phase-5-final-audit.md) for limits and manual
Resolve/GPU/storage/model-quality checks. No real collection was tested.

## Media Downloader (Phase 6)

The dashboard includes **New Download, Queue, History and Settings** views. Paste
or drop links, review playlists/formats, select original streams or audio outputs,
and queue resumable downloads. Completed bundles support tool handoffs, Framecut
→ Resolve PCM workflows and optional scoped Music Manager indexing. Settings and
credentials use the existing local architecture; no Docker/AI hosting is involved.

Use the dedicated KDE **Media Downloader** launcher or `bin/media-downloader`.
Install `yt-dlp` with your package manager, or run
`bin/media-tools-setup-downloader` (requires uv) for an isolated, independently
updatable runtime. FFmpeg/ffprobe are required; aria2c and desktop-keyring support
are optional. System-managed Python packages and existing configuration survive
installation and updates.

[Downloader guide and Parabolic comparison](docs/downloader.md) ·
[Phase 6 verification and limitations](docs/phase-6-final-audit.md).

## Local AI Toolkit (Phase 7)

Open **Local AI Toolkit** in the dashboard or KDE launcher (`bin/media-tools-ai`).
Models are optional and installed only with explicit buttons after sizes/licences
are displayed. Existing compatible models can be verified and reused. Runtime
installation stays isolated and never changes system Python packages.

The workspace provides editable local Whisper captions and subtitle exports,
Demucs stems and RNNoise speech enhancement, tiled image/video upscaling, cut-aware
frame interpolation, existing/optional foreground masks and manual aligned face
restoration. Saved workflows support upscaling → interpolation → Resolve PCM, or
vocals → Whisper → SRT. Shared history, presets and tool handoffs remain available.

CPU is the default and the verified inference backend. Vulkan is explicit and
requires a compatible native build; no AMD/ROCm inference or GPU-stability claim
is made. No weights ship in the repository or installer. Model-specific limits,
licences and untested adapters are documented, including HDR/VFR/face restrictions.

[Local AI guide and runtime setup](docs/local-ai.md) ·
[Phase 7 requirements audit and verification](docs/phase-7-final-audit.md).
Docker and multi-user hosting remain deferred.

### Dashboard appearance

The dashboard uses a persistent desktop sidebar and category-coloured tool cards.
On narrow screens the top-bar selector provides the same tool navigation. Search
matches tool names and descriptions. Press `/` on the dashboard to focus search,
Enter to open the first result, and Escape to clear it.

The dashboard and all eight embedded workspaces share the neutral charcoal,
lime-action theme in `lib/ui-theme.css`. FrameConvert, Framecut and the legacy
Resolve web launcher also serve this stylesheet when launched independently.
Tool-specific timelines, waveform colours and editing layouts retain their
existing meaning. No external fonts, scripts or theme services are required.
Module switches continue to control cards, sidebar links and handoffs. The
consolidated converter, PNG, cover and desktop controls remain in place.

After updating, run the installer so the HTML, stylesheet and local servers are
updated together. Restart existing web processes after their jobs finish.

Framecut also offers **Analyse current frame** below its preview. Choose a
preview position, click the button, then edit Left, Right, Top and Bottom as
needed. It analyses that displayed source frame at full resolution using the
shared crop `LIMIT` setting. The outline and margins update without exporting.
The **FRAME ONLY** label distinguishes this suggestion from validation across
the clip. Dark frames may give poor suggestions, so review the crop before export.
If analysis fails, the existing margins are retained.

### Saving a finished encode after an export error

If a queued single-file export finishes encoding but cannot save to its
chosen folder, its completed file is retained. Open **Queue & history**, choose
another folder beside the failed job and click **Save encoded file**. This saves
the existing bytes without running the encoder again. Saved encodes survive app
restarts and **Clear finished history**. Use **Discard encoded file** to remove
one when it is no longer needed.

Framecut and the converters also reuse a retained failed encode when the same
source and conversion settings are submitted to a new output folder. Changed
source metadata or conversion options start a fresh encode. Saved output hashes
are verified before reuse. Moving to a different filesystem copies into a
private destination workspace and verifies the bytes before publication.
Directory bundles retain their existing export/recovery behaviour. Files already
cleaned up by older versions cannot be recovered by this update.
