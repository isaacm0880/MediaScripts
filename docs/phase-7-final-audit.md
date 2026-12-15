# Phase 7 — Local AI Toolkit requirements audit

Branch `pre`; no merge to main. Docker/multi-user hosting remain deferred. All
processing tests use synthetic or permitted disposable media. Existing media,
configuration and model caches were preserved; system Python was not modified.

## Requirement mapping

| Original area | Delivered implementation and practical boundary |
| --- | --- |
| Central model manager | Pinned catalogue, intended use/licence/source/size/hardware, installed storage, explicit queued install/progress/cancel/retry, integrity checks, uninstall/reinstall, configurable storage, existing-model adoption and runtime diagnostics. Catalogue updates come through reviewed app updates, not arbitrary remote “latest weights”. |
| Optional models / isolated environments | No inference-time downloads. Native runtime compilation and CPU Python environments are separate explicit actions; existing background/scene runtimes and matching Whisper caches are reused. Owned and adopted assets have different removal policies. |
| CPU/GPU/resources | CPU default, threads/tiles/address-space/segment controls, global inference lock across queue lanes. Explicit NCNN Vulkan option and executable overrides; ONNX/Demucs adapters use CPU. No CUDA/ROCm assumption or GPU inference claim; see the hardware evaluation below. |
| Local transcription | Evaluated Whisper/whisper.cpp/Sherpa/faster-whisper. Native GGML tiny/base/small, Sherpa tiny INT8 and compatible cached CTranslate2 large-v3. Auto/manual language, translation option and selected time ranges. Older Sherpa snapshot is segment-only; CTranslate2 supplies real word estimates. |
| Transcript editing | Persistent words/drafts/history, text/timing edits, waveform/audio playback, click-to-seek, active highlight/scroll, global offsets, undo/redo, line/duration controls, recogniser punctuation, user-word-list profanity filtering and invalid/out-of-order timing refusal. |
| Caption exports | Unicode SRT/VTT/TXT/JSON/ASS/LRC, optional subtitle embedding or video burn-in. SRT is suitable for Resolve import but actual Resolve acceptance remains manual. Embedding copies compatible streams; burn-in explicitly re-encodes primary video. |
| Stems | Explicit local Demucs model, bounded overlap-context chunks, vocals/drums/bass/other and derived instrumental, individual playback/solo/mute/volume, reviewed mixes, Audio Studio handoff and optional copy-video soundtrack replacement. Vocals are not claimed to be dedicated dialogue separation. Other stem counts require a separately integrated model. |
| Audio enhancement | Real RNNoise speech model, adjustable strength, original/processed playback and optional compatible A/B preview, dialogue-oriented usage. DeepFilterNet evaluated, not integrated or mislabelled. |
| Image upscaling | Photo/JPEG RealSR NCNN and anime Real-ESRGAN model choices; native 4x with 2x/custom resampling, tiled inference, explicit image batches, preserved alpha, sRGB ICC conversion, before/after full-resolution browser zoom. Unsupported high-bit-depth input is refused. Denoising options exist only through supported model choice. |
| Face restoration | Optional manual aligned GFPGAN crop with explicit generated-detail acknowledgement/blend. No automatic face detection/alignment promise. Third-party model terms are visible; actual GFPGAN inference remains untested. |
| Video upscaling | Short inference preview plus browser-compatible proxy, custom dimensions, H.264/HEVC/FFV1, measured estimates where available, small active frame segments, hashed completed segments and interrupted-job recovery. Supported SDR/VFR timing/audio/subtitle preservation; HDR/wide-gamut/rotated layouts require reviewed normalisation. |
| Interpolation / slow motion | Real RIFE CPU adapter, factors/custom FPS, cut heuristic and accepted Scenepack boundaries, preview and optional speed/pitch handling. CFR required; VFR is refused with a Workbench conversion path. Speed changes re-encode primary A/V and omit extra audio/subtitles with an explicit warning. |
| Existing AI | Existing U²-Net discovery/fingerprint and unchanged original tool, optional BiRefNet ONNX, shared character files/runtime resolution and preserved projects/settings. |
| Integration | Shared queue/history/export folders/presets, Audio Studio/Workbench/Scenepack/Resolve handoffs, Downloader AI steps and a single inference lock. Saved multi-step recipes retain intermediate exports and verified stage receipts for recovery. |
| Protection / performance | Source files unchanged; no-overwrite finished bundles, source/settings/version checks, private model/checkpoint state, memory-conscious activation/frame processing, disk-space refusal and explicit checkpoint discard. Audio/waveform/proxy assets expire; user output/history files are not silently deleted. |

## Real inference evidence

All inference below used CPU. No AMD GPU inference or stress test was performed;
NCNN tests disabled Vulkan driver access and selected `-g -1`.

- Existing cached Whisper tiny ONNX and official SYSTRAN large-v3 model/tokenizer
  files were checked against pinned hashes and reused read-only. Auto English
  detection passed on the permitted official whisper.cpp JFK sample. The older
  tiny ONNX export lacks attention outputs, so it reports segment-only timing;
  CTranslate2 produced actual aligned words/times. New models were not downloaded
  for either cached backend. Native whisper.cpp compiled, but GGML inference was
  not tested without its separate weights.
- Real Demucs produced vocals, drums, bass, other and instrumental at the expected
  sample rate and three-second duration. RNNoise enhancement produced readable
  48 kHz output of the correct duration.
- Official Real-ESRGAN anime 6B CPU inference produced native 4x, resized 2x output
  and preserved transparent alpha on a synthetic image. RIFE generated a real
  intermediate frame, distinct from the input, at the expected dimensions.
- Complete real inference chains passed: upscaling → RIFE → existing Resolve PCM
  builder, with verified dimensions/cadence/audio codec; and Demucs vocals →
  cached Whisper word transcription → SRT with recognised speech/timestamps.
- Existing U²-Net also passed a separate real CPU synthetic-image check, without
  downloading or moving its already-installed model.
- Five opt-in real inference test cases passed before completion regression.
  These are distinct from the offline/mocked pipeline tests below.

The permitted speech fixture is the [official whisper.cpp sample](https://github.com/ggml-org/whisper.cpp/tree/master/samples),
containing JFK inaugural-address speech. No personal recording was read. New test
media/results and runtime environments were isolated under `/tmp`.

## Download allowance and provenance

The user authorised **200,000,000 bytes maximum** of disposable test weights.
The ledger records **199,913,633 bytes**, conservatively including a 3,654,741-byte
official executable ZIP containing no weights. No more weights were downloaded.

| Official test asset | Bytes counted | Integrity/provenance |
| --- | ---: | --- |
| Meta Demucs MDX checkpoint | 167,391,595 | Official Meta CDN; full pinned SHA-256 |
| nihui RIFE v4.6 graph/weights | 10,630,852 | Pinned official repository; Git blob hashes then recorded full SHA-256 |
| Upstream RNNoise speech model | 297,646 | Pinned model-author repository; Git blob hash then full SHA-256 |
| xinntao official runtime ZIP | 3,654,741 | Official release size, ZIP CRC and recorded SHA-256; no weights included |
| Official Real-ESRGAN anime 6B checkpoint | 17,938,799 | Official xinntao release; full pinned SHA-256 |

Cached model reuse and dependency packages are not new weight downloads. No weights,
environments, permitted speech files or test output media were committed. The
runtime ZIP was inspected but its prebuilt executable was not needed; NCNN runtimes
were built from pinned source instead.

Licence review uses primary upstream notices: [Whisper MIT](https://github.com/openai/whisper/blob/main/LICENSE),
[Demucs MIT](https://github.com/facebookresearch/demucs/blob/main/LICENSE),
[Real-ESRGAN BSD-3-Clause](https://github.com/xinntao/Real-ESRGAN/blob/master/LICENSE),
[original RealSR Apache-2.0](https://github.com/jixiaozhong/RealSR/blob/master/LICENSE),
[NCNN RealSR MIT](https://github.com/nihui/realsr-ncnn-vulkan/blob/master/LICENSE),
[RIFE MIT](https://github.com/nihui/rife-ncnn-vulkan/blob/master/LICENSE),
[RNNoise model provenance](https://github.com/GregorR/rnnoise-models), and
[GFPGAN/upstream third-party terms](https://huggingface.co/HowToSD/GFPGAN-ONNX).
The original RealSR label was corrected from an early incorrect BSD assumption to
Apache-2.0. GFPGAN is not represented as unconditionally permissive: its full
upstream third-party terms include additional conditions. BasicSR's notice is
included with the small compatible RRDB architecture implementation.

## Offline and browser evidence

Tiny fixture-byte tests cover missing/invalid assets, integrity, insufficient model
space, interrupted/ranged downloads, adoption/removal and persistent preferences.
Transcript fixtures cover Unicode, parsing/timing/history/offsets/filtering and all
subtitle text formats; embedding/burn-in run actual FFmpeg on disposable footage.

Mocked neural stages explicitly test only pipeline plumbing: real FFmpeg decoded
frame counts, AAC packet-copy hashes, VFR timestamps/duration, interpolation count,
cut gate and verified segment/stage reuse after interruption. They are not evidence
of AI quality. Source/settings changes invalidate checkpoints instead of silently
mixing different renders.

The source browser passed model/settings/inspection, transcript editing/undo/redo,
waveform, real queued subtitle export and desktop/390px layouts. A separate real CPU
browser passed a model-backed short workflow preview, file handoff, cached Whisper
word transcription, waveform/seek and RNNoise A/B controls. Completion verification: **134 tests run, 131 passed, three existing optional
skips** (VA-API and two opt-in character-model cases). This ONE full suite included
all five real CPU inference cases. **27 shell checks and all 12 installed browser
scripts passed**, including separate offline-transcript and real-inference AI browser
checks plus all ten previous workspace scripts. Actual browser MP4 proxy playback,
AI handoff, waveform seeking and original/processed audio comparison were checked.

Final review strengthened recovery fingerprints for model hashes, segment length
and resource settings, and added a Pillow-capable isolated-worker fallback. Focused
recovery/model tests passed after these changes; the installed real AI browser
passed again. An installed lean-host test with no Pillow in its Python environment
also passed image inspection and actual ESRGAN inference through the isolated worker.
The full suite was not repeated for these focused compatibility/safety refinements.
Compilation, new-module/test Pyflakes, JavaScript/shell syntax and whitespace checks
passed. Final source/install comparison is recorded in DEVELOPMENT_STATUS.md.

## Hardware evaluation

Read-only package metadata found ROCm core 10.2-1.1 and existing rocminfo/rocm-smi
tools. They were not used to run GPU inference. Their presence does not establish
support for the RX 6800/CachyOS combination; [AMD publishes specific GPU/OS matrices](https://rocm.docs.amd.com/projects/radeon-ryzen/en/latest/docs/compatibility/compatibilityrad/compatibility.html).
The selected ONNX environments expose CPU execution. [ONNX Runtime deprecates its
ROCm provider in favour of MIGraphX](https://onnxruntime.ai/docs/execution-providers/ROCm-ExecutionProvider.html),
so no old ROCm-provider recipe or CUDA assumption was enabled. Native NCNN CPU
fallbacks were verified; Vulkan/ROCm execution remains a separate manual acceptance
step. No driver settings, system packages or GPU power/clock limits were changed.

## Remaining limitations and manual acceptance

- Actual BiRefNet, GFPGAN, DF2K photographic/JPEG and community-converted NCNN anime
  model inference was not tested within the allowance. These are optional adapters,
  not claimed verified models. Face crops must already be aligned; automatic full-
  photo face detection/alignment is not integrated. Generated identity/detail and
  edge quality require human review.
- Word timestamps are estimates. Foreign-language recognition/translation, accents,
  noisy/music-heavy dialogue, profanity rules and font/glyph rendering need broader
  permitted fixtures. Sherpa's old cached model is explicitly segment-only.
- No dedicated film-dialogue model or DeepFilterNet backend is integrated. Demucs
  vocals are music stems; long chunk-boundary quality and subjective reconstruction
  need listening tests. Additional stem-count models are not offered.
- HDR/wide-gamut/rotation, 10/16-bit image/video preservation and image RAW are not
  implemented in this 8-bit restoration path. Unsupported sources are refused.
  VFR upscaling is verified at supported timestamps; interpolation requires CFR.
  Subtle cuts, fast motion and scene transitions need preview review; heuristics
  do not guarantee perfect shot-boundary detection.
- Playback speed reuses the Workbench primary-track path, with its explicit extra-
  track/subtitle omissions. Supported normal-speed outputs retain original streams;
  unusual subtitle/container/codecs may require remuxing first. Browser proxies use
  one audio track; full outputs remain unchanged.
- Full-length 4K throughput, NAS disconnect/power-loss behaviour, maximum-size images,
  thermal/resource estimates and actual AMD Vulkan/ROCm inference remain unverified.
  No claim that this cures Resolve GPU resets. CPU defaults avoid dependence on
  Resolve motion estimation or CUDA, and tests did not exercise the RX 6800.
- Native runtime compilation depends on local compiler/loader support and upstream
  pinned code. The tested Arch/CMake compatibility path uses isolated headers;
  other distributions need acceptance. Cached build environments consume storage
  until explicitly removed. No system packages are installed automatically.
- KDE/Wayland launcher/picker/clipboard integration, actual Resolve subtitle/relink/
  timecode/audio acceptance, subjective colour/sound/restoration quality and broad
  multilingual/character accuracy remain manual tests using disposable media.

Phase 7 is the final active roadmap phase. Docker/multi-user hosting remain deferred.
