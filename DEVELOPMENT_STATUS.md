# Development status — Phase 8C complete

Branch `pre`. Only Phase 8C (colour-based image background removal) implemented.
No Phase 8D work, external plugins, brush/video editing or broader preset redesign.

Milestones:
- `21edf01` — ImageMagick colour-mask backend, full-resolution point sampling,
  alpha-preserving feathering, source/preview/queue/module tests.
- `4177b40` — colour controls, picker, zoom/comparison, registry diagnostics,
  installed browser workflow and documentation.
- Final verification checkpoint — installed results and completion record.

The existing Remove background page offers Colour-based removal (default UI) and
its unchanged optional U²-Net AI selection. Colour mode uses only ImageMagick:
click Original or enter #RRGGBB; adjust RGB fuzz tolerance and Gaussian feathering;
choose point-connected or global removal. A checkerboard Original/Result preview
supports Fit/2×/4×/8× zoom/panning and reset. Preview is capped at 900 pixels, while
sampling reads oriented full-resolution pixels and PNG export keeps source
oriented dimensions. Existing alpha multiplies the feathered mask, never restoring
previously transparent pixels. Export uses the existing queue, Background folder,
collision handling and module controls; originals are retained. No-method legacy
API jobs/presets retain AI behaviour. The registry marks U²-Net optional because
colour mode needs no model or optional AI Python runtime.

Verification:
- 10 focused backend/registry tests passed: tolerance, manual colours, connected
  versus global selection, feather/alpha, exact source sampling, validation,
  configured-folder queued PNGs/collisions/source checksum, module admission and
  registry contracts. Actual colour rendering also passed under Python -S with no
  optional packages and an unavailable AI interpreter/model directory.
- Legacy AI dispatcher tested with explicitly mocked runner/model selection;
  missing-model errors verified. No neural inference claimed or rerun.
- ONE installed browser workflow passed at 1280px/375px: click/manual colour,
  connected/global masks, feathering, existing transparency, checkerboard, zoom/
  scrolling, reset, configured-folder exports, source preservation, module switch,
  AI selection/missing-model error and existing Image Converter comparison.
- Python compilation, JavaScript/installer syntax and whitespace checks passed.
  Full regression was not repeated for this focused milestone.
- Installed at `~/Custom/Scripts/media-tools`: all 7 changed managed files match
  source byte for byte, including this status. Existing installer backup/copy rules
  cover these files; configuration, CLI/KDE/Dolphin entry points remain intact.

Limits: plain backgrounds work best; same-coloured subject details, hair, colour
spill or complex backgrounds may need AI/a dedicated editor. Colour tolerance is
ImageMagick RGB fuzz, not semantic segmentation. Feathering is in source pixels;
zoom magnifies a 900-pixel preview rather than fetching full-resolution tiles.
Multi-frame files use the first frame. New settings require Preview to refresh
comparison, and API jobs without a mode intentionally still request AI.
No models downloaded, actual media collection accessed, optional Python packages
installed or desktop controls changed. Restart existing dashboards after jobs
finish to load this update. Installation/removal, plugins, brush/video removal
and broader custom presets remain later work. Stop after 8C; no merge into main.

# Development status — Phase 8B complete

Branch `pre`. Phase 8B adds persistent web enable/disable switches; Phase 8C is
not started. No merge into main.

Milestones:
- `c1f959f` — atomic shared web preferences and HTTP-scoped submission/route guards.
- `29b4c8b` — Modules Settings UI, navigation/handoff filtering and documentation.
- Final verification checkpoint — installed smoke results and completion record.

Settings → Modules lists every registered web tool, including legacy entries;
core Settings/queue switches are locked on. Missing/new preferences default on.
Aliases retain their own preference and require their main workspace. Disabled
links explain the state and link to Modules settings. Disabled tools disappear
from cards/selectors/handoffs. Missing dependencies are separately labelled.
Preferences are stored in `media-tools/web-modules.json` under XDG_CONFIG_HOME,
with atomic replacement and a cross-process merge lock; existing tool config,
projects, presets and history are retained. Disabling does not stop existing jobs
or owned workers. New HTTP submissions and retries/restarts are guarded, including
cross-route and legacy API paths; worker execution and queued work remain ungated.
Core history/status/cancel and existing download pause/resume stay available.

Verification:
- Focused run: 13 tests, 12 passed and one existing opt-in VA-API skip; subsequent
  targeted backend checks passed after adding downloader retry/restart coverage.
- Disposable workspace tests prove running/queued jobs finish after disable,
  persistence/re-enable across restart, retained preset/project data, cross-route
  and alias enforcement, concurrent switch merging, and protected core services.
- ONE installed dashboard browser smoke passed at 1280px/375px: default navigation,
  audio/image exports and batch/presets; module persistence, filtered navigation/
  handoffs, core controls, disabled URLs/API, explanations, separate prerequisite
  status and re-enable with existing preferences. No JavaScript page errors.
- Python compilation, changed JavaScript syntax, installer syntax and whitespace
  checks passed. Full regression was not repeated for this focused milestone.
- Installed at `~/Custom/Scripts/media-tools`; all 13 changed managed files match
  source byte for byte, including this status file. Existing installer backup/copy
  rules cover these paths; no installer format changes were required.

Limits: controls apply to the unified dashboard, not independent legacy converter
servers, CLI/native desktop tools, or processing helpers inside accepted workflows.
They are availability preferences, not a security sandbox. Other open dashboard
tabs refresh within five seconds/on focus; server submission guards check current
preferences immediately. Restart existing dashboard processes to load this code
update after their work finishes. Malformed preference files require repair and
keep core Settings/history accessible; preferences are not silently reset.

No models downloaded, actual media collection accessed, system Python modified
or desktop controls changed during tests. Installation/removal, external plugins,
non-AI background removal and broader custom presets remain later milestones.
Stop after Phase 8B. Do not begin 8C.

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

## Dashboard and workspace design refresh

Applied the supplied dashboard reference to current `pre`, retaining registry
navigation, persistent module switches, colour-based background removal and the
consolidated tools. Added desktop category navigation, breadcrumbs, searchable
cards, queue status edges and compact mobile navigation. Shared theme tokens and
workspace controls live in `lib/ui-theme.css`, included by all eight tool pages
and served by the dashboard and independent converter/crop servers. No processing
algorithms or saved settings formats changed.

Browser tests now navigate through the sidebar on desktop and selector on mobile.
The colour-removal fixture uses an explicit transparent overlay because this
host's ImageMagick made the previous region operation clear the entire image.

Verification for this design change

- 20 focused Python checks passed across dashboard, tool registry, module guards
  and Resolve web compatibility. Python, inline JavaScript, installer syntax and
  whitespace checks passed.
- Ten real-server browser workflows passed using disposable inputs. They cover
  the new design, dashboard/queue/modules, consolidated tools, colour removal,
  Video Workbench, Scenepack, Audio Studio, Music Manager artwork/lyrics,
  Downloader and the AI interface. AI browser checks exercised captions/export
  with fixtures, without new neural inference or model downloads.
- The design check covers 320, 390, 800, 859, 860, 1100 and 1440 pixel widths,
  all eight embedded workspaces and current tool visibility. No initial-page
  horizontal overflow was found. Loaded complex projects retain existing tests
  and specialised editing layouts.
- A disposable installation at `/tmp/media-design-install` passed the design,
  dashboard and colour-removal browser workflows. All 15 changed installed
  runtime/documentation files match source. Standalone FrameConvert, Framecut
  and Resolve launchers served the same CSS with the correct content type.
- Native KDE/Wayland/Discord acceptance remains manual. The actual installation
  at `/home/isaac/Custom/Scripts/media-tools` is unavailable in this workspace
  and has not been updated here. The full processing regression and new model
  inference were outside this presentation-only verification.

## Framecut current-frame crop analysis

Added **Analyse current frame** below the Framecut preview in both the standalone
app and unified dashboard. The action uses the displayed preview's timestamp,
analyses one original-resolution frame and returns its matching preview image.
It fills editable crop margins, resets the aspect selector to Auto and marks the
suggestion **FRAME ONLY**. It does not export or replace margins on failure.
The existing clip-wide Analyse action remains available. Single-frame analysis
uses the shared CLI black threshold `LIMIT`, with the same default of 24.

Three focused backend tests passed for changing borders, invalid/black/unavailable
frames, shared configuration and source preservation. The real-server browser
workflow passed in standalone and dashboard modes at desktop/narrow widths,
including displayed-frame selection, manual edits and error preservation.
Eight existing dashboard regression tests also passed. The focused browser check
passed again from a disposable installation, and all five changed installed
runtime/documentation files match source. JavaScript/Python syntax and whitespace
checks passed. The user's desktop prefix is unavailable here and was not updated.

## Export publication on filesystems without hard links

Fixed the shared queue's final publication failure when a destination mount
rejects hard links with EPERM or reports that linking is unsupported. Finished
files now fall back to the same Linux atomic no-overwrite rename operation used
for complete output folders. Existing names, directories, symlinks and competing
writers retain their contents, with a numbered output chosen when necessary.
Actual access-denied errors are still reported. The workspace remains on the
export filesystem, avoiding a second copy of large video outputs.

Verification passed with disposable files and synthetic video. Five publication
tests cover unsupported-link errors, existing names, racing/concurrent writers
and failed renames. Queue tests include a real encode/full decode with simulated
EPERM at publication, unchanged input and workspace cleanup. Existing folder
publication and queue restart/retry tests passed. Total 13 passed and one opt-in
GPU test skipped. Python syntax and whitespace checks passed. This workspace
cannot inspect the user's `/mnt/dual` mount, so actual filesystem/mount acceptance
remains to be checked after updating. Previously failed jobs need explicit retry;
this change does not recover workspaces already cleaned up by the older queue.

## Retain completed single-file encodes after publication failures

The queue now checkpoints finished single-file outputs with their size, SHA-256,
worker result and input metadata before publication. A save failure retains the
completed encode across restarts, clearing history and cancelling a save-only
retry. Queue provides a destination field, Browse, **Save encoded file** and
explicit **Discard encoded file**. Retry saves retained bytes without invoking a
worker. Framecut/converter resubmission with unchanged source metadata and export
options also reuses the retained failed encode when the output folder changes.
Framecut preview position is excluded from that export-settings comparison.

A different destination filesystem uses a private staged copy, byte-count/hash
verification and no-overwrite publication. Original retained bytes remain until
success or explicit discard. Modified retained outputs are refused. Changed
sources/options start new work. Existing directory-bundle publication is unchanged.
AI metadata-hook errors after publication now leave the output completed and
report a metadata warning, avoiding a misleading failed-encode recovery action.
This does not claim full power-loss durability or recover old deleted workspaces.

Verification for this follow-up passed with disposable media. There were 34
focused Python passes and one opt-in GPU skip, covering nine new recovery cases
plus queue/publication, dashboard/module guards, restart, scene queue and bundle
publication regressions. The browser tested a real encode with a permission-denied
publication, retained history after clear/reload, typed destination change,
identical output checksum, successful full decode and desktop/narrow layouts.
Existing dashboard browser smoke passed. The new browser workflow also passed
from a temporary installation. All five changed installed runtime/documentation
files match source. Syntax and whitespace checks passed. Native KDE folder-picker
acceptance and the user's actual NAS/mount behaviour remain manual. The user's
desktop installation was unavailable and was not modified here.
