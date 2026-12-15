# Dashboard module registry (Phase 8A)

`lib/dashboard/modules.json` is the shipped catalogue. `lib/tool_registry.py`
validates it at startup. IDs are persistent identifiers in URLs, queue history,
saved presets and export settings: **never rename or reuse an existing ID**.
Keep compatibility definitions when consolidating a page.

The dashboard builds its cards, categories, selector, iframe routes and folder
controls from the catalogue. The server derives its accepted tool IDs, upload
transport groups and workspace pages from it. Existing processing adapters stay
in place; their configuration files, queues and special validation are unchanged.
`GET /registry.json` exposes definitions plus read-only dependency results.
Dependency results reuse `system_info` executable/package/model checks; they do
not execute inference, download weights, or prove hardware/feature availability.
Missing dependencies do not hide tools. Card tooltips report known prerequisites;
Settings retains the fuller dependency/hardware diagnostic. Optional runtimes
and model-specific checks still belong to their existing workspaces.

## Add a first-party workspace

Add **one entry** to the `modules` list, plus its own page and Python backend.
No edits to unrelated tools, dashboard navigation or route tables are needed.
For example (replace the example names with your implementation):

```json
{
  "id": "media-inspector",
  "name": "Media Inspector",
  "description": "Inspect a local file before processing.",
  "icon": "M3 4h18v16H3z",
  "category": "video",
  "navigation": true,
  "view": "iframe",
  "url": "/media-inspector/",
  "adapter": "workspace",
  "backend": "media_inspector",
  "page": "media_inspector.html",
  "route": true,
  "queue": false,
  "export_folder": false,
  "dependencies": [
    {"kind": "command", "name": "ffprobe", "optional": false},
    {"kind": "command", "name": "kdialog", "optional": true}
  ]
}
```

Create `lib/dashboard/media_inspector.html` and
`lib/dashboard/media_inspector.py`. The backend implements `api(data) -> dict`;
the page sends JSON to relative `api`, e.g. action `inspect`. All requests retain
the existing loopback Host/Origin checks and per-tool lock. Backend code is
responsible for validating its own inputs and review/confirmation requirements.
Do not trust filenames, options or output paths received from the browser.

For a queued workspace, set `queue` and `export_folder` to `true`, then implement
`process(data, work, progress) -> {"output": absolute_path}`. Sending action
`enqueue` with an absolute local `path` uses the existing destination/picker and
shared queue. The worker receives a private output workspace. Write the finished
result inside `work` and return its path; the queue publishes it without
silently replacing existing files. `progress(percent)` emits progress. Do not
publish directly, reimplement recovery, or write into the original media file.
Existing cancellation uses the isolated worker process group. Shared job status
is available at `/convert/status/<job-id>` and history at `/queue/api`.
These simple contracts do not replace specialized existing review protocols.

The extension-contract test adds only a definition/page/backend to a disposable
installation and exercises routes, missing dependencies, settings, real queued
fixture processing, saved presets and restart persistence:

```sh
python -m unittest tests.test_tool_registry
```

## Definition format (schema version 1)

The root contains exactly `schema_version: 1`, `categories` and `modules`.
Categories have unique `id`, `name` and `color` (`#RRGGBB`). Array order controls
category/card order. IDs match `[a-z][a-z0-9_-]*`.

Required module fields: `id`, `name`, `description`, `icon` (may be empty),
`url` (exactly `/<id>/`), `adapter`, and `view`. Unknown fields, duplicate IDs,
invalid types, unsafe page paths and invalid alias targets fail startup with
`ValueError: Module registry <context>: <reason>`.

Optional fields:

| Field | Meaning |
| --- | --- |
| `category`, `navigation` | Category ID and home-card/selector inclusion; navigation requires a concrete view and a registered route. |
| `selector` | Additional selector label for a non-card utility, e.g. Queue or Settings. |
| `route` | Accept the tool's HTTP namespace; false for folder-only compatibility entries. |
| `queue` | Backend supports queued processing; does not replace its own safety validation. |
| `export_folder`, `folder_order` | Add a persistent folder key; optional nonnegative display order. Existing keys/order are retained. |
| `backend`, `page` | Workspace Python module name and local HTML filename. Required for `workspace`. |
| `assets` | Map local asset names to shipped local filenames (currently JavaScript). |
| `serve` | Delegate other workspace GET endpoints to backend `serve(handler, endpoint)`. |
| `dependencies` | List of `{kind, name, optional}`; kinds `command`, `python`, or `model` (currently `u2net`). Defaults to empty. |
| `alias` | An `alias` view targets a concrete tool's ID; chains/cycles are rejected. |
| `redirect` | Redirect its bare URL to the dashboard hash; legacy APIs stay active. |
| `handoff` | Existing iframe controller: `accept` calls `acceptFile(path)`; `load`/`analyse` populate `#path` and click that button. |
| `pause` | Call optional `pauseStudio()` when leaving an iframe. |
| `exporter` | Include in existing export/batch/handoff lists; use only with compatible file input controls. |
| `transport` | Existing `media`/`video` upload/probe adapter group. Omit for new simple workspaces. |

Boolean flags default to false. Views: `iframe`, `utility`, `alias`, `internal`.
Adapters: `workspace` for the contract above; `frameconvert`, `framecut`, `media`,
`desktop`, `internal` retain existing special integrations. Generic workspaces
are the extension path; those compatibility adapters are not interchangeable
plugin APIs. Preserve existing legacy alias initialization (PNG options, square
cropping, Resolve preset) when changing the shared dashboard.

This is a trusted first-party catalogue, loaded from a fixed shipped path at
startup. It is **not** external plugin discovery, hot loading, enable/disable,
installation/removal, or a sandbox for untrusted Python. Install source updates
and restart the dashboard after registration changes. No automatic model or
runtime installation occurs. Phase 8B could add persistent user enable/disable
controls while retaining definitions, settings, history and queued jobs.
