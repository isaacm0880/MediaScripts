# Phase 4 final verification and requirements review

> Historical milestone record. See the [current Phase 4D guide](music-manager-4d.md)
> and [final Phase 4 audit](phase-4-final-audit.md) for superseding work and limits.

Reviewed on 2026-12-14, starting from `8a86523` on `pre`.
The working tree was initially clean and the remote `pre` pointed to that
commit. The installed `bin`, `lib` and README at
`~/Custom/Scripts/media-tools` also matched it.

## Scope and safety

This review uses the original detailed Music Manager request as well as the
shorter checklist in GitHub issue #4. The issue's five checked Music Manager
items describe the implemented foundation; they do not establish completion
of every requirement in the detailed request. **Phase 4 is partially complete
against that full request.** Phase 5 has not started.

All media tests use temporary directories and synthetic files. Browser servers
use temporary XDG configuration and state directories. No real music library
was scanned, played, tagged, reorganised or restored.

## Fixes from this review

- Explicitly clearing MP3/M4A fields outside Mutagen's easy interface now
  removes the underlying frames/atoms. Previously lyrics and custom fields
  could remain despite an explicit removal request. Round-trip tests cover
  every advertised editor field across MP3, FLAC, M4A, Ogg and Opus; removal
  tests also verify untouched fields, audio packet integrity and exact undo.
- Selecting a page or an album updates selection without fetching the library
  again. Late browse-facet responses no longer rebuild the metadata editor
  and erase a newly typed draft. Stale library responses are discarded.
  The browser test deliberately delays facet responses while editing.
- Sort direction now persists with the sort field and has the correct arrow
  after reloading the workspace.
- Actions refuse selections containing files outside the displayed page,
  preventing a batch edit based on incomplete mixed-value information. The
  status explains how to clear and reselect the current page.
- Existing search candidates retain their release/recording type when the
  next search's type is changed. Recording candidates direct artwork searches
  to album releases instead of submitting a recording ID to the release API.
- Filename templates reject nonportable literal characters after template and
  regex expansion, alongside traversal and reserved-name checks.
- Restoration handles an intact original plus a verified destination copy
  left by an interrupted move, and a missing destination after a completed
  move. Externally modified destinations remain protected.
- Browser verification waits for actual queued scan completion, fails on scan
  errors, checks resulting tags and playback, and rescans after restoration
  before planning another edit. Its Python environment needs both Playwright
  and Mutagen; a missing Mutagen previously appeared as an empty library.

## Requirements coverage

| Area | Implemented | Incomplete or partial |
| --- | --- | --- |
| Library | Multiple persistent roots, recursive incremental scans, SQLite, search/filter/sort, table and album cards, playback/waveform, statistics, missing-tag/artwork and packet-duplicate flags, unavailable-root/device checks | Album cards group only the current 200-file page; artwork thumbnails are limited to the first 30 cards per page. Folder facets list library roots rather than a nested directory tree. Category browsing uses general text search rather than exact category filters. The 12,000-row test measures indexed listing, not a real large-library scan or end-to-end browser performance. |
| Metadata | Requested text fields, custom fields, multiple values, mixed-value indication, batch writes, field locks, shortcuts, track/disc totals, five-format round trips, preservation of untouched tags | Editing is limited to the displayed page. Actions block selections containing off-page files; clear and reselect the current page after navigating. WAV, AIFF, APE and WavPack extensions are recognised but their full tag/artwork compatibility is not validated by the five-format suite. |
| Identification | Optional MusicBrainz release/recording searches, candidates and provider relevance, editable comparisons, per-field/release acceptance, optional fingerprint lookup, server-side credentials, persistent cache and request pacing | Album assignment uses selected-file order and release track order, without duration/title/fingerprint alignment, track reassignment, or a mismatch-resolution workflow. Search relevance is not a calculated match confidence. Default queries use existing tags; filename searches require entering text manually. Metadata suggestions cover a subset of the available editor fields. Live fingerprint matching is unverified. |
| Artwork | Release-based Cover Art Archive listing/download/preview, local drops, extraction, embedding/addition/replacement/removal, picture types, resizing/compression, folder images, batch application | Artist/album search goes through MusicBrainz release selection; there is no independent artwork search workspace. Remote images are downloaded before dimensions and size are displayed. Recording candidates require a separate album release search to find artwork. M4A does not distinguish front/back/disc types. |
| Lyrics | Embedded plain/LRC text editing, LRC import/export, optional LRCLIB search, synchronised line display during playback | Timestamp edits use the text editor; there is no dedicated interactive timestamp editor or native per-format synchronised-lyrics conversion. Imported/provider lyrics are staged for review but do not immediately populate the editor controls. |
| Organisation | Relative metadata templates, debounced preview, collision and portable-name checks, regex substitution, named-group extraction, saved template strings, explicit reviewed writes | Filename extraction handles one selected file at a time. Presets store template strings rather than complete named bundles of template, regex and extraction settings. Preview creates stored plans; automatic plan expiry/cleanup is absent. |
| Data protection | Read-only scans, explicit write confirmation, per-file review, full-file verified backups, persistent journal/undo, external-modification checks, compressed-audio packet verification, no re-encoding or duplicate deletion | Batches are not atomic and earlier files may already be changed when a later file fails. Cross-filesystem moves copy directly into the destination; an interruption can leave a partial destination requiring manual inspection and backup recovery. Directory entries are not explicitly fsynced, so full power-loss durability is not established. Sidecar artwork and media writes are not one atomic transaction. Actual SMB/CIFS/exFAT failure behaviour is unverified. |
| Interface | Dark workspace, library sidebar, table/grid, collapsible editor, bottom player, comparison/artwork dialogs, batch toolbar, persistent columns/widths/sorting, desktop/narrow checks | Match/artwork flows share a modal rather than separate persistent workspaces. Batch actions and album selection are page-limited. Browser coverage exercises selected workflows, not every editor, provider or failure state. |
| Settings | Persistent roots, locks, countries, resolution, template strings, backup path/retention and scan interval | Music settings use their own persistent SQLite settings store rather than the dashboard Settings model. Provider preferences have no full settings UI; credentials are environment-only. The artwork width/quality defaults are separate from preferred remote image resolution. |
| Hosting | Single-user loopback operation, local basic editing without accounts, optional external lookup, shared queue/backend and dependency reporting | Authenticated remote hosting, Docker deployment and per-user isolation remain Phase 6. This implementation should not be described as a finished multi-user hosted service. |

## Automated verification

- Python regression suite: **44 tests run, 43 passed, one skipped** (the
  explicitly opt-in VA-API device test).
- Shell regression suite: **27 passed**.
- Source Music Manager browser interactions: passed.
- Installed Music Manager, Audio Studio and dashboard browser interactions:
  passed, including desktop and narrow layouts.
- Installed `bin`, `lib` and README compared byte for byte with the final
  source implementation, excluding generated Python bytecode.

Run from the repository root:

```bash
python -m unittest discover -s tests -p 'test_*.py' -v
bash lib/run-tests.sh
uv run --with playwright --with mutagen python tests/browser_music.py
MEDIA_TEST_DASHBOARD=/home/isaac/Custom/Scripts/media-tools/bin/media-tools-web uv run --with playwright --with mutagen python tests/browser_music.py
MEDIA_TEST_DASHBOARD=/home/isaac/Custom/Scripts/media-tools/bin/media-tools-web uv run --with playwright --with mutagen python tests/browser_studio.py
MEDIA_TEST_DASHBOARD=/home/isaac/Custom/Scripts/media-tools/bin/media-tools-web uv run --with playwright --with mutagen python tests/browser_smoke.py
```

Playwright Chromium must already be installed. Provider matching in the music
browser test uses offline fixtures; it does not establish live-service
compatibility. The shell checks passed before these Music Manager-only fixes;
the changed Python and browser paths were retested afterward.

## Remaining manual acceptance tests

Use disposable copies on a dedicated test share or volume, never the real
library, for filesystem tests:

1. SMB/CIFS and exFAT: read-only/unwritable folders, full disk, disconnect during
   scan/backup/tagging/move/restore, remount/device changes and recovery from
   partial destinations. Inspect journals and original backups before retrying.
2. With deliberately configured server credentials, verify fpcalc/AcoustID
   matches and credential-free error messages. Verify live MusicBrainz
   releases, Cover Art Archive availability/downloads and LRCLIB results.
3. KDE Plasma/Wayland: launch the installed application/menu entry, use the
   native NAS folder picker and drag/drop artwork from Dolphin.
4. Listen to supported formats, seek with the waveform and check LRC timing on
   desktop/mobile browsers and the intended audio hardware. Automated playback
   checks do not assess sound quality.
5. Confirm the optional AMD VA-API regression separately when hardware testing
   is intended. It is not needed for metadata-only Music Manager operations.
6. Measure representative large-library scanning and browsing, including long
   NAS paths and albums spanning pages. Keep the batch/pagination limitations
   above in mind; these need implementation work, not just manual sign-off.

## Phase 4A follow-up

The library improvements supersede the page limitations described in the
historical audit above. Whole-library matching selection, full-album selection,
server-computed common/mixed values, exact category filters, nested folders,
searchable paginated facets and persistent views are implemented. Selection
is an explicit path snapshot, never a live query that silently expands before
a confirmed write. Album identities include release ID, artist, album and date.

Targeted verification covers a 205-file synthetic batch write, full-album
selection from a single-track search, incremental scans that do not reread or
rehash unchanged audio, a 12,000-row selection, facet pagination and browser
selection/review across pages. Filesystem, artwork, lyrics, organisation and
hosting limitations outside 4A remain as documented.

## Phase 4B follow-up

The intelligent identification work supersedes the selected-file-order matching
limitations above. Automatic one-to-one alignment, evidence/confidence scores,
manual swaps/unmatching, missing/unmatched/ambiguity flags, compilation and
multi-disc metadata, optional fingerprint evidence and explicit per-field
acceptance are implemented. Release IDs now determine album identity even when
individual indexed artist/date tags disagree. See [the current 4A/4B guide](music-manager-4ab.md).

No Phase 4C artwork/lyrics/organisation work or Phase 5 work is included. The
remaining filesystem, provider, artwork, lyrics, settings and hosting limits in
this historical audit still apply unless explicitly superseded here.

## Phase 4C follow-up

Dedicated artwork and lyrics/timing workspaces, individual multi-image edits,
original-resolution assets, CAA/Commons discovery, Unicode/enhanced LRC editing,
interactive timing and reviewable batch enrichment supersede the related
historical gaps. Sidecars now have explicit collision/replacement review,
backups and journalled restoration. See [the 4C guide](music-manager-4c.md).
Native timed-metadata interoperability, session-only drafts/undo, preview-asset
retention and real filesystem crash semantics remain limited as documented.
Phase 4D and Phase 5 have not started.
