---
name: ai-visual-production
description: Write image and video prompts that keep characters and places consistent across AI-generated scenes.
---

# Visual production

Method: character reference sheet, then one start frame per scene using it, then image-to-video from that frame.
All generation uses the ElevenLabs connector (`creative_*` tools). Keep one flow per video.

## Comic-book design, original characters
- Apply the universal character standard and its limit in the master instructions.
- Record each character in the character database (`MARVEL_CHARACTER_DATABASE.md`): silhouette, 2-3 colours, mask or helmet, physique, signature accessory, powers, flaw.
- A design must read from its black silhouette alone. No generic suits.
- House style is 2D anime: read `VISUAL_STYLE_GUIDE.md` and start every image and video prompt with
  "2D anime style, clean outlines, cel shading, painted background". Generate frames and clips in 16:9.
- Do not design or prompt Marvel, DC or other owned characters, logos or costumes, or close lookalikes.
- Reference sheet first (front, side, back, face), approved by the owner, then reused in every frame.

## Prompts
- Image: style, subject, action pose, place, light, lens, 16:9. Wire the reference image with `connect_from`; do not redescribe the face.
- Video: only motion, one camera move and one action. Keep the subject central; captions sit below the picture.
- Avoid readable text, fine finger work, crowds, grappling.
- Inspect every output (hands, extra limbs, face and armour drift) before spending on the next step.

## Models (estimates from 2027-01-02; always re-check with `estimate_only`)
| Use | Model | Credits |
|---|---|---|
| Hero reference sheet | `gemini-3-pro-image` | ~1,220 |
| Scene frame | `bytedance-seedream-5-lite` (if identity drifts, use gemini) | ~210 |
| Clip 5 s, budget | `kling-2.5-turbo` | ~2,100 |
| Clip 5 s, key shot | `kling-3-pro` | ~5,100 |

Read `creative_get_model_guide` before prompting a model. `creative_get_model_schema` lists its settings.
