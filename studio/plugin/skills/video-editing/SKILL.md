---
name: video-editing
description: Assemble clips, voices, effects and music into a 9:16 Facebook Reel with film.py and check it.
---

# Editing

`python3 film.py assemble <folder>` (the script beside this file) builds `final.mp4`: 1080x1920, 30 fps, with `headline` set: 16:9 picture on black under a fixed caption, dialogue captions, effects under voice,
music ducked under both, loudness -14 LUFS. Order is the order of `scenes`; cuts are hard cuts.

Then check, and fix before delivering:
- Frames: `ffmpeg -i final.mp4 -vf "fps=1,scale=270:-1,tile=5x4" -frames:v 3 sheet%d.png`, then look at the sheets.
- Hook visible in the first second. No dead air over 1 s unless intended. Captions match speech and hide no face.
- You cannot hear the file: say so, and ask the owner to listen once for voice tone, mix and sync.

To change one thing, replace that one file in `clips/` or `audio/` (with approval for the cost) and assemble again.
`film.py missing <folder>` lists what is not there yet. Audio inside a generated clip is discarded.
