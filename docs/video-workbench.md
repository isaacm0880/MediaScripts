# Video Workbench

Phase 5 adds a dedicated Video Workbench alongside Scenepack Studio,
FrameConvert, Resolve Converter and Framecut. All long operations use the shared
queue/history/cancellation/retry system. Inspect a source, choose an operation,
review its inputs/options and warnings, then explicitly confirm a new-file
export. Sources never change. Multi-file results publish as one finished,
uniquely named folder using Linux no-replace rename; an existing folder is not
overwritten. Generated outputs include an operation/source-stamp manifest.
Shared Settings control default and per-tool output folders; a one-off folder
choice remains available through the KDE picker.

## Available operations

- **Target-size compressor:** custom MiB limit, upload-size buttons and per-track
  audio bitrate. Two-pass CPU H.264 budgets all audio tracks and muxing overhead,
  checks the actual file size and retries once at a smaller bitrate. Impossible
  targets fail explicitly. Output is refused if it exceeds the chosen limit.
  Upload buttons use decimal MB converted to MiB; check your account's actual
  limit. [Discord's file-attachment FAQ](https://support.discord.com/hc/en-us/articles/25444343291031-File-Attachments-FAQ)
  and older caps documents can differ; the application does not assert your
  account tier or perform uploads.
- **Lossless/accurate cutter:** Open scene/lossless cutter sends the source to
  Scenepack Studio. It provides frame-indexed manual selection, keyframe-aware
  review, packet-copy checks and accurate re-encoding without a second editor.
- **Join:** stream-copy compatible inputs in the entered order. Stream layouts,
  codecs, dimensions, sample rates and time bases must agree. Normalise differing
  sources in FrameConvert first; there is no silent stream loss/normalisation.
- **Remux:** copy all streams/metadata/chapters into MKV/MP4/MOV/WebM. Unsupported
  codec/container combinations fail; the tool does not silently transcode them.
- **Track management:** select/remove/reorder audio and subtitle tracks, change
  audio language/default disposition, retain attachments. Replace or append audio
  from a local source. Replacing audio clips it to the video's duration; a shorter
  replacement is not silently looped or padded.
- **Subtitles:** extract a selected track to SRT/ASS or a supported native format;
  embed a local subtitle with a language code in MKV. Text conversion cannot OCR
  image subtitles. Use native copy where supported; DVD VobSub extraction may
  require a container-specific companion index and is not guaranteed.
- **Frames / animations / contact sheets:** sample original frames over a range
  with an explicit count cap; create GIF/animated WebP with FPS/size/range controls;
  generate a configurable tiled contact sheet. Zero animation end defaults to
  five seconds; animations are capped at 120 seconds. Images are decoded for
  validation; videos/GIF are strictly decoded, WebP uses ImageMagick.
- **Speed and pitch:** re-encode video with changed presentation times and apply
  Rubber Band audio tempo/pitch to every audio track. Semitone pitch and speed
  are independent. Requires FFmpeg Rubber Band support; subjective sound quality
  remains a listening check.
- **Stabilisation:** FFmpeg vidstab motion analysis plus a second encode pass,
  configurable shakiness/smoothing. It can crop/warp edges; inspect the result.
- **Diagnostics / recovery:** strict decode report/log, or explicit new-file
  best-effort genpts/discardcorrupt/re-encode recovery. Failed recovery is reported;
  damaged content is not guaranteed recoverable and originals remain untouched.
- **Resolve report:** inspect container/codecs/pixel format/audio and suggest
  conservative DNxHR HQ/PCM MOV options through the existing Resolve builder.
  Actual import support depends on Resolve edition/version and OS/hardware;
  this is a compatibility assessment, not a claimed successful Resolve import.
- **Proxy / CFR:** bounded-size editing proxy or explicit rational/integer CFR
  conversion. H.264/AAC CPU encoding is always available with FFmpeg. Optional
  VA-API attempts fall back to CPU and record the reason; AMD hardware execution
  is not claimed tested without the opt-in device test.
- **LUT / aspect previews:** compare source and a local .cube LUT or cinematic/
  social crop ratio at a chosen timestamp. Only before/after stills enter the
  temporary cache; no source or user export is changed. Dedicated Framecut
  remains available for reviewed full-video cropping.
- **Beat/Resolve markers:** adjustable streamed energy-onset suggestions, CSV
  timestamps and an explicitly executed Lua marker script. This is heuristic
  onset detection rather than a guaranteed musical downbeat/grid estimate.
  Review the CSV and place the matching source at timeline start before running
  the Lua in Resolve. It adds markers without deleting existing ones. The Lua
  syntax is checked; actual Resolve API/import execution remains manual.
- **LRC → SRT:** UTF-8/multilingual enhanced LRC, global offsets and timed lines
  become subtitle blocks; word markers are removed from display text. Configure
  the final line duration. Invalid timing fails rather than being silently fixed.
- **iPhone/social presets:** H.264/AAC MP4, CFR, square/portrait/landscape padding
  and standard dimensions. These are local export presets, not API integrations
  or guarantees that a particular service/device will accept every file.

Encoding operations explicitly disclose that subtitle/data/attachment streams
are omitted. Use stream management/remux operations when those streams must be
preserved. Other ordinary audio tracks are retained. LUT/aspect previews expire
after seven days, as do unused review plans. Plans verify all source/extra-file
versions again in the worker before processing.

## Presets, chaining and consolidation

Save operation options from Queue after a job. Presets exclude input plans,
project IDs, input/reference/LUT paths and one-off folder choices. Apply saved
Video Workbench options without starting a write; review the current input.
Compatible Workbench presets can also use the existing explicit batch queue.
Scenepack export presets apply inside a project; clip selections are not copied
onto unrelated videos. Finished folder exports expose their individual media
files for the existing Send to workflow.

FrameConvert and Resolve Converter already share convert.py. They retain their
independent entry points, fast playback presets, audio/video controls, shared
CLI configuration and Dolphin/KDE launchers. New tools share video_common.py;
Scenepack DNxHR and Workbench compatibility suggestions reuse resolve_options.py.
The existing tools were not replaced by a competing converter implementation.

## Focused verification and limits

Six focused tests exercised every Workbench operation and active-plan expiry with synthetic footage,
two audio tracks and Unicode subtitles. They checked strict output decoding,
actual target-size limits, copied video/audio payloads, audio ordering, subtitle
count, speed/dimensions/CFR, still previews, click-onset timing, invalid decode
reports, LRC round trips and stale input refusal. A browser check passed source
inspection, reviewed sized export, reusable path-free preset, before/after
preview and desktop/375px layouts. A separate real queue test passed scene
cancellation, explicit retry, restart interruption, preservation of project
cuts/source hashes and preset path stripping.

Dedicated 4K/nonzero-timestamp and VFR scene tests exist; representative full-length
movie throughput, physical NAS publishing, GPU encoding, subjective stabilisation/
audio quality, actual iPhone/social playback and native Resolve import remain
manual checks. Review [the final audit](phase-5-final-audit.md) for phase-wide
results and honest practical limitations.
