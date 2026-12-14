# Optional local character analysis

Character labels, multi-character scene assignment and all/any filters work
without models. Automatic live-action and anime analysis are separate optional
CPU modes. No inference calls an online service. No model is bundled or fetched
when opening the workspace, creating a project, or running the ordinary tests.

Run bin/media-tools-setup-scenes to explicitly install an optional Python 3.13
runtime under XDG_DATA_HOME/media-tools/scenes (default ~/.local/share). It
installs OpenCV, ONNX Runtime, Pillow and PySceneDetect. MEDIA_SCENE_PYTHON can
select an existing compatible Python. The runtime installer does not download
models. Ordinary video work needs only the existing FFmpeg/ffprobe dependencies.

In Scenepack Studio, **Analysis and model setup** shows download sizes, sources,
licence labels, runtime status and installed files. Choose the mode, review the
listed models, then explicitly confirm downloading. Downloads are pinned to
upstream revisions with exact sizes and SHA-256 verification. An unfamiliar file
already using a model name is refused. Inference verifies its models again.

| Mode | Model | Bytes | Upstream terms |
| --- | --- | ---: | --- |
| Live action | YuNet 2023mar | 232589 | MIT |
| Live action | SFace 2021dec | 38696353 | Apache-2.0 |
| Anime | Anime face v1.4 small | 44583229 | Model card MIT; inspect upstream terms |
| Anime | CCIP caformer-5 FP32 | 150248245 | OpenRAIL; inspect restrictions |
| Anime | CCIP learned distance | 1618 | OpenRAIL |

Sources: [OpenCV Zoo](https://github.com/opencv/opencv_zoo),
[anime detector](https://huggingface.co/deepghs/anime_face_detection),
[CCIP weights](https://huggingface.co/deepghs/ccip_onnx),
[CCIP implementation/reference](https://github.com/deepghs/imgutils/blob/main/imgutils/metrics/ccip.py).
Exact revisions/checksums are in scene_models.py. Models default to the
Scenepack state/models folder; MEDIA_SCENE_MODEL_HOME can override it.

## Analysis and review

Set sampling interval, explicit sample budget, face confidence and maximum match
distance. Live-action uses cosine distance between aligned SFace features;
anime uses CCIP's learned pair distance. Thresholds are not interchangeable.
Analysis streams decoded video and retains one frame at a time. Sampling also
includes every clip midpoint. If the budget cannot cover the requested sampling,
the operation refuses rather than silently omitting scenes. Per-frame inference
and face thumbnails are cached locally; grouping can be rerun with different
thresholds. Appearance tracks link the same group between adjacent sampled
frames; this is conservative sampled association, not dense motion tracking.

All groups start unnamed unless matched to a project reference/group. Similarity
is fallible. Close alternatives and threshold-edge matches are marked uncertain.
Every group has representative thumbnails and paginated appearances. Name or
confirm a reviewed cluster; merge groups; select appearances to split/reassign
or mark unidentified. Corrections, names, references and undo/redo are per-project.
Explicit scene labels override reanalysis, including a scene manually marked
unidentified. Analysis refuses to commit if the project changed while it ran.

A reference must contain exactly one detected face; crop it first if necessary.
Select the intended group and mode before analysing the local reference path.
For scenes containing several characters, assign multiple labels and choose
an explicit primary character. Export policies are a shared Multiple Characters
folder, every character folder, or the selected primary. Unidentified/no-face
scenes remain available and are never silently discarded. Filters change the
view, not the export selection; inspect the final selected-clip review.

Expired generated previews/caches are cleaned after seven days. Referenced face
thumbnails, project history and frame indexes remain. Expired proxies require
explicit preparation again. Unreferenced model partial-download files expire;
verified model files are retained. Source media is never cleaned up or changed.

## Actual testing and limits

A separate temporary runtime/models directory was used for real CPU inference:
OpenCV 5.1.0.95, ONNX Runtime 1.32.0, Pillow 13.0.0 and PySceneDetect 0.7.4.
YuNet/SFace detected two distinct public-domain test portraits, separated their
embeddings, matched a mirrored repeat, and detected both in a composite shot.
A generated video tested sampled grouping, references and preservation of an
explicit unidentified-region correction. Anime-face/CCIP detected a permitted
illustration and matched its mirrored repeat. These are narrow fixture checks,
not production accuracy benchmarks. Offline merge/split/reassignment is also
tested. Ordinary regression skips model tests unless explicitly enabled:

    MEDIA_TEST_SCENE_MODELS=1 MEDIA_TEST_SCENE_FIXTURES=/path/to/disposable-fixtures MEDIA_SCENE_MODEL_HOME=/path/to/verified-models /path/to/optional/python -m unittest discover -s tests -p test_scene_characters.py -v

Permitted external fixtures (not bundled and never fetched by ordinary tests):
- Eileen Collins portrait, NASA public-domain image distributed as
  [scikit-image astronaut.png](https://scikit-image.org/docs/0.22.x/api/skimage.data.html#skimage.data.astronaut).
- Grace Hopper U.S. Navy public-domain portrait from
  [Matplotlib sample data](https://github.com/matplotlib/matplotlib/blob/v3.10.8/lib/matplotlib/mpl-data/sample_data/grace_hopper.jpg).
- Wikipe-tan by Kasuga, [Wikimedia Commons source and attribution/licence](https://commons.wikimedia.org/wiki/File:Wikipe-tan_full_length.png),
  CC BY-SA 3.0. Tests used the illustration plus mirroring/resizing; generated
  derivatives remain disposable and are not distributed with the application.

Anime outfits, hair/style changes, expressions, unusual angles, very similar
characters, occluded/distant faces and rapid appearances are not validated by
these fixtures. Sampling can miss brief appearances. Neither mode guarantees
identity, and no demographic/age/emotion classification is performed. Manual
review remains necessary. Models use CPU explicitly; AMD model acceleration is
not advertised as tested. PySceneDetect's optional adapter was separately run
on synthetic cuts and returned two suggestions. TransNetV2 remains evaluated
but unintegrated, rather than a selectable fake/untested detector.

Final installed integration also passed with the optional runtime selected even
when its Python executable resolves to the same underlying binary as the main
virtual environment. Runtime dispatch follows environment paths so dependencies
remain isolated. The default regression skips two opt-in inference cases; both
were enabled and passed separately with the verified temporary models/fixtures.
