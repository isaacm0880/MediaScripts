# Media Downloader

Open **Media Downloader** in MediaScripts Web, or run `bin/media-downloader`.
The KDE application shortcut opens the same loopback-only dashboard directly in
this workspace. Close its terminal with Ctrl+C to stop the local server.

Paste/drop HTTP(S) links, import a text file or use the clipboard button. Automatic
analysis never starts a download. Individual videos, yt-dlp playlists and channels
use the same metadata/selection flow. Search, select page entries, select all
matching entries across pages, or enter original playlist ranges (`1-5,8,12-15`).
Unavailable entries retain their position and remain visible. Each analysis is
limited to 100,000 entries; split very large channels into smaller analyses.

**Formats & chapters** loads fresh technical information for an entry. Choose
exact IDs, or leave them unchecked for automatic selection. Resolution/FPS limits
apply to available streams; zero means original/best. Codec preferences prefer
matching original streams; **Require preferred codecs** refuses a missing match.
Exact IDs are site-specific; clear them before selecting unrelated playlist items.
Multiple requested audio languages require separate language-tagged streams.
Combined source files retain all their existing audio streams in video mode.
Audio-only output selects one audio stream.

Preview explains stream copying versus re-encoding. Normal downloads/remuxes copy
streams. Frame-accurate time ranges, chapter splits, SponsorBlock removal, audio
conversion and explicit codec conversion can re-encode. HDR conversion is refused
with Preserve HDR enabled. Download original HDR streams for reliable preservation;
no automatic tone mapping is provided. Unsupported container/codec or artwork
combinations fail explicitly, retaining checkpoints. Format availability and
estimated size depend on the website; unknown sizes are shown as unknown.

TXT descriptions, sanitised information JSON, thumbnails, selected manual/automatic
subtitles, embedded metadata/artwork/chapters, original timestamps and SponsorBlock
categories are optional. SponsorBlock depends on its public service and the site's
support. Removed segments change later timestamps; use chapter/time ranges without
SponsorBlock removal when original-timestamp interpretation matters.

Each completed item publishes as an atomic **bundle folder**, with matching media
and sidecar filenames. Relative filename templates support `{title}`, `{id}`,
`{uploader}`, `{upload_date}`, `{playlist}`, `{playlist_index}` and `{number}`;
`{playlist_index:04d}` provides padded original numbering. Template folder segments
are portable and cannot escape the destination. Separate playlist folders preserve
ordering. Preview updates when a selected entry's template changes. Name collisions
receive a numbered folder; existing files and sidecars are never overwritten.

Queue and History share the dashboard's persistent processing database. Downloads
have a separate lane (1–8 simultaneous workers), leaving editing jobs' existing
serial lane intact. Native progress includes bytes, estimated totals, speed, ETA
and download/merge/post-processing stages. Pause/resume uses the Linux process
group during transfer; post-processing can be cancelled. Retry retains `.part`
checkpoints and resumes if the server accepts ranges. Restart discards that job's
checkpoints and bypasses the archive. Interrupted items require explicit retry.
Reorder waiting downloads with Move up/down. Publication records and SHA-256
checks recover a completed rename without repeating a transfer and refuse files
modified after publication. Disk/storage errors retain checkpoints for review.

Duplicate prevention uses site/media identity plus output-affecting options. An
already verified bundle or another matching pending publication prevents a second
transfer. Different output recipes and explicit archive bypass may create another
bundle. Published audio/video is probed and fully decoded before publication;
this costs an extra sequential read for long films. Data remains disk-backed,
not loaded into RAM. Finishing workers flush files and the destination directory.

Optional aria2c handles public HTTP transfers through an ephemeral checked
HTTP/CONNECT proxy. Redirect destinations and DNS are checked/pinned. HLS/DASH and
credential profiles use native yt-dlp. aria2c's fine-grained speed/ETA is not exposed
by yt-dlp's external downloader; completion progress remains available. Missing
aria2c gives an explicit error. No BitTorrent/FTP/RTMP downloader is enabled.

Finished bundles expose Open, Reveal in Dolphin and handoffs to Framecut,
FrameConvert, Resolve Converter, Scenepack Studio, Audio Studio, Music Manager and
Video Workbench. Workflows reuse Framecut's validated cropper, Resolve's existing
builder and reviewed Workbench operations. The UI offers Framecut → Resolve PCM
and proxy recipes; saved presets retain workflow options. Additional files are
created alongside the retained original. A failed workflow keeps the original
checkpoint; **Retry without workflow** finishes the download without that workflow.
Automatic Music Manager transfer is audio-only and indexes just the newly published
bundle, never its parent or an existing collection. A manual Music Manager handoff
also scans only the selected bundle directory.

Preferences, presets and history live below `$XDG_STATE_HOME/media-tools` (default
`~/.local/state/media-tools`). Video/audio default folders share the dashboard's
export-folder settings; other tools' preferences are preserved. Completed-history
retention does not delete downloaded media. Failed/interrupted checkpoints remain
until the user removes them. Queue removal of completed items can be configured;
History remains available until retention expires. Thumbnail cache expires after
30 days. Diagnostic logs are redacted and bounded; extractor caching uses yt-dlp's
own cache. Content-service responses/formats are reanalysed before a transfer so
expired CDN links are not trusted.

Credentials are optional. Named username/password/Netscape-cookie profiles are
bound to authorised hosts and stored exclusively in Secret Service/KWallet via
python-keyring. No plaintext fallback, browser-profile scraping or browser storage
is used. Imported cookies remain in memory-backed Linux file descriptors; no cookie
export file is left behind by normal completion or process termination. Signed
source URLs with recognised secret query parameters also require desktop-secret
storage. Queue records contain opaque IDs, not raw credentials/CDN links. Database
and diagnostic directories are private. Raw website source URLs without recognised
secret parameters are stored in the private database; use a credential profile,
not URL-embedded credentials. Settings export and presets exclude credential values
and references. No live account or real desktop-wallet write was used during tests.

Network lookups reject private/loopback/link-local/reserved destinations and pin
validated addresses at socket connection time; cross-host redirects strip HTTP
Authorization. Unrestricted proxies, arbitrary shell commands/FFmpeg arguments,
file URLs and remote external-FFmpeg download protocols are intentionally excluded.
The exact loopback origin exception is an environment-only disposable-test hook,
not a browser preference. Desktop mode remains loopback-only with Origin checks.

Dependencies: Python, yt-dlp, FFmpeg/ffprobe; optional Pillow for cached thumbnail
cards, python-keyring/Secret Service for credentials, aria2c, notify-send and
systemd-inhibit. Dependency versions appear in Settings. Install/update an isolated
runtime using **Install / update isolated yt-dlp** or:

```bash
bin/media-tools-setup-downloader
```

Requires uv. It installs yt-dlp's default extras, keyring, Pillow and Mutagen under
`$XDG_DATA_HOME/media-tools/downloader-runtime`, checks the guarded transport, and
retains the previous environment on successful replacement. Updates never alter
system-managed packages or user preferences. Downloads hold a shared runtime lock;
updates take an exclusive lock. Actual site support may require a supported local
Node/Deno runtime and yt-dlp's bundled EJS package. Remote JS component downloads
are disabled. DRM-protected content and every site's authentication/challenge
behaviour are not promised.

## Parabolic comparison

Reviewed [Parabolic 2026.5.0](https://github.com/NickvisionApps/Parabolic/releases/tag/2026.5.0)
(latest stable release reviewed), its README, DownloadOptions, PreferencesDialog
and PreferencesViewController at that tag. Its time-range fix also supports doing
local FFmpeg cuts rather than relying on broken partial download sections.

| Parabolic preference/feature area | MediaScripts implementation |
| --- | --- |
| Video/audio formats, quality, FPS, languages, playlists | Original streams, caps/preferences, exact IDs, original-order paginated review |
| Concurrent downloads, limits, .part, history | Shared persistent queue lane, rate limit, resumable checkpoints and retention |
| Metadata, cover, chapters, subtitles, SponsorBlock | Optional advanced controls and local post-processing |
| aria2c, connection limit | Optional public HTTP transport through checked proxy; native HLS/DASH/auth |
| Cookies/keyring | Explicit host-bound desktop-secret profiles; no browser-profile scraping |
| Templates, folder defaults, presets | Safe relative templates, separate audio/video/playlist folders and workflow presets |
| Prevent sleep, completion notifications | Optional systemd inhibitor and KDE desktop notification |
| Dependency updates | Staged isolated yt-dlp environment; system packages preserved |
| Theme, app language, browser extensions, portable USB mode | Dashboard dark theme; no Parabolic extensions/localisation/portable-mode integration |
| Proxy, overwrite, custom postprocessor arguments | Deliberately restricted; no silent overwrite or unrestricted command/network execution |
| Super-resolution preference and metadata-language translation | No upscaling or metadata translation; Phase 7 AI remains separate |

The interface is original and uses the dashboard's visual language. These are
capability comparisons, not a claim of complete Parabolic preference parity.
See [Phase 6 audit](phase-6-final-audit.md) for precise verification and manual tests.
