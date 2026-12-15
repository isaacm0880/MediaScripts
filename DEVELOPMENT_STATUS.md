# Development status — Phase 7 verification in progress

Branch pre. Starting e7b397e; pushed 0743cad (central optional models), 3ce4d4e
(editable captions and media adapters). Preserve all current uncommitted changes.
Docker/multi-user hosting remain deferred; do not merge main or process real media.
No system Python changes, implicit model downloads or GPU stress tests.

Current implementation: shared model catalogue/lifecycle, existing-model adoption,
Whisper.cpp and offline Sherpa/CTranslate2 caption adapters, transcript editor/
waveform/history and SRT/VTT/TXT/JSON/ASS/LRC; Demucs/RNNoise; tiled RealSR/official
Real-ESRGAN, segmented upscaling and cut-aware RIFE; existing U2Net/BiRefNet and
manual aligned GFPGAN adapter; reusable checkpointed multi-step workflows,
Downloader/Studio/tool handoffs, resource limits, estimates/recovery controls.

User explicitly authorised <=200,000,000 bytes of disposable test weights.
Downloaded 199,913,633 bytes, conservatively INCLUDING a runtime ZIP containing no
weights. Ledger: /tmp/phase7-test-weight-ledger.json. NO FURTHER WEIGHT DOWNLOADS
without permission. Official sources: Meta Demucs, nihui RIFE, upstream RNNoise,
xinntao official Real-ESRGAN checkpoint/release. All isolated under /tmp/phase7-inference.
Cached Whisper tiny ONNX and SYSTRAN large-v3 hashes verified/adopted read-only;
no cached weights copied/modified. Runtime envs/binaries: /tmp/phase7-runtimes.
Permitted speech fixture: official whisper.cpp JFK sample /tmp/phase7-jfk.wav.

Real CPU inference: five opt-in tests passed (66.110s): cached Whisper language/
word timing, Demucs/RNNoise, official ESRGAN alpha/RIFE, full upscale → RIFE →
Resolve PCM and vocals → Whisper → SRT workflows. Existing U2Net CPU inference
also passed manually on a synthetic image. No GPU inference run or claim.
Sherpa tiny old snapshot exposes segment timings only, clearly labelled; cached
CTranslate2 large-v3 supplies actual word timestamps. Bypassed incompatible PyAV
19 file decode by passing the already decoded 16 kHz NumPy waveform.

Offline tests: 11 passed before latest VFR test, which now also passes. These cover
model integrity/space/interruption/reuse; Unicode/timing/undo/real subtitle writes;
real FFmpeg frame counts/AAC copying with MOCKED neural stages and reusable-step
recovery. VFR frame timestamps exposed a B-frame/duration issue; disabled B-frames
for VFR and fixed packet durations; CFR outputs retain native cadence. Checkpoint
fingerprints include source/settings/pipeline version. Source AI browser passed
transcript/model/settings/waveform/export/narrow before latest control additions.

Still required: final targeted browser/compatibility tests and remaining UI audit;
README/installer/docs/requirements audit; commit/push milestone; install and verify
all affected browsers; ONE full regression at phase completion (not run yet).
BiRefNet/GFPGAN, DF2K/NCNN photo/community anime weights remain untested; do not
claim these inference tests passed. GPU/ROCm/large-film/NAS/quality acceptance manual.
Licence audit corrected original RealSR to Apache-2.0 (NCNN implementation MIT);
Real-ESRGAN/BasicSR BSD-3-Clause; GFPGAN has additional upstream third-party terms.
