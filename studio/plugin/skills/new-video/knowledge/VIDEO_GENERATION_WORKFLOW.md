# Images and video
Route: the ElevenLabs connector, which also serves Kling, Veo, Seedance and Runway models. One flow per video.
`creative_generate_image` then `creative_generate_video` with the frame in `connect_from`.
Always `estimate_only` first. Estimates on 2027-01-02:

| Use | Model | Credits |
|---|---|---|
| Character reference | gemini-3-pro-image | 1,218 (spent once, confirmed) |
| Scene frame | bytedance-seedream-5-lite | 212 |
| 5 s clip, budget | kling-2.5-turbo | 2,121 |
| 5 s clip, key shot | kling-3-pro | 5,090 |
| 5 s clip | veo-3.1-lite | 2,424 |
| 5 s clip | bytedance-seedance-v2.5 | 14,005 |

Video prompts describe motion only: one camera move, one action, "one continuous shot".
Check every clip for hands, extra limbs, face and armour drift.
The Runway Dev connector manages accounts and cannot generate; its account has no project or credits.

Before any generation here, follow the paid generation gate in MASTER_PROJECT_INSTRUCTIONS.md.
