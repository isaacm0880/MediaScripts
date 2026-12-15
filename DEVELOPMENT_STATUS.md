# Development status — Phase 7 Local AI Toolkit in progress

Branch pre; starting commit e7b397e. Phase 6 complete. Read current issue #4;
Phase 7 is the final active phase. Docker/multi-user hosting remain deferred.
Never process real media automatically, download weights implicitly, modify system
Python packages, stress the GPU or merge main. All tests use disposable fixtures.

Milestone 1: central pinned model catalogue/manager, explicit queued resumable
install/verify/uninstall/adopt, resource/settings diagnostics, known-location reuse,
shared Scenepack model resolution and original responsive Models/Settings workspace.
Two offline lifecycle tests passed (tiny fixture bytes, NOT real inference):
licence/size confirmation, integrity refusal, low-space refusal, reuse preserving
external files, removal and persistent settings. Model/runtime research covered
Whisper/whisper.cpp, Demucs, DeepFilterNet/RNNoise, Real-ESRGAN/RealSR NCNN,
RIFE, BiRefNet and existing character/background components. No new real weights
have been downloaded. Optional disposable test-weight approval is pending.

Next: implement persistent caption/transcript projects and subtitle exports, audio
stems/enhancement, tiled image/video inference and bounded cut-aware interpolation;
explicit isolated runtime setup, UI playback/editing/tool chains, focused tests.
Need audit/licence refinements, real inference only with permitted installed models,
README/installer/docs, installed browsers, ONE full regression at phase completion.
Do not claim unfinished operations or unverified AMD acceleration as working.
