---
name: cinematic-screenwriting
description: Turn a story into a timed scene-by-scene script and project.json with dialogue, narration, sound and music.
---

# Screenwriting

Output is `project.json` (shape: the template in the new-video skill's `knowledge/SCRIPT_AND_STORYBOARD_TEMPLATES.md`) and nothing that contradicts it.

- 45 to 58 s total, never 60 or more. Scenes of 4 to 6 s; default 5, which the budget video model produces.
- Speech runs about 2.3 words a second, starting 0.3 s in: a 5 s scene holds about 9 words. `assemble` refuses overruns.
- `lines[].who` is a key of `characters`; `narrator` has no `look`.
- Delivery tags like `[whispers]` go at the start of a line; they are removed from captions.
- Every spoken noun should be visible on screen in that scene.
- `sfx`: one short description of what is heard. `music`: one description for the whole video, instrumental.
- `headline`: the fixed hook caption, under 35 characters.
- Give each line a `caption` of 1-4 keywords; it is shown instead of the full sentence.
- First scene: hook image and line, no title card.
