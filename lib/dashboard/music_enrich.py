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


def inventory(paths):
    records = checked(paths)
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
                            music_art.asset(meta["asset"]), meta["mime"]
                        ),
                        locations=[],
                    )
            except (ValueError, OSError):
                continue
    return dict(
        tracks=tracks,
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
    for item in items:
        path = item["path"]
        if item.get("stamp") != records[path]["stamp"]:
            raise ValueError(
                "File changed since enrichment review; reopen the workspace"
            )
        if item.get("changes"):
            fields.setdefault(path, {}).update(item["changes"])
        if item.get("art"):
            art.setdefault(path, dict(operations=[]))["operations"].extend(
                item["art"]["operations"]
            )
        sides.setdefault(path, []).extend(item.get("sidecars", []))
    return music.plan(
        dict(paths=paths, changes={}, perFile=fields, perFileArt=art, sidecars=sides)
    )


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
    return result


def scan(paths, report=lambda _: None, online=False, low=500):
    import music_providers as providers

    rows = checked(paths)
    result = []
    images_cache = {}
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
            images.append(dict(hash=digest, type=pic["type"], **images_cache[digest]))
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
        return inventory(d["paths"])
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
        return dict(**music_art.prepare(result), source=d["url"])
    if action == "lyrics_read":
        return read_lyrics(d["path"])
    if action == "lyrics_parse":
        return music_lyrics.parse(d["text"])
    if action == "enrich_plan":
        return plan(d)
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
