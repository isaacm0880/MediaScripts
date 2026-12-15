# Local AI Toolkit

Open **Local AI Toolkit** from MediaScripts Web, the KDE application launcher, or
`bin/media-tools-ai`. The local server remains loopback-only. No model weights or
Python environments are shipped in the repository or installer, and inference
never downloads a missing model. Existing media/configuration are preserved.

## Models and runtimes

The Models view shows intended use, download bytes, stored bytes, hardware notes,
licence/provenance links and installation state. Install explicitly after reading
those details. Downloads use pinned URLs and size/hash checks, retain resumable
`.part` files, and appear in the existing queue with cancellation/retry. Installed
models are checked before inference. Verify runs the integrity check on demand;
Uninstall removes only owned model files. External/adopted models are unregistered
without deleting them. A pinned catalogue update arrives with a repository update;
there is no unreviewed automatic “latest weights” replacement.

Choose model storage in Settings. Changing it never moves/deletes old files.
Unavailable configured storage raises an error instead of recreating a disconnected
mount. Known Whisper/character cache locations can be inspected and hash-verified
for reuse; media folders are not scanned. Existing U²-Net is shown separately and
can have its local fingerprint recorded without changing its original installation.
Character models remain shared with Scenepack and existing projects/settings.

Runtime setup is a separate explicit action. Buttons install isolated CPU Python
environments or compile native programs from pinned source; no weights are fetched.
System Python packages are never changed. If the dashboard Python lacks Pillow, image inspection/processing can use an isolated Pillow-capable worker. CLI equivalents:

```bash
bin/media-tools-setup-ai captions     # pinned whisper.cpp CPU build
bin/media-tools-setup-ai asr          # isolated Sherpa/faster-whisper CPU adapters
bin/media-tools-setup-ai stems        # CPU PyTorch/Demucs; also official ESRGAN
bin/media-tools-setup-ai onnx         # reuse optional scene/background ONNX runtime
bin/media-tools-setup-ai upscale      # RealSR NCNN build
bin/media-tools-setup-ai interpolate  # RIFE NCNN build
```

Native builds need git, CMake and a C++ compiler; NCNN also needs the Vulkan loader.
Missing headers are downloaded into an isolated pinned SDK directory, never into
system directories. Source/build caches allow interrupted compilation to resume.
CPU PyTorch packages are a substantial separate dependency download. Override native
executable paths if you already have compatible builds. Existing background/scene
Python runtimes are reused where compatible.

Resource preferences include CPU threads, tile size, worker address-space limit,
video segment length and explicit Vulkan device choice. One global inference lock
serialises AI across the editing queue and Downloader workflows. Native NCNN can
use CPU (`-g -1`) or Vulkan; ONNX, the supplied Whisper builds and Demucs adapters
use CPU. GPU Whisper needs a compatible user-provided build. Diagnostics list the
selected runtime and ONNX providers; a listed provider/device is **not** proof of
successful inference. No CUDA/ROCm support is assumed for the RX 6800.

## Captions

Choose a local audio/video file, transcription model, automatic/manual language,
optional English translation and optional start/end seconds. Native whisper.cpp
supports tiny/base/small GGML files. Sherpa tiny INT8 and CTranslate2 large-v3 can
reuse matching existing caches. Loading is strictly local/offline; tokenizers must
also be present. The older Sherpa snapshot supplies **segment-only** timestamps,
which the editor labels explicitly. CTranslate2 supplies word-alignment estimates;
Whisper timings and recognised text always need review.

Open the finished transcript project, generate an audio/waveform preview, then
click a word's play button to seek. Playback highlights the active word and scrolls
the editor. Edit text/start/end, apply a global offset, or undo/redo. Draft words and
history persist on Save; invalid/out-of-order times are refused. Maximum line length,
minimum/maximum caption duration and export defaults are saved with the project.
Punctuation comes from the recogniser; line breaking is deterministic. Optional
profanity filtering uses your supplied word list at export and preserves raw text.

Export Unicode SRT, VTT, TXT, JSON, ASS or LRC. SRT is suitable for Resolve subtitle
import, which still needs desktop acceptance. Subtitle embedding copies media into
MKV where its codecs are compatible. Burn-in re-encodes the primary video and copies
audio; subtitles use a fixed safe local filter path. Source files are never edited.

## Audio

Demucs separates vocals, drums, bass and other. Instrumental is the sum of non-vocal
stems, not a dedicated dialogue model. Music vocals may contain reverb/backing
instruments and may not isolate film dialogue reliably. Audio is processed in bounded
chunks with overlap context, rather than loading an entire movie soundtrack.

Results provide individual playback, solo/mute/volume and reviewed combined mixes.
Instrumental defaults muted when its component stems are present to avoid double
counting. Compare processed audio with the original; a compatible AAC original
preview can be prepared explicitly for formats the browser cannot play. Mixing
creates a new file; optional soundtrack replacement copies the original video and
compatible subtitles. Audio Studio receives finished files through Send to, and its
Local AI button sends an explicitly selected source back to this workspace.

RNNoise's optional speech model powers adjustable neural noise reduction. Compare
against the original before accepting: suppression may remove non-speech sounds.
DeepFilterNet was evaluated as an alternative; its additional runtime/model path is
not integrated. No fake “DeepFilterNet” control is presented.

## Images and foregrounds

RealSR NCNN offers photographic/JPEG models. Real-ESRGAN anime models include an
official PyTorch 6B checkpoint and a separately labelled community NCNN conversion.
Inference is tiled; native 4x output can be resized to 2x or custom dimensions. Model
choice controls supported denoising/restoration behaviour; no unsupported strength
slider is invented. Explicit batch paths are processed individually.

Outputs are new 8-bit PNGs. Alpha is resized separately and preserved, EXIF rotation
is applied, and embedded ICC profiles are converted to sRGB before inference. High
bit-depth images are refused rather than silently reduced. Before/after images link
to full-resolution browser views for zoom/detail review. Generated details may differ
from the original; upscaling is not evidence of recovered factual detail.

Existing U²-Net remains available. Optional BiRefNet is a separate large ONNX model.
GFPGAN restoration is an explicit **manually selected aligned face crop**, not an
automatic full-photo detector/aligner. Enter `x,y,width,height`, choose blend strength,
and acknowledge that identity/details may change. Its model card includes upstream
third-party licence conditions; review them. BiRefNet/GFPGAN inference was not tested
within the disposable weight allowance and is not presented as verified.

## Video and interpolation

Queue a short preview before full processing. The same model path is used for both.
Estimates use matching local measurements when available; otherwise time is unknown.
Temporary-storage figures are conservative active-frame estimates, not final output
size guarantees. User-selected encoders include CPU H.264, HEVC and FFV1 with quality
control where applicable.

Only a short configurable segment is extracted to PNGs at once. Completed compressed
segments and checksums remain in private checkpoints after interruption. Retry reuses
verified segments; changed inputs/settings/pipeline versions are refused. Inspect
retained checkpoint storage and explicitly discard it when no longer needed. Finished
publication uses the existing no-overwrite queue. No whole long movie is extracted
to an uncompressed frame directory.

Upscaling preserves decoded frame timestamps, including supported VFR, and carries
supported SDR colour tags while remuxing original audio/subtitles. HDR, unsupported
wide gamut and rotated video require explicit reviewed normalisation first.
Interpolation requires CFR and refuses VFR; use Video Workbench CFR conversion first.
RIFE supports 2x/4x or custom target rates. A conservative adjacent-frame image-change
check and optional accepted Scenepack boundaries avoid interpolation across recognised
cuts; heuristics can miss subtle cuts or reject fast motion, so review previews.

Playback speed is optional. Changing it uses the existing Workbench speed/pitch path:
primary video/audio are re-encoded and extra audio/subtitles are omitted, with an
explicit warning. Pitch can be preserved or changed with speed. Slow-motion sampling
is adjusted so requested output cadence remains meaningful. Unsupported layouts fail
with retained checkpoints, not a simulated successful export.

## Workflows, recovery and verification

Presets retain options/model/workflow choices without input paths. Built-in examples:

- Upscale → RIFE interpolation, or upscale → Resolve PCM.
- Demucs vocals → Whisper → reviewed SRT export.

Advanced API recipes can chain up to eight supported local steps. External input
path overrides and model/runtime installation steps are refused. Completed stages
have source/settings receipts and output checksums; retries reuse them. All stage
exports are retained in the final bundle. Downloader recipes can invoke the same AI
worker; manual handoffs cover Scenepack, Workbench, Studio and Resolve.

State lives under `$XDG_STATE_HOME/media-tools/ai`; runtime binaries/environments
under `$XDG_DATA_HOME/media-tools`. Audio/waveform preview assets expire after seven
days and can be regenerated. History/output media are not silently deleted. Failed
checkpoints/build caches are retained until explicitly cleared.

Offline regression tests use synthetic media and tiny fixture model bytes. Mocked
neural stages test FFmpeg timing/recovery plumbing and are explicitly **not** inference
evidence. Opt-in real CPU tests require already prepared/verified models and permitted
speech; they never download models:

```bash
MEDIA_TEST_AI_INFERENCE=1 \
MEDIA_TEST_AI_STATE=/path/to/isolated/media-tools/ai \
MEDIA_TEST_AI_RUNTIME_HOME=/path/to/isolated/xdg-data-root \
MEDIA_TEST_AI_SPEECH=/path/to/permitted-speech.wav \
python -m unittest discover -s tests -p test_ai_inference.py -v
```

See [the Phase 7 audit](phase-7-final-audit.md) for the exact real/mock/untested matrix,
weight allowance, licence sources and remaining desktop/hardware acceptance.
