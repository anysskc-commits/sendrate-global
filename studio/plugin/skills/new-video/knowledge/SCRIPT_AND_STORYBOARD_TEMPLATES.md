# Templates

## Concept
Title / Type (Lore Reel or Original) / Logline / Hook frame and line / Ending / Length / Estimated credits

## Script
| # | Seconds | Picture | Line (who) | Effect | Music |

## Storyboard
| # | Framing | Camera move | Key colour | Joins next scene by |

## Character reference sheet
Full body front, side, back and face, neutral background, materials and colours named, no text.

## Image prompt
Style, character (wired reference), action pose, place, light, lens, 16:9.

## Video prompt
One camera move. One subject action. How the shot ends. One continuous shot, no cuts.

## Voice instruction
[delivery tag] Line. voice_id, model.

## project.json
{"title","headline","caption","hashtags","music","characters":{name:{"voice_id","look"}},
 "scenes":[{"id","seconds","refs","image_prompt","video_prompt","lines":[{"who","text","caption"}],"sfx"}]}

## Production package (every Reel)
A. Concept: title, storyline, hook, duration, intended feeling.
B. Script: narration and dialogue with timestamps.
C. Storyboard, per shot: number and time, narration, picture, character action, camera (angle, lens, move, framing),
   animation over time, lighting and atmosphere, transition.
D. Video prompt per shot: character and costume, position and movement, background, camera, style, lighting and colour,
   effects, continuity with neighbouring shots, composition (16:9 picture inside the 9:16 frame).
   No vague "epic fight, 4K". Split a shot only if the model requires it, keeping direction and action.
E. Audio and edit: narration and dialogue timing, music mood and level, effect per action, impacts, highlighted caption words,
   rhythm, export (1080x1920, H.264, AAC).
Before the prompts, write a continuity guide: characters, costumes, colours, power effects, battlefield map, light direction.

## Research sheet (before the concept)
| Claim | Comic, film, rumour, theory or original | Source link |

## Character check (before storyboard and prompts)
| Character | Status: original, public domain, owned | Source | Consistency anchors |
An owned character gets no visual row or prompt.
