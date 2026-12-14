"""Project-local reviewed character labels; analysis adapters are optional."""

import uuid
import video_common as media


def edit(doc, state, d):
    action = d["operation"]
    chars = {c["id"]: c for c in state["characters"]}
    if action == "character_add":
        state["characters"].append(
            dict(id=uuid.uuid4().hex, name=media.safe_name(d["name"]))
        )
    elif action == "character_name":
        chars[d["character"]]["name"] = media.safe_name(d["name"])
    elif action == "character_merge":
        target = d["target"]
        sources = set(d["characters"])
        if target not in chars or sources - set(chars):
            raise ValueError("Unknown characters")
        for observation in state["observations"]:
            if observation.get("character") in sources:
                observation["character"] = target
        state["characters"] = [
            c
            for c in state["characters"]
            if c["id"] not in sources or c["id"] == target
        ]
    elif action == "character_split":
        ids = set(d["observations"])
        found = [o for o in state["observations"] if o["id"] in ids]
        if len(found) != len(ids):
            raise ValueError("Unknown appearances")
        key = uuid.uuid4().hex
        state["characters"].append(dict(id=key, name=media.safe_name(d["name"])))
        for observation in found:
            observation.update(character=key, manual=True)
    elif action == "assign":
        start, end = int(d["start"]), int(d["end"])
        keys = list(dict.fromkeys(d["characters"]))
        if not 0 <= start < end <= doc["meta"]["frameCount"] or set(keys) - set(chars):
            raise ValueError("Invalid character assignment")
        # A manual scene label overrides sampled evidence within that region.
        state["observations"] = [
            o for o in state["observations"] if not start <= o["frame"] < end
        ]
        state["observations"].extend(
            dict(
                id=uuid.uuid4().hex,
                frame=start,
                character=k,
                manual=True,
                scope=[start, end],
                uncertain=False,
            )
            for k in keys
        )
    else:
        raise ValueError("Unknown character edit")
