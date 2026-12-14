# Phase 4 final audit after 4D

Reviewed on 2026-12-14 on pre, starting at 5a2d35e; organisation/storage milestone
0e6f086 and management/draft/native-timing milestone cb7b7fe. This review covers
the original Music Manager areas, issue #4 and the detailed 4A–4D follow-ups.
It supersedes the historical [foundation audit](phase-4-review.md) where noted.
Phase 4D implementation is delivered with the explicit limits below. Phase 5,
6 and 7 are not started; main is not merged.

All tests use generated media, temporary libraries, isolated XDG state/config,
offline provider fixtures and a temporary second filesystem where available.
No actual music collection is scanned, played, edited or reorganised.

## Requirements review

| Area | Completed implementation | Remaining limits / verification |
| --- | --- | --- |
| 4A library and scale | Persistent multiple roots, recursive incremental scans, unchanged-file tag/hash avoidance, exact artist/album/genre/year filters, nested folder browsing, paginated facets/table/album views, full-album and all-matching selection across pages, whole-selection mixed/common values, persistent filters/sort/columns | Explicit path snapshots and complete plans are materialised in memory; not a streaming million-track solution. 12,000 indexed rows and 205 real synthetic batch files are tested, not representative large NAS performance. |
| Metadata editing | Existing standard/custom fields, multiple values, totals, dates, locks, manual edits, per-field acceptance, backups/undo, MP3/FLAC/M4A/Ogg/Opus round trips; new WAV/AIFF raw ID3 and WavPack APEv2 coverage | Provider suggestions populate available release/recording data, not every editor field. APE container behaviour is unverified. Unsupported M4A picture types/formats are explicitly rejected. |
| 4B identification | Maximum-weight one-to-one album alignment; title/artist/duration/track/disc/recording-ID and optional fingerprint evidence; explainable track/release confidence; missing/unmatched/ambiguous flags; manual swaps/unmatching; multi-disc/compilation/deluxe handling; side-by-side field acceptance | Confidence is heuristic, not calibrated probability. Fingerprints require fpcalc and user-supplied AcoustID credentials. No automatic metadata application. Live provider and unusual-release accuracy need manual checks. |
| 4C artwork | Dedicated paginated embedded/folder/discovered gallery, source/type/dimensions/format/size, full-size zoom, comparisons, individual edits/order/extraction, selection/album changes, drop/paste/URL import, crop framing, optional transforms, custom folder images, missing/low/duplicate/inconsistent detection, CAA/Commons suggestions | Provider coverage/rights and higher-resolution availability vary. Commons is not an exact-cover database. ID3/APEv2 order is application-recorded; players may ignore it. Imported-gallery history/selector state is session-only; the current artwork preview and staged edits persist. |
| 4C lyrics and timing | Plain/LRC editor, Unicode TXT/LRC round trips, embedded/external sources, optional multi-result LRCLIB comparison, instrumental distinctions, waveform/line and word markers, seek/highlight/follow, keyboard stamping, offsets, loops, speed, undo/redo, errors and previews; individual native USLT/millisecond SYLT language frames | Estimated word timing requires review; no forced alignment. Frame-based SYLT is read-only. Delimiter-free native word grouping cannot be recovered reliably. No Lyricsfile/YAML conversion or universal timed-format translation. Player/pitch/timing quality needs manual listening. |
| 4C enrichment | Read-only selected/album/library scans; local and optional online suggestions; persistent paginated reports; individually selectable changes; explicit final reviewed write | Per-file batch operations, not batch atomicity. Album consistency compares image bytes, not visual equivalence. |
| 4D organisation | Named preset CRUD, advanced folder/filename formats, missing-data rules, per-file filename extraction, ordered regex rules, live/full paginated/exportable review, all-library/multi-album scope, error/skip/suffix conflicts, companion moves, confirmed empty-folder removal and per-file organisation undo | No overwrite policy; case-only renames may need an intermediate name. Empty-folder removal itself is not journalled undo; restoring media recreates parents. Whole reviewed plans remain memory-resident. |
| 4D preferences/drafts | Provider/country/language preferences, artwork defaults, locks, backup/retention, scan preferences, persistent metadata/lyrics/enrichment/artwork-preview drafts and undo, stale-source rebase, referenced-asset cleanup, reviewed credential-free settings import/export | Existing Music SQLite and shared settings remain separate. Last unsaved keystrokes can be lost on immediate termination. Moved/missing draft paths require inspection/reselection. Credentials stay environment-only. |
| 4D integrity/recovery | Complete backups, tag-only writes, audio packet checks, external-change checks, mount identities, disk preflight, verified cross-filesystem staging/no-overwrite publication, companion/sidecar journalling, guarded partial-copy resume/restoration, explicit remount revalidation and recovery UI | No atomicity across media plus sidecars or entire batches. Physical SMB/CIFS/exFAT durability, disconnect and power-loss behaviour is unverified. Unsupported fsync and the exclusive-create/journal crash window can require manual intervention; unfamiliar files are preserved. |
| Interface/integration | Dedicated artwork/lyrics/organisation/preferences/draft/recovery screens, dark desktop/narrow layout, existing Audio Studio components, shared queue and configuration preserved, updated installer | Browser tests cover specified workflows, not every browser/permission/provider combination. KDE/Wayland native controls require desktop testing. |
| Hosting and later roadmap | Existing single-user loopback dashboard and optional online lookups | Authenticated remote hosting, Docker/per-user isolation belong to Phase 6. Phase 5 scene splitter and character-detection requirements remain unchanged in issue #4. No Phase 5–7 work included. |

## Automated verification

- One full Python regression run: **83 run, 82 passed, one opt-in VA-API test skipped**.
- Full shell regression: **27 passed**.
- All **seven installed browser scripts passed**, including desktop/narrow
  management screens, existing library/matching/content, Audio Studio and dashboard.
- Final audit identified a restoration-copy recovery gap on filesystems without
  hard links. After fixing it, **24 focused tests passed**: nine organisation/
  recovery (including the newly added partial-restoration case), eleven existing
  enrichment/preservation cases and four native/compatibility cases. The full
  suite was not repeated; the repository now contains 84 Python tests.
- Installed management and content browser scripts passed again after that fix,
  covering queued restoration, word timing, draft recovery, sidecars and artwork.
- Installer syntax, Python compilation, JavaScript syntax and diff checks passed.
  Installed bin/lib/docs/README match the final source byte for byte, excluding
  generated Python bytecode.

Synthetic coverage includes MP3/FLAC/M4A/Ogg/Opus preservation and restoration,
WAV/AIFF/WavPack text/multi-artwork, native multilingual USLT/SYLT, Unicode/enhanced
LRC, interrupted destination/sidecar/restoration copies, unknown external changes,
mount/disk failures, explicit remount revalidation, settings/draft restart/rebase,
referenced-asset expiry and actual temporary-filesystem moves to /dev/shm.

Commands (from repository root):

    python -m unittest discover -s tests -p 'test_*.py' -v
    bash lib/run-tests.sh
    MEDIA_TEST_DASHBOARD=/home/isaac/Custom/Scripts/media-tools/bin/media-tools-web uv run --with playwright --with mutagen python tests/browser_music_manage.py

The installed browser pass also runs browser_music.py, browser_music_library.py,
browser_music_matching.py, browser_music_content.py, browser_studio.py and
browser_smoke.py. Chromium must be installed beforehand. The optional VA-API
hardware test remains opt-in and unrelated to metadata operations.

## Remaining manual acceptance

Use disposable generated media or disposable copies on a dedicated test share:

1. Physical SMB/CIFS and exFAT: disconnect/remount during scan, backup, move,
   sidecar publication and restoration; permissions/read-only/full disk;
   case-only/long/Unicode names, loss of inode stability and actual power loss.
   Inspect originals, journal, owned staging data and backups before recovery.
2. Live MusicBrainz/CAA/Commons/LRCLIB behaviour, missing/deleted artwork,
   provider attribution and limits; real configured fpcalc/AcoustID. Automated
   fixtures do not establish live-service availability or matching quality.
3. Native MP3/WAV/AIFF USLT/SYLT and portable LRC/MP4/Vorbis lyrics in the actual
   target players; multilingual text, word boundaries, sound synchronisation,
   playback speed/pitch and artwork ordering. Actual APE audio files separately.
4. KDE Plasma/Wayland installed launchers, folder picker, Dolphin multi-drop and
   native clipboard permission flows. Browser clipboard fixtures do not test
   desktop integration.
5. Representative large NAS libraries: first/incremental scan duration, memory,
   selection/review latency and batch progress. Optional GPU smoke test only
   when intended hardware is available.
