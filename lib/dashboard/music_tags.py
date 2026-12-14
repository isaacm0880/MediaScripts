"""Additional text mappings while retaining unedited frames and atoms."""

ID3_MAP = {
    "lyrics": "USLT",
    "syncedlyrics": "TXXX:SYNCEDLYRICS",
    "comment": "COMM",
    "originaldate": "TDOR",
    "organization": "TPUB",
    "label": "TPUB",
    "catalognumber": "TXXX:CATALOGNUMBER",
    "musicbrainz_albumid": "TXXX:MusicBrainz Album Id",
    "musicbrainz_artistid": "TXXX:MusicBrainz Artist Id",
    "musicbrainz_albumartistid": "TXXX:MusicBrainz Album Artist Id",
}
MP4_MAP = {
    "bpm": "tmpo",
    "lyrics": "©lyr",
    "syncedlyrics": "----:com.apple.iTunes:SYNCEDLYRICS",
    "comment": "©cmt",
    "originaldate": "----:com.apple.iTunes:ORIGINALDATE",
    "organization": "----:com.apple.iTunes:LABEL",
    "label": "----:com.apple.iTunes:LABEL",
    "catalognumber": "----:com.apple.iTunes:CATALOGNUMBER",
    "musicbrainz_albumid": "----:com.apple.iTunes:MusicBrainz Album Id",
}


def extra(raw):
    from mutagen.id3 import ID3
    from mutagen.mp4 import MP4Tags

    tags = raw.tags
    out = {}
    if isinstance(tags, ID3):
        for k, v in ID3_MAP.items():
            frames = tags.getall(v)
            if frames:
                out[k] = [
                    str(x.text) if isinstance(x.text, str) else str(y)
                    for x in frames
                    for y in ([x.text] if isinstance(x.text, str) else x.text)
                ]
        for frame in tags.getall("TXXX"):
            out.setdefault(frame.desc, list(map(str, frame.text)))
    if isinstance(tags, MP4Tags):
        for key, values in tags.items():
            if key.startswith("----:com.apple.iTunes:"):
                out[key.split(":", 2)[2]] = [
                    bytes(v).decode("utf8", errors="replace") for v in values
                ]
        for k, v in MP4_MAP.items():
            if v in tags:
                out[k] = [
                    x.decode("utf8") if isinstance(x, bytes) else str(x)
                    for x in tags[v]
                ]
    return out


def write(raw, easy, changes):
    from mutagen.id3 import ID3, TXXX, USLT, COMM, TDOR, TPUB
    from mutagen.mp4 import MP4Tags, MP4FreeForm

    if raw.tags is None:
        raw.add_tags()
    for key, values in changes.items():
        try:
            if values:
                easy[key] = values
            else:
                del easy[key]
        except (KeyError, ValueError):
            if isinstance(raw.tags, ID3):
                name = ID3_MAP.get(key, "TXXX:" + key)
                raw.tags.delall(name)
                if values:
                    if name.startswith("TXXX:"):
                        raw.tags.add(
                            TXXX(encoding=3, desc=name.split(":", 1)[1], text=values)
                        )
                    elif name in ("USLT", "COMM"):
                        raw.tags.add(
                            (USLT if name == "USLT" else COMM)(
                                encoding=3, lang="eng", desc="", text="\n".join(values)
                            )
                        )
                    else:
                        raw.tags.add(
                            (TDOR if name == "TDOR" else TPUB)(encoding=3, text=values)
                        )
            elif isinstance(raw.tags, MP4Tags):
                atom = MP4_MAP.get(key, "----:com.apple.iTunes:" + key)
                if values:
                    raw.tags[atom] = (
                        [MP4FreeForm(x.encode()) for x in values]
                        if atom.startswith("----")
                        else ([int(v) for v in values] if atom == "tmpo" else values)
                    )
                elif atom in raw.tags:
                    del raw.tags[atom]
            else:
                raise
    # Easy and raw wrappers share no tag object. Save easy first, reload and apply raw edits.
    easy.save()
    return raw
