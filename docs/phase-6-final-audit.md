# Phase 6 — Media Downloader audit

Scope is the loopback desktop Downloader on branch `pre`. Phase 7 AI and Docker
hosting are unchanged. No merge to main. All media fixtures and live verification
outputs used disposable temporary directories; no real collection or account was
accessed. See [user guide and Parabolic comparison](downloader.md).

## Delivered functionality

| Original requirement area | Implementation and qualification |
| --- | --- |
| URL entry and analysis | Paste, drop, clipboard, multiline/TXT import; optional automatic metadata analysis; locally cached thumbnail cards and technical formats; yt-dlp video/playlist/channel extraction |
| Playlist selection | Search, pagination, explicit entries, all matching entries across pages, original position ranges, numbering; unavailable entries retained; analysis capped at 100,000 entries |
| Video | Best/original streams, 144p–8K caps, FPS caps, codec preferences/strict missing-format refusal, exact stream IDs, original/MP4/MKV/WebM/MOV containers, separate stream merging, video-only, selected audio languages/multiple audio, original HDR preservation, local accurate time/chapter cuts |
| Audio | Original stream copying and MP3/FLAC/WAV/raw AAC/M4A/Opus; bitrate/sample rate/channels; artwork/metadata when format supports it; optional index of only the new audio bundle |
| Extras | Thumbnail save/embed, manual/automatic subtitle languages/embed, metadata/chapters, Unicode description/sanitised JSON, upload timestamps, selectable SponsorBlock categories, optional checked aria2c HTTP transport, speed/connections/archive settings |
| Queue | Existing persistent shared job store plus configurable concurrent download lane; native live bytes/speed/ETA/stages, transfer pause/resume, cancellation, explicit retry/restart/interruption recovery, waiting reorder, bounded diagnostic logs |
| History/desktop | Persistent results, redownload/archive bypass, retention and completed-queue visibility preferences, open/reveal, tool handoffs, optional completion notifications and sleep inhibitor, dedicated KDE launcher |
| Preferences | Shared separate audio/video folders, playlist folders, quality/codec defaults, safe relative templates and selected-entry live preview, saved presets/workflows, credential-free settings import/export |
| Dependencies | Installed versions and missing dependencies; staged, guarded-transport-checked isolated yt-dlp updater, shared/exclusive runtime locking and previous environment retained; no system package changes |
| Tool integration | All requested manual file handoffs; automatic validated Framecut → existing Resolve PCM builder, Workbench operations and scoped audio indexing; derivative files retain original download |
| Data protection | No-overwrite atomic bundles, portable constrained filenames, restricted network transport, memory-backed cookies, desktop-secret-only credentials, redacted metadata/logs, checksum publication journal, source/checkpoint retention on failure, probe/full decode before publication |

## Verification record

Completed focused verification before final regression:

- Actual native yt-dlp HTTP transfers using synthetic FFmpeg footage, rather than
  simulated download progress or synthetic completed outputs.
- Offline extractor metadata fixtures with actual downloaded media: Unicode tags
  and SRT, JPEG artwork/FLAC embedded image, selected chapter timing, sidecar JSON,
  original upload timestamp, multiple audio languages/streams and PCM derivatives.
- All audio output formats; original/M4A AAC packet payloads compared to the source;
  sample-rate/channel/bitrate conversion; frame-accurate chapter duration.
- Real subprocess pause/resume, cancel/retry and server restart with retained `.part`
  checkpoint, explicit interrupted state and resumed completion.
- Atomic publication/recovery, modified-output refusal, archive duplicate prevention,
  missing-format refusal, template traversal/attribute injection refusal, private
  redirect rejection, memory-only cookies and mocked locked secret-store refusal.
- A 125-entry offline playlist with an unavailable entry, page-independent matching
  selection, original-index ranges, reanalysis without duplicates and credential-free
  presets. Queue submission is mocked only in this selection unit test.
- Actual Framecut → Resolve PCM and Workbench proxy workflows. Music Manager's
  automatic transfer was verified to register only the newly published audio bundle.
- Source browser: clipboard, analysis, technical format preview, actual queued
  download, FFprobe output, history/logs, persistent shared settings, search and
  desktop/390px layouts. Also passed through a separately installed isolated
  yt-dlp 2026.12.12 runtime; system yt-dlp was 2026.11.23.
- Actual optional aria2c 1.37.0 transfer via checked HTTP proxy, using a package
  extracted under `/tmp` only; it was not installed into the user's system.
- Permitted live source: [Blender Big Buck Bunny trailer](https://download.blender.org/peach/trailer/trailer_480p.mov),
  [(c) copyright 2008, Blender Foundation / www.bigbuckbunny.org, CC BY 3.0](https://peach.blender.org/about/).
  Real extraction/download/remux/full decode passed: H.264/AAC, 33.002 seconds,
  11,054,555-byte MKV output. Temporary media removed. Initial generic OGG video
  attempt was refused because yt-dlp reported audio-only formats; it is not claimed
  as verified video detection.

Final verification: **117 tests run, 114 passed, three existing optional skips**
(VA-API and two opt-in scene-model cases). **27 shell checks passed. All ten
installed browser scripts passed**, covering Downloader plus the nine existing
workspace scripts. The final Downloader browser also checked preservation of
custom workflow options and complete filename previews after focused refinements;
its first added test attempt needed to open the Advanced panel before selecting
its hidden control, and passed after correcting the test interaction. Targeted
format/template checks passed after those refinements. A separate disposable
portrait/time-range check passed (90×160, .4–1.4 seconds, audio retained, full decode).
The full suite was run once; it was not repeated for these small refinements.
Compilation, Pyflakes on the new modules/tests, JavaScript/shell syntax and
whitespace checks passed. Installation is at `~/Custom/Scripts/media-tools`;
final managed-file comparison is recorded in DEVELOPMENT_STATUS.md. No real keyring write, account login,
browser-profile access, or collection scan was performed by tests.

## Remaining limitations and manual acceptance

- This is a substantial Parabolic alternative, **not complete preference parity**:
  no Parabolic browser extensions, translated UI/metadata, portable-USB app mode,
  super-resolution/upscaling or unrestricted proxy/custom FFmpeg command options.
  No silent overwrite preference is provided.
- Website availability, login/cookie challenge flows, DRM and expired/deleted/live
  content remain extractor-dependent. Only permitted Blender direct-content traffic
  was tested live; no YouTube/channel/account/SponsorBlock live acceptance claim.
  Generic direct-file metadata may be incomplete or misclassify OGG video as audio.
  Remote JS component downloads are disabled; supported local JS runtimes and
  yt-dlp default extras may be needed for challenge handling.
- Native HLS/DASH use yt-dlp, but segmented live/adaptive streams, multiple separately
  downloaded language streams, and SponsorBlock service responses/removal have not
  been independently verified end to end. Existing combined multi-audio tracks are
  verified. SponsorBlock depends on supported sites/categories and changes later
  timestamps; do not combine removal with original-timestamp chapter expectations.
- Original HDR copy is supported; HDR conversion is explicitly refused while
  preservation is enabled. HDR/Dolby Vision, unusual codecs, complex subtitle styles,
  platform-specific thumbnail compatibility and A/V sync on long VFR/multi-language
  online material still need permitted-content acceptance.
- Audio-only output selects one audio stream. WAV/raw AAC have limited metadata and
  no artwork embedding in this pipeline; use sidecars or FLAC/MP3/M4A. Rich tags,
  chapters and subtitle support remain container-specific; conversion failures retain
  checkpoints and surface diagnostics.
- Pause applies during network transfer, with checkpoints resumable only where the
  remote server supports ranges. Expired authentication/signed media can require
  fresh analysis/restart. aria2c fine-grained speed/ETA is unavailable through this
  external downloader interface; native mode provides detailed progress. External
  HLS/DASH/RTMP/FTP/BitTorrent downloaders are not enabled.
- One atomic directory per item is intentional. Filename templates create nested
  bundle folders; there is no flat multi-file transactional publication mode.
  Full output decode and SHA-256 publication checks add disk/CPU work for large films.
  No full-length 4K/NAS throughput, unplug/power-loss/low-space hardware benchmark is
  claimed. Interrupted-process recovery is tested, not a power-loss simulation.
- Workbench automatic workflows cover operations with one downloaded video input;
  joins/replacement audio/arbitrary external local inputs require manual review.
  Failed workflows expose retry without workflow; automatic indexing is audio-only
  and confined to the published bundle. Existing media is never deleted by history
  retention. Failed checkpoints remain until explicitly removed.
- Private credentials require an unlocked, usable Secret Service/KWallet backend.
  Actual KDE wallet prompts, cookies for a permitted account, Dolphin open/reveal,
  notifications, inhibitor behaviour, Wayland native drag/drop/file pickers and desktop
  launcher terminal lifecycle require the user's desktop acceptance. Tests never read
  real wallets, browser profiles or accounts.
- Isolated updater creates a fresh runtime and retains previous environments, which
  are not automatically deleted. It checks transport API compatibility but cannot
  guarantee future yt-dlp releases' extraction behaviour. Source URL secret detection
  recognises common token/cookie/signature names; ordinary source URLs otherwise
  remain in the private local database. Settings export omits profiles and references.

Use disposable/permitted content for all remaining manual acceptance. Phase 6
stops here; Phase 7 and Docker must be separately authorised.
