# Music Manager 4D

Starting at 5a2d35e on pre, this phase extends the existing Music Manager
without changing the later roadmap phases.

The first milestone implements advanced organisation templates and named
presets, per-file extraction/fallback/conflict previews, companion-file moves,
empty-directory review, and versioned recovery journals. Destinations are
verified before sources are removed. Mount identities and free space are
checked, and recoverable partial copies retain their verified staging files.

Targeted synthetic tests cover ordinary round trips, suffix/skip/error
collisions, template extraction and fallbacks, companion restoration, explicit
empty-folder cleanup, unavailable roots, insufficient space, partial-copy
resume, externally modified destinations, and actual cross-filesystem copying
between temporary directories and /dev/shm.

Preferences, persistent drafts, remaining compatibility improvements and the
final audit follow in later milestones of this same phase.
