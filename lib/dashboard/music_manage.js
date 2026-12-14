/* Organisation, preferences, drafts and recovery share the existing Music APIs. */
(() => {
  const root = el("section");
  root.id = "manageWorkspace";
  root.hidden = true;
  root.style.margin = "14px";
  const style = el("style");
  style.textContent =
    "#manageWorkspace{overflow-wrap:anywhere}#manageWorkspace pre,#dialog pre{white-space:pre-wrap;overflow-wrap:anywhere;max-width:100%}#manageWorkspace input,#manageWorkspace select,#manageWorkspace textarea{max-width:100%;box-sizing:border-box}#enrichWorkspace pre{white-space:pre-wrap;overflow-wrap:anywhere}";
  document.head.append(style);
  document.querySelector("main").before(root);
  let metadataDocument = null,
    metadataTimer = null,
    saving = Promise.resolve(),
    view = 0;
  function button(text, fn) {
    const b = el("button", text);
    b.onclick = () => {
      b.disabled = true;
      work(fn).finally(() => (b.disabled = false));
    };
    return b;
  }
  function input(parent, name, type = "text", value = "") {
    const label = el("label", name),
      node = el(type === "textarea" ? "textarea" : "input");
    if (type !== "textarea") node.type = type;
    if (type === "checkbox") node.checked = !!value;
    else node.value = value;
    node.setAttribute("aria-label", name);
    label.append(node);
    parent.append(label);
    return node;
  }
  function select(parent, name, options, value) {
    const label = el("label", name),
      node = el("select");
    node.setAttribute("aria-label", name);
    for (const [v, t] of options) node.add(new Option(t, v));
    if (value !== undefined) node.value = value;
    label.append(node);
    parent.append(label);
    return node;
  }
  function close() {
    view++;
    root.hidden = true;
    document.querySelector("main").hidden = false;
  }
  function open(title) {
    window.musicEnrich?.close();
    view++;
    root.replaceChildren();
    root.hidden = false;
    document.querySelector("main").hidden = true;
    const nav = el("div", undefined, "row");
    nav.append(
      button("Back to library", close),
      button("Organisation workspace", organisation),
      button("Preferences workspace", preferences),
      button("Draft recovery", drafts),
      button("Operation recovery", recovery),
    );
    root.append(nav, el("h1", title));
    return view;
  }
  function dump(data) {
    return el("pre", JSON.stringify(data, null, 2));
  }
  function download(data, name) {
    const blob = URL.createObjectURL(
        new Blob([JSON.stringify(data, null, 2)], { type: "application/json" }),
      ),
      a = el("a");
    a.href = blob;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(blob), 1000);
  }
  function metadataValue() {
    return {
      paths: [...selected],
      draft: { ...draft },
      organisation: {
        template: $("template").value,
        regex: $("regex").value,
        replacement: $("replacement").value,
        extract: $("extract").value,
      },
    };
  }
  function saveMetadata() {
    clearTimeout(metadataTimer);
    metadataTimer = setTimeout(() => {
      saving = saving
        .then(async () => {
          metadataDocument = await call("draft_save", {
            key: "metadata",
            value: metadataValue(),
          });
        })
        .catch((e) => say(e.message));
    }, 250);
  }
  async function flushMetadata() {
    clearTimeout(metadataTimer);
    await saving;
    metadataDocument = await call("draft_save", {
      key: "metadata",
      value: metadataValue(),
    });
    return metadataDocument;
  }
  async function applyMetadata(document) {
    if (!document.value) return;
    if (document.missing?.length) {
      selected = new Set();
      draft = {};
      await load();
      say(
        "Saved draft contains moved or missing paths. Its content is preserved in Draft recovery for inspection; select the current files before a new edit.",
      );
      return;
    }
    selected = new Set(document.value.paths || []);
    draft = { ...document.value.draft };
    for (const key of ["template", "regex", "replacement", "extract"])
      $(key).value = document.value.organisation?.[key] || "";
    metadataDocument = document;
    await load();
    say(
      document.stale?.length
        ? "Recovered draft has changed sources. Inspect Draft recovery before writing."
        : "Editing draft restored.",
    );
  }
  function reference() {
    return metadataDocument?.value
      ? { draftKey: "metadata", draftRevision: metadataDocument.revision }
      : {};
  }
  async function reviewPlan(result, title) {
    plan = result;
    const body = el("div");
    body.append(
      el(
        "p",
        result.rows.length +
          " files to write · " +
          (result.skipped?.length || 0) +
          " skipped. Inspect all pages before confirming.",
      ),
    );
    const content = el("div");
    content.style.overflow = "auto";
    let offset = 0;
    function draw() {
      content.replaceChildren();
      const table = el("table"),
        head = el("tr");
      for (const text of ["Source", "Destination", "Changes / fallback rules"])
        head.append(el("th", text));
      table.append(head);
      for (const row of result.rows.slice(offset, offset + 50)) {
        const tr = el("tr");
        tr.append(
          el("td", row.path),
          el("td", row.dest),
          el(
            "td",
            JSON.stringify({
              changes: row.changes,
              fallbacks: row.fallbacks,
              companions: row.companions,
            }),
          ),
        );
        table.append(tr);
      }
      content.append(
        table,
        el(
          "p",
          (result.rows.length ? offset + 1 : 0) +
            "–" +
            Math.min(offset + 50, result.rows.length) +
            " of " +
            result.rows.length,
        ),
      );
    }
    const nav = el("div", undefined, "row");
    nav.append(
      button("Previous review page", async () => {
        offset = Math.max(0, offset - 50);
        draw();
      }),
      button("Next review page", async () => {
        if (offset + 50 < result.rows.length) offset += 50;
        draw();
      }),
      button("Export complete review", async () =>
        download(result, "organisation-review.json"),
      ),
    );
    body.append(content, nav);
    if (result.skipped?.length) body.append(el("details"));
    if (result.skipped?.length) {
      const details = body.lastChild;
      details.append(el("summary", "Skipped conflicts"), dump(result.skipped));
    }
    draw();
    modal(title, body);
    $("confirm").hidden = !result.rows.length;
  }
  async function organisation() {
    const version = open("File Organisation"),
      body = el("div");
    root.append(body);
    const scope = select(
      body,
      "Organisation scope",
      [
        ["selection", "Selected tracks / albums"],
        ["matching", "All matching tracks"],
        ["album", "Entire selected album"],
        ["library", "Entire indexed library"],
      ],
      selected.size ? "selection" : "matching",
    );
    const chosenPreset = select(
      body,
      "Organisation preset",
      [["", "Unsaved configuration"]],
      "",
    );
    const name = input(body, "Preset name"),
      template = input(
        body,
        "Filename and folder template",
        "text",
        $("template").value ||
          "{album_artist}/{album}[ ({year})]/{track:02d} - {title}",
      );
    const destination = select(
      body,
      "Destination library root",
      [
        ["", "Each track’s original library root"],
        ...(config.roots || []).map((p) => [p, p]),
      ],
      "",
    );
    const policy = select(
      body,
      "Filename conflict handling",
      [
        ["error", "Stop and review conflicts"],
        ["skip", "Skip conflicting files"],
        ["suffix", "Use a numbered unused name"],
      ],
      "error",
    );
    const fallback = input(
      body,
      "Metadata fallback rules (JSON)",
      "textarea",
      JSON.stringify(
        {
          albumartist: ["artist", "literal:Unknown artist"],
          title: ["filename"],
          album: ["literal:Unknown album"],
        },
        null,
        2,
      ),
    );
    const extraction = input(body, "Batch filename-to-tags regex", "text", "");
    const regex = input(body, "Organisation regex replacement", "text", "");
    const replacement = input(
      body,
      "Organisation replacement text",
      "text",
      "",
    );
    const replacements = input(
      body,
      "Additional regex replacements (JSON)",
      "textarea",
      "[]",
    );
    const companions = input(
      body,
      "Move companion .lrc and .txt files",
      "checkbox",
      true,
    );
    const help = el("details");
    help.append(
      el("summary", "Template syntax"),
      el(
        "p",
        "Use metadata names in braces. Numeric examples: {disc:02d}, {track:03d}. Text formats: :lower, :upper, :title, :slug. Bracketed segments such as [ ({year})] are omitted when raw metadata is missing. Fallback rules try metadata keys in order; literal: prefixes a fixed fallback. Extraction uses Python named groups, e.g. (?P<tracknumber>\\d+) - (?P<title>.+). Nothing moves before reviewed confirmation.",
      ),
    );
    body.append(help);
    let presets = [],
      preview = null,
      previewVersion = 0,
      timer;
    function value() {
      return {
        name: name.value,
        template: template.value,
        targetRoot: destination.value,
        conflict: policy.value,
        fallbacks: JSON.parse(fallback.value || "{}"),
        extract: extraction.value,
        regex: regex.value,
        replacement: replacement.value,
        replacements: JSON.parse(replacements.value || "[]"),
        moveSidecars: companions.checked,
      };
    }
    async function paths() {
      if (scope.value === "selection") {
        if (!selected.size) throw Error("Select tracks first");
        return [...selected];
      }
      if (scope.value === "album") {
        if (!selected.size) throw Error("Select an album track first");
        return (await call("album_selection", { path: [...selected][0] }))
          .paths;
      }
      return (
        await call("selection", {
          query: scope.value === "matching" ? libraryQuery() : {},
        })
      ).paths;
    }
    async function refreshPresets(id = chosenPreset.value) {
      presets = (await call("organisation_presets")).rows;
      chosenPreset.replaceChildren(new Option("Unsaved configuration", ""));
      for (const p of presets) chosenPreset.add(new Option(p.name, p.id));
      chosenPreset.value = id;
    }
    function fill(p) {
      name.value = p.name;
      template.value = p.template;
      destination.value = p.targetRoot || "";
      policy.value = p.conflict || "error";
      fallback.value = JSON.stringify(p.fallbacks || {}, null, 2);
      extraction.value = p.extract || "";
      regex.value = p.regex || "";
      replacement.value = p.replacement || "";
      replacements.value = JSON.stringify(p.replacements || [], null, 2);
      companions.checked = p.moveSidecars !== false;
    }
    chosenPreset.onchange = () => {
      const p = presets.find((p) => p.id === chosenPreset.value);
      if (p) fill(p);
      schedule();
    };
    const presetActions = el("div", undefined, "row");
    presetActions.append(
      button("Save organisation preset", async () => {
        const result = await call("organisation_presets", {
          operation: "save",
          id: chosenPreset.value || undefined,
          preset: value(),
        });
        await refreshPresets(
          result.rows.find((p) => p.name === name.value)?.id,
        );
      }),
      button("Duplicate organisation preset", async () => {
        const result = await call("organisation_presets", {
          operation: "duplicate",
          id: chosenPreset.value,
          preset: { ...value(), name: name.value + " copy" },
        });
        await refreshPresets(result.rows.at(-1).id);
        fill(result.rows.at(-1));
      }),
      button("Delete organisation preset", async () => {
        if (!chosenPreset.value) throw Error("Choose a saved preset");
        await call("organisation_presets", {
          operation: "delete",
          id: chosenPreset.value,
        });
        await refreshPresets("");
      }),
    );
    body.append(presetActions);
    const note = el("p", "Choose a scope and preview the complete operation."),
      previewBox = el("div");
    previewBox.id = "organisationPreview";
    previewBox.style.overflow = "auto";
    body.append(note, previewBox);
    async function previewNow() {
      const token = ++previewVersion,
        selectedPaths = await paths();
      if (!selectedPaths.length) throw Error("No matching tracks");
      const next = await call("plan", {
        paths: selectedPaths,
        changes: {},
        organisation: value(),
      });
      if (version !== view || token !== previewVersion) return;
      preview = next;
      note.textContent =
        next.rows.length +
        " files · " +
        (next.skipped?.length || 0) +
        " skipped. No files changed.";
      previewBox.replaceChildren();
      for (const row of next.rows.slice(0, 100))
        previewBox.append(
          el("p", row.path + " → " + row.dest),
          el(
            "small",
            row.fallbacks?.length
              ? "Fallbacks: " + row.fallbacks.join(", ")
              : "",
          ),
        );
      if (next.rows.length > 100)
        previewBox.append(
          el("p", "The complete paginated review includes every file."),
        );
    }
    function schedule() {
      clearTimeout(timer);
      timer = setTimeout(() => work(previewNow), 400);
    }
    for (const field of [
      template,
      destination,
      policy,
      fallback,
      extraction,
      regex,
      replacement,
      replacements,
      scope,
      companions,
    ])
      field.addEventListener("input", schedule);
    body.append(
      button("Preview organisation", previewNow),
      button("Review organisation", async () => {
        await previewNow();
        if (preview) await reviewPlan(preview, "Review organisation changes");
      }),
      button("Review empty directories", async () => {
        const locations = config.roots?.length
          ? config.roots
          : [
              ...new Set(
                (await call("selection", { query: {} })).paths.map((p) =>
                  p.slice(0, p.lastIndexOf("/")),
                ),
              ),
            ];
        const result = await call("empty_directories", { roots: locations });
        const list = el("div");
        list.append(
          el(
            "p",
            "Only reviewed empty folders below library roots can be removed. Roots, symlinks and folders that become non-empty are protected.",
          ),
        );
        const chosen = [];
        for (const row of result.rows) {
          const check = input(list, row.path, "checkbox", true);
          chosen.push([check, row]);
        }
        list.append(
          button("Confirm removal of selected empty directories", async () => {
            await call("empty_directories", {
              roots: locations,
              directories: chosen.filter(([c]) => c.checked).map(([, r]) => r),
              confirm: true,
            });
            $("dialog").close();
            say("Reviewed empty directories removed.");
          }),
        );
        modal("Confirm empty-directory cleanup", list);
      }),
    );
    await refreshPresets();
  }
  async function preferences() {
    open("Music Preferences");
    config = await call("settings");
    root.append(
      el(
        "p",
        "Preferences remain in the existing Music settings store. Credentials stay in server environment variables and are excluded from imports/exports.",
      ),
    );
    const fields = {};
    for (const [key, label] of [
      ["roots", "Library locations"],
      ["providerPriorities", "Provider priorities"],
      ["countries", "Preferred release countries"],
      ["languages", "Preferred release languages"],
      ["locks", "Default field locks"],
      ["scanExclude", "Ignored folder patterns"],
      ["scanExtensions", "Scanned extensions (blank: all supported)"],
    ])
      fields[key] = input(
        root,
        label,
        "textarea",
        (config[key] || []).join("\n"),
      );
    fields.resolution = select(
      root,
      "Preferred CAA preview resolution",
      [
        ["250", "250 pixels"],
        ["500", "500 pixels"],
        ["1200", "1200 pixels"],
        ["original", "Original"],
      ],
      config.resolution || "500",
    );
    fields.backup = input(
      root,
      "Existing backup directory",
      "text",
      config.backup || "",
    );
    for (const [key, label] of [
      ["retentionDays", "Backup retention days (0 keeps all)"],
      ["scanMinutes", "Periodic scan interval in minutes (0 disables)"],
      ["previewDays", "Preview expiration days"],
      ["draftHistoryLimit", "Persistent undo history limit"],
    ])
      fields[key] = input(root, label, "number", config[key] || 0);
    fields.scanOnStart = input(
      root,
      "Scan configured libraries on startup",
      "checkbox",
      config.scanOnStart,
    );
    const width = input(
      root,
      "Preferred artwork maximum pixels (0: original)",
      "number",
      config.artworkDefaults?.width || 0,
    );
    const format = select(
      root,
      "Preferred artwork format",
      [
        ["original", "Original"],
        ["jpeg", "JPEG"],
        ["png", "PNG"],
        ["webp", "WebP"],
      ],
      config.artworkDefaults?.format || "original",
    );
    const quality = input(
      root,
      "Preferred artwork quality (blank: unchanged)",
      "number",
      config.artworkDefaults?.quality ?? "",
    );
    root.append(
      el(
        "p",
        "Provider ordering applies within supported content types; MusicBrainz and LRCLIB are currently the metadata/lyrics search sources. Fingerprinting remains explicitly opt-in. Artwork imports can use these saved defaults; existing embedded bytes are never transformed just by opening a workspace.",
      ),
    );
    root.append(
      button("Save music preferences", async () => {
        const values = {};
        for (const [key, node] of Object.entries(fields))
          values[key] =
            node.type === "checkbox"
              ? node.checked
              : node.tagName === "TEXTAREA"
              ? node.value
                  .split("\n")
                  .map((s) => s.trim())
                  .filter(Boolean)
              : node.type === "number"
              ? +node.value
              : node.value;
        values.artworkDefaults = {
          width: +width.value || 0,
          format: format.value,
          quality: quality.value === "" ? null : +quality.value,
        };
        config = await call("settings", { values });
        await libraries();
        say("Music preferences saved.");
      }),
      button("Export music preferences", async () =>
        download(await call("settings_export"), "music-preferences.json"),
      ),
      button("Clean expired unreferenced previews", async () =>
        say((await call("preview_cleanup")).message),
      ),
    );
    const file = input(root, "Import music preferences", "file");
    file.accept = ".json,application/json";
    file.onchange = () =>
      work(async () => {
        const item = file.files[0];
        if (!item) return;
        const packageData = JSON.parse(await item.text()),
          review = await call("settings_import", { package: packageData });
        const body = el("div");
        body.append(
          el(
            "p",
            "Review imported values before applying them. Media, drafts and credentials are not part of settings import.",
          ),
          dump(review.settings),
          button("Apply imported preferences", async () => {
            config = await call("settings_import", {
              package: packageData,
              confirm: true,
            });
            await libraries();
            $("dialog").close();
            await preferences();
          }),
        );
        modal("Review preference import", body);
      });
  }
  async function drafts() {
    open("Persistent Draft Recovery");
    const rows = (await call("draft_list")).rows;
    root.append(
      el(
        "p",
        "Drafts retain proposed edits and undo history, not write permission. Changed sources require a rescan and explicit rebase before another complete review.",
      ),
    );
    if (!rows.length) root.append(el("p", "No saved drafts."));
    for (const row of rows) {
      const card = el("section");
      card.append(
        el("h2", row.key),
        el(
          "p",
          new Date(row.updated * 1000).toLocaleString() +
            " · revision " +
            row.revision +
            (row.stale.length ? " · changed sources: " + row.stale.length : ""),
        ),
        dump(row.value),
      );
      card.append(
        button("Open saved draft", async () => {
          const document = await call("draft_load", { key: row.key });
          if (row.key === "metadata") {
            close();
            await applyMetadata(document);
          } else if (row.key === "artwork") {
            close();
            await musicEnrich.artwork(document.value.paths);
          } else if (row.key.startsWith("lyrics:")) {
            close();
            await musicEnrich.lyricEditor([document.value.path]);
          } else if (row.key === "enrichment") {
            close();
            await musicEnrich.reloadDrafts();
            await musicEnrich.review();
          }
        }),
        button("Undo saved draft", async () => {
          await call("draft_undo", { key: row.key });
          await drafts();
        }),
        button("Redo saved draft", async () => {
          await call("draft_redo", { key: row.key });
          await drafts();
        }),
        button("Inspect current metadata", async () => {
          const paths = row.value?.paths || [row.value?.path].filter(Boolean);
          modal(
            "Current metadata and proposed draft",
            dump({
              current: paths.length ? await call("selection", { paths }) : null,
              proposed: row.value,
            }),
          );
        }),
        button("Rebase proposed edits after rescan", async () => {
          const body = el("div");
          body.append(
            el(
              "p",
              "This keeps the proposed edits but accepts current indexed source versions. Rescan first, inspect current metadata, and review every change again before writing.",
            ),
            dump(row.value),
            button("Confirm draft rebase", async () => {
              await call("draft_rebase", { key: row.key, confirm: true });
              $("dialog").close();
              await drafts();
            }),
          );
          modal("Review draft rebase", body);
        }),
        button("Discard saved draft", async () => {
          await call("draft_delete", { key: row.key });
          if (row.key === "metadata") {
            metadataDocument = null;
            draft = {};
          }
          await drafts();
        }),
      );
      root.append(card);
    }
  }
  async function recovery() {
    const version = open("Operation Recovery"),
      all = input(root, "Include completed operations", "checkbox", false),
      content = el("div");
    root.append(content);
    let offset = 0,
      total = 0;
    async function refresh() {
      const result = await call("recovery_list", {
        all: all.checked,
        offset,
        quick: true,
      });
      if (version !== view) return;
      total = result.total;
      content.replaceChildren(
        el(
          "p",
          "Inspect an operation before resuming/restoring. Recovery never silently overwrites unfamiliar files. Revalidation accepts current mounted directories only after known contents match the journal.",
        ),
      );
      if (!result.rows.length)
        content.append(el("p", "No operations require recovery."));
      for (const item of result.rows) {
        const card = el("section");
        card.append(
          el("h2", item.path),
          el("p", item.status + " · " + item.phase + " → " + item.dest),
        );
        if (item.error) card.append(el("p", item.error));
        const details = el("div");
        card.append(
          details,
          button("Inspect operation", async () => {
            const record = (
              await call("recovery_list", { id: item.id, all: true })
            ).rows[0];
            details.replaceChildren(
              dump({
                phase: record.phase,
                problems: record.problems,
                backup: record.backup,
                journal: record.record,
              }),
            );
            for (const [mode, label] of [
              ["resume", "Resume inspected operation"],
              ["restore", "Restore original files"],
              ["revalidate", "Revalidate remounted storage"],
            ])
              details.append(
                button(label, async () => {
                  const review = el("div");
                  review.append(
                    el(
                      "p",
                      mode === "revalidate"
                        ? "Accept the currently mounted directories after checking known file hashes. Unknown file contents are never accepted."
                        : "Review the inspected source, destination and backup before continuing.",
                    ),
                    dump({
                      source: record.path,
                      destination: record.dest,
                      problems: record.problems,
                      phase: record.phase,
                    }),
                    button("Confirm " + mode, async () => {
                      await call("recover", {
                        id: record.id,
                        mode,
                        confirm: true,
                      });
                      $("dialog").close();
                      say(
                        "Recovery queued. Inspect Queue, then refresh recovery.",
                      );
                    }),
                  );
                  modal("Confirm operation " + mode, review);
                }),
              );
          }),
        );
        content.append(card);
      }
    }
    all.onchange = () =>
      work(async () => {
        offset = 0;
        await refresh();
      });
    root.append(
      button("Refresh recovery", refresh),
      button("Previous recovery page", async () => {
        offset = Math.max(0, offset - 100);
        await refresh();
      }),
      button("Next recovery page", async () => {
        if (offset + 100 < total) {
          offset += 100;
          await refresh();
        }
      }),
    );
    const mountPath = input(root, "Storage path to re-register", "text", "");
    root.append(
      button("Inspect current storage identity", async () => {
        const body = el("div");
        body.append(
          el(
            "p",
            "Only configured library/backup directories can be re-registered. Rescan afterward; existing operation journals still require their own content revalidation.",
          ),
          el("p", mountPath.value),
          button("Confirm storage registration", async () => {
            await call("storage_register", {
              path: mountPath.value,
              confirm: true,
            });
            $("dialog").close();
            say("Storage identity registered. Rescan before new plans.");
          }),
        );
        modal("Review storage registration", body);
      }),
    );
    await refresh();
  }
  window.musicManage = {
    organisation,
    preferences,
    drafts,
    recovery,
    saveMetadata,
    flushMetadata,
    reference,
    applyMetadata,
  };
  const saveDraft = button("Save editing draft now", async () => {
    await flushMetadata();
    say("Editing draft saved.");
  });
  $("draftRecovery").after(saveDraft);
  $("settings").onclick = () => work(preferences);
  $("organise").onclick = () => work(organisation);
  $("recovery").onclick = () => work(recovery);
  $("draftRecovery").onclick = () => work(drafts);
  work(async () => {
    metadataDocument = await call("draft_load", { key: "metadata" });
    if (metadataDocument.value) await applyMetadata(metadataDocument);
  });
})();
