---
name: new-video
description: Produce a finished vertical video for the What The World Is Hiding page from an idea, end to end. Use for /new-video <idea> or when the owner asks for a new video.
---

# New video

First read `knowledge/MASTER_PROJECT_INSTRUCTIONS.md` beside this file and follow it; read the other documents there as needed.

Idea: `$ARGUMENTS`. If it is empty, offer three ideas and stop.
Work folder: `studio/projects/<slug>/` (never commit it).

Load each skill when its step starts. Stop at every **Gate** and wait for the owner.

1. **Research** the idea and what is trending around it (`facebook-growth`); for a Marvel topic also run `marvel-comics-research`.
2. **Story** (`cinematic-story`): logline, hook, three beats, ending. Gate: owner picks or edits.
3. **Script and scenes** (`cinematic-screenwriting`, `cinematic-director`): write `project.json`, shaped like the template in `knowledge/SCRIPT_AND_STORYBOARD_TEMPLATES.md`.
4. **Prompts** (`ai-visual-production`): fill `look`, `image_prompt`, `video_prompt`.
5. **Budget**: follow the paid generation gate in the master instructions: itemised costs, total, credits left. Gate: no generation before an explicit yes.
6. **References and frames**: `creative_create_flow`, then `creative_generate_image`. Save to `refs/<name>.png` and `frames/<scene>.png`, and look at each. Gate: owner approves the look.
7. **Test clip**: one scene with `creative_generate_video`, image connected as the start frame. Gate: owner approves.
8. **Clips**: the rest, saved to `clips/<scene>.mp4`.
9. **Audio**: `creative_generate_speech` (`generations_count` 1; voice from the character database or `creative_list_voices`), then `sfx` and `music` with `creative_generate_in_flow`. Save as `audio/<scene>_<line>.mp3`, `audio/<scene>_sfx.mp3`, `audio/music.mp3`.
10. **Edit** (`video-editing`): `film.py assemble <folder>`.
11. **Publish pack** (`facebook-growth`): write `publish.md`, send `final.mp4` and `publish.md` to the owner.

Poll `creative_get_flow_run_status`, then download each `generation_links` URL with `curl -o`.

## Rules
- Original characters only. Films and comics may inspire genre, tone or theme, never their characters, actors, logos, footage or music.
- Never a real person's face or voice. Never clone a voice.
- Never repeat a generation call to retry without approval: each call charges again.
- A failed or skipped step is reported as it happened. Never present placeholder media as generated.
- The container is temporary: send finished files to the owner.
- If a download host is blocked, ask to allow exactly the host named in the error.
