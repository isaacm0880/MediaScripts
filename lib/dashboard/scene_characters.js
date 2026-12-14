/* Local model setup and review of real sampled face evidence. */
window.characterSetup = async () => {
  const info = await call("models_info"),
    box = el("div");
  box.append(
    el("p", info.disclosure),
    el("p", "Runtime: " + info.runtime + " · " + info.python),
    el(
      "p",
      "Install optional CPU dependencies with media-tools-setup-scenes. This does not download models. Live action: YuNet/SFace. Anime: anime-face/CCIP, with separate distance calibration. Occlusion, profiles, tiny faces, outfits and style changes can cause missed/split/false matches.",
    ),
  );
  const models = el("div");
  for (const row of info.models)
    models.append(
      el(
        "p",
        `${row.name} · ${(row.bytes / 1048576).toFixed(2)} MiB · ${
          row.license
        } · ${row.installed ? "installed" : "not installed"}`,
      ),
    );
  box.append(models);
  const mode = el("select");
  mode.setAttribute("aria-label", "Character analysis mode");
  mode.add(new Option("Live action — faces", "live"));
  mode.add(
    new Option("Anime — experimental visual character matching", "anime"),
  );
  box.append(mode);
  const input = (name, value) => {
    const label = el("label", name),
      node = el("input");
    node.type = "number";
    node.value = value;
    node.setAttribute("aria-label", name);
    label.append(node);
    box.append(label);
    return node;
  };
  const distance = input("Maximum match distance", 0.55),
    confidence = input("Face confidence threshold", 0.7),
    interval = input("Sample every seconds", 2),
    budget = input("Maximum sampled frames", 5000);
  distance.step = 0.01;
  confidence.step = 0.01;
  interval.step = 0.1;
  mode.onchange = () => {
    distance.value = mode.value === "anime" ? 0.184 : 0.55;
    confidence.value = mode.value === "anime" ? 0.31 : 0.7;
  };
  box.append(
    button("Review selected-mode model download", async () => {
      const rows = info.models.filter((m) => m.mode === mode.value),
        body = el("div");
      body.append(
        el(
          "p",
          rows
            .map(
              (r) =>
                r.name +
                " · " +
                (r.bytes / 1048576).toFixed(2) +
                " MiB · " +
                r.license +
                " · " +
                r.url,
            )
            .join("\n"),
        ),
        el(
          "p",
          "Downloads contact only the named public model hosts. Inference stays local. Files are checked against pinned SHA-256 and size. Review upstream licences.",
        ),
        button("Confirm optional model download", async () => {
          $("dialog").close();
          await queued("models", {
            keys: rows.map((r) => r.key),
            confirm: true,
          });
        }),
      );
      $("dialog").close();
      modal("Confirm model download", body);
    }),
  );
  box.append(
    button("Run local character analysis", async () => {
      $("dialog").close();
      await queued("characters", {
        mode: mode.value,
        distance: +distance.value,
        confidence: +confidence.value,
        interval: +interval.value,
        maxSamples: +budget.value,
      });
    }),
  );
  const target = el("select");
  target.setAttribute("aria-label", "Reference character");
  for (const c of doc.state.characters) target.add(new Option(c.name, c.id));
  const reference = el("input");
  reference.placeholder = "Full reference image path";
  reference.setAttribute("aria-label", "Reference image path");
  box.append(
    el("h3", "Reference image (exactly one face)"),
    target,
    reference,
    button("Analyse local reference", async () => {
      $("dialog").close();
      await queued("characters", {
        operation: "reference",
        character: target.value,
        path: reference.value,
        mode: mode.value,
      });
    }),
  );
  modal("Optional local character analysis", box);
};
$("characterSetup").hidden = false;
const baseDrawCharacters = drawCharacters;
drawCharacters = function () {
  baseDrawCharacters();
  for (const [index, c] of doc.state.characters.entries()) {
    const box = $("characters").children[index],
      target = el("select");
    target.setAttribute("aria-label", "Merge target for " + c.name);
    for (const other of doc.state.characters)
      if (other.id !== c.id) target.add(new Option(other.name, other.id));
    box.append(
      button("Confirm reviewed cluster", () =>
        edit("character_confirm", { character: c.id }),
      ),
      target,
      button("Merge into selected character", () =>
        edit("character_merge", { characters: [c.id], target: target.value }),
      ),
    );
    const appearances = doc.state.observations.filter(
        (o) => o.character === c.id,
      ),
      selected = new Set(),
      list = el("div");
    // Paginate review independently of the movie/project length.
    let offset = 0;
    function draw() {
      list.replaceChildren();
      for (const observation of appearances.slice(offset, offset + 24)) {
        const item = el("div"),
          check = el("input");
        check.type = "checkbox";
        check.checked = selected.has(observation.id);
        check.setAttribute("aria-label", "Select appearance " + observation.id);
        check.onchange = () =>
          check.checked
            ? selected.add(observation.id)
            : selected.delete(observation.id);
        const label = el(
          "label",
          `Frame ${observation.frame} · ${
            observation.uncertain ? "UNCERTAIN — review" : "reviewable"
          } · ${observation.mode || "manual"}${
            observation.track ? " · track " + observation.track.slice(0, 6) : ""
          }`,
        );
        label.prepend(check);
        item.append(label);
        if (observation.thumbnail) {
          const image = el("img");
          image.loading = "lazy";
          image.src = "/scenepack/" + doc.id + "/" + observation.thumbnail;
          image.style.maxHeight = "95px";
          image.alt = "Detected face crop";
          item.append(image);
        }
        item.append(button("Seek appearance", () => seek(observation.frame)));
        list.append(item);
      }
      list.append(
        el(
          "p",
          `${Math.min(offset + 24, appearances.length)} / ${
            appearances.length
          } appearances`,
        ),
      );
    }
    const name = el("input");
    name.placeholder = "New split group name";
    name.setAttribute("aria-label", "Split group name for " + c.name);
    const correction = el("select");
    correction.setAttribute("aria-label", "Reassign target for " + c.name);
    correction.add(new Option("Unidentified / reject face", ""));
    for (const other of doc.state.characters)
      correction.add(new Option(other.name, other.id));
    box.append(
      list,
      button("Previous appearances", async () => {
        offset = Math.max(0, offset - 24);
        draw();
      }),
      button("Next appearances", async () => {
        offset = Math.min(Math.max(0, appearances.length - 1), offset + 24);
        draw();
      }),
      name,
      button("Split selected appearances", () => {
        if (!selected.size) throw Error("Select appearances");
        return edit("character_split", {
          observations: [...selected],
          name: name.value,
        });
      }),
      correction,
      button("Reassign selected appearances", () => {
        if (!selected.size) throw Error("Select appearances");
        return edit("character_reassign", {
          observations: [...selected],
          character: correction.value || null,
        });
      }),
    );
    draw();
  }
};
