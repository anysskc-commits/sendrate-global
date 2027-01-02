"""Offline tests of assembly. Run: python3 -m unittest studio/test_studio.py -v"""
import contextlib, io, json, shutil, subprocess, sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent / "plugin/skills/video-editing"))
import film

PROJECT = json.loads((Path(__file__).parent / "example.project.json").read_text())


def tone(path, seconds, video=False):
    src = ["-f", "lavfi", "-i", f"testsrc2=s=720x1280:r=24:d={seconds}"] if video else \
          ["-f", "lavfi", "-i", f"sine=frequency=330:d={seconds}"]
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-v", "error", "-y", *src, str(path)], check=True)


class Studio(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.dir)
        (self.dir / "project.json").write_text(json.dumps(PROJECT))

    def quiet(self, *argv):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            film.main(list(argv))
        return out.getvalue()

    def test_example_meets_the_standards(self):
        total = sum(s["seconds"] for s in PROJECT["scenes"])
        self.assertTrue(30 <= total <= 60, total)
        self.assertTrue(all(4 <= s["seconds"] <= 6 for s in PROJECT["scenes"]))

    def test_bad_scene_id_is_refused(self):
        bad = dict(PROJECT, scenes=[dict(PROJECT["scenes"][0], id="../x")])
        (self.dir / "project.json").write_text(json.dumps(bad))
        with self.assertRaises(SystemExit):
            film.load(self.dir)

    def test_assembles_vertical_video_with_audio_and_captions(self):
        _, p = film.load(self.dir)
        for path in film.needed(self.dir, p):
            video = path.suffix == ".mp4"
            tone(path, 10 if video else 1.5, video=video)
        self.quiet("assemble", str(self.dir))
        info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-of", "json", "-show_streams", "-show_format",
                                          str(self.dir / "final.mp4")], capture_output=True, check=True).stdout)
        video, audio = info["streams"]
        self.assertEqual((video["width"], video["height"], video["codec_name"]), (1080, 1920, "h264"))
        self.assertEqual(audio["codec_name"], "aac")
        self.assertAlmostEqual(float(info["format"]["duration"]), sum(s["seconds"] for s in p["scenes"]), delta=0.2)

    def test_dialogue_longer_than_scene_is_refused(self):
        _, p = film.load(self.dir)
        for path in film.needed(self.dir, p):
            video = path.suffix == ".mp4"
            tone(path, 10 if video else 8, video=video)
        with self.assertRaises(SystemExit):
            self.quiet("assemble", str(self.dir))


if __name__ == "__main__":
    unittest.main()
