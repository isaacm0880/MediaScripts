# Music Manager 4D — Organisation, preferences and recovery

Phase 4D extends the existing architecture on pre, beginning at 5a2d35e.
It retains the shared queue/configuration, Music SQLite index, Mutagen tagging,
Audio Studio playback, provider cache, immutable artwork assets and backups.
The [final Phase 4 audit](phase-4-final-audit.md) supersedes historical gaps
that this phase resolves. No Phase 5, 6 or 7 implementation is included.

## File organisation

Open **Organise library**. Choose selected tracks/albums, all matching tracks,
the complete selected album or the entire indexed library. Selection and
review include every matching file across pagination. Destination roots must
already be registered library locations. Source libraries can retain their
own roots. Named presets save the complete template, target, conflict policy,
fallbacks, extraction, replacement rules and companion preference. Save edits,
duplicate or delete a preset without changing media.

Templates support metadata names, track/disc/year/filename/album_artist aliases,
zero-padded numbers such as {disc:02d}/{track:03d}, and :lower, :upper, :title
and :slug text formatting. The original extension is appended automatically.
For example:

    {album_artist}/{album}[ ({year})]/{disc:02d}-{track:02d} - {title}

Bracketed portions are omitted if their raw metadata is missing. Ordered
fallback rules try other metadata fields; literal: introduces fixed text.
Title defaults to the original filename stem. Artist/album/year/track/disc
fallbacks are reported in the plan. Slash/path traversal, reserved portable
names and unsafe literal characters are rejected. Python named regex groups,
e.g. (?P<tracknumber>\d+) - (?P<title>.+), extract tags independently for every
file. Regex replacements run in the configured order on the rendered path.

Live previews change no audio. **Review organisation** shows the complete
paginated plan, companion paths, extracted tag changes and applied fallbacks;
export its complete JSON if needed. Conflict choices are stop, skip, or choose
a numbered unused name. There is no overwrite policy. Case-folded checks help
with case-insensitive shares. Case-only renames can require an intermediate
name; actual NAS/exFAT name semantics still need manual acceptance.

Companion .lrc/.txt moves are enabled by default, use the renamed track's stem
and have their own backups, conflict checks and recovery state. Unrelated
folder files stay put. **Review empty directories** is a separate explicit
confirmation: only selected, reviewed empty descendants are removed using
rmdir; roots, symlinks, replaced folders and newly nonempty folders are guarded.
Restoration history/Recovery undo completed organisation per file. Removed
empty folders have no independent undo entry; restoring media recreates its
required parent folders.

## Preferences and editing drafts

**Library settings** opens persistent provider priorities, preferred release
countries/languages, remote CAA preview size, import artwork size/format/quality,
default field locks, backup directory/retention, startup/periodic scanning,
ignored folder patterns, selected extensions, preview expiration and draft
undo limits. Size zero/original format/blank quality preserve imported artwork
by default. Opening existing artwork never transforms it. Country/language
preferences rank search candidates; provider ordering applies only among
sources that support the requested content. MusicBrainz remains the metadata
search provider, LRCLIB the lyrics source, and fingerprints explicitly opt-in.

The existing Music settings store remains separate from shared dashboard
settings; existing shared configuration is preserved. Custom backup locations
must already exist. Retention defaults to keep all and only removes reviewed,
selected expired backups after confirmation. It includes media, sidecar and
companion backups and permanently removes their restoration capability.

Export/import uses versioned, reviewed JSON containing allowlisted settings.
Credentials remain environment-only; sensitive keys are rejected recursively
on import and omitted from API/export responses. Paths and organisation rules
are included, so inspect a settings file before sharing it.

Metadata drafts/selection, lyrics text with undo/redo, pending enrichment
changes, and the artwork replacement/framing preview are stored in compressed
SQLite records. **Draft recovery** lists saved work and supports inspect,
reopen, undo/redo, discard and explicit rebase after checking current metadata.
Draft source versions are checked before review/write. Rescan and inspect
external changes before rebasing; rebase keeps proposed content rather than
writing it. Successfully saving/restoring a draft's own media advances its
source version without erasing editing history.

Drafts save after a short idle period; use **Save editing draft now**, **Save
lyrics draft now**, or **Save artwork draft now** before closing immediately.
An abrupt process/browser crash can lose the last unsaved keystrokes. Native
frame-selector controls and the complete imported-image gallery are session
state; staged frame requests and the current artwork replacement/framing
persist. Drafts with moved/missing paths remain available for inspection rather
than being silently applied to a different file. Re-select current files to
create a new edit. Discard unneeded drafts to release their pinned assets.

Maintenance runs at startup and every minute. It expires old unreferenced
artwork/provider caches and unused stored plans; active queued/running plans,
unfinished recovery journals and current/undo/redo draft asset references are
protected. Audio Studio continues managing its own playback preview lifecycle.
The preferences workspace also offers an immediate cleanup action.

## Lyrics and additional formats

The existing Lyrics workspace now switches between line and word markers.
**Estimate initial word timings** explicitly creates approximate timings from
Unicode word segmentation; it does not perform speech recognition or forced
alignment. Review estimates against playback. Edit individual word times,
drag word markers, or use the configured timestamp-and-advance shortcut in
word mode. Line moves shift their words. Negative, malformed, out-of-order
and next-line-crossing word timings are rejected. Existing LRC import/export,
line loops, seeking, highlighting, playback speed, offsets and undo/redo remain.

Optional **Native ID3 language and timing frames** exposes individual
language/description USLT/SYLT frames in MP3/WAV/AIFF. Select an existing frame
or explicitly create a new language/description, then stage it for review.
Other native language frames remain intact. Millisecond SYLT supports line
and word entries; frame-based SYLT is read-only. Existing non-delimited SYLT
entries are displayed as lines because word boundaries cannot be inferred
reliably. Portable SYNCEDLYRICS and external LRC remain separate choices;
third-party player support varies. Blank explicit native text removes only
the selected frame. The basic logical plain field still replaces its complete
logical field; use native selectors for individual language variants.

Additional synthetic tests validate WAV/AIFF raw ID3 and WavPack APEv2 common
text, Unicode lyrics, multiple artwork images, type changes/reordering,
unrelated metadata, unchanged audio and exact restoration. APEv2 binary cover
entries are excluded from the text editor. The application records image order
in a private tag for ID3/APEv2; external players may ignore that order. M4A
still supports JPEG/PNG front-cover images without distinct picture types.
Actual Monkey's Audio/APE files have not been exercised: WavPack tests cover
the shared APEv2 path, not all APE container behaviour.

## Storage and recovery

Queued writes preflight source versions, source/destination/backup mount
identities, current locks, companion/sidecar state and available space. Full
originals are backed up before edits. Mutagen changes tags on a temporary copy;
compressed audio packet hashes must match before publication. No audio is
re-encoded. Moves copy into verified destination staging files, publish without
replacing an existing name, verify related destinations, then remove verified
unchanged sources. File fsync and supported directory fsync are used. When
hard links are unavailable, exclusive destination copying retains an owned
staging file and partial-destination recovery journal.

**Recovery** lists interrupted operations, with explicit inspection before
resume, restoration or mounted-storage revalidation. Resume/restore runs in
the shared queue under the same writer lock. Complete file hashes and known
ownership/prefixes distinguish recoverable partial destinations from external
changes. Revalidation checks known contents before accepting current mount
identities; it does not accept arbitrary changed media. After reconnecting,
inspect/revalidate existing journals and rescan before new work. Registering a
changed library identity is a separate confirmed action, not automatic trust.
Legacy journals support guarded restoration rather than the new resume flow.

Batches remain per-file, not all-or-nothing. A later failure can leave earlier
files completed. Recovery preserves the journal and backups; use Queue status
and Recovery before retrying. Backup removal, mount failures and unknown
external contents can require manual intervention. There is a narrow crash
window between exclusive destination creation and journalling its ownership:
an unrecognised destination is refused rather than deleted. Filesystems may
reject directory syncing or acknowledge writes before hardware persistence;
no universal power-loss/SMB durability guarantee is claimed. Physical shares,
case-only names, permissions and power loss require disposable-volume testing.
