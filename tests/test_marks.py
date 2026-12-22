"""Red marks: labels stay off the picture's content, and every picture has one set of marks."""

from __future__ import annotations

import base64
import copy
import json
import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
from unittest import mock
import zlib

from tests.support import REPO_ROOT, SCRIPTS_DIR, ReviewFixture

import build_artifact
from unmaze.board.visuals.panel import render_visuals_block_html
from unmaze.e2e import mark_files, recordings, results as e2e_results
from unmaze.e2e.recordings import clean_frame, take_gif
from unmaze.marks import _place, _read_marks, lay_out_marks
from unmaze.pixels import load_canvas

WIDTH, HEIGHT = 1000, 500
MARK_JS = REPO_ROOT / "skills" / "e2e" / "scripts" / "mark.js"
EXAMPLE_MEDIA = REPO_ROOT / "examples" / "free-shipping" / "e2e" / "media"


def picture(busy: list[tuple[int, int, int, int]], *, width: int = WIDTH, height: int = HEIGHT) -> bytes:
    """A white PNG with striped blocks standing in for text."""
    rows = []
    for y in range(height):
        row = bytearray(b"\xff" * width * 3)
        for x0, y0, x1, y1 in busy:
            if y0 <= y < y1:
                for x in range(x0, x1):
                    if (x // 2 + y // 3) % 2:
                        row[x * 3 : x * 3 + 3] = b"\x20\x20\x20"
        rows.append(b"\x00" + bytes(row))

    def chunk(kind: bytes, body: bytes) -> bytes:
        return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))

    head = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head) + chunk(b"IDAT", zlib.compress(b"".join(rows))) + chunk(b"IEND", b""))


def data_uri(png: bytes) -> str:
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def box(x: float, y: float, w: float, h: float, label: str = "") -> dict:
    return {"kind": "box", "x": x, "y": y, "w": w, "h": h, **({"label": label} if label else {})}


class MarkLayoutTests(unittest.TestCase):
    # Text right above the first mark, where labels used to go no matter what.
    BUSY = [(100, 100, 400, 130), (100, 140, 400, 170), (500, 300, 800, 330)]
    MARKS = [box(9.5, 27, 31, 8, "Joined text"), box(49.5, 59, 31, 8, "Second")]

    def test_labels_sit_on_empty_space_next_to_their_mark(self) -> None:
        canvas = load_canvas(data_uri(picture(self.BUSY)))
        layout = lay_out_marks(self.MARKS, WIDTH, HEIGHT, canvas)
        self.assertEqual((layout.key, layout.covered, layout.checked), ([], [], True))
        self.assertIn(">Joined text</text>", layout.svg)

        marks = _read_marks(self.MARKS, HEIGHT)
        self.assertTrue(_place(marks, canvas, numbered=False))
        for m in marks:
            self.assertLessEqual(canvas.content(*m.spot), 1)
            for other in marks:
                apart = (m.spot[2] <= other.box[0] or other.box[2] <= m.spot[0]
                         or m.spot[3] <= other.box[1] or other.box[3] <= m.spot[1])
                self.assertTrue(apart, "a label may not cross an outline")

    def test_a_full_picture_gets_numbers_and_words_below(self) -> None:
        # Gaps between the lines fit a 20-unit dot, but no 22-unit label.
        lines = [(0, y, WIDTH, y + 30) for y in range(0, HEIGHT, 56)]
        canvas = load_canvas(data_uri(picture(lines)))
        label = "A label with quite a few words"
        with mock.patch("unmaze.marks.LABEL_HEIGHT", 30.0):
            layout = lay_out_marks([box(30, 33.6, 20, 6, label), box(60, 56, 20, 6, "Other")], WIDTH, HEIGHT, canvas)
        self.assertEqual((layout.key, layout.covered), ([label, "Other"], []))
        self.assertNotIn(label, layout.svg)
        self.assertEqual(layout.svg.count("ann-dot"), 2)

    def test_a_picture_with_no_empty_spot_at_all_is_reported(self) -> None:
        canvas = load_canvas(data_uri(picture([(0, 0, WIDTH, HEIGHT)])))
        self.assertEqual(lay_out_marks([box(40, 40, 10, 10, "Buried")], WIDTH, HEIGHT, canvas).covered, ["Buried"])

    def test_png_pixels_are_read_without_ffmpeg(self) -> None:
        # A size of its own, so the cache can't answer for it.
        png = picture(self.BUSY, width=990)
        with mock.patch("shutil.which", return_value=None):
            canvas = load_canvas(data_uri(png))
        self.assertGreater(canvas.content(110, 105, 390, 125), 500)
        self.assertEqual(canvas.content(450, 20, 950, 250), 0)

    def test_unreadable_pictures_fall_back_to_numbers(self) -> None:
        self.assertIsNone(load_canvas("https://example.com/shot.png"))
        layout = lay_out_marks(self.MARKS, WIDTH, HEIGHT, None)
        self.assertEqual((layout.key, layout.checked), (["Joined text", "Second"], False))

    def test_word_list_shows_under_single_and_compared_pictures(self) -> None:
        def shot(role: str | None, label: str) -> dict:
            out = {"src": "https://example.com/a.png", "caption": "Cap", "annotations": [box(10, 10, 20, 20, label)]}
            return {**out, "role": role} if role else out

        single = render_visuals_block_html([shot(None, "Only <one>")], search_dirs=[], concept_lookup={})
        self.assertIn('<ol class="mark-key"', single)
        self.assertIn("<span>Only &lt;one&gt;</span>", single)
        pair = render_visuals_block_html([shot("before", "Old"), shot("after", "New")], search_dirs=[], concept_lookup={})
        captions = pair[pair.index('<div class="vis-cmp-captions">'):]
        self.assertIn("<span>Old</span>", captions)
        self.assertIn("<span>New</span>", captions)


class PlanMarkTests(ReviewFixture):
    def _errors(self, tmp: str, png: bytes, visual: dict) -> str:
        (Path(tmp) / "shot.png").write_bytes(png)
        plan = copy.deepcopy(self.sample_plan)
        plan["steps"][3]["visuals"] = [{"src": "shot.png", **visual}]
        try:
            build_artifact.validate_and_normalize_plan(
                self._build_sample_manifest(), plan, search_dirs=[Path(tmp), REPO_ROOT / "examples"])
        except build_artifact.PlanValidationError as exc:
            return str(exc)
        return ""

    def test_build_stops_when_a_label_would_hide_something(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            full = picture([(0, 0, WIDTH, HEIGHT)])
            self.assertIn("no empty spot for 'Buried'", self._errors(tmp, full, {"annotations": [box(40, 40, 10, 10, "Buried")]}))
            self.assertEqual(self._errors(tmp, picture([]), {"annotations": [box(40, 40, 10, 10, "Clear")]}), "")

    def test_a_picture_has_one_set_of_marks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            png = picture([])
            self.assertEqual(self._errors(tmp, png, {"marks_in_picture": True}), "")
            both = {"marks_in_picture": True, "annotations": [box(40, 40, 10, 10, "Twice")]}
            self.assertIn("Keep one set", self._errors(tmp, png, both))


class RecordingMarkTests(ReviewFixture):
    RETURNED = '{"drawn":1,"numbered":true,"marks":[{"kind":"box","x":10,"y":5.5,"w":30,"h":6,"label":"It\'s left"}]}'

    def test_take_gif_saves_the_marks_and_drops_stale_ones(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(recordings, "run_dir", return_value=Path(tmp) / "run"):
            downloads = Path(tmp) / "dl"
            downloads.mkdir()
            gif = downloads / "S1-step1.gif"

            def take(marks: str | None) -> Path:
                shutil.copy(EXAMPLE_MEDIA / "S2-step1.gif", gif)
                gif.touch()
                return take_gif(".", None, "S1-step1.gif", downloads, 300, marks)

            target = take(self.RETURNED)
            self.assertEqual(mark_files.load_marks(target)["marks"], [box(10, 5.5, 30, 6, "It's left")])
            self.assertEqual(mark_files.number_key(target), ["It's left"])
            take(json.dumps(self.RETURNED))  # some tools hand the string back quoted
            self.assertEqual(mark_files.number_key(target), ["It's left"])
            take(None)
            self.assertIsNone(mark_files.load_marks(target))
            with self.assertRaises(SystemExit):
                take('{"drawn": 1}')
            self.assertTrue(gif.is_file(), "a bad --marks leaves the export where it was")

    def test_board_lists_the_words_of_a_numbered_recording(self) -> None:
        from unmaze.board.e2e.panel import render_section_body_html

        with tempfile.TemporaryDirectory() as tmp:
            media = Path(tmp) / "media"
            media.mkdir()
            shutil.copy(EXAMPLE_MEDIA / "S2-step1.gif", media / "S1-step1.gif")
            (media / "S1-step1.marks.json").write_text(self.RETURNED)
            step = {"action": "Open", "expected": "Banner", "status": "pass", "gif": "media/S1-step1.gif"}
            (Path(tmp) / "results.json").write_text(json.dumps({
                "tested_sha": "4f2c9a1d7e3b", "summary": "Ok.",
                "scenarios": [{"id": "S1", "title": "T", "why": "W", "kind": "browser", "status": "pass", "steps": [step]}],
            }))
            model = e2e_results.prepare(e2e_results.load_results(Path(tmp) / "results.json"), {}, None, inline_gifs=True)
            self.assertIn("<span>It&#x27;s left</span>", render_section_body_html(model, []))

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_extracted_frames_have_no_marks_and_carry_their_places(self) -> None:
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(recordings, "run_dir", return_value=EXAMPLE_MEDIA.parent):
            plan = {"S1": {"kind": "browser", "compare": True, "steps": [1, 2]}}
            with mock.patch.object(recordings, "load_plan", return_value=plan):
                out = recordings.extract_frames(".", None, Path(tmp), ["S1"])
            self.assertTrue(out["ok"], out)
            self.assertEqual(len(out["frames"]), 4)
            for frame in out["frames"]:
                self.assertFalse(frame["marks_in_picture"])
                self.assertTrue(frame["annotations"])
                rgb = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", frame["png"], "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                     capture_output=True, check=True).stdout
                last = subprocess.run(["ffmpeg", "-loglevel", "error", "-sseof", "-0.2", "-i", str(EXAMPLE_MEDIA / f"S1-step{frame['step']}{'-before' if frame['role'] == 'before' else ''}.gif"),
                                       "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], capture_output=True, check=True).stdout
                self.assertGreater(recordings._red_count(last) - recordings._red_count(rgb), 300)

    @unittest.skipUnless(shutil.which("ffmpeg"), "needs ffmpeg")
    def test_a_recording_that_only_shows_marked_frames_says_so(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            last, gif = Path(tmp) / "last.png", Path(tmp) / "marked.gif"
            for args in ([str(EXAMPLE_MEDIA / "S2-step1.gif"), "-update", "1", str(last)], [str(last), str(gif)]):
                subprocess.run(["ffmpeg", "-loglevel", "error", "-i", *args], check=True)
            self.assertFalse(clean_frame("ffmpeg", gif)[1])


@unittest.skipUnless(os.environ.get("CHROME_BIN"), "set CHROME_BIN to run the browser test")
class MarkScriptTests(unittest.TestCase):
    def test_labels_in_a_live_page_cover_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copy(REPO_ROOT / "tests" / "browser" / "marks.html", tmp)
            shutil.copy(MARK_JS, tmp)
            res = subprocess.run(
                [os.environ["CHROME_BIN"], "--headless", "--disable-gpu", "--no-first-run", "--window-size=900,600",
                 "--virtual-time-budget=500", f"--user-data-dir={tmp}/profile", "--dump-dom", (Path(tmp) / "marks.html").as_uri()],
                capture_output=True, text=True, timeout=30, check=True)
            self.assertIn('<pre id="result">PASS</pre>', res.stdout, res.stdout[-1500:])


if __name__ == "__main__":
    unittest.main()
