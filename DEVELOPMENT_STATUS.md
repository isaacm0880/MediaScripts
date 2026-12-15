# Development status — Phase 8B in progress

Backend milestone: persistent web-only switches default on for existing/new IDs;
core Settings/queue protected, aliases respect parent state, disabled routes and
web submissions/retries enforced. Existing queued/running jobs execute without
availability checks. Three focused backend tests pass, including actual queued
fixture completion across disable and restart, preserved preset/project data,
cross-route submission enforcement and concurrent preference writes.
Modules UI, navigation/handoff filtering and alias/core explanations are implemented.
Focused registration/queue/legacy checks: 13 run, 12 passed, one opt-in VA-API skip.
Next: installed browser smoke,
documentation, issue #4, installation comparison and push. No Phase 8C work.

# Development status — Phase 8A complete

Branch `pre`. Remaining future improvements are Phase 8, delivered separately.
Only Phase 8A (modular-tool foundation) is complete; Phase 8B is not started.

Milestones:
- `a80e2d1` — validated shipped catalogue, stable IDs and shared cheap diagnostics.
- `09bfc90` — registry-generated navigation/routes/folder keys; adapters around
  existing backends; simple first-party workspace API/queue contract and guide.
- Final verification checkpoint — installed browser assertions and completion record.

`lib/dashboard/modules.json` retains existing names, categories, URLs, aliases,
queue IDs and export-folder keys/order. Invalid definitions, duplicate IDs,
invalid aliases and missing shipped workspace resources fail clearly at startup.
`GET /registry.json` exposes prerequisites using existing read-only diagnostics;
card tooltips report them. Missing prerequisites do not hide tools or download
anything. This is not runtime inference or hardware verification.

Verification:
- 6 focused tests passed: registration/validation/missing dependencies, disposable
  extension contract, legacy routes and existing export-folder workflows.
- The extension test added only its definition/page/backend to a temporary copy,
  then verified HTTP API, queue publication, settings, presets/history and restart
  persistence. Queue fixture processing copied disposable text, not real media.
- Final resource-validation checks passed after tightening validation.
- ONE installed dashboard browser smoke passed at 1280px and 375px: exact generated
  cards/selector names and order, dependency tooltips, old hash entries, audio
  preview/export/batch/preset/handoff, image export and dependency report.
- Python compilation, installer syntax and whitespace checks passed.
- Installed at `~/Custom/Scripts/media-tools`: all 10 changed managed files match
  source byte for byte, including this status file. Installer preserves config
  and launchers and now backs up the registry and guide.

No models downloaded, real media collection accessed, desktop controls changed,
system Python packages modified or full regression repeated. Processing algorithms
were not rewritten; existing specialized adapters remain. Developer format and
registration contract: `docs/tool-modules.md`.

Limitations: trusted shipped catalogue only; restart required after source changes.
No external plugins, hot loading, user enable/disable/install/remove controls,
non-AI background removal, broader preset redesign or dashboard redesign.
Suggested Phase 8B: persistent user enable/disable controls while preserving module
IDs, queued work, history, presets, settings and legacy entry points. Installation
and external-plugin management need separately scoped later milestones.
Stop after Phase 8A; no merge into main.

# Development status — four tool consolidations complete

Branch `pre`; work limited to the four requested consolidations. Milestones:
- `3d1be39` — original PNG backend integrated with Image Converter.
- `e1c8bce` — full Resolve preset in FrameConvert (also standalone).
- `7501ceb` — combined cover previews and desktop state switches.
- Final compatibility/documentation checkpoint includes legacy PNG folder/default behaviour and browser verification.

Existing CLI commands, KDE launchers, Dolphin actions, APIs, saved job presets
and shared configuration remain. Old web entries open the consolidated pages.
Native PNG and square-cover exports retain their old folder overrides.

Verification: 13 focused backend tests passed; subsequent targeted checks passed
for the final PNG folder compatibility and external Presence ownership cases.
Installed focused browser checks and final dashboard smoke passed at desktop
and narrow widths using disposable generated media. Synthetic video exports
were decoded; PNG/cover dimensions checked. KDE actions/state/failures used an
offline D-Bus fixture and process tests used mocks; no real desktop toggles or
Discord activity were started. Full regression was not repeated for this scope.
Installation: `~/Custom/Scripts/media-tools`; changed managed files verified
byte for byte against source. Installer preserves configuration and existing
launchers; no installer format change was needed.

Manual acceptance remains: actual KDE appmenu/Wayland interaction, Discord
connectivity, GIMP 3 layered XCF composite and Resolve import. An external
desktop-owned Presence worker is shown as running but must be stopped in the
desktop app before the dashboard takes control. Cover cropping remains centred.
No real collection accessed. Modular architecture, non-AI background removal,
broad preset redesign, Docker and multi-user hosting remain deferred. Stop here.

# Development status — Phase 7 implemented; final acceptance

Branch pre. Phase 7 is the final active roadmap phase. Docker/multi-user hosting
remain deferred. No merge main, real-media collection processing, system Python
changes or GPU stress tests. All new weights/runtimes used for tests are isolated.

Pushed milestones:
- 0743cad — central optional model catalogue, verified asset lifecycle and reuse.
- 3ce4d4e — editable captions, subtitle formats and resource-conscious AI adapters.
- 84ac137 — verified CPU inference and recoverable multi-step workflows.
- Final acceptance commit contains the UI/dependency refinements, docs and checks.

ONE full regression: 134 tests run, 131 passed, 3 existing optional skips (VA-API
and two character-model cases). Included five REAL CPU inference tests. 27 shell
checks passed. All 12 installed browser scripts passed: offline and real AI plus
the ten prior workspace scripts, with desktop/narrow layouts. New recovery/model
fingerprints and optional Pillow worker fallback passed focused checks after the
full run; no unnecessary full-suite repetition. Installed real AI browser passed;
an installed lean-host (Pillow absent) also completed real ESRGAN via isolation.

Real inference: cached Whisper auto-language/word timestamps; Demucs and RNNoise;
official Real-ESRGAN alpha/RIFE; full upscale → interpolate → Resolve PCM and
vocals → Whisper → SRT. Existing U2Net also passed separately. Mocked neural tests
are limited to pipeline timing/recovery plumbing; actual FFmpeg verifies frame
counts, AAC copy, VFR timestamps, subtitle writes and recovered stages.

User test-weight cap: 200,000,000 bytes. Downloaded 199,913,633 bytes, conservatively
including an official executable ZIP. Ledger /tmp/phase7-test-weight-ledger.json.
NO MORE WEIGHT DOWNLOADS without permission. Official assets under
/tmp/phase7-inference; runtimes /tmp/phase7-runtimes; permitted speech
/tmp/phase7-jfk.wav. Existing Whisper cache hashes verified/reused read-only.
No weights/environments/test media committed or installed into the normal model root.

README/installer/docs updated; guide docs/local-ai.md and complete requirements/
licence/real-vs-mock/manual matrix docs/phase-7-final-audit.md. Compilation/Pyflakes/
JavaScript/shell/whitespace checks pass. Installed at ~/Custom/Scripts/media-tools.
Final byte comparison: 100 managed bin/lib/docs/README/status files plus the AI KDE
launcher match this checkout (generated bytecode excluded).

Remaining manual acceptance: actual BiRefNet/GFPGAN/DF2K/community model inference;
AMD Vulkan/ROCm inference, large 4K/NAS/power loss; subjective speech/colour/face
quality and multilingual/Resolve/KDE/Wayland behaviour. ROCm package/tool presence
was checked read-only; no GPU inference or reset-avoidance guarantee is claimed.
Pinned Sherpa tiny snapshot is segment-only; CTranslate2 supplies verified words.
HDR/wide gamut/rotated video and high-bit-depth photos need explicit normalisation;
interpolation requires CFR. Manual aligned face restoration is not auto detection.
Stop after Phase 7; no Docker or further roadmap phase started.
