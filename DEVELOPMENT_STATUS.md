# Phase 5 development status

Branch: pre. Starting commit: c0ddbdb. Phase 6/7 and main are out of scope.
All tests must use synthetic/disposable media and isolated XDG state.

Current work: Scenepack Studio first. Issue #4 Phase 5 and scene/character
requirements read; existing queue, Framecut, FrameConvert/Resolve and Audio
Studio integration inspected. Working tree initially clean.

Planned milestones:
1. Persistent frame-indexed scene projects, browser timeline/player, local
   cut/fade suggestions and reviewed scene exports with manifests.
2. Optional local live-action/anime character analysis and review/grouping.
3. Remaining video/Resolve utilities, consolidation, tests and final audit.

Do not mark optional model inference tested without actual model/fixture runs.
Keep model downloads opt-in. No mandatory heavy dependencies. Commit/push and
update issue #4 after each working milestone; update this file with exact tests
and outstanding work before context/usage recovery is needed. Run full
regression only at phase completion; targeted checks during development.

Research sources: PySceneDetect API, FFmpeg scdet/blackdetect; upstream
soCzech/TransNetV2; OpenCV Zoo YuNet/SFace; deepghs/imgutils anime face/CCIP.
FFmpeg, scdet, blackdetect, vidstab and rubberband are installed. cv2,
scenedetect, onnxruntime and torch are not in the default Python environment.

Scene-project milestone implemented (not Phase 5 completion):
- Added video_common.py, scenepack.py/html, scene_detect.py, scene_export.py and
  manual scene_characters.py, dashboard/worker/shared-folder routing and atomic
  no-replace folder publication in jobs.py.
- Four targeted synthetic backend tests and browser_scenepack.py passed.
- Browser test covered persistent project/undo, exact frame controls, zoom,
  explicit clip selection, queued exports decoded successfully and 375px layout.
- Tests used isolated temp state/footage. No real media accessed.
- Next: optional local live-action/anime model inference, downloaded model
  size/checksum catalog, reference images, grouping review/corrections; then
  remaining video utilities. Full regression still deferred to completion.

Character milestone working tree:
- Added opt-in pinned model catalog/download verification, explicit optional
  runtime installer, CPU YuNet/SFace and anime-face/CCIP inference, per-frame
  caches, reference images, sampled association, uncertainty and merge/split/
  reassignment/confirmation UI. Manual/unidentified overrides persist.
- Real models downloaded ONLY to /tmp/mediascripts-phase5-models; runtime ONLY
  /tmp/mediascripts-phase5-runtime. Permitted fixture images ONLY under /tmp.
- Actual model tests: 3 passed (offline corrections + real embedding/detection
  fixtures + generated-video/reference/manual-override integration).
- Optional PySceneDetect 0.7.4 adapter ran on synthetic footage: 2 suggestions.
- docs/scene-models.md records exact versions, fixture licences and limits.
- Targeted scene/cleanup and updated browser checks running; inspect
  /tmp/mediascripts-5-scenes-character-milestone.log and
  /tmp/mediascripts-5-browser-characters.log before committing this milestone.
- Remaining Phase 5 utilities and final regression/install/audit are outstanding.

Character milestone final checks: five scene/cleanup tests passed; updated
Scenepack browser passed, including model-size disclosure and group merge.
No full regression run yet. Remaining video utilities are next.
