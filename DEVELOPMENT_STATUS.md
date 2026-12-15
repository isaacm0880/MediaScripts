# Development status — Phase 8A verification

Remaining future improvements are now Phase 8, delivered as separate milestones.
Only Phase 8A is active: central registration foundation, not a backend rewrite.

- `a80e2d1`: validated shipped catalogue, stable IDs and shared cheap diagnostics.
- Integration: registry-generated navigation, workspace page/API/queue adapter,
  existing route/upload families, legacy aliases and persistent folder keys.
- Developer guide: `docs/tool-modules.md`; installer backs up/copies new files.
- Focused checks passed: validation/duplicate IDs/missing dependencies; a disposable
  added workspace exercised page/API/settings/queue/preset/restart persistence;
  existing legacy routes and export folder workflows passed (6 tests).

Next: final resource-validation check, installed dashboard browser smoke, byte
comparison of changed installed files, issue #4 completion update and push.
No model downloads, real media access or desktop state changes. Phase 8B is not
started. Enable/disable/install/remove controls, external plugins, non-AI background
removal, broader presets and visual redesign remain out of scope.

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
