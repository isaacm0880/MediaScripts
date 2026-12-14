# Scenepack Studio — Phase 5 milestones

## Scene project and export milestone

Open Scenepack Studio in the dashboard Video group. Paste a video path or use
Browse, create a persistent project, then queue proxy/frame-index preparation.
Nothing changes the source. Preparation decodes/indexes the full video using
bounded streaming processes; frame timestamps live in SQLite, not an in-memory
frame array. Browser previews use a downscaled proxy; exact paused source-frame
images are separate. Preview audio track can be chosen before preparation.

Seek by indexed frame or draggable playhead, zoom/scroll the timeline, use
Left/Right frame stepping, Space playback, K to add a cut and I/O for region
in/out. Drag a region, loop or save it. Frame numbers are decoded presentation
order, not nominal FPS multiplication. Project edits/undo/redo persist locally.
Source changes invalidate editing/export until a new project is created.

FFmpeg detects hard cuts, fade-through-black and bounded gradual-change
transition suggestions with threshold and minimum duration controls. Gradual
classification is heuristic: motion/flashes and unusual dissolves can be wrong.
Optional PySceneDetect uses ContentDetector and ThresholdDetector when installed
in the dashboard Python environment. Suggestions remain unaccepted. Inspect
images immediately before/after a boundary, loop its neighbourhood, accept,
reject/merge, nudge one frame or drag it. Reanalysis preserves manual and
reviewed boundaries. Rejected proposals are retained as review tombstones.

Select clips separately from cuts. Character labels can be entered manually,
assigned to multiple characters and filtered as any/all together. Unidentified
clips stay visible by default and are never discarded. Character folder policies
are shared, every character, or primary character. An explicit primary role is available in each clip's assignment controls.
See [optional local character analysis](scene-models.md) for the completed
live-action/anime inference and correction milestone.

Review exact filenames, original PTS/frame ranges, selected audio and actual
keyframe ranges before confirming. Accurate H.264/AAC or DNxHR HQ/PCM for Resolve
re-encodes the selected interval; optional Framecut analysis provides validated
black-bar cropping. Fast stream copy snaps outward to keyframes, can include
unselected footage/overlaps, and is explicitly warned in the review. Export
all audio, one selected track or none. Combined output and original scene/timecode
manifests are optional. Finished outputs are decoded before publication. Folder
publication uses Linux renameat2 no-replace, choosing an unused numbered folder;
existing outputs are never replaced. Cancellation/interruption uses the shared
queue; retry explicitly. The work directory is disposable; source/project edits
are retained and partial exports are not published.

EDL/FCPXML export is experimental: currently integer-CFR only. VFR/fractional
rates use the original PTS/frame manifest instead. Generated timeline files
reference original source media; third-party Resolve import/relink/audio/timecode
acceptance remains manual. No claim of tested Resolve import is made.

Project data lives under XDG_STATE_HOME/media-tools/scenepack. Long-running
preparation/detection/export uses the existing queue/history/presets. Output
folder preferences use the shared settings store. Existing Framecut,
FrameConvert/Resolve Converter and their launchers remain intact.

## Detector evaluation

- [FFmpeg filters](https://ffmpeg.org/ffmpeg-filters.html#scdet-1): default local
  lightweight scdet plus blackdetect, exercised on synthetic hard cuts. Motion,
  flashes and dissolves can cause false/missed boundaries; review is mandatory.
- [PySceneDetect](https://www.scenedetect.com/api/): optional Content/Threshold
  adapter; adaptive detection can be useful for camera-motion false positives.
  No heavyweight model is required. The optional adapter was run with version
  0.7.4 on synthetic cuts and returned two suggestions.
- [TransNetV2](https://github.com/soCzech/TransNetV2): evaluated as an optional
  learned cut/transition candidate. Its original TensorFlow integration is not
  enabled or advertised as tested. Streaming/windowed inference and explicit
  model/runtime setup would be required; no automatic download occurs.

## Verification so far

Four synthetic backend cases passed: exact frame indexing/edit/undo/reanalysis,
selected accurate exports with multiple audio tracks/decoded outputs/manifests,
no-overwrite directory publication, keyframe warnings, manual character/unknown
folder coverage, VFR positioning and external source modification checks.
The dedicated Chromium browser test passed project persistence, exact-frame
controls, cuts/undo, explicit clip selection, queued decoded exports and desktop/
375-pixel layouts. Source hashes stayed unchanged. No real media was accessed.
This is the historical first-milestone verification. Later permitted-fixture
character inference and a disposable 4K proxy were tested; full-length throughput,
AMD acceleration and actual Resolve imports remain manual. See the final audit
and DEVELOPMENT_STATUS.md for current completion results.

## Character and cache milestone

The optional analysis workflow, real-inference tests, source/licence disclosures,
manual corrections and remaining accuracy limits are documented in
[scene-models.md](scene-models.md). Updated browser acceptance includes model-size
review and manual character merging. Five targeted scene tests also validate
expired-preview cleanup while preserving project/history/referenced faces.
The remaining video-tool milestone is delivered in Video Workbench. Final
phase verification is recorded in phase-5-final-audit.md.

## Final scene refinements

Copy exports now inspect the exact source keyframe packet and its decode/presentation
ordering, isolate video/audio packet intervals separately, verify the first copied
packet and strictly decode/count the completed frames. Predicted mux delay and
packet-boundary rounding are disclosed before confirmation. An unverifiable
copy layout is refused with an accurate-mode alternative rather than publishing
an earlier GOP. Tests cover middle-GOP selection with exact decoded frame count
and AAC click sync within 30 ms, plus full-range copied packet hashes.

VFR accurate ranges and nonzero source PTS are exercised. A disposable 4K source
produced a lightweight proxy. Waveform/proxy generation uses the same indexed
video interval. The together filter distinguishes same-sampled-frame coappearance
from alternating appearances elsewhere in a clip. Boundary/clip/character lists
are paginated; zoomed thumbnails are generated for the visible viewport. Project
view state (playhead/zoom/region) is saved locally in the browser. Full movie
performance and physical hardware/player interoperability remain manual.
