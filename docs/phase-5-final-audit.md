# Phase 5 requirements audit

Branch pre, starting at c0ddbdb. Scope: issue #4 Phase 5 plus the detailed
Scenepack/character request. Phase 6/7 and main remain out of scope. Earlier
phase behaviour, installations, shared configuration and launchers are retained.
All tests use isolated state/config, generated video or explicitly permitted
external model fixtures. No real media collection is read or modified.

## Implemented and practical limits

| Requirement area | Implemented | Remaining limitation / manual acceptance |
| --- | --- | --- |
| Scenepack workspace | Interactive proxy player, disk-backed presentation-frame index, exact paused source frames, timestamps/frame numbers, zoom/viewport thumbnails, waveform, frame stepping/shortcuts, playhead, regions/loops, project persistence and undo/redo | Full-movie throughput is unmeasured; previews/indexing require a complete initial decode. Duplicate/nonmonotonic frame PTS are refused for accurate editing rather than guessed. |
| Scene detection | FFmpeg hard-cut, fade-to-black and bounded gradual-change transition suggestions; thresholds/minimum duration; optional PySceneDetect content/fade adapter; before/after/loop review; accept/reject/add/drag/nudge/merge; preserved manual reviews | Gradual-change classification is heuristic and can mistake motion/flashes. TransNetV2 was evaluated but is not integrated or advertised as runnable; optional TF/model setup was not added. No guaranteed detection across all transition styles. |
| Character analysis | Separate optional CPU YuNet/SFace and anime-face/CCIP; streaming sampled frames plus clip midpoints, cached features, group thumbnails/uncertainty, references, naming/confirmation/merge/split/reassignment, persistent project corrections | Sampled appearance association is not dense optical tracking. Brief/occluded/small/profile faces may be missed. Limited real fixtures do not validate production accuracy across expressions, outfits, angles, similar characters or animation styles. No AMD inference claim. |
| Character filtering/folders | One/multiple-character filters; same-sampled-frame together versus anywhere-in-clip; explicit primary labels; shared/every/primary folders; unknown scenes retained; complete filename/folder review | Sampling cannot prove absence between samples. Manual interval labels assert the user's chosen coappearance. Filters change views rather than silently modifying export selections. |
| Scene exports | Explicit selected clips; individual/combined output; filenames/numbering; character folders; original PTS/frame/timecode manifests; verified keyframe-copy video and decoded frame count; accurate H.264 or Resolve DNxHR; all/selected/no audio; validated Framecut crop; file handoff | Copy audio is packet-aligned and mux delay is disclosed. Unsupported unverifiable copy layouts are refused. Arbitrary subtitles/data streams are not included in scene exports. Extra character copies increase storage. |
| Resolve timelines | Source-linked integer-CFR EDL/FCPXML and manifest; DNxHR/PCM output uses existing builder; Resolve Converter handoff | EDL/FCPXML are experimental and integer-CFR only; actual Resolve relinking/audio/timecode import is untested. VFR/fractional projects retain PTS/frame manifests. |
| Core video tools | Target-size/custom/upload presets, lossless cutter through Scenepack, join/remux, audio replace/order/language/default management, subtitle extract/embed | Join requires compatible streams; arbitrary mixed-layout joining requires prior conversion. Image-subtitle OCR is absent; native DVD VobSub companion handling is not guaranteed. Impossible size/container combinations fail. |
| Video utilities | Frames, GIF/WebP, contact sheets, independent speed/pitch, vidstab, strict decode diagnostics and explicit best-effort recovery | Visual/audio quality is not established by decode success. Animations and sampled frame counts have explicit caps. Corrupt sources may not be recoverable. |
| Editing/export helpers | Resolve compatibility assessment, proxies, rational/integer CFR, LUT/aspect still comparisons, energy-onset CSV/Lua markers, Unicode LRC→SRT, iPhone/social presets | Beat detection is heuristic. Actual Resolve marker execution, device/service acceptance and colour-managed/HDR/LUT fidelity require manual checks. Source HDR is not automatically tone-mapped. |
| Performance/architecture | Existing queue/history/cancellation/retry, safe option presets, shared output settings, disk-backed index/cache, viewport paging/thumbnails, lightweight proxies, bounded processes, optional sized/pinned model downloads, generated-asset expiry, CPU and optional VA-API fallback | No resumable encoder checkpoint or batch atomicity. Interrupted work is cleaned and explicitly retried. Directory publication requires Linux renameat2 no-replace support on the destination FS. No mandatory large AI package; optional dependencies remain separate. |
| Consolidation | FrameConvert/Resolve already share convert.py; their entry points/settings/independent controls remain. New common FFmpeg code and existing Resolve builder are reused | Existing CLI wrappers remain intentionally available; no broad launcher rewrite or feature removal. |

## Automated verification

Final phase regression, installed browser results, installation identity and
milestone hashes will be recorded here after completion checks. Development
focused tests cover every new renderer, exact video boundaries/audio timing,
4K/VFR/nonzero PTS, actual permitted-fixture CPU model inference, unknown/manual
character corrections, previews, stale inputs and real queue interruption.

## Remaining manual tests

Use disposable footage only:

1. Actual Resolve EDL/FCPXML import/relink, source timecodes, audio mapping,
   DNxHR/PCM import and Lua marker execution. Do not run generated Lua against
   an important timeline before validating a disposable project.
2. RX 6800 VA-API encoding/profile availability and actual device playback;
   optional GPU tests are separate from CPU fallback coverage. Models currently
   use CPU explicitly, not an advertised ROCm path.
3. Representative long 4K movies on intended storage: indexing/proxy/inference
   throughput, peak disk/RAM, long-GOP/rare codecs, HDR/rotation/aspect behaviour,
   destination space and physical NAS/exFAT disconnect/power-loss semantics.
4. Real live-action/anime accuracy with permitted disposable examples across
   angle/expression/outfit/style changes, similar characters and crowded shots;
   threshold tuning, manual grouping and missed brief appearances.
5. Subjective audio sync/pitch/stabilisation quality, iPhone/social application
   acceptance, colour/LUT handling, KDE/Wayland pickers and clipboard/drop flows.

Sources, runtime setup, tested fixture licences and limitations are in
[scene-models.md](scene-models.md). Workflows are in
[Scenepack Studio](scenepack-studio.md) and [Video Workbench](video-workbench.md).
