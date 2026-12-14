"""Offline project corrections; optional real inference uses explicit permitted fixtures."""

import copy
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib/dashboard"))
import scene_characters as chars


class Corrections(unittest.TestCase):
    def test_merge_split_manual_unknown_and_examples(self):
        doc = dict(meta=dict(frameCount=100))
        state = dict(
            characters=[
                dict(id="a", name="A", examples=["f1"]),
                dict(id="b", name="B", examples=["f2"]),
            ],
            observations=[
                dict(id="f1", frame=2, character="a", thumbnail="faces/one.jpg"),
                dict(id="f2", frame=7, character="b", thumbnail="faces/two.jpg"),
            ],
        )
        chars.edit(
            doc, state, dict(operation="character_merge", target="a", characters=["b"])
        )
        self.assertEqual(len(state["characters"]), 1)
        self.assertEqual(state["characters"][0]["examples"], ["f1", "f2"])
        self.assertTrue(
            all(
                o["character"] == "a" and o.get("manual") for o in state["observations"]
            )
        )
        chars.edit(
            doc,
            state,
            dict(operation="character_split", name="Corrected", observations=["f2"]),
        )
        self.assertEqual(len(state["characters"]), 2)
        self.assertEqual(state["characters"][1]["examples"], ["f2"])
        chars.edit(
            doc,
            state,
            dict(operation="character_reassign", character=None, observations=["f2"]),
        )
        self.assertIsNone(state["observations"][1]["character"])
        chars.edit(doc, state, dict(operation="assign", start=0, end=10, characters=[]))
        self.assertEqual(state["observations"], [])
        self.assertEqual(state["manualAssignments"], [[0, 10]])


@unittest.skipUnless(
    os.getenv("MEDIA_TEST_SCENE_MODELS") == "1",
    "Opt-in real local models/permitted fixtures",
)
class RealInference(unittest.TestCase):
    def test_permitted_live_and_anime_grouping(self):
        import cv2
        import numpy as np
        import scene_models
        from scene_inference import Engine

        fixture = Path(os.environ["MEDIA_TEST_SCENE_FIXTURES"])
        live = Engine("live", scene_models.require("live"))
        astronaut = cv2.imread(str(fixture / "astronaut.png"))
        grace = cv2.imread(str(fixture / "grace.jpg"))
        first = live.faces(astronaut)
        second = live.faces(grace)
        again = live.faces(cv2.flip(astronaut, 1))
        self.assertEqual(len(first), 1)
        self.assertEqual(len(second), 1)
        self.assertEqual(len(again), 1)
        same = live.distance(first[0]["feature"], again[0]["feature"])
        different = live.distance(first[0]["feature"], second[0]["feature"])
        self.assertLess(same, 0.55)
        self.assertGreater(different, 0.55)
        # A composite provides a permitted two-person shot without borrowing footage.
        a = cv2.resize(astronaut, (512, 512))
        b = cv2.resize(grace, (512, 512))
        composite = np.concatenate([a, b], axis=1)
        self.assertEqual(len(live.faces(composite)), 2)
        anime = Engine("anime", scene_models.require("anime"), 0.31)
        image = cv2.imread(str(fixture / "wikipe.png"))
        a = anime.faces(image)
        b = anime.faces(cv2.flip(image, 1))
        self.assertEqual(len(a), 1)
        self.assertEqual(len(b), 1)
        self.assertLess(anime.distance(a[0]["feature"], b[0]["feature"]), 0.184)
        self.assertEqual(live.faces(np.zeros((512, 512, 3), np.uint8)), [])
        print(
            "Real CPU inference: two public-domain people separate; repeated/mirrored same person matches; two-face composite detected; CC-BY-SA anime illustration and mirror match. This is limited fixture coverage, not a benchmark."
        )

    def test_actual_sampled_project_analysis_reference_and_manual_override(self):
        import scenepack as scene
        import video_common as media
        import cv2
        from pathlib import Path

        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, XDG_STATE_HOME=tmp),
        ):
            root = Path(tmp)
            fixture = Path(os.environ["MEDIA_TEST_SCENE_FIXTURES"])
            source = root / "portraits.mkv"
            media.run(
                media.ffmpeg(
                    [
                        "-loop",
                        "1",
                        "-framerate",
                        "12",
                        "-t",
                        "1",
                        "-i",
                        fixture / "astronaut.png",
                        "-loop",
                        "1",
                        "-framerate",
                        "12",
                        "-t",
                        "1",
                        "-i",
                        fixture / "grace.jpg",
                        "-loop",
                        "1",
                        "-framerate",
                        "12",
                        "-t",
                        "1",
                        "-i",
                        fixture / "astronaut.png",
                        "-filter_complex",
                        "[0:v]scale=512:512,setsar=1[a];[1:v]scale=512:512,setsar=1[b];[2:v]scale=512:512,setsar=1[c];[a][b][c]concat=n=3:v=1:a=0[v]",
                        "-map",
                        "[v]",
                        "-r",
                        "12",
                        "-c:v",
                        "libx264",
                        "-pix_fmt",
                        "yuv420p",
                        source,
                    ]
                )
            )
            original = media.digest(source)
            doc = scene.create(source)
            work = root / "work"
            work.mkdir()
            scene.prepare(dict(id=doc["id"]), work)
            doc = scene.load(doc["id"])
            scene.edit(
                dict(
                    id=doc["id"],
                    revision=doc["revision"],
                    operation="character_add",
                    name="Reference A",
                )
            )
            doc = scene.load(doc["id"])
            key = doc["state"]["characters"][0]["id"]
            chars.process(
                dict(
                    action="characters",
                    id=doc["id"],
                    operation="reference",
                    character=key,
                    path=str(fixture / "astronaut.png"),
                    mode="live",
                ),
                work,
                lambda p: None,
            )
            chars.process(
                dict(
                    action="characters",
                    id=doc["id"],
                    mode="live",
                    interval=0.5,
                    maxSamples=100,
                ),
                work,
                lambda p: None,
            )
            doc = scene.load(doc["id"])
            observations = doc["state"]["observations"]
            self.assertGreaterEqual(len(observations), 6)
            self.assertEqual(len({o["character"] for o in observations}), 2)
            self.assertTrue(
                all(
                    o["character"] == key
                    for o in observations
                    if o["frame"] < 12 or o["frame"] >= 24
                )
            )
            scene.edit(
                dict(
                    id=doc["id"],
                    revision=doc["revision"],
                    operation="assign",
                    start=0,
                    end=12,
                    characters=[],
                )
            )
            chars.process(
                dict(
                    action="characters",
                    id=doc["id"],
                    mode="live",
                    interval=0.5,
                    maxSamples=100,
                ),
                work,
                lambda p: None,
            )
            again = scene.load(doc["id"])
            self.assertFalse(
                any(o["frame"] < 12 for o in again["state"]["observations"])
            )
            self.assertEqual(media.digest(source), original)
