/* Dedicated content workspaces. Media changes use the existing reviewed queue. */
(() => {
  const workspace = el("section");
  workspace.id = "enrichWorkspace";
  workspace.hidden = true;
  document.querySelector("main").before(workspace);
  const style = el("style");
  style.textContent =
    "#enrichWorkspace{margin:14px;padding:18px} .enrich-grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:12px}.enrich-card{padding:12px;border:1px solid #465052;border-radius:10px;overflow-wrap:anywhere}.enrich-card img{max-width:100%;max-height:200px;object-fit:contain}.enrich-compare{display:grid;grid-template-columns:1fr 1fr;gap:12px}.enrich-compare img{max-width:100%;max-height:300px;object-fit:contain}.enrich-scroll{overflow:auto;max-height:65vh}.lyric-active{background:#304c39}.lyric-line{display:grid;grid-template-columns:105px 1fr;gap:8px;margin:5px 0}.timing-wave{position:relative;overflow:auto}.timing-wave canvas{display:block;width:100%}.enrich-error{color:#ffc887;white-space:pre-wrap}#enrichWorkspace textarea{min-height:130px} @media(max-width:600px){.enrich-compare{grid-template-columns:1fr}.lyric-line{grid-template-columns:90px 1fr}}";
  document.head.append(style);
  let contextPaths = [],
    active = "",
    cleanup = () => {},
    pending = [],
    scene = 0;
  const lyricDrafts = new Map();
  let pendingSave = Promise.resolve();
  const hydration = call("draft_load", { key: "enrichment" })
    .then((doc) => {
      pending = doc.value?.items || [];
    })
    .catch((e) => say(e.message));
  function savePending() {
    const snapshot = structuredClone(pending);
    pendingSave = pendingSave.then(() =>
      call("draft_save", {
        key: "enrichment",
        value: {
          items: snapshot,
          paths: [...new Set(snapshot.map((i) => i.path))],
        },
      }),
    );
    return pendingSave;
  }
  async function reloadDrafts() {
    await pendingSave;
    const doc = await call("draft_load", { key: "enrichment" });
    pending = doc.value?.items || [];
  }

  const types = [
    [3, "Front cover"],
    [4, "Back cover"],
    [6, "Disc"],
    [5, "Booklet"],
    [8, "Artist"],
    [0, "Other"],
  ];
  const typeName = (n) => types.find((t) => t[0] === n)?.[1] || "Type " + n;
  const stagingTasks = new Set();
  function button(text, fn) {
    const b = el("button", text);
    b.onclick = () => {
      if (b.disabled) return;
      b.disabled = true;
      const task = Promise.resolve()
        .then(() => work(fn))
        .finally(() => {
          b.disabled = false;
          stagingTasks.delete(task);
        });
      if (
        /^(Stage |Move image|Remove individual|Replace individual)/.test(text)
      )
        stagingTasks.add(task);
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
    for (const [v, text] of options) node.add(new Option(text, v));
    if (value !== undefined) node.value = value;
    label.append(node);
    parent.append(label);
    return node;
  }
  function status(parent, text = "") {
    const node = el("p", text);
    node.setAttribute("role", "status");
    parent.append(node);
    return node;
  }
  function close() {
    cleanup();
    cleanup = () => {};
    scene++;
    active = "";
    workspace.hidden = true;
    document.querySelector("main").hidden = false;
  }
  function open(title, paths) {
    cleanup();
    cleanup = () => {};
    scene++;
    contextPaths = [...paths];
    active = title;
    workspace.replaceChildren();
    workspace.hidden = false;
    document.querySelector("main").hidden = true;
    const nav = el("div", undefined, "row");
    nav.append(
      button("Back to library", close),
      button("Artwork workspace", () => artwork(contextPaths)),
      button("Lyrics workspace", () => lyricEditor(contextPaths)),
      button("Batch workspace", () => batch(contextPaths)),
      button("Review staged changes", review),
    );
    workspace.append(nav, el("h1", title));
    return scene;
  }
  async function stage(paths, payload, label) {
    await hydration;
    const response = await call("enrich_stage", { paths, ...payload });
    for (const item of response.items)
      pending.push({ ...item, label, enabled: true, uid: crypto.randomUUID() });
    await savePending();
    say(
      "Staged " +
        response.items.length +
        " improvement(s). Review staged enrichment before writing.",
    );
    return response.items;
  }
  async function review() {
    await hydration;
    await pendingSave;
    await Promise.all([...stagingTasks]);
    open("Staged enrichment review", contextPaths);
    workspace.append(
      el(
        "p",
        "Select individual staged changes. No music or sidecar files change until the final reviewed Confirm write.",
      ),
    );
    if (!pending.length) {
      workspace.append(el("p", "No staged improvements."));
      return;
    }
    const list = el("div");
    workspace.append(list);
    for (const item of pending) {
      const box = input(
        list,
        item.label + " · " + item.path,
        "checkbox",
        item.enabled,
      );
      box.onchange = () => {
        item.enabled = box.checked;
        work(savePending);
      };
      const summary = el("details");
      summary.append(
        el("summary", "Inspect proposed content"),
        el(
          "pre",
          JSON.stringify(
            {
              changes: item.changes,
              art: item.art,
              sidecars: item.sidecars,
              nativeLyrics: item.nativeLyrics,
            },
            null,
            2,
          ),
        ),
      );
      list.append(summary);
    }
    workspace.append(
      button("Remove unchecked drafts", async () => {
        pending = pending.filter((i) => i.enabled);
        await savePending();
        await review();
      }),
      button("Review selected improvements", async () => {
        const items = pending.filter((i) => i.enabled);
        plan = await call("enrich_plan", { items });
        modal(
          "Review artwork, lyrics and sidecars",
          el("pre", JSON.stringify(plan.rows, null, 2)),
        );
        $("confirm").hidden = false;
        const original = $("confirm").onclick;
        const confirm = async () => {
          $("confirm").onclick = original;
          await original();
          if (!$("dialog").open) {
            const ids = new Set(items.map((i) => i.uid));
            pending = pending.filter((i) => !ids.has(i.uid));
            await savePending();
          }
        };
        $("confirm").onclick = confirm;
        $("dialog").addEventListener(
          "close",
          () => {
            if ($("confirm").onclick === confirm)
              $("confirm").onclick = original;
          },
          { once: true },
        );
      }),
    );
  }
  function download(text, name, mime = "text/plain;charset=utf-8") {
    const url = URL.createObjectURL(new Blob([text], { type: mime })),
      a = el("a");
    a.href = url;
    a.download = name;
    a.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  async function artwork(paths, initial = null) {
    if (!paths.length) throw Error("Select tracks or an album first");
    const version = open("Artwork Manager", paths),
      body = el("div");
    const artDocument = await call("draft_load", { key: "artwork" });
    if (version !== scene) return;
    const savedArt =
      JSON.stringify(artDocument.value?.paths) === JSON.stringify(paths)
        ? artDocument.value
        : null;
    let artTimer,
      artSaving = Promise.resolve();
    const cleanImage = (image) =>
      image?.asset
        ? { asset: image.asset, source: image.source, type: image.type }
        : null;
    function rememberArt() {
      clearTimeout(artTimer);
      artTimer = setTimeout(() => work(saveArt), 250);
    }
    async function saveArt() {
      clearTimeout(artTimer);
      const value = {
        paths,
        focus,
        candidate: cleanImage(candidate),
        base: cleanImage(base),
        framing: {
          crop: crop.checked,
          x: x.value,
          y: y.value,
          zoom: zoom.value,
          max: max.value,
          format: format.value,
          quality: quality.value,
          pictureType: pictureType.value,
        },
      };
      artSaving = artSaving.then(() =>
        call("draft_save", { key: "artwork", value }),
      );
      await artSaving;
    }
    workspace.append(body);
    let focus = paths[0],
      offset = 0,
      inventory = null,
      candidate = initial,
      base = initial,
      original = null,
      projected = [];
    const top = el("div", undefined, "row");
    body.append(top);
    const track = select(
      top,
      "Focused artwork track",
      paths.map((p) => [p, p]),
      focus,
    );
    const scope = select(
      top,
      "Apply new artwork to",
      [
        ["focus", "Focused track"],
        ["selection", "All selected tracks"],
        ["album", "Entire album"],
      ],
      "focus",
    );
    body.append(
      el(
        "p",
        "Individual-image edits affect the focused track. Add, replace by type and exports can target the selection or entire album. Original bytes and resolution remain unchanged unless a transformation is requested.",
      ),
    );
    const note = status(body, "Loading artwork…");
    const gallery = el("div", undefined, "enrich-grid"),
      projection = el("div", undefined, "enrich-grid");
    gallery.id = "artGallery";
    projection.id = "artProjection";
    body.append(el("h2", "Embedded and folder artwork"), gallery);
    const galleryNav = el("div", undefined, "row");
    galleryNav.append(
      button("Previous gallery page", async () => {
        offset = Math.max(0, offset - 50);
        await loadGallery();
      }),
      button("Next gallery page", async () => {
        if (offset + 50 < paths.length) {
          offset += 50;
          await loadGallery();
        }
      }),
    );
    body.append(
      galleryNav,
      el("h2", "Staged artwork order for focused track"),
      projection,
    );
    const imports = el("section");
    const importedGallery = el("div", undefined, "enrich-grid");
    body.append(imports, el("h2", "Compare existing and replacement artwork"));
    const file = input(imports, "Import images", "file");
    file.accept = "image/jpeg,image/png,image/webp,image/gif";
    file.multiple = true;
    const imageUrl = input(imports, "Image URL");
    imports.append(
      button("Import URL (online)", async () => {
        choose(await call("art_import_url", { url: imageUrl.value }));
      }),
    );
    imports.append(importedGallery);
    const drop = el("p", "Drop images here or paste an image with Ctrl+V.");
    imports.append(drop);
    async function fromFile(f) {
      if (!f) return;
      if (f.size > 20 * 1024 * 1024)
        throw Error("Maximum artwork size is 20 MiB");
      const data = await new Promise((resolve, reject) => {
        const reader = new FileReader();
        reader.onload = () => resolve(String(reader.result).split(",")[1]);
        reader.onerror = reject;
        reader.readAsDataURL(f);
      });
      const imported = {
        ...(await call("art_prepare", { data, useDefaults: true })),
        source: "Local import: " + f.name,
      };
      choose(imported);
      card(imported, importedGallery);
    }
    file.onchange = () =>
      work(async () => {
        for (const f of file.files) await fromFile(f);
      });
    body.ondragover = (e) => e.preventDefault();
    body.ondrop = (e) => {
      e.preventDefault();
      e.stopPropagation();
      work(async () => {
        for (const f of e.dataTransfer.files)
          if (f.type.startsWith("image/")) await fromFile(f);
      });
    };
    const remoteObservers = [];
    const paste = (e) => {
      const f = [...(e.clipboardData?.items || [])]
        .find((i) => i.type.startsWith("image/"))
        ?.getAsFile();
      if (f) {
        e.preventDefault();
        work(() => fromFile(f));
      }
    };
    document.addEventListener("paste", paste);
    imports.append(
      button("Paste image from clipboard", async () => {
        if (!navigator.clipboard?.read)
          throw Error("Use Ctrl+V to paste an image in this browser");
        for (const item of await navigator.clipboard.read())
          for (const type of item.types)
            if (type.startsWith("image/")) {
              await fromFile(
                new File([await item.getType(type)], "clipboard", { type }),
              );
              return;
            }
        throw Error("Clipboard contains no supported image");
      }),
    );
    cleanup = () => {
      work(saveArt);
      document.removeEventListener("paste", paste);
      for (const observer of remoteObservers) observer.disconnect();
    };
    const compare = el("div", undefined, "enrich-compare"),
      existing = el("div"),
      replacement = el("div");
    compare.id = "artComparison";
    compare.append(existing, replacement);
    body.append(compare);
    const transform = el("section");
    body.append(transform);
    const crop = input(transform, "Square crop", "checkbox", false);
    const x = input(transform, "Crop horizontal framing", "range", 0.5);
    x.min = 0;
    x.max = 1;
    x.step = 0.01;
    const y = input(transform, "Crop vertical framing", "range", 0.5);
    y.min = 0;
    y.max = 1;
    y.step = 0.01;
    const zoom = input(transform, "Crop zoom", "range", 1);
    zoom.min = 1;
    zoom.max = 10;
    zoom.step = 0.1;
    const max = input(
      transform,
      "Maximum pixels (0 preserves resolution)",
      "number",
      config.artworkDefaults?.width || 0,
    );
    max.min = 0;
    max.max = 12000;
    const format = select(
      transform,
      "Artwork output format",
      [
        ["original", "Original"],
        ["jpeg", "JPEG"],
        ["png", "PNG"],
        ["webp", "WebP"],
      ],
      "original",
    );
    const quality = input(
      transform,
      "Compression quality (blank preserves original)",
      "number",
      "",
    );
    max.value = config.artworkDefaults?.width || 0;
    format.value = config.artworkDefaults?.format || "original";
    quality.value = config.artworkDefaults?.quality ?? "";
    quality.min = 1;
    quality.max = 100;
    const pictureType = select(transform, "Artwork type", types, 3);
    for (const node of [crop, x, y, zoom, max, format, quality, pictureType])
      node.addEventListener("change", rememberArt);
    transform.append(button("Save artwork draft now", saveArt));
    transform.append(
      button("Preview crop and compression", async () => {
        if (!base)
          throw Error("Choose an imported or discovered replacement first");
        candidate = {
          ...(await call("art_prepare", {
            asset: base.asset,
            crop: crop.checked
              ? { x: +x.value, y: +y.value, zoom: +zoom.value }
              : null,
            width: +max.value,
            format: format.value,
            quality: quality.value || undefined,
          })),
          source: base.source,
        };
        drawCompare();
        rememberArt();
      }),
    );
    async function targets() {
      return scope.value === "focus"
        ? [focus]
        : scope.value === "selection"
        ? paths
        : (await call("album_selection", { path: focus })).paths;
    }
    transform.append(
      button("Stage additional image", async () => {
        if (!candidate) throw Error("Choose an image first");
        await stage(
          await targets(),
          {
            art: {
              operations: [
                {
                  op: "add",
                  asset: candidate.asset,
                  type: +pictureType.value,
                  newId: crypto.randomUUID(),
                },
              ],
            },
          },
          "Add " + typeName(+pictureType.value),
        );
        await project();
      }),
      button("Stage replacement of this artwork type", async () => {
        if (!candidate) throw Error("Choose an image first");
        await stage(
          await targets(),
          {
            art: {
              operations: [
                {
                  op: "replace_type",
                  asset: candidate.asset,
                  type: +pictureType.value,
                  newId: crypto.randomUUID(),
                },
              ],
            },
          },
          "Replace " + typeName(+pictureType.value),
        );
        await project();
      }),
    );
    const exportName = input(
      transform,
      "Artwork sidecar filename",
      "text",
      "folder.jpg",
    );
    const overwrite = input(
      transform,
      "Back up and replace an existing artwork sidecar",
      "checkbox",
      false,
    );
    transform.append(
      button("Stage artwork file export", async () => {
        const image = candidate || original;
        if (!image) throw Error("Choose an image to export");
        await stage(
          await targets(),
          {
            sidecars: [
              {
                name: exportName.value,
                asset: image.asset,
                kind: "artwork",
                overwrite: overwrite.checked,
              },
            ],
          },
          "Export " + exportName.value,
        );
      }),
    );
    const full = el("details"),
      fullBody = el("div", undefined, "enrich-scroll");
    full.append(el("summary", "Full-resolution preview with zoom"), fullBody);
    body.append(full);
    const scale = input(fullBody, "Preview zoom", "range", 1);
    scale.min = 0.1;
    scale.max = 4;
    scale.step = 0.1;
    const fullImage = el("img");
    fullImage.alt = "Full-resolution artwork";
    let fullWidth = 0;
    fullImage.style.maxWidth = "none";
    fullBody.append(fullImage);
    scale.oninput = () =>
      (fullImage.style.width = (fullWidth || 500) * +scale.value + "px");
    async function showFull(image) {
      const data = await call("art_asset", { asset: image.asset });
      fullWidth = data.width;
      fullImage.src = data.src;
      fullImage.style.width = data.width * +scale.value + "px";
      full.open = true;
    }
    function properties(image) {
      return (
        (image.width || "?") +
        " × " +
        (image.height || "?") +
        " · " +
        (image.format || image.mime || "unknown format") +
        " · " +
        (image.bytes === undefined ? "unknown size" : image.bytes + " bytes") +
        " · " +
        (image.source || "Embedded") +
        " · " +
        typeName(image.type ?? +pictureType.value)
      );
    }
    function imageBox(parent, title, image) {
      parent.replaceChildren(el("h3", title));
      if (!image) return;
      const img = el("img");
      img.src = image.src;
      img.alt = title;
      parent.append(
        img,
        el("p", properties(image)),
        button("Full resolution: " + title, () => showFull(image)),
      );
    }
    function drawCompare() {
      imageBox(existing, "Existing artwork", original);
      imageBox(replacement, "Replacement preview", candidate);
      if (candidate && original)
        replacement.append(
          el(
            "p",
            Math.min(candidate.width, candidate.height) >
              Math.min(original.width, original.height)
              ? "Higher-resolution replacement candidate"
              : "Candidate is not higher resolution than the existing image",
          ),
        );
    }
    function choose(image) {
      candidate = image;
      base = image;
      rememberArt();
      drawCompare();
      note.textContent =
        "Replacement preview loaded. Nothing has been written.";
    }
    function card(image, parent, editable = false, index = 0) {
      const node = el("div", undefined, "enrich-card"),
        img = el("img");
      img.src = image.src;
      img.alt = typeName(image.type || 0);
      node.append(
        img,
        el("p", properties(image)),
        button("Compare this image", async () => {
          original = image;
          drawCompare();
        }),
        button("Use as replacement", async () =>
          choose({
            ...(await call("art_asset", { asset: image.asset })),
            source: image.source,
            type: image.type,
          }),
        ),
        button("Full-size preview", () => showFull(image)),
      );
      const link = el("a", "Extract original image");
      link.href = "/music/";
      link.onclick = (e) => {
        e.preventDefault();
        work(async () => {
          const data = await call("art_asset", { asset: image.asset });
          const a = el("a");
          a.href = data.src;
          a.download =
            "artwork." +
            (data.format === "JPEG" ? "jpg" : data.format.toLowerCase());
          a.click();
        });
      };
      node.append(link);
      if (Math.min(image.width, image.height) < 500)
        node.append(el("p", "Low-resolution artwork", "enrich-error"));
      const locations = image.locations || [];
      if (
        locations.some((location, index) =>
          locations.some(
            (other, j) => j !== index && other.path === location.path,
          ),
        ) ||
        (editable &&
          projected.filter((p) => p.asset === image.asset).length > 1)
      )
        node.append(
          el("p", "Duplicate embedded image occurrence", "enrich-error"),
        );
      if (editable) {
        const type = select(
          node,
          "Type for image " + (index + 1),
          types,
          image.type,
        );
        node.append(
          button("Stage type change", async () => {
            await stage(
              [focus],
              {
                art: {
                  operations: [{ op: "type", id: image.id, type: +type.value }],
                },
              },
              "Change individual picture type",
            );
            await project();
          }),
          button("Move image up", async () => {
            await stage(
              [focus],
              {
                art: {
                  operations: [
                    { op: "move", id: image.id, to: Math.max(0, index - 1) },
                  ],
                },
              },
              "Reorder image",
            );
            await project();
          }),
          button("Move image down", async () => {
            await stage(
              [focus],
              {
                art: {
                  operations: [{ op: "move", id: image.id, to: index + 1 }],
                },
              },
              "Reorder image",
            );
            await project();
          }),
          button("Replace individual image", async () => {
            if (!candidate) throw Error("Choose a replacement preview");
            await stage(
              [focus],
              {
                art: {
                  operations: [
                    {
                      op: "replace",
                      id: image.id,
                      asset: candidate.asset,
                      type: +type.value,
                      newId: crypto.randomUUID(),
                    },
                  ],
                },
              },
              "Replace individual image",
            );
            await project();
          }),
          button("Remove individual image", async () => {
            await stage(
              [focus],
              { art: { operations: [{ op: "remove", id: image.id }] } },
              "Remove individual image",
            );
            await project();
          }),
        );
      }
      parent.append(node);
    }
    async function project() {
      const ops = pending
        .filter((i) => i.enabled && i.path === focus)
        .flatMap((i) => i.art?.operations || []);
      projected = (await call("art_project", { path: focus, operations: ops }))
        .images;
      if (version !== scene) return;
      projection.replaceChildren();
      projected.forEach((image, i) => card(image, projection, true, i));
      if (!projected.length)
        projection.append(el("p", "No embedded images in the staged result"));
    }
    async function loadGallery() {
      inventory = await call("art_inventory", { paths, offset });
      if (version !== scene) return;
      gallery.replaceChildren();
      for (const image of inventory.gallery) card(image, gallery);
      const focused = inventory.tracks.find((t) => t.path === focus);
      original = focused?.images[0] || original;
      note.textContent =
        "Gallery tracks " +
        (offset + 1) +
        "–" +
        Math.min(offset + 50, paths.length) +
        " of " +
        inventory.total +
        ". " +
        inventory.limitations;
      drawCompare();
      await project();
    }
    track.onchange = () =>
      work(async () => {
        focus = track.value;
        offset = Math.floor(paths.indexOf(focus) / 50) * 50;
        await loadGallery();
      });
    const online = el("section");
    body.append(online, el("h2", "Discovered online artwork"));
    online.append(
      el(
        "p",
        "Optional searches send artist/album text or a release ID to the selected provider. Downloads use the local paced cache. Inspect source and licensing before accepting a candidate.",
      ),
    );
    const provider = select(
      online,
      "Artwork provider",
      [
        ["caa", "Cover Art Archive"],
        ["commons", "Wikimedia Commons"],
      ],
      "caa",
    );
    const priorities = config.providerPriorities || [];
    if (
      priorities.includes("commons") &&
      (!priorities.includes("coverartarchive") ||
        priorities.indexOf("commons") < priorities.indexOf("coverartarchive"))
    )
      provider.value = "commons";
    const query = input(online, "Artwork search", "text", "");
    const release = input(online, "MusicBrainz release ID", "text", "");
    const results = el("div", undefined, "enrich-grid");
    online.append(results);
    async function discover() {
      results.replaceChildren();
      const row = (await call("selection", { paths: [focus] })).first;
      if (!query.value)
        query.value = [
          ...(row.tags.artist || []),
          ...(row.tags.album || []),
        ].join(" ");
      const currentSize = original
        ? Math.min(original.width, original.height)
        : 0;
      async function show(images) {
        const observer = new IntersectionObserver((entries) => {
          for (const entry of entries)
            if (entry.isIntersecting) {
              observer.unobserve(entry.target);
              call("art_import_url", { url: entry.target.dataset.url })
                .then((image) => {
                  if (version === scene) {
                    entry.target.src = image.src;
                    entry.target.alt = "Discovered artwork thumbnail";
                  }
                })
                .catch(() => {
                  entry.target.alt = "Thumbnail unavailable; use full preview";
                });
            }
        });
        remoteObservers.push(observer);
        for (const pic of images) {
          const node = el("div", undefined, "enrich-card");
          const thumbnail = el("img");
          thumbnail.alt = "Artwork thumbnail";
          thumbnail.dataset.url = (
            pic.thumbnail ||
            (config.resolution === "original"
              ? pic.image
              : pic.thumbnails?.[config.resolution || "500"]) ||
            pic.thumbnails?.["250"] ||
            pic.thumbnails?.small ||
            pic.image
          ).replace("http:", "https:");
          node.append(thumbnail);
          observer.observe(thumbnail);
          node.append(
            el(
              "p",
              (pic.title || pic.types?.join(" / ") || "Artwork") +
                " · " +
                (pic.source || "Cover Art Archive"),
            ),
            el(
              "p",
              (pic.width
                ? pic.width + " × " + pic.height
                : "Resolution available after preview") +
                " · " +
                (pic.mime || "format after preview") +
                " · " +
                (pic.bytes ?? "unknown") +
                " bytes",
            ),
            el(
              "p",
              pic.license
                ? pic.license + " · " + pic.attribution
                : "Source: " + (pic.sourceUrl || pic.image),
            ),
            el(
              "p",
              pic.width && Math.min(pic.width, pic.height) > currentSize
                ? "Higher-resolution option"
                : "Inspect full-size candidate",
            ),
          );
          if (pic.sourceUrl) {
            const link = el("a", "Source and licence");
            link.href = pic.sourceUrl;
            link.target = "_blank";
            link.rel = "noopener";
            node.append(link);
          }
          node.append(
            button("Download and compare candidate", async () =>
              choose({
                ...(await call("art_import_url", {
                  url: pic.image.replace("http:", "https:"),
                })),
                type: pic.back ? 4 : pic.front ? 3 : 0,
                source: pic.source || "Cover Art Archive",
              }),
            ),
          );
          results.append(node);
        }
      }
      if (provider.value === "commons")
        await show((await call("commons_art", { query: query.value })).images);
      else {
        const id = release.value || row.tags.musicbrainz_albumid?.[0];
        if (id) await show((await call("artwork", { id })).images);
        else
          for (const candidate of (
            await call("search", { kind: "release", query: query.value })
          ).releases || [])
            results.append(
              button(
                "Discover " +
                  candidate.title +
                  " · search relevance " +
                  candidate.score,
                async () =>
                  show((await call("artwork", { id: candidate.id })).images),
              ),
            );
      }
      if (!results.children.length)
        results.append(el("p", "No artwork candidates found."));
    }
    online.prepend(
      button("Find artwork and higher-resolution options (online)", discover),
    );
    await loadGallery();
    if (savedArt && !initial) {
      const f = savedArt.framing || {};
      for (const [key, node] of Object.entries({
        x,
        y,
        zoom,
        max,
        format,
        quality,
        pictureType,
      }))
        if (f[key] !== undefined) node.value = f[key];
      crop.checked = !!f.crop;
      for (const key of ["base", "candidate"]) {
        const image = savedArt[key];
        if (image) {
          const restored = {
            ...(await call("art_asset", { asset: image.asset })),
            source: image.source,
            type: image.type,
          };
          if (key === "base") base = restored;
          else candidate = restored;
        }
      }
      drawCompare();
      note.textContent =
        "Artwork preview draft restored. Review before staging.";
    }
    if (initial) choose(initial);
  }
  function stamp(seconds) {
    const ms = Math.round(Number(seconds) * 1000);
    if (ms < 0) return "-" + stamp(-seconds);
    return (
      String(Math.floor(ms / 60000)).padStart(2, "0") +
      ":" +
      String(Math.floor(ms / 1000) % 60).padStart(2, "0") +
      "." +
      String(ms % 1000).padStart(3, "0")
    );
  }
  function serialize(model) {
    return [
      ...model.metadata.filter((m) => !m.toLowerCase().startsWith("[offset:")),
      ...model.lines.map(
        (row) =>
          (row.time === null ? "" : "[" + stamp(row.time) + "]") +
          (row.words.length
            ? (row.prefix || "") +
              row.words.map((w) => "<" + stamp(w.time) + ">" + w.text).join("")
            : row.content),
      ),
    ].join("\n");
  }
  async function lyricEditor(paths, initial = null) {
    if (!paths.length) throw Error("Select a track first");
    const version = open("Lyrics & Timing Manager", paths),
      path = paths[0],
      data = await call("lyrics_read", { path });
    if (version !== scene) return;
    const body = el("div");
    workspace.append(body);
    const track = select(
      body,
      "Lyrics track",
      paths.map((p) => [p, p]),
      path,
    );
    track.onchange = () =>
      work(() =>
        lyricEditor([track.value, ...paths.filter((p) => p !== track.value)]),
      );
    body.append(
      el(
        "p",
        "Edit plain text or LRC locally. Embedded lyrics and sidecars are staged separately. Portable LRC and optional native ID3 language frames are separate reviewed changes. Frame-based SYLT remains read-only.",
      ),
    );
    const compare = el("div", undefined, "enrich-compare"),
      old = el("div"),
      replacement = el("div");
    compare.append(old, replacement);
    body.append(compare);
    old.append(
      el("h2", "Existing lyrics"),
      el("pre", "Embedded plain: " + (data.plain || "(none)")),
      el("pre", "Embedded synchronised: " + (data.synced || "(none)")),
    );
    if (data.sidecar !== null) old.append(el("details")); // Show the independent sidecar source explicitly.
    if (data.sidecar !== null) {
      const details = old.lastChild;
      details.append(
        el("summary", "Existing .lrc sidecar"),
        el("pre", data.sidecar),
      );
    }
    let candidate = initial;
    function showCandidate(value) {
      candidate = value;
      replacement.replaceChildren(el("h2", "Suggested replacement"));
      if (!value) return;
      replacement.append(
        el(
          "p",
          (value.instrumental
            ? "Instrumental"
            : value.syncedLyrics
            ? "Synchronised LRC"
            : "Plain lyrics") +
            " · " +
            (value.artistName || "") +
            " · " +
            (value.trackName || ""),
        ),
        el("pre", value.syncedLyrics || value.plainLyrics || "(Instrumental)"),
      );
      replacement.append(
        button("Use suggested plain lyrics", async () => {
          if (value.plainLyrics !== null && value.plainLyrics !== undefined)
            plain.value = value.plainLyrics;
          instrumental.checked = !!value.instrumental;
          changed();
        }),
        button("Use suggested synchronised lyrics", async () => {
          if (value.syncedLyrics) synced.value = value.syncedLyrics;
          instrumental.checked = !!value.instrumental;
          changed();
        }),
      );
    }
    const plain = input(body, "Plain lyrics", "textarea", data.plain);
    const synced = input(
      body,
      "Synchronised LRC",
      "textarea",
      data.synced || data.sidecar || "",
    );
    const instrumental = input(
      body,
      "Instrumental",
      "checkbox",
      data.instrumental,
    );
    const lyricKey = "lyrics:" + path;
    let lyricDocument = await call("draft_load", { key: lyricKey });
    const cached = lyricDocument.value || lyricDrafts.get(path);
    if (cached) {
      plain.value = cached.plain;
      synced.value = cached.synced;
      instrumental.checked = cached.instrumental;
    }
    const tools = el("div", undefined, "row");
    body.append(tools);
    const importFile = input(tools, "Import TXT or LRC", "file");
    importFile.accept = ".txt,.lrc,text/plain";
    const errors = el("p", "", "enrich-error");
    errors.id = "lyricErrors";
    body.append(errors);
    let parsed = { lines: [], metadata: [], errors: [] },
      parseVersion = 0,
      lineIndex = 0,
      history = lyricDocument.history || [],
      future = lyricDocument.future || [],
      last = snapshot();
    function snapshot() {
      return {
        plain: plain.value,
        synced: synced.value,
        instrumental: instrumental.checked,
      };
    }
    let lyricTimer = null,
      lyricSaving = Promise.resolve();
    function lyricPayload() {
      return {
        key: lyricKey,
        value: { ...snapshot(), path },
        history: history.map((state) => ({ ...state, path })),
        future: future.map((state) => ({ ...state, path })),
      };
    }
    async function flushLyrics() {
      clearTimeout(lyricTimer);
      await lyricSaving;
      lyricDocument = await call("draft_save", lyricPayload());
      return lyricDocument;
    }
    function remember() {
      lyricDrafts.set(path, snapshot());
      clearTimeout(lyricTimer);
      lyricTimer = setTimeout(() => {
        lyricSaving = lyricSaving
          .then(() => call("draft_save", lyricPayload()))
          .then((doc) => {
            lyricDocument = doc;
          })
          .catch((e) => say(e.message));
      }, 250);
    }
    function changed() {
      history.push(last);
      if (history.length > (config.draftHistoryLimit || 100)) history.shift();
      last = snapshot();
      future = [];
      remember();
      work(validate);
    }
    function restore(state) {
      plain.value = state.plain;
      synced.value = state.synced;
      instrumental.checked = state.instrumental;
      last = snapshot();
      remember();
      work(validate);
    }
    tools.append(
      button("Use plain lines for synchronisation", async () => {
        synced.value = plain.value;
        changed();
        await validate();
      }),
      button("Undo lyrics edit", async () => {
        if (history.length) {
          future.push(snapshot());
          restore(history.pop());
        }
      }),
      button("Redo lyrics edit", async () => {
        if (future.length) {
          history.push(snapshot());
          restore(future.pop());
        }
      }),
      button("Export TXT", async () => download(plain.value, "lyrics.txt")),
      button("Export LRC", async () => download(synced.value, "lyrics.lrc")),
    );
    plain.oninput = changed;
    synced.oninput = changed;
    instrumental.onchange = changed;
    importFile.onchange = () =>
      work(async () => {
        const f = importFile.files[0];
        if (!f) return;
        if (f.size > 2 * 1024 * 1024)
          throw Error("Maximum lyrics import is 2 MiB");
        const text = (await f.text()).replace(/^\uFEFF/, "");
        if (
          f.name.toLowerCase().endsWith(".lrc") ||
          (await call("lyrics_parse", { text })).timed
        )
          synced.value = text;
        else plain.value = text;
        changed();
      });
    const controls = el("section"),
      playHost = el("div", undefined, "row"),
      waveHost = el("div", undefined, "timing-wave");
    body.append(controls);
    controls.append(el("h2", "Timing preview"), playHost, waveHost);
    const player = $("player"),
      wave = $("wave"),
      playerHome = el("span"),
      waveHome = el("span");
    player.before(playerHome);
    wave.before(waveHome);
    playHost.append(player);
    waveHost.append(wave);
    wave.style.touchAction = "none";
    const markers = el("canvas");
    markers.height = 65;
    markers.style.position = "absolute";
    markers.style.inset = "0";
    markers.style.height = "65px";
    markers.style.touchAction = "none";
    waveHost.append(markers);
    const waveformZoom = input(controls, "Waveform zoom", "range", 1);
    waveformZoom.min = 1;
    waveformZoom.max = 10;
    waveformZoom.step = 0.25;
    const speed = input(controls, "Lyrics playback speed", "number", 1);
    speed.min = 0.25;
    speed.max = 2;
    speed.step = 0.05;
    player.preservesPitch = true;
    speed.onchange = () => {
      player.preservesPitch = true;
      player.playbackRate = Math.max(0.25, Math.min(2, +speed.value || 1));
    };
    const shortcut = input(
      controls,
      "Timestamp shortcut",
      "text",
      config.lyricsShortcut || "F8",
    );
    shortcut.onchange = () =>
      work(async () => {
        config.lyricsShortcut = shortcut.value;
        await saveConfig();
      });
    const autoScroll = input(controls, "Follow active lyric", "checkbox", true);
    const offset = input(controls, "Global offset in seconds", "number", 0);
    offset.step = 0.1;
    controls.append(
      button("Apply global timing offset", async () => {
        await validate();
        const delta = +offset.value;
        if (!Number.isFinite(delta)) throw Error("Invalid timing offset");
        const model = structuredClone(parsed);
        for (const row of model.lines) {
          if (row.time !== null) row.time += delta;
          for (const word of row.words) word.time += delta;
        }
        synced.value = serialize(model);
        changed();
        await validate();
      }),
    );
    const loopStart = input(controls, "First line to loop", "number", 1);
    loopStart.min = 1;
    const loopEnd = input(controls, "Last line to loop", "number", 1);
    loopEnd.min = 1;
    const loop = input(controls, "Loop selected lines", "checkbox", false);
    const timingMode = select(
      controls,
      "Timing markers",
      [
        ["line", "Lines"],
        ["word", "Words"],
      ],
      "line",
    );
    const wordNumber = input(controls, "Word to timestamp", "number", 1);
    wordNumber.min = 1;
    controls.append(
      button("Estimate initial word timings", async () => {
        await validate();
        const model = structuredClone(parsed);
        for (const [i, row] of model.lines.entries()) {
          if (row.time === null || row.words.length || !row.text) continue;
          const parts =
            typeof Intl.Segmenter === "function"
              ? [
                  ...new Intl.Segmenter(undefined, {
                    granularity: "word",
                  }).segment(row.text),
                ].map((s) => s.segment)
              : row.text.match(/\S+\s*|\s+/gu) || [];
          const chunks = [];
          for (const part of parts) {
            if (/^\s+$/u.test(part) && chunks.length)
              chunks[chunks.length - 1] += part;
            else chunks.push(part);
          }
          const end = model.lines[i + 1]?.time ?? duration ?? row.time + 2;
          const step = Math.max(0, end - row.time) / Math.max(1, chunks.length);
          row.prefix = "";
          row.words = chunks.map((text, j) => ({
            text,
            time: row.time + j * step,
          }));
        }
        synced.value = serialize(model);
        timingMode.value = "word";
        changed();
        await validate();
        say("Estimated word timings need manual review against playback.");
      }),
    );
    timingMode.onchange = () => work(validate);
    const lineNumber = input(controls, "Line to timestamp", "number", 1);
    lineNumber.min = 1;
    let duration = data.duration,
      drag = null,
      activeLine = -1;
    const lineList = el("div", undefined, "enrich-scroll");
    lineList.id = "lyricLines";
    body.append(lineList);
    async function validate() {
      const v = ++parseVersion;
      const result = await call("lyrics_parse", { text: synced.value });
      if (v !== parseVersion || version !== scene) return;
      parsed = result;
      errors.textContent =
        result.errors.join("\n") ||
        (result.enhanced ? "Valid enhanced LRC" : "No timing errors");
      lineList.replaceChildren();
      for (const [i, row] of result.lines.entries()) {
        const node = el("div", undefined, "lyric-line");
        node.dataset.line = String(i);
        const time = el("input");
        time.type = "number";
        time.step = ".001";
        time.min = 0;
        time.value = row.time ?? "";
        time.setAttribute("aria-label", "Timestamp for line " + (i + 1));
        time.onchange = () =>
          work(() => setTime(i, time.value === "" ? null : +time.value));
        const words = el("div");
        if (row.words.length)
          for (const [j, word] of row.words.entries()) {
            const b = button(word.text || " ", async () => {
              player.currentTime = Math.max(0, word.time);
              lineNumber.value = i + 1;
              lineIndex = i;
              wordNumber.value = j + 1;
            });
            if (timingMode.value === "word") {
              const stamp = input(
                words,
                "Timestamp for word " + (j + 1) + " of line " + (i + 1),
                "number",
                word.time,
              );
              stamp.step = ".001";
              stamp.min = 0;
              stamp.onchange = () =>
                work(() => setWordTime(i, j, +stamp.value));
            }
            b.dataset.wordTime = word.time;
            words.append(b);
          }
        else
          words.append(
            button(row.text || "(Empty lyric)", async () => {
              if (row.time !== null) player.currentTime = Math.max(0, row.time);
              lineIndex = i;
              lineNumber.value = i + 1;
            }),
          );
        node.append(time, words);
        lineList.append(node);
      }
      markersDraw();
    }
    async function setTime(index, value) {
      const model = structuredClone(parsed),
        row = model.lines[index];
      if (!row) return;
      const previous = row.time ?? value ?? 0;
      row.time = value;
      if (value !== null)
        for (const word of row.words) word.time += value - previous;
      synced.value = serialize(model);
      changed();
      await validate();
    }
    async function setWordTime(index, word, value) {
      const model = structuredClone(parsed);
      if (!model.lines[index]?.words[word])
        throw Error("Estimate or import word timings first");
      model.lines[index].words[word].time = value;
      synced.value = serialize(model);
      changed();
      await validate();
    }
    async function timestampLine() {
      await validate();
      const index = Math.max(
        0,
        Math.min(parsed.lines.length - 1, (+lineNumber.value || 1) - 1),
      );
      if (timingMode.value === "word") {
        const word = Math.max(0, (+wordNumber.value || 1) - 1);
        await setWordTime(index, word, player.currentTime);
        if (word + 1 < parsed.lines[index].words.length) {
          wordNumber.value = word + 2;
          return;
        }
        wordNumber.value = 1;
      } else await setTime(index, player.currentTime);
      lineIndex = Math.min(index + 1, parsed.lines.length - 1);
      lineNumber.value = lineIndex + 1;
    }
    controls.append(
      button("Timestamp line and advance", timestampLine),
      button("Preview edited lyrics", async () => {
        await validate();
        if (parsed.errors.length) throw Error(parsed.errors.join("; "));
        await player.play();
      }),
    );
    function key(e) {
      const parts = shortcut.value
          .toLowerCase()
          .split("+")
          .map((s) => s.trim()),
        code = parts.pop();
      if (
        !e.repeat &&
        e.code.toLowerCase() === code &&
        e.ctrlKey === parts.includes("ctrl") &&
        e.shiftKey === parts.includes("shift") &&
        e.altKey === parts.includes("alt")
      ) {
        e.preventDefault();
        work(timestampLine);
      }
    }
    document.addEventListener("keydown", key);
    function tick() {
      let best = -1,
        bestTime = -Infinity;
      parsed.lines.forEach((row, i) => {
        if (
          row.time !== null &&
          row.time <= player.currentTime &&
          row.time >= bestTime
        ) {
          best = i;
          bestTime = row.time;
        }
      });
      for (const node of lineList.children)
        node.classList.toggle("lyric-active", +node.dataset.line === best);
      if (
        best !== activeLine &&
        best >= 0 &&
        autoScroll.checked &&
        !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName)
      )
        lineList.children[best]?.scrollIntoView({ block: "nearest" });
      activeLine = best;
      if (best >= 0) {
        $("lyric").textContent = parsed.lines[best].text;
        const words = [
          ...lineList.children[best].querySelectorAll("[data-word-time]"),
        ];
        let activeWord = null;
        for (const word of words)
          if (+word.dataset.wordTime <= player.currentTime) activeWord = word;
        for (const word of words)
          word.classList.toggle("lyric-active", word === activeWord);
      }
      if (loop.checked) {
        const start = parsed.lines[(+loopStart.value || 1) - 1]?.time;
        const end = parsed.lines[+loopEnd.value || 1]?.time ?? duration;
        if (start === null || start === undefined || end <= start) {
          loop.checked = false;
          say("Choose timed lines in chronological order to loop");
        } else if (
          !player.paused &&
          (player.currentTime >= end || player.currentTime < start)
        )
          player.currentTime = start;
      }
      markersDraw();
    }
    player.addEventListener("timeupdate", tick);
    let animation = null;
    const onPlay = () => {
      cancelAnimationFrame(animation);
      const advance = () => {
        tick();
        if (!player.paused && version === scene)
          animation = requestAnimationFrame(advance);
      };
      advance();
    };
    const onEnded = () => {
      if (loop.checked) {
        const start = parsed.lines[(+loopStart.value || 1) - 1]?.time;
        if (start !== null && start !== undefined) {
          player.currentTime = Math.max(0, start);
          work(() => player.play());
        }
      }
    };
    player.addEventListener("play", onPlay);
    player.addEventListener("ended", onEnded);
    function timingPoints() {
      return parsed.lines.flatMap((row, i) =>
        timingMode.value === "word"
          ? row.words.map((word, j) => ({
              index: i,
              word: j,
              time: word.time,
              label: i + 1 + "." + (j + 1),
            }))
          : row.time === null
          ? []
          : [{ index: i, time: row.time, label: String(i + 1) }],
      );
    }
    function markersDraw() {
      const zoom = +waveformZoom.value || 1,
        w = Math.max(300, Math.round(waveHost.clientWidth * zoom));
      wave.style.width = w + "px";
      markers.style.width = w + "px";
      if (markers.width !== w) markers.width = w;
      const ctx = markers.getContext("2d");
      ctx.clearRect(0, 0, w, 65);
      timingPoints().forEach((point) => {
        if (!duration) return;
        const x = (point.time / duration) * w;
        ctx.strokeStyle = point.index === activeLine ? "#ffdc8c" : "#c5e7ff";
        ctx.beginPath();
        ctx.moveTo(x, 0);
        ctx.lineTo(x, 65);
        ctx.stroke();
        ctx.fillStyle = "#ffdc8c";
        ctx.fillText(point.label, x + 2, 12);
      });
      if (duration) {
        const x = (player.currentTime / duration) * w;
        ctx.fillStyle = "#ffffff";
        ctx.fillRect(x, 0, 2, 65);
      }
    }
    waveformZoom.oninput = markersDraw;
    markers.onpointerdown = (e) => {
      const box = markers.getBoundingClientRect(),
        x = e.clientX - box.left,
        time = (x / box.width) * duration;
      let nearest = -1,
        distance = 12;
      timingPoints().forEach((point) => {
        const d = Math.abs((point.time / duration) * box.width - x);
        if (d < distance) {
          nearest = point;
          distance = d;
        }
      });
      if (nearest === -1) {
        player.currentTime = Math.max(0, time);
        return;
      }
      drag = { ...nearest, time };
      markers.setPointerCapture(e.pointerId);
    };
    markers.onpointermove = (e) => {
      if (!drag) return;
      const box = markers.getBoundingClientRect();
      drag.time = Math.max(
        0,
        Math.min(duration, ((e.clientX - box.left) / box.width) * duration),
      );
      markersDraw();
      const ctx = markers.getContext("2d");
      ctx.fillStyle = "#ff9e7d";
      ctx.fillRect((drag.time / duration) * markers.width, 0, 3, 65);
    };
    markers.onpointerup = (e) => {
      if (drag) {
        const move = drag;
        drag = null;
        work(() =>
          move.word === undefined
            ? setTime(move.index, move.time)
            : setWordTime(move.index, move.word, move.time),
        );
      }
      if (markers.hasPointerCapture(e.pointerId))
        markers.releasePointerCapture(e.pointerId);
    };
    cleanup = () => {
      remember();
      player.pause();
      player.playbackRate = 1;
      document.removeEventListener("keydown", key);
      player.removeEventListener("timeupdate", tick);
      cancelAnimationFrame(animation);
      player.removeEventListener("play", onPlay);
      player.removeEventListener("ended", onEnded);
      playerHome.replaceWith(player);
      waveHome.replaceWith(wave);
      wave.style.width = "";
      wave.style.touchAction = "";
    };
    controls.append(button("Save lyrics draft now", flushLyrics));
    const save = el("section");
    body.append(save);
    const plainApply = input(
      save,
      "Include embedded plain lyrics",
      "checkbox",
      true,
    );
    const syncApply = input(
      save,
      "Include embedded synchronised LRC",
      "checkbox",
      true,
    );
    const locked = new Set(config.locks || []);
    plainApply.disabled = locked.has("lyrics");
    syncApply.disabled = locked.has("lyrics") || locked.has("syncedlyrics");
    const native = {};
    if (
      data.variants?.plain?.length ||
      data.variants?.synced?.length ||
      /\.(mp3|wav|aiff)$/i.test(path)
    ) {
      const nativeBox = el("details");
      nativeBox.append(el("summary", "Native ID3 language and timing frames"));
      save.append(nativeBox);
      for (const kind of ["plain", "synced"]) {
        const rows = data.variants?.[kind] || [];
        const choose = select(
          nativeBox,
          "Native " + kind + " frame",
          [
            ["", "New language frame"],
            ...rows.map((r) => [
              r.id,
              r.language +
                " · " +
                r.description +
                (r.readOnly ? " (frame timing, read-only)" : ""),
            ]),
          ],
          "",
        );
        const apply = input(
          nativeBox,
          "Write native " + kind + " frame",
          "checkbox",
          false,
        );
        const language = input(
          nativeBox,
          "Native " + kind + " language",
          "text",
          "eng",
        );
        const description = input(
          nativeBox,
          "Native " + kind + " description",
          "text",
          "MediaScripts",
        );
        native[kind] = { choose, apply, language, description };
        apply.disabled = locked.has(
          kind === "plain" ? "lyrics" : "syncedlyrics",
        );
        choose.onchange = () => {
          const row = rows.find((r) => r.id === choose.value);
          if (!row) return;
          language.value = row.language;
          description.value = row.description;
          apply.disabled =
            !!row.readOnly ||
            locked.has(kind === "plain" ? "lyrics" : "syncedlyrics");
          apply.checked = !apply.disabled;
          if (!row.readOnly) {
            (kind === "plain" ? plain : synced).value = row.text;
            (kind === "plain" ? plainApply : syncApply).checked = false;
            changed();
          }
        };
      }
      save.append(
        button("Stage selected native language frames", async () => {
          await flushLyrics();
          const request = {};
          for (const [kind, c] of Object.entries(native)) {
            if (!c.apply.checked || c.apply.disabled) continue;
            request[kind] = {
              id: c.choose.value || null,
              language: c.language.value,
              description: c.description.value,
              text: kind === "plain" ? plain.value : synced.value,
            };
          }
          if (!Object.keys(request).length)
            throw Error("Select a native language frame to write");
          if (request.synced) {
            await validate();
            if (parsed.errors.length) throw Error(parsed.errors.join("; "));
          }
          await stage(
            [path],
            {
              nativeLyrics: request,
              draftKey: lyricKey,
              draftRevision: lyricDocument.revision,
            },
            "Native ID3 language frames",
          );
        }),
      );
    }
    save.append(
      button("Stage embedded lyrics", async () => {
        await flushLyrics();
        if (lyricDocument.stale?.length)
          throw Error(
            "Saved lyrics sources changed; inspect and rebase the draft first",
          );
        await validate();
        if (syncApply.checked && !syncApply.disabled && parsed.errors.length)
          throw Error(parsed.errors.join("; "));
        if (plainApply.checked && !plainApply.disabled)
          await stage(
            [path],
            {
              changes: { lyrics: plain.value ? [plain.value] : [] },
              draftKey: lyricKey,
              draftRevision: lyricDocument.revision,
            },
            "Embedded plain lyrics",
          );
        if (syncApply.checked && !syncApply.disabled)
          await stage(
            [path],
            {
              changes: { syncedlyrics: synced.value ? [synced.value] : [] },
              draftKey: lyricKey,
              draftRevision: lyricDocument.revision,
            },
            "Embedded synchronised lyrics",
          );
        if (
          !locked.has("lyrics") &&
          !locked.has("instrumental") &&
          instrumental.checked !== data.instrumental
        )
          await stage(
            [path],
            { changes: { instrumental: [instrumental.checked ? "1" : "0"] } },
            "Instrumental flag",
          );
      }),
    );
    const sideName = input(
      save,
      "Lyrics sidecar filename",
      "text",
      "{stem}.lrc",
    );
    const sideReplace = input(
      save,
      "Back up and replace an existing lyrics sidecar",
      "checkbox",
      false,
    );
    save.append(
      button("Stage lyrics sidecar", async () => {
        await flushLyrics();
        if (lyricDocument.stale?.length)
          throw Error(
            "Saved lyrics sources changed; inspect and rebase the draft first",
          );
        await validate();
        if (
          parsed.errors.length &&
          sideName.value.toLowerCase().endsWith(".lrc")
        )
          throw Error(parsed.errors.join("; "));
        await stage(
          [path],
          {
            draftKey: lyricKey,
            draftRevision: lyricDocument.revision,
            sidecars: [
              {
                name: sideName.value,
                text: sideName.value.toLowerCase().endsWith(".txt")
                  ? plain.value
                  : synced.value,
                kind: "lyrics",
                overwrite: sideReplace.checked,
              },
            ],
          },
          "Lyrics sidecar " + sideName.value,
        );
      }),
    );
    const lookup = el("section");
    body.append(lookup, el("h2", "LRCLIB candidates"));
    lookup.append(
      el(
        "p",
        "Optional online search sends artist, title and album text to LRCLIB. Duration ranks returned candidates locally. Previewing a result does not accept it.",
      ),
    );
    const artist = input(
      lookup,
      "Lyrics search artist",
      "text",
      (data.tags.artist || []).join(" "),
    );
    const title = input(
      lookup,
      "Lyrics search title",
      "text",
      (data.tags.title || []).join(" "),
    );
    const album = input(
      lookup,
      "Lyrics search album",
      "text",
      (data.tags.album || []).join(" "),
    );
    const length = input(
      lookup,
      "Lyrics search duration",
      "number",
      data.duration,
    );
    const results = el("div", undefined, "enrich-grid");
    lookup.append(results);
    lookup.prepend(
      button("Search LRCLIB (online)", async () => {
        const rows = await call("lyrics", {
          artist_name: artist.value,
          track_name: title.value,
          album_name: album.value,
          duration: +length.value,
        });
        results.replaceChildren();
        for (const result of rows) {
          const card = el("div", undefined, "enrich-card");
          card.append(
            el("h3", result.trackName + " · " + result.artistName),
            el(
              "p",
              (result.instrumental
                ? "Instrumental"
                : result.syncedLyrics
                ? "Synchronised"
                : "Plain") +
                " · " +
                (result.albumName || "") +
                " · " +
                result.duration +
                "s · difference " +
                (result.durationDifference ?? "?") +
                "s",
            ),
            button("Compare lyrics candidate", async () => {
              showCandidate(result);
              replacement.scrollIntoView({ block: "nearest" });
            }),
          );
          results.append(card);
        }
        if (!rows.length)
          results.append(el("p", "No lyrics candidates found."));
      }),
    );
    showCandidate(initial);
    await validate();
    const preview = await call("preview", { path });
    if (version !== scene) {
      await parent.request("studio", {
        action: "release",
        token: preview.token,
      });
      return;
    }
    const oldToken = token;
    token = preview.token;
    current = { path, tags: data.tags };
    duration = preview.duration;
    player.src = "/studio/" + token;
    paintMusicWave(wave, preview.peaks);
    $("now").textContent = (data.tags.title || [path]).join(" / ");
    if (oldToken)
      parent.request("studio", { action: "release", token: oldToken });
    markersDraw();
  }
  async function batch(paths) {
    const version = open("Batch Enrichment", paths),
      body = el("div");
    workspace.append(body);
    body.append(
      el(
        "p",
        "Scans run in Queue and only read music. Suggestions require individual staging, review and final confirmation. Online lookups are optional and may be slow for a whole library.",
      ),
    );
    const scope = select(
      body,
      "Enrichment scope",
      [
        ["selection", "Selected tracks"],
        ["album", "Entire selected album"],
        ["library", "Entire indexed library"],
      ],
      paths.length ? "selection" : "library",
    );
    const low = input(
      body,
      "Low-resolution threshold in pixels",
      "number",
      500,
    );
    low.min = 1;
    low.max = 12000;
    const online = input(
      body,
      "Fetch optional online artwork and lyrics suggestions",
      "checkbox",
      false,
    );
    body.append(
      el(
        "p",
        "Online mode sends artist/title/album text or release IDs to MusicBrainz, Cover Art Archive and LRCLIB. It does not apply returned content.",
      ),
    );
    const reportBox = el("div"),
      note = status(body);
    let reportId = null,
      offset = 0,
      total = 0;
    const filter = select(
      body,
      "Enrichment issue",
      [
        ["", "All tracks"],
        ["missing_artwork", "Missing artwork"],
        ["low_resolution_artwork", "Low-resolution artwork"],
        ["duplicate_artwork", "Duplicate artwork"],
        ["inconsistent_album_artwork", "Inconsistent album artwork"],
        ["missing_lyrics", "Missing lyrics"],
        ["missing_synced_lyrics", "Missing synchronised lyrics"],
      ],
      "",
    );
    const reports = select(
      body,
      "Saved enrichment review",
      [["", "Choose a previous review"]],
      "",
    );
    async function recent() {
      const r = await call("enrichment_reports");
      reports.replaceChildren(new Option("Choose a previous review", ""));
      for (const row of r.rows)
        reports.add(
          new Option(row.count + " tracks · " + row.id.slice(0, 8), row.id),
        );
    }
    reports.onchange = () =>
      work(async () => {
        reportId = reports.value;
        offset = 0;
        await render();
      });
    filter.onchange = () =>
      work(async () => {
        offset = 0;
        await render();
      });
    const scanButton = button("Scan for enrichment", async () => {
      let selectedPaths =
        scope.value === "selection"
          ? paths
          : scope.value === "library"
          ? (await call("selection", { query: {} })).paths
          : paths.length
          ? (await call("album_selection", { path: paths[0] })).paths
          : [];
      if (!selectedPaths.length)
        throw Error("Select tracks or scan an indexed library");
      scanButton.disabled = true;
      try {
        const key = (
          await call("enrichment_scan", {
            paths: selectedPaths,
            online: online.checked,
            low: +low.value,
          })
        ).job;
        while (version === scene) {
          const job = (
            await parent.request("queue", { action: "list" })
          ).jobs.find((j) => j.id === key);
          if (!job) throw Error("Scan history was cleared");
          note.textContent =
            "Enrichment " +
            job.status +
            " · " +
            selectedPaths.length +
            " selected tracks";
          if (job.status === "completed") {
            reportId = job.result.review;
            offset = 0;
            await recent();
            reports.value = reportId;
            await render();
            break;
          }
          if (["failed", "cancelled", "interrupted"].includes(job.status))
            throw Error(job.error || job.status);
          await new Promise((resolve) => setTimeout(resolve, 300));
        }
      } finally {
        scanButton.disabled = false;
      }
    });
    body.append(scanButton, reportBox);
    const nav = el("div", undefined, "row");
    nav.append(
      button("Previous enrichment page", async () => {
        offset = Math.max(0, offset - 100);
        await render();
      }),
      button("Next enrichment page", async () => {
        if (offset + 100 < total) {
          offset += 100;
          await render();
        }
      }),
    );
    body.append(nav);
    async function render() {
      if (!reportId) return;
      const result = await call("enrichment_report", {
        id: reportId,
        offset,
        issue: filter.value,
      });
      if (version !== scene) return;
      total = result.total;
      reportBox.replaceChildren();
      note.textContent =
        "Review " +
        (total ? offset + 1 : 0) +
        "–" +
        Math.min(offset + 100, total) +
        " of " +
        total +
        " tracks. No suggestions are accepted automatically.";
      for (const row of result.rows) {
        const card = el("section");
        card.append(
          el("h2", row.path),
          el("p", row.issues.join(" · ") || "No issues found"),
        );
        if (row.errors.length)
          card.append(el("p", row.errors.join("\n"), "enrich-error"));
        card.append(
          button("Manage artwork for this track", () => artwork([row.path])),
          button("Manage lyrics for this track", () => lyricEditor([row.path])),
        );
        for (const proposal of row.suggestions) {
          const node = el("div", undefined, "enrich-card");
          node.append(
            el(
              "p",
              (proposal.source || "Local suggestion") +
                " · " +
                (proposal.kind === "lyrics"
                  ? proposal.instrumental
                    ? "Instrumental"
                    : proposal.syncedLyrics
                    ? "Synchronised lyrics"
                    : "Plain lyrics"
                  : proposal.types?.join(" / ") || "Artwork"),
            ),
            el("p", proposal.note || ""),
          );
          if (proposal.kind === "lyrics")
            node.append(
              button("Preview suggested lyrics", () =>
                lyricEditor([row.path], proposal),
              ),
            );
          else if (proposal.kind === "art_operation")
            node.append(
              button("Stage duplicate image removal", () =>
                stage(
                  [row.path],
                  { art: { operations: [{ op: "remove", id: proposal.id }] } },
                  "Remove duplicate embedded image",
                ),
              ),
            );
          else
            node.append(
              button("Preview suggested artwork", async () =>
                artwork(
                  [row.path],
                  proposal.asset
                    ? {
                        ...(await call("art_asset", { asset: proposal.asset })),
                        source: proposal.source,
                        type: proposal.type,
                      }
                    : {
                        ...(await call("art_import_url", {
                          url: proposal.url,
                        })),
                        source: proposal.source,
                        type: proposal.type,
                      },
                ),
              ),
            );
          card.append(node);
        }
        reportBox.append(card);
      }
    }
    await recent();
  }
  $("covers").onclick = () => work(() => artwork(chosen()));
  $("lyricManager").onclick = () => work(() => lyricEditor(chosen()));
  $("enrichment").onclick = () => work(() => batch([...selected]));
  $("enrichReview").onclick = () => work(review);
  window.musicEnrich = {
    artwork,
    lyricEditor,
    batch,
    review,
    close,
    reloadDrafts,
  };
})();
