# Music Manager 4C — artwork and lyrics

Development starts at `d8a1493` on `pre`. The existing library selection,
queue, write planning, complete-file backups, audio packet verification and
persistent restoration remain the processing foundation.

The first milestone adds content-addressed artwork previews and individual
image operations, Unicode/LRC validation, read-only enrichment reports, provider
extensions and journalled sidecars. Local MP3, FLAC, M4A, Ogg and Opus tests cover
multiple image preservation/order, exact undo, unchanged audio, Unicode and
enhanced LRC, explicit sidecar replacement, interruption recovery, locks and
read-only offline/online-provider fixtures. Dedicated interfaces follow in the
next milestone. No real collection is used for these tests.
