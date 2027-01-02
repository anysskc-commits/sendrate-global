# ElevenLabs (connector, no API key)
1. `account_get_usage` for the balance.
2. Voices: `creative_list_voices` (languages ["en"]). One voice per recurring character; record the id in the database.
3. Speech: `creative_generate_speech`, model `eleven_v4`, `generations_count` 1 (the default is 2 and doubles the cost).
4. Delivery: tags such as [hushed], [whispers], [calm, deep]; short sentences; about 2.3 words a second.
5. Effects: `creative_generate_in_flow`, node_type sfx, `eleven_text_to_sound_v3`, `duration_seconds`.
6. Music: node_type music, `eleven_music_v2_5`, `duration_seconds`, `instrumental` true.
7. Poll `creative_get_flow_run_status`; download; save as audio/<scene>_<line>.mp3, <scene>_sfx.mp3, music.mp3.

Seen on 2027-01-02: 63-character line 65 credits; 30 s music about 750; sound effect about 200 (estimates).
Never clone a real person's voice.

Before any generation here, follow the paid generation gate in MASTER_PROJECT_INSTRUCTIONS.md.
