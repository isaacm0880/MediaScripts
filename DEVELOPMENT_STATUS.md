# Development status — Phase 5 complete

Branch: pre. Starting point c0ddbdb. No merge into main. Phase 6/7 unstarted.
Only generated/disposable media and permitted model fixtures were used; the
real media collection was never accessed or modified.

Pushed working milestones:
- dd3f4f8 — Scenepack persistent projects, frame index/proxies/timeline,
  reviewed cuts and selected exports/manifests.
- 3ac7ec9 — Optional local live-action/anime analysis, references, corrections,
  pinned opt-in downloads and generated-asset maintenance.
- f1b4bfe — Video Workbench, precise copy boundaries, 4K/VFR/audio-sync checks,
  coappearance, paging, presets, queue interruption/retry and utility renderers.
- Final acceptance commit — optional-runtime environment dispatch fix and audit.
Issue #4 is updated after milestones; final result links the audit.

Verification:
- ONE full Python regression: 104 run, 101 passed, 3 optional skips.
- Shell: 27 passed. All 9 installed browser scripts passed at desktop/narrow.
- Three explicitly enabled character tests passed with REAL CPU inference and
  permitted fixtures; PySceneDetect 0.7.4 returned expected synthetic cuts.
- Installed Scenepack passed again with the separate optional runtime enabled,
  verifying dispatch across environments sharing one Python binary.
- Compilation, new-module Pyflakes, JavaScript/installer syntax and diff checks
  passed. Final managed installation matches source, excluding bytecode.
- Installed at ~/Custom/Scripts/media-tools; user configuration retained.

No outstanding Phase 5 implementation work is planned in this turn. Honest
practical limits/manual acceptance are in docs/phase-5-final-audit.md:
actual Resolve timeline/marker import, AMD device execution, representative
full-length movie/NAS throughput and failure semantics, HDR/rotation/colour,
subjective sound/stabilisation/device playback, and broad character accuracy.
TransNetV2 is evaluated but unintegrated; integer-CFR EDL/FCPXML are experimental.
Manual splitting and CPU exports need no optional models.
## Next milestones (issue #4)

1. Phase 6 — implement the local Parabolic alternative with yt-dlp and FFmpeg. Stop after downloader verification and handoff.
2. Phase 7 — local AI tools, last and separately scheduled.

Docker and multi-user hosting are deferred. Keep desktop mode loopback-only.
