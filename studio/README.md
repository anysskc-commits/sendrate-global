# Studio

Video production for the "What The World Is Hiding" page. Separate from SendRate Global.

Start in a Claude session on this branch: `/new-video <your idea>`

| Piece | Where |
|---|---|
| Skills | `.claude/skills/` (new-video and six specialists) |
| Images, clips, voices, effects, music | ElevenLabs connector in Claude (OAuth, no API keys) |
| Assembly | `python3 studio/film.py assemble <folder>` (needs ffmpeg) |
| Characters and voices | `studio/universe.md`, `studio/voices.json` |
| Example project | `studio/example.project.json` |
| Output | `studio/projects/` (not committed) |
| Tests | `python3 -m unittest studio/test_studio.py` |

Publishing is manual through Meta Business Suite.
