#!/usr/bin/env python3
"""Free local voices (Kokoro, Apache-2.0). Writes voice/<shot>-<line>.wav for every line in demo.js.

Setup once:  pip install kokoro-onnx soundfile
Then download kokoro-v1.0.onnx and voices-v1.0.bin into a folder and set KOKORO_DIR to it:
https://github.com/thewh1teagle/kokoro-onnx/releases/tag/model-files-v1.0
"""
import json
import os
import subprocess
from pathlib import Path

import soundfile
from kokoro_onnx import Kokoro

HERE = Path(__file__).parent
VOICES = {"narrator": ("bm_george", 1.05), "keeper": ("am_onyx", 0.9), "brinewarden": ("bf_emma", 1.0)}


def main():
    models = Path(os.environ["KOKORO_DIR"])
    tts = Kokoro(str(models / "kokoro-v1.0.onnx"), str(models / "voices-v1.0.bin"))
    reel = json.loads(subprocess.check_output(
        ["node", "-e", "const GROUND=0;eval(require('fs').readFileSync('demo.js','utf8')+';console.log(JSON.stringify(REEL))')"],
        cwd=HERE))
    (HERE / "voice").mkdir(exist_ok=True)
    for shot in reel["shots"]:
        for i, line in enumerate(shot.get("lines_of_speech", [])):
            voice, speed = VOICES[line["who"]]
            audio, rate = tts.create(line["say"], voice=voice, speed=speed, lang="en-gb" if voice[0] == "b" else "en-us")
            soundfile.write(HERE / "voice" / f"{shot['id']}-{i}.wav", audio, rate)
            print(shot["id"], i, line["who"], f"{len(audio) / rate:.2f}s")


if __name__ == "__main__":
    main()
