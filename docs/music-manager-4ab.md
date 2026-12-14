# Music Manager 4A and 4B

These milestones extend `bc6c408` on `pre`. No real collection is used by the
verification suite. The earlier Phase 4 audit remains a historical account;
this document describes the current library and identification workflows.

## Library selection and browsing

- The table renders 200 tracks per page. **Select page** adds the visible
  tracks; **Select all matching** replaces selection with every indexed path
  satisfying the current search, flags and exact category/folder filters.
- Selection is an explicit snapshot of paths. Paging and changing filters do
  not silently remove selected files or add newly scanned files. Common and
  mixed editor values are calculated on the server over the entire selection.
  Metadata, artwork, rename review and queued writes use that full selection.
  Existing plans still verify every source before writing, and batches retain
  per-file journals/backups rather than becoming an atomic filesystem batch.
- Album cards represent full albums, including tracks outside the current
  search or page. Cards are paginated in groups of 60. Selecting a card selects
  its whole album; **Select page** in album view adds all tracks in the displayed
  albums. A MusicBrainz release ID determines identity when present; otherwise
  album artist (falling back to track artist), album title and date are used.
  Editions without adequate distinguishing tags cannot be inferred perfectly.
- Artist, album and genre filters match exact values, including additional
  artists/genres. Year uses the first four characters of the release date.
  Folder browsing descends into indexed child folders and includes descendants
  in filtering. **Up folder**, removable filter buttons and **Clear filters**
  allow navigation without replacing category values with broad text searches.
- Category lists offer search and pagination instead of truncating at 2,000
  values. Text search treats `%` and `_` literally. Search, flags, filters,
  browse category, table/album view, sort direction and existing column
  visibility/width preferences persist in the current Music settings store.
- Browsing reads SQLite only. Incremental scans retain unchanged rows and skip
  tag reading/audio hashing when the filesystem stamp has not changed.
  Unavailable roots and device changes retain their existing protective checks.
  Large selections use one indexed SQL join, avoiding SQLite's parameter limit;
  only path lists and aggregated common/mixed fields are sent to the editor.

## Identification and confidence

**Find metadata → Compare** fetches the chosen release and computes a maximum
weight one-to-one assignment, with unmatched slots. It does not rely on local
filename order. A dependency-free rectangular Hungarian solver avoids greedy
assignments that consume another track's stronger candidate. Comparison state
is stored in SQLite separately from write plans.

Evidence weights are title 42, track artist 20, duration 22, track number 10,
disc number 6, existing MusicBrainz recording ID 30 and optional AcoustID
recording similarity 160. Unicode/case/punctuation-normalised text similarity
is used for titles and artist credits. Durations within two seconds receive
full agreement; agreement decreases to zero at a 30-second difference.
Absent evidence is excluded. Evidence weight below 65 reduces confidence so
that track numbering or duration alone cannot imply certainty. Various Artists
is not used as evidence against an individual compilation performer.

Scores are transparent heuristics, **not calibrated probabilities**. Automatic
assignments need at least 55/100. Scores below 85 remain suggestions; a competing
track or alternative candidate within eight points marks ambiguity. Existing
recording IDs and optional fingerprints supplement rather than silently replace
review. The overall release score is the sum of assigned track scores divided
by the larger of local/release track counts, penalising missing/unmatched tracks.
The UI distinguishes this score from MusicBrainz search relevance.

Compilation track artist credits are retained separately from album artists.
Disc/track numbers and totals use MusicBrainz medium positions. Unmatched local
files have no proposed changes; unused release tracks appear in the missing
list. Deluxe/bonus/live variants are scored using their actual title, duration
and numbering instead of being assigned merely by position.

## Manual correction and review

Select a file in the paginated comparison list to inspect evidence and the
side-by-side field table. Use **Release track assignment** to choose any release
track or leave the file unmatched. Choosing an occupied track swaps assignments,
preserving one-to-one mapping. Every reassignment clears acceptance so stale
field choices cannot be carried into a new mapping.

No suggested field is accepted automatically. Missing, conflicting and unchanged
fields are labelled. Accept individual unlocked fields, edit their proposed
values, or explicitly choose **Accept all unlocked fields** across the full
comparison. The final review includes assignments, scores, reasons and per-file
changes. Only **Confirm write** queues the reviewed plan. Locked fields are also
filtered by the backend. Source stamps are checked both against the comparison
snapshot and before writes; a changed/rescanned file requires a fresh comparison.

Optional fingerprint comparison is off by default. Enabling it explicitly sends
fingerprints and durations for selected files through the existing AcoustID
client, pacing/cache and server-environment credentials. Errors/no candidates
are explained per file and local matching remains usable. Live credentials and
actual provider responses are not exercised by the offline fixture suite.

## Verification and manual checks

Targeted tests cover 205-file writes across table pages, whole-album selection,
12,000-row selections and facet paging, exact and nested filters, unchanged
rescan avoidance, shuffled/multi-disc compilations, deluxe variants, ambiguous
matches, global assignment, manual swaps/unmatching, optional fingerprint
success/failure, per-field locks, stale comparisons and unchanged audio packets.
Browser fixtures cover review across pages, persisted views, matching evidence,
manual correction, acceptance reset and explicit confirmed writes. All inputs,
state and backups are temporary. Automated provider results are fixtures.

Use disposable test copies for remaining manual checks: actual SMB/CIFS/exFAT
mount permissions and interruptions; representative large NAS scan/latency;
KDE/Wayland picker and drag/drop; live MusicBrainz and opt-in AcoustID credentials;
and playback/LRC timing on the intended hardware. Filesystem recovery guarantees,
artwork/lyrics/provider settings enhancements and authenticated hosting remain
outside these two milestones. Do not test these operations on the real library.

### Final verification on 2026-12-14

- Targeted development checks passed before the single full regression run.
- Full Python suite: **54 run, 53 passed, one opt-in VA-API test skipped**.
- Full shell smoke suite: **27 passed**.
- Installed `browser_music.py`, `browser_music_library.py` and
  `browser_music_matching.py`: **all passed**, including desktop/narrow layouts.
- Installer syntax and diff whitespace checks passed. Installed `bin`, `lib`
  and README match the checkout byte for byte, ignoring generated bytecode.
- No real library was scanned or modified; no Phase 4C or Phase 5 work started.
