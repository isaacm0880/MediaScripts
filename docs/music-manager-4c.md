# Music Manager 4C — Artwork and Lyrics

> Historical milestone record. See the [current Phase 4D guide](music-manager-4d.md)
> and [final Phase 4 audit](phase-4-final-audit.md) for superseding work and limits.

This extends d8a1493 on pre. Dedicated artwork, lyrics/timing and batch
workspaces reuse existing library selection, queued writes, complete-file
backups, Audio Studio previews and the restoration journal. No Phase 4D or
Phase 5 work is included.

## Artwork Manager

Select tracks, a complete album or all matching tracks, then open **Artwork**.
The gallery shows all embedded images and discovered folder JPEG/PNG/WebP
images, paginated over 50 selected tracks. Cards show original resolution,
format, byte size, source and type. Identical image/type entries share a card;
the focused track's staged-order view keeps occurrences separately editable.
Thumbnails do not change full-resolution assets.

Individual controls reorder, replace, extract, remove or relabel images on
the focused track. Replacement preserves its type unless explicitly changed.
New images, replacement by type and file exports can target the focused
track, selection or full album. Types include front, back, disc, booklet,
artist and other. The staged preview updates without touching music.

Import local files, multiple-file drops, clipboard images (Ctrl+V or clipboard
button) or direct public HTTPS raster URLs. Supported input is JPEG, PNG,
WebP or GIF, up to 20 MiB and 100 megapixels. Browser clipboard permissions
apply; Ctrl+V works without programmatic clipboard reading. Local imports
remain in the session gallery.

Compare existing/replacement images side by side and zoom/scroll originals.
Original bytes and resolution are preserved by default. Optional square crop
has horizontal/vertical framing and crop zoom. Maximum size zero preserves
dimensions; blank quality requests no recompression. Explicit crop, resizing,
format or quality changes create a new preview asset. Resizing never upscales;
transformations use the first animation frame. JPEG, PNG and WebP output are
available.

Export folder.jpg, cover.jpg or custom .jpg/.jpeg/.png/.webp names. The filename
extension controls sidecar encoding without changing embedded bytes/resolution.
Existing files require explicit backed-up replacement. M4A stores ordered
JPEG/PNG covers without picture-type distinctions: choose Front cover.
Unsupported type/format requests are rejected before writing. MP3, FLAC, Ogg
and Opus preserve the tested picture types/order and untouched payloads.
Other players can choose their own cover ordering.

CAA discovery reuses the existing MusicBrainz release search and release-ID
lookup. Wikimedia Commons adds keyless artist/other imagery with available
dimensions, format, size, attribution, licence and source links. Commons does
not guarantee an exact album-cover match. See [MediaWiki image information](https://www.mediawiki.org/wiki/API:Imageinfo).
Licensing information is displayed rather than automatically embedded.

Searches are explicit. Visible discovered cards lazily fetch thumbnail
previews through the paced cache; full-size comparison is separate. Candidates
are labelled higher resolution only when known dimensions exceed the compared
image. Unknown dimensions stay unknown until preview. Nothing is accepted
automatically.

## Lyrics and timing

Open **Lyrics & timing**. The track selector edits one song at a time.
Read embedded plain/portable synced lyrics and an existing UTF-8 .lrc sidecar.
Compare existing and proposed text. Import/export TXT and LRC, preserving
Unicode/multilingual content. Stage plain lyrics, synced lyrics, instrumental
flag and external .lrc/.txt files independently. The default sidecar name
{stem}.lrc follows the track filename; custom portable names are supported.

Optional LRCLIB searches send artist/title/album text and rank returned
candidates locally by duration difference. Results distinguish instrumental,
plain and synchronised lyrics. Multiple results can be previewed; placing
one in the editor does not stage/save it. This uses v1 search and never
publishes lyrics. See [LRCLIB API documentation](https://lrclib.net/docs.txt).

Playback uses the existing audio element and Audio Studio's local FLAC,
byte-range and reduced-waveform pipeline. Timing adds draggable line markers,
waveform zoom, active-line/word highlighting and optional following/scrolling.
Click a line or enhanced-LRC word to seek. Start from untimed text with
**Use plain lines for synchronisation**.

Choose a line and timestamp-and-advance with the button or shortcut (default
F8, persisted). Shortcut syntax uses browser key codes, e.g. F7 or Ctrl+Enter.
Edit individual times, apply positive/negative global offsets, change playback
speed with browser pitch preservation, loop an inclusive line range and
undo/redo up to 200 session snapshots. Moving a line shifts its word timings.

The parser handles [mm:ss.xxx], metadata headers, multiple line timestamps,
[offset:milliseconds] and enhanced <mm:ss.xxx> word timings. It flags malformed,
negative and out-of-order times. Invalid synced content cannot be staged in
the timing workspace or written through reviewed plans. Offsets producing
negative timestamps require correction, not silent clamping. Timing edits
expand multi-stamp lines and normalise offsets/precision while retaining text.
Word timings can be edited in LRC text, highlighted and clicked; separate
draggable word markers are not implemented.

Portable sync uses SYNCEDLYRICS text: ID3 TXXX, M4A freeform or Vorbis comments.
Plain USLT/M4A lyrics fields remain available. Native millisecond ID3 SYLT
is readable and preserved; frame-based SYLT is listed but not converted.
Native timing streams are not rewritten. Other players may prefer old SYLT
or ignore portable synced tags; external .lrc export is available.

Language/description-specific native frames are not separate editing targets.
Explicit plain-field editing replaces the logical plain field; unrelated tags
and artwork remain. Unicode within the field round-trips across all five
tested formats. Native timed-format conversion, separate language-frame
selection and LRCLIB Lyricsfile/YAML conversion are not implemented.

## Batch enrichment and review

Scan selected tracks, a full album or the entire indexed library in Queue.
Read-only scans detect missing/duplicate/low-resolution artwork, inconsistent
album front-image hashes, missing lyrics and missing synchronised lyrics,
considering .lrc sidecars and instrumental flags. Batch resolution threshold
is adjustable; gallery warnings use 500 pixels. Consistency detects differing
bytes, not visual equivalence. Album identity reuses 4A/4B rules.

Offline proposals include larger folder images, album-consistency alternatives,
duplicate removal and local LRC embedding. Opt-in online mode adds CAA/LRCLIB
candidates and records provider failures. Cancel scans through Queue. Completed
reports persist in SQLite and offer pagination, issue filters and reopening
through **Saved enrichment review**. Scanning never changes music/sidecars.

Preview candidates in their workspace, then stage only desired changes.
**Review staged enrichment** offers individual draft checkboxes and waits for
in-flight staging actions. Remove unchecked drafts or inspect the final plan:
every file, field, image operation/asset properties and sidecar path/content.
Only **Confirm write** submits it. Draft/editor undo state is session-only;
completed reports and write/restoration history persist.

## Data protection, storage and limits

Mutagen edits a temporary copy, preserving compressed audio packet hashes and
complete verified original backups. Audio is never re-encoded during tagging.
Locks are checked at planning and before writing. Use artwork in the Library
settings lock list for pictures/exports; lyrics protects plain/synced lyrics
and sidecars; syncedlyrics can be locked separately. Source stamps reject
stale enrichment drafts/plans.

Sidecar original/expected hashes and original backups are journalled before
publication. Pre-4C artwork export plans require fresh review so they cannot bypass the
sidecar journal. New files use exclusive creation, including filesystems without
hard links. Replacement needs explicit consent, matching reviewed stamp/hash
and a verified backup. Conflicting batch exports are rejected; identical shared
album sidecars belong to the first file transaction. Undo restores/removes
that transaction's sidecars and refuses external modifications before restoring
media. Explicit backup retention also includes sidecar backups.

Batches remain per-file rather than atomic across the library. A later failure
can leave earlier files completed; interrupted operations retain backups/journal.
New sidecar copying can expose partial content on interruption; unknown partial
content is not automatically overwritten/deleted by undo. Directory entries
are not explicitly fsynced. Real NAS/exFAT power-loss/disconnect recovery needs
manual testing; atomic recovery on every filesystem is not guaranteed.

Provider JSON/image responses cache for seven days. A shared process lock
paces batch and interactive requests. Generic imports validate public HTTPS
hosts/redirects and raster content. Local editing needs no account/network.
Preview assets are content-addressed in Music state; automatic garbage
collection is not implemented. Keep assets required by pending plans.

## Verification and manual acceptance

All automated media/state/backups are temporary and providers use offline
fixtures. Tests cover five-format multi-image preservation/order, crop framing,
Unicode/enhanced LRC, native SYLT preservation, sidecar collisions/undo/failure,
external changes, locks and process-shared request pacing.

The content browser test covers upload/paste/URL fixtures, image comparison,
crop/order/removal, draft selection, timestamp editing/dragging, offsets,
keyboard advance, speed, loops, TXT/LRC import/export, LRCLIB fixtures,
Unicode sidecars, restoration, read-only batch suggestions and narrow layouts.

Manual checks use disposable copies: KDE/Wayland native clipboard/drop
permissions, sound quality/synchronisation, third-party picture-order/synced-tag
interpretation, live CAA/Commons/LRCLIB availability, large NAS workloads and
SMB/CIFS/exFAT permissions, full disks, disconnects and power loss.
Do not use the real collection for interruption testing.

### Final verification on 2026-12-14

- One full Python regression run: **65 run, 64 passed, one opt-in GPU test
  skipped**.
- Full shell smoke suite: **27 passed**.
- All six installed browser scripts passed: content/artwork/lyrics, Music
  Manager, library selection, release matching, Audio Studio and dashboard.
- Desktop and 375-pixel layouts, image paste/URL/provider fixtures, crop and
  full-size zoom, line dragging/offsets/shortcut/loop controls, TXT/LRC
  import/export, Unicode sidecars and restoration passed.
- Installer shell/JavaScript syntax and diff checks passed. Installed bin,
  lib, README and docs match the checkout, excluding generated bytecode.
- Tests used disposable media and offline provider fixtures only. The real
  music collection was not accessed or modified.

Final focused checks also passed for stale/locked sidecars and pre-upgrade
export-plan rejection; the content browser was rerun after those integration
checks. Backup-retention review lists sidecar backup paths as well as media.
