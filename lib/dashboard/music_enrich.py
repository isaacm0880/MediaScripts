"""Artwork/lyrics workspaces and persistent read-only enrichment reviews."""

import json
from pathlib import Path
import uuid

import music
import music_art
import music_lyrics


def checked(paths):
    records = music.indexed_rows(paths)
    for row in records:
        p = Path(row["path"])
        if p.is_symlink() or not p.is_file() or music.stamp(p) != row["stamp"]:
            raise ValueError("File changed or unavailable; rescan first: " + str(p))
    return records


def inventory(paths, offset=0):
    unique = list(dict.fromkeys(paths))
    total = len(unique)
    records = checked(unique[max(0, int(offset)) : max(0, int(offset)) + 50])
    tracks = []
    gallery = {}
    folders = set()
    for row in records:
        images = music_art.view(row["path"], thumbnail=True)
        tracks.append(
            dict(
                path=row["path"],
                stamp=row["stamp"],
                tags=row["tags"],
                images=images,
                album=row.get("album"),
            )
        )
        for image in images:
            key = (image["asset"], image["type"])
            if key not in gallery:
                gallery[key] = dict(image, locations=[])
            gallery[key]["locations"].append(dict(path=row["path"], id=image["id"]))
        folders.add(Path(row["path"]).parent)
    for folder in sorted(folders):
        for path in sorted(folder.iterdir()):
            if (
                path.suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp")
                or not path.is_file()
                or path.is_symlink()
                or path.stat().st_size > music_art.LIMIT
            ):
                continue
            try:
                meta = music_art.store(path.read_bytes())
                key = (meta["asset"], 3)
                if key not in gallery:
                    gallery[key] = dict(
                        **meta,
                        type=3,
                        source="Folder image: " + str(path),
                        src=music_art.data_url(
                            music_art.thumbnail_bytes(music_art.asset(meta["asset"])),
                            "image/png",
                        ),
                        locations=[],
                    )
            except (ValueError, OSError):
                continue
    return dict(
        tracks=tracks,
        total=total,
        gallery=list(gallery.values()),
        limitations="M4A stores ordered JPEG/PNG covers without picture-type labels. Other tested formats preserve picture types and order.",
    )


def read_lyrics(path):
    row = checked([path])[0]
    return dict(
        path=path,
        stamp=row["stamp"],
        tags=row["tags"],
        duration=row["duration"],
        **music_lyrics.read(path),
    )


def plan(d):
    items = [item for item in d.get("items", []) if item.get("enabled", True)]
    if not items:
        raise ValueError("Select at least one staged improvement")
    paths = list(dict.fromkeys(item["path"] for item in items))
    records = {r["path"]: r for r in checked(paths)}
    fields = {}
    art = {}
    sides = {}
    native = {}
    for item in items:
        path = item["path"]
        if item.get("stamp") != records[path]["stamp"]:
            raise ValueError(
                "File changed since enrichment review; reopen the workspace"
            )
        if item.get("sourceDraft"):
            import music_state

            music_state.validate_draft(
                item["sourceDraft"]["key"],
                item["sourceDraft"].get("revision"),
                paths=[path],
            )
        native.setdefault(path, {}).update(item.get("nativeLyrics", {}))
        if item.get("changes"):
            fields.setdefault(path, {}).update(item["changes"])
        if item.get("art"):
            art.setdefault(path, dict(operations=[]))["operations"].extend(
                item["art"]["operations"]
            )
        sides.setdefault(path, []).extend(item.get("sidecars", []))
    result = music.plan(
        dict(
            paths=paths,
            changes={},
            perFile=fields,
            perFileArt=art,
            sidecars=sides,
            perFileNative=native,
        )
    )
    with music.db() as c:
        rows = json.loads(
            c.execute(
                "SELECT record FROM plans WHERE id=?", (result["id"],)
            ).fetchone()[0]
        )
        for row in rows:
            row["sourceDrafts"] = [
                item["sourceDraft"]
                for item in items
                if item["path"] == row["path"] and item.get("sourceDraft")
            ]
        c.execute(
            "UPDATE plans SET record=? WHERE id=?", (json.dumps(rows), result["id"])
        )
    return result


def artwork_suggestions(row):
    import music_providers as providers

    ids = row["tags"].get("musicbrainz_albumid", [])
    if not ids:
        query = " ".join(
            row["tags"].get("albumartist", row["tags"].get("artist", []))
            + row["tags"].get("album", [])
        )
        if not query:
            return []
        candidates = providers.api(
            dict(action="search", kind="release", query=query)
        ).get("releases", [])[:3]
        ids = [c["id"] for c in candidates]
    result = []
    for identity in ids[:3]:
        try:
            for image in providers.api(dict(action="artwork", id=identity)).get(
                "images", []
            ):
                result.append(
                    dict(
                        kind="artwork",
                        url=image["image"].replace("http:", "https:"),
                        type=4 if image.get("back") else 3 if image.get("front") else 0,
                        source="Cover Art Archive",
                        release=identity,
                        types=image.get("types", []),
                        note="Full-size candidate; inspect dimensions before accepting",
                    )
                )
        except ValueError:
            continue
    priorities = music.settings().get("providerPriorities", [])
    query = " ".join(row["tags"].get("artist", []) + row["tags"].get("album", []))
    if (
        query
        and "commons" in priorities
        and (
            not result
            or "coverartarchive" not in priorities
            or priorities.index("commons") < priorities.index("coverartarchive")
        )
    ):
        try:
            commons = providers.api(dict(action="commons_art", query=query)).get(
                "images", []
            )[:5]
            extras = [
                dict(
                    kind="artwork",
                    url=image["image"],
                    type=8,
                    source="Wikimedia Commons",
                    note="Artist/other imagery, not a verified album cover; inspect source and licence",
                    **{
                        k: image[k]
                        for k in (
                            "width",
                            "height",
                            "license",
                            "sourceUrl",
                            "attribution",
                        )
                        if k in image
                    },
                )
                for image in commons
            ]
            commons_first = "coverartarchive" not in priorities or priorities.index(
                "commons"
            ) < priorities.index("coverartarchive")
            result = extras + result if commons_first else result + extras
        except ValueError:
            pass
    return result


def scan(paths, report=lambda _: None, online=False, low=500):
    import music_providers as providers

    rows = checked(paths)
    result = []
    images_cache = {}
    folder_cache = {}
    albums = {}
    online_art = {}
    with music.db() as c:
        keys = {
            r["path"]: r["identity"]
            for r in c.execute(
                "SELECT path," + music.ALBUM_KEY + " AS identity FROM tracks"
            )
        }
    for index, row in enumerate(rows):
        issues = []
        images = []
        for pic in music_art.pictures(row["path"]):
            digest = pic["id"].split("@")[0]
            if digest not in images_cache:
                images_cache[digest] = music_art.info(pic["data"])
            images.append(
                dict(
                    hash=digest, id=pic["id"], type=pic["type"], **images_cache[digest]
                )
            )
        lyrics = music_lyrics.read(row["path"])
        if not images:
            issues.append("missing_artwork")
        if any(min(p["width"], p["height"]) < int(low) for p in images):
            issues.append("low_resolution_artwork")
        if len({p["hash"] for p in images}) < len(images):
            issues.append("duplicate_artwork")
        if (
            not (
                lyrics["plain"].strip()
                or lyrics["synced"].strip()
                or (lyrics["sidecar"] or "").strip()
            )
            and not lyrics["instrumental"]
        ):
            issues.append("missing_lyrics")
        if (
            not any(
                music_lyrics.parse(text)["timed"]
                for text in (lyrics["synced"], lyrics["sidecar"] or "")
            )
            and not lyrics["instrumental"]
        ):
            issues.append("missing_synced_lyrics")
        signature = tuple(p["hash"] for p in images if p["type"] == 3) or tuple(
            p["hash"] for p in images[:1]
        )
        identity = keys[row["path"]]
        albums.setdefault(identity, []).append((len(result), signature))
        item = dict(
            path=row["path"],
            stamp=row["stamp"],
            tags=row["tags"],
            duration=row["duration"],
            issues=issues,
            images=images,
            suggestions=[],
            errors=[],
        )
        seen = set()
        for image in images:
            if image["hash"] in seen:
                item["suggestions"].append(
                    dict(
                        kind="art_operation",
                        id=image["id"],
                        source="Duplicate embedded image",
                        note="Remove this duplicate occurrence; keep the first image",
                    )
                )
            seen.add(image["hash"])
        if lyrics["sidecar"] and not lyrics["synced"]:
            parsed = music_lyrics.parse(lyrics["sidecar"])
            item["suggestions"].append(
                dict(
                    kind="lyrics",
                    source="Local .lrc sidecar",
                    plainLyrics="\n".join(line["text"] for line in parsed["lines"]),
                    syncedLyrics=lyrics["sidecar"] if parsed["timed"] else None,
                    instrumental=False,
                )
            )
        folder = Path(row["path"]).parent
        if folder not in folder_cache:
            folder_cache[folder] = []
            for name in (
                "folder.jpg",
                "cover.jpg",
                "front.jpg",
                "folder.png",
                "cover.png",
                "front.png",
            ):
                path = folder / name
                if (
                    path.is_file()
                    and not path.is_symlink()
                    and path.stat().st_size <= music_art.LIMIT
                ):
                    try:
                        folder_cache[folder].append(
                            dict(
                                kind="artwork",
                                type=3,
                                source="Folder image: " + str(path),
                                **music_art.store(path.read_bytes()),
                            )
                        )
                    except (ValueError, OSError):
                        pass
        for candidate in folder_cache[folder]:
            if not images or min(candidate["width"], candidate["height"]) > max(
                min(i["width"], i["height"]) for i in images
            ):
                item["suggestions"].append(
                    dict(
                        candidate,
                        note="Local artwork candidate; inspect before embedding",
                    )
                )
        if online:
            if any(
                issue in issues
                for issue in ("missing_artwork", "low_resolution_artwork")
            ):
                try:
                    if identity not in online_art:
                        online_art[identity] = artwork_suggestions(row)
                    item["suggestions"].extend(online_art[identity])
                except ValueError as exc:
                    item["errors"].append(str(exc))
            if any(
                issue in issues for issue in ("missing_lyrics", "missing_synced_lyrics")
            ):
                try:
                    candidates = providers.api(
                        dict(
                            action="lyrics",
                            artist_name=" ".join(row["tags"].get("artist", [])),
                            track_name=" ".join(row["tags"].get("title", [])),
                            album_name=" ".join(row["tags"].get("album", [])),
                            duration=row["duration"],
                        )
                    )
                    item["suggestions"].extend(
                        dict(kind="lyrics", source="LRCLIB", **candidate)
                        for candidate in candidates[:5]
                    )
                except ValueError as exc:
                    item["errors"].append(str(exc))
        result.append(item)
        if index % 10 == 0:
            report(100 * (index + 1) / max(1, len(rows)))
    for members in albums.values():
        if len({signature for _, signature in members}) > 1:
            for i, _ in members:
                result[i]["issues"].append("inconsistent_album_artwork")
    for members in albums.values():
        if len({signature for _, signature in members}) <= 1:
            continue
        variants = {}
        for index, _ in members:
            for image in result[index]["images"]:
                if image["type"] == 3:
                    variants.setdefault(image["hash"], (image, result[index]["path"]))
        for index, _ in members:
            item = result[index]
            existing = {image["hash"] for image in item["images"]}
            for digest, (image, source) in variants.items():
                if digest not in existing:
                    item["suggestions"].append(
                        dict(
                            kind="artwork",
                            asset=music_art.store(
                                next(
                                    pic["data"]
                                    for pic in music_art.pictures(source)
                                    if pic["id"].split("@")[0] == digest
                                )
                            )["asset"],
                            width=image["width"],
                            height=image["height"],
                            type=3,
                            source="Album image: " + source,
                            note="Album consistency option; verify the image and edition",
                        )
                    )
            if online and not any(
                s.get("source") == "Cover Art Archive" for s in item["suggestions"]
            ):
                try:
                    identity = keys[item["path"]]
                    if identity not in online_art:
                        online_art[identity] = artwork_suggestions(item)
                    item["suggestions"].extend(online_art[identity])
                except ValueError as exc:
                    item["errors"].append(str(exc))
    key = uuid.uuid4().hex
    with music.db() as c:
        c.execute("INSERT INTO enrichments VALUES (?,?)", (key, json.dumps(result)))
    return dict(
        output="",
        review=key,
        message=f"Reviewed {len(result)} tracks. No music or sidecars changed.",
    )


def api(d):
    action = d["action"]
    if action == "art_inventory":
        return inventory(d["paths"], d.get("offset", 0))
    if action == "enrich_stage":
        if d.get("draftKey"):
            import music_state

            music_state.validate_draft(
                d["draftKey"], d.get("draftRevision"), paths=d["paths"]
            )
        return dict(
            items=[
                dict(
                    path=row["path"],
                    stamp=row["stamp"],
                    sourceDraft=dict(key=d["draftKey"], revision=d.get("draftRevision"))
                    if d.get("draftKey")
                    else None,
                    **{
                        k: d[k]
                        for k in ("changes", "art", "sidecars", "nativeLyrics")
                        if k in d
                    },
                )
                for row in checked(d["paths"])
            ]
        )
    if action == "album_selection":
        checked([d["path"]])
        with music.db() as c:
            identity = c.execute(
                "SELECT " + music.ALBUM_KEY + " FROM tracks WHERE path=?", (d["path"],)
            ).fetchone()[0]
        return music.selection(dict(query=dict(album=identity)))
    if action == "art_project":
        checked([d["path"]])
        projected = music_art.resolve(
            music_art.pictures(d["path"]), dict(operations=d.get("operations", []))
        )
        result = []
        for pic in projected:
            meta = music_art.store(pic["data"])
            result.append(
                dict(
                    **meta,
                    id=pic.get("id", ""),
                    type=pic["type"],
                    source="Staged preview",
                    src=music_art.data_url(
                        music_art.thumbnail_bytes(pic["data"]), "image/png"
                    ),
                )
            )
        return dict(images=result)
    if action == "art_prepare":
        return music_art.prepare(d)
    if action == "art_asset":
        blob = music_art.asset(d["asset"])
        meta = music_art.info(blob)
        return dict(
            **meta, asset=d["asset"], src=music_art.data_url(blob, meta["mime"])
        )
    if action == "art_import_url":
        import music_providers

        result = music_providers.download_art(d["url"], public=True)
        return dict(
            **music_art.prepare(dict(result, useDefaults=True)), source=d["url"]
        )
    if action == "lyrics_read":
        return read_lyrics(d["path"])
    if action == "lyrics_parse":
        return music_lyrics.parse(d["text"])
    if action == "enrich_plan":
        return plan(d)
    if action == "enrichment_reports":
        with music.db() as c:
            return dict(
                rows=[
                    dict(row)
                    for row in c.execute(
                        "SELECT id,json_array_length(record) AS count FROM enrichments ORDER BY rowid DESC LIMIT 20"
                    )
                ]
            )
    if action == "enrichment_report":
        with music.db() as c:
            row = c.execute(
                "SELECT record FROM enrichments WHERE id=?", (d["id"],)
            ).fetchone()
        if not row:
            raise ValueError("Enrichment report not found")
        rows = json.loads(row[0])
        rows = [r for r in rows if not d.get("issue") or d["issue"] in r["issues"]]
        start = max(0, int(d.get("offset", 0)))
        return dict(rows=rows[start : start + 100], total=len(rows), id=d["id"])
    raise ValueError("Invalid enrichment action")
