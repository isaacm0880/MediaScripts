# Development status — Phase 6 Media Downloader in progress

Branch pre; starting commit a2eeada. Phase 5 is complete. Current issue #4
renumbers Downloader as Phase 6, AI as Phase 7; Docker is deferred. Do not
start AI, Docker or merge main. Preserve existing media/configuration.

Read current issue #4 and DEVELOPMENT_STATUS.md. Reviewed Parabolic stable
2026.5.0 (2026-05-24), README, DownloadOptions and PreferencesDialog/controller
at that tag. Preferences comparison will be recorded in docs/downloader.md.
Installed yt-dlp is 2026.11.23; FFmpeg/ffprobe and desktop notification/secret
service tools exist. aria2c is absent. Do not update system-managed packages.

Planned working milestones:
1. Guarded yt-dlp metadata/playlist analysis, safe format/filename plans,
   persistent settings and secure credential references; offline tests.
2. Real download/post-processing, shared persistent concurrent queue lane,
   progress, pause/resume/recovery, archive and no-overwrite publication.
3. Dedicated responsive Downloader UI/settings/history/workflows, KDE launcher,
   safe tool handoffs and isolated dependency updating.
4. Focused/live permitted-content checks, ONE full regression at completion,
   installed browser checks, final audit, byte-verified install and issue update.

All development tests must use disposable footage/offline yt-dlp fixtures or
explicit permitted public test content. Never read real media/browser profiles
or real credentials during tests. No placeholder/simulated production downloads.
Keep this file concise and update exact commits/tests after each milestone.

Milestone 1 foundation implemented: guarded/pinned yt-dlp HTTP transport,
playlist metadata persistence, desktop-secret references, memory-only cookies,
redacted metadata/logs, constrained filename templates and format planner.
Focused tests: 4 passed (test_downloader.py). Actual local HTTP and blocked
redirect tested. No real credentials/profile access. Queue/UI not connected yet.

Milestone 2 implemented: real native yt-dlp transfers and local FFmpeg outputs,
shared concurrent download lane, live byte/speed/ETA/stage progress, network
pause/resume, cancel/retry, durable checkpoints, archive checks, no-overwrite
atomic bundles and checksum-verified publication recovery. Targeted Downloader
suite: 7 passed, including real queued HTTP video/FLAC, pause/cancel/retry,
archive and external-modification recovery refusal. Existing queue: 4 passed,
1 optional VA-API skip. UI and isolated updater are connected but browser,
advanced extras/workflows, documentation and final regression remain underway.

Milestone 3 connected the original responsive New/Queue/History/Settings UI,
shared default folders, KDE launcher, handoffs, reusable workflows and staged
isolated updater. Targeted suite: 10 passed. Browser passed desktop/narrow,
clipboard, real format preview/queued transfer, settings, history/logs; repeated
against separately installed yt-dlp 2026.12.12 runtime, also passed. Native system
yt-dlp remains 2026.11.23. Actual aria2c 1.37 HTTP transfer passed using a package
extracted only under /tmp. Permitted live Blender trailer MOV → MKV passed full
decode (33.002s; H.264/AAC; 11,054,555 bytes), temporary files removed. Initial
OGG trailer attempt exposed generic yt-dlp audio-only classification; not claimed
as working video inference. No wallet/profile or real collection accessed.
README/installer/guide updated. Final audit/regression/installed verification next.
