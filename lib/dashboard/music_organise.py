"""Portable organisation templates, named presets and reviewed empty folders."""

import fnmatch
import json
from pathlib import Path
import re
import string
import unicodedata
import uuid

INVALID = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED = re.compile(r"(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?")
DEFAULTS = {
    "album_artist": ["albumartist", "artist", "literal:Unknown artist"],
    "albumartist": ["artist", "literal:Unknown artist"],
    "artist": ["literal:Unknown artist"],
    "album": ["literal:Unknown album"],
    "title": ["filename"],
    "year": ["literal:Undated"],
    "track": ["literal:0"],
    "disc": ["literal:1"],
}


def safe(value):
    value = (
        INVALID.sub("_", unicodedata.normalize("NFC", str(value))).strip().rstrip(".")
    )
    if RESERVED.fullmatch(value):
        value += "_"
    return value


def options(d):
    result = dict(d.get("organisation") or {})
    result.pop("_guards", None)
    for key in ("template", "regex", "replacement", "extract"):
        if key in d and d[key]:
            result[key] = d[key]
    if result.get("conflict", "error") not in ("error", "skip", "suffix"):
        raise ValueError("Choose error, skip or suffix conflict handling")
    return result


def extracted(path, opts):
    expression = opts.get("extract")
    if not expression:
        return {}
    match = re.search(expression, Path(path).stem)
    if not match:
        raise ValueError("Filename did not match the expression: " + str(path))
    return {k: [v] for k, v in match.groupdict().items() if v is not None}


def render(path, tags, opts):
    fields = {k: " ; ".join(v) for k, v in tags.items() if v}
    fields.update(
        filename=Path(path).stem,
        album_artist=fields.get("albumartist", ""),
        year=fields.get("date", "")[:4],
        track=fields.get("tracknumber", "").split("/")[0],
        disc=fields.get("discnumber", "").split("/")[0],
    )
    fallbacks = {**DEFAULTS, **opts.get("fallbacks", {})}
    used = []

    def get(key, trail=()):
        if key in trail:
            raise ValueError("Circular metadata fallback: " + key)
        if fields.get(key):
            return fields[key]
        rules = fallbacks.get(key, [])
        if isinstance(rules, str):
            rules = [rules]
        for rule in rules:
            value = (
                rule[8:] if rule.startswith("literal:") else get(rule, trail + (key,))
            )
            if value:
                used.append(key)
                return value
        return ""

    def expand(template, optional=False):
        result = ""
        for literal, key, spec, conversion in string.Formatter().parse(template):
            result += literal
            if key is None:
                continue
            if not re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", key):
                raise ValueError(
                    "Templates use metadata names, not attribute/index expressions"
                )
            value = fields.get(key, "") if optional else get(key)
            if not value and optional:
                return ""
            if not value:
                raise ValueError("Missing metadata: " + key + ". Configure a fallback.")
            if conversion:
                raise ValueError(
                    "Template conversions are not supported; use :lower, :upper, :title or :slug"
                )
            if spec in ("lower", "upper", "title"):
                value = getattr(value, spec)()
            elif spec == "slug":
                value = (
                    re.sub(r"[^\w]+", "-", value, flags=re.UNICODE).strip("-").lower()
                )
            elif spec:
                if not re.fullmatch(r"0?[1-9]\d?d", spec):
                    raise ValueError("Invalid numeric format: " + spec)
                try:
                    value = format(int(value), spec)
                except ValueError:
                    raise ValueError("Numeric metadata required for " + key) from None
            result += safe(value)
        return result

    template = str(opts["template"])
    template = re.sub(
        r"\[([^\[\]]*)\]",
        lambda m: expand(m[1], True).replace("{", "{{").replace("}", "}}"),
        template,
    )
    relative = expand(template)
    replacements = list(opts.get("replacements") or [])
    if opts.get("regex"):
        replacements.append(
            dict(pattern=opts["regex"], replacement=opts.get("replacement", ""))
        )
    for rule in replacements:
        relative = re.sub(rule["pattern"], rule.get("replacement", ""), relative)
    if not relative or Path(relative).is_absolute() or ".." in Path(relative).parts:
        raise ValueError("Invalid relative template")
    for part in Path(relative).parts:
        if (
            not part
            or INVALID.search(part)
            or part.endswith((" ", "."))
            or RESERVED.fullmatch(part)
        ):
            raise ValueError("Invalid portable filename component " + part)
    return relative, list(dict.fromkeys(used))


def target(row, tags, opts, reserved):
    import music, music_storage

    root = Path(opts.get("targetRoot") or row["root"]).expanduser().absolute()
    if str(root) != row["root"]:
        allowed = music.settings().get("roots", [])
        if str(root) not in allowed:
            raise ValueError("Add the destination root in Library settings first")
    guards = opts.setdefault("_guards", {})
    if str(root) not in guards:
        guards[str(root)] = music_storage.root_guard(root)
    relative, used = render(row["path"], tags, opts)
    dest = root / (relative + Path(row["path"]).suffix)
    if not dest.resolve().is_relative_to(root.resolve()):
        raise ValueError("Destination escapes the selected library root")
    source = Path(row["path"])

    def collision(candidate):
        if str(candidate) == str(source):
            return False
        # Case-folded component checks protect case-insensitive NAS/exFAT paths.
        parent = root
        for part in candidate.relative_to(root).parts:
            if parent.is_symlink():
                raise ValueError("Destination includes a symlink")
            if parent.is_dir():
                matches = [
                    child
                    for child in parent.iterdir()
                    if child.name.casefold() == part.casefold()
                ]
                if matches:
                    parent = matches[0]
                    if parent == source and candidate == source:
                        return False
                else:
                    return str(candidate).casefold() in reserved
            else:
                return True
        return (
            parent.exists()
            or parent.is_symlink()
            or str(candidate).casefold() in reserved
        )

    conflict = opts.get("conflict", "error")
    if collision(dest):
        if conflict == "skip":
            return dest, root, used, True
        if conflict == "error":
            raise ValueError("Filename collision " + str(dest))
        for index in range(2, 100002):
            candidate = dest.with_name(dest.stem + f" ({index})" + dest.suffix)
            if not collision(candidate):
                dest = candidate
                break
        else:
            raise ValueError("No unused destination filename")
    reserved.add(str(dest).casefold())
    return dest, root, used, False


def preset(d):
    import music

    presets = list(music.settings().get("organisationPresets", []))
    action = d.get("operation", "list")
    index = next((i for i, p in enumerate(presets) if p["id"] == d.get("id")), None)
    if action == "delete":
        if index is None:
            raise ValueError("Preset not found")
        presets.pop(index)
    elif action in ("save", "duplicate"):
        value = dict(d.get("preset") or (presets[index] if index is not None else {}))
        if not value.get("name") or not value.get("template"):
            raise ValueError("Preset needs a name and template")
        value["id"] = (
            presets[index]["id"]
            if action == "save" and index is not None
            else uuid.uuid4().hex
        )
        if action == "save" and index is not None:
            presets[index] = value
        else:
            presets.append(value)
    elif action != "list":
        raise ValueError("Unknown preset operation")
    if action != "list":
        music.settings({"organisationPresets": presets})
    return dict(rows=presets)


def empty_directories(d):
    import music, music_storage

    roots = [
        Path(p).absolute() for p in d.get("roots", music.settings().get("roots", []))
    ]
    allowed = {str(Path(p).absolute()) for p in music.settings().get("roots", [])}
    with music.db() as c:
        allowed.update(r[0] for r in c.execute("SELECT path FROM roots"))
    candidates = []
    if d.get("confirm") is True:
        for item in sorted(
            d.get("directories", []),
            key=lambda x: len(Path(x["path"]).parts),
            reverse=True,
        ):
            path = Path(item["path"])
            root = next(
                (
                    r
                    for r in roots
                    if str(r) in allowed and path != r and path.is_relative_to(r)
                ),
                None,
            )
            if root is None:
                raise ValueError("Cleanup must stay below a registered library root")
            music_storage.verify_guard(root, item["guard"])
            if path.is_symlink() or any(
                p.is_symlink()
                for p in path.parents
                if p != root and p.is_relative_to(root)
            ):
                raise ValueError("Symlink directory cleanup refused")
            if path.exists():
                if path.stat().st_ino != item["inode"]:
                    raise ValueError("Directory changed since review")
                path.rmdir()
                music_storage.fsync_dir(path.parent)
        return dict(message="Removed only the reviewed empty directories.")
    import os

    for root in roots:
        if str(root) not in allowed:
            raise ValueError("Choose a registered root")
        guard = music_storage.root_guard(root)
        removable = set()
        for folder, dirs, files in os.walk(root, topdown=False, followlinks=False):
            p = Path(folder)
            if p == root or p.is_symlink() or files:
                continue
            children = list(p.iterdir())
            if all(child in removable and not child.is_symlink() for child in children):
                removable.add(p)
                candidates.append(dict(path=str(p), inode=p.stat().st_ino, guard=guard))
    return dict(rows=candidates)
