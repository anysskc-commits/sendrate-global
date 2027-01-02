# Zero-cost animation prototype

Rigged 2D characters drawn in Chromium, encoded with FFmpeg. No paid services, no image or video models.

    npm i -g playwright && npx playwright install chromium   # once
    node render.js s02 --preview    # one shot, half size, 15 fps
    node render.js --check          # proves the characters move with the camera locked
    node render.js                  # whole Reel -> out/reel.mp4

Needs Node 18+ and FFmpeg. If Playwright is installed globally, set `NODE_PATH="$(npm root -g)"`.
Voices (optional, free, local): see the top of `voice.py`. Without them the Reel renders with captions only.

- `demo.js`: shots, camera, poses over time, effects, dialogue. Edit this to direct.
- `engine.js`: character rigs, pose presets, background, effects, frame layout.

Limits: side view only, no mouths or faces, feet can slide, hits are not solved for contact, mono audio,
one background, two characters. A new character is a new drawing function in `engine.js`.
