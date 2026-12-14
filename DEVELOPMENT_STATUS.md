# Phase 5 development status

Branch pre. Starting point c0ddbdb. Do not touch real media. Phase 6/7 and main
are out of scope. All tests use synthetic/disposable media and isolated XDG state.

Pushed milestones:
- dd3f4f8: persistent Scenepack projects, frame index/proxy/timeline, reviewed
  scene suggestions/edits and selected exports/manifests. Issue #4 updated.
- 3ac7ec9: optional local live-action/anime analysis, pinned downloads/reference
  images and reviewed character corrections; cache maintenance. Issue #4 updated.

Video Workbench milestone implemented; commit/push in progress: Video Workbench covers target-size CPU compression,
join/remux, audio/subtitle management, frames/GIF/WebP/contact sheets,
speed/pitch, stabilisation, decode diagnostics/recovery, Resolve report,
proxy/CFR, LUT/aspect previews, beat/Lua markers, LRC→SRT and phone/social
presets. Uses existing queue/settings/presets and shared media/Resolve builders.
Also adds gradual-transition suggestions, 4K/nonzero-PTS proxy checks, exact
cut thumbnails, stream-copy payload checks and long-timeline thumbnail zoom.

Completed focused verification:
- 8 Scenepack backend tests passed, including 4K/nonzero PTS, VFR, two audio
  tracks, accurate cuts, packet-copy integrity, gradual transitions, cleanup.
- 5 Workbench tests passed, exercising every renderer; decoded video outputs,
  packet preservation, track ordering, size limit, Unicode, click-beat timing.
- 3 character tests passed with REAL CPU inference enabled (separate /tmp runtime
  and verified models). Public-domain portraits + CC-BY-SA illustration;
  docs/scene-models.md records licences/versions and narrow accuracy limits.
- Optional PySceneDetect 0.7.4 ran on synthetic cuts (2 suggestions).
- Scenepack browser previously passed desktop/375px, model-size disclosure,
  group merging, persistent edits and decoded queued exports.

In progress: tests/browser_video_tools.py → /tmp/mediascripts-5-browser-video.log.
Real queue cancellation/retry/restart and path-free preset checks passed.
Remaining: Workbench milestone commit/push and issue update, then ONE full
regression pass + shell checks + installed browser tests,
final audit, byte-verified install and completion issue update. No full suite
has been run for Phase 5 yet. Do not claim actual Resolve import, AMD acceleration,
full-movie performance or broad anime accuracy tested. TransNetV2 is evaluated
but not enabled; FFmpeg/PySceneDetect and manual cuts are real supported paths.

Latest targeted follow-ups passed: middle-copy frame count and AAC click sync,
VFR accurate export, source-change refusal and same-frame coappearance. Source
Pyflakes (F rules), Python compilation and diff checks passed. Documentation and
installer now include Workbench and the final-audit draft. No full Phase 5
regression run yet; run that next after the milestone is pushed.
