// One Reel = shots. Edit this file to direct; engine.js holds the rigs, presets and effects.
const REEL = {
  headline: "Never take the key",
  fps: 30,
  shots: [
    {
      id: "s01", seconds: 5,
      camera: [[0, { x: 620, y: 600, z: 1.12 }], [2.2, { x: 900, y: 590, z: 1.0 }], [5, { x: 1080, y: 640, z: 1.22 }]],
      actors: [
        { who: "brinewarden", face: 1, s: 1, seed: 1,
          path: [[0, [120, GROUND]], [.8, [230, GROUND]], [2.9, [900, GROUND]], [5, [920, GROUND]]],
          poses: [[0, "guard"], [.6, "run"], [2.7, "run"], [3.2, "guard"], [4.4, "guard"], [5, "windup"]] },
        { who: "keeper", face: -1, s: 1.08, seed: 4,
          path: [[0, [1500, GROUND]], [5, [1440, GROUND]]],
          poses: [[0, "idle"], [3, "idle"], [3.8, "cast"], [5, "cast"]] },
      ],
      effects: [
        { type: "dust", at: .8, pos: [230, GROUND] }, { type: "dust", at: 1.3, pos: [360, GROUND] }, { type: "dust", at: 1.8, pos: [540, GROUND] },
        { type: "dust", at: 2.3, pos: [720, GROUND] }, { type: "dust", at: 2.9, pos: [910, GROUND] },
        { type: "charge", at: 3.6, dur: 1.4, pos: [1250, 610] },
      ],
      lines: [[1, 1.4]],
      lines_of_speech: [
        { at: .2, show: 2.2, who: "narrator", say: "Nobody who takes the key comes back.", caption: "NOBODY COMES BACK" },
        { at: 2.65, show: 2.2, who: "keeper", say: "That key is not yours.", caption: "NOT YOURS" },
      ],
      sfx: [[.85, "step"], [1.25, "step"], [1.65, "step"], [2.05, "step"], [2.45, "step"], [2.9, "slam"], [3.6, "charge"]],
    },
    {
      id: "s02", seconds: 5,
      camera: [[0, { x: 1160, y: 640, z: 1.3 }], [.9, { x: 1150, y: 610, z: 1.12 }], [1.5, { x: 1150, y: 610, z: 1.5 }], [2.1, { x: 1200, y: 600, z: 1.05 }], [5, { x: 1260, y: 620, z: .98 }]],
      actors: [
        { who: "brinewarden", face: 1, s: 1, seed: 1,
          path: [[0, [920, GROUND]], [.6, [880, GROUND]], [1.05, [1130, GROUND - 130]], [1.35, [1170, GROUND]], [2.2, [1060, GROUND]], [5, [1040, GROUND]]],
          poses: [[0, "windup"], [.6, "windup"], [1.05, "kick"], [1.35, "strike"], [1.6, "strike"], [2.2, "recoil"], [3.2, "guard"], [5, "guard"]] },
        { who: "keeper", face: -1, s: 1.08, seed: 4,
          path: [[0, [1440, GROUND]], [1.35, [1470, GROUND]], [2.1, [1760, GROUND]], [3.6, [1720, GROUND]], [5, [1620, GROUND]]],
          poses: [[0, "cast"], [1.0, "guard"], [1.35, "guard"], [1.7, "recoil"], [2.6, "recoil"], [3.4, "idle"], [4.2, "cast"], [5, "cast"]] },
      ],
      effects: [
        { type: "blast", at: 1.35, pos: [1360, 660] }, { type: "dust", at: 2.1, pos: [1760, GROUND] }, { type: "dust", at: 2.2, pos: [1060, GROUND] },
        { type: "charge", at: 3.9, dur: .6, pos: [1440, 610] }, { type: "bolt", at: 4.5, dur: .5, pos: [1430, 610], to: [1100, 640] },
      ],
      shakes: [[1.35, 42], [2.1, 14]],
      lines: [[.55, .8], [4.5, .5]],
      flashes: [1.35],
      lines_of_speech: [
        { at: .1, show: 1.1, who: "brinewarden", say: "Then stop me.", caption: "STOP ME" },
        { at: 2.5, show: 2.2, who: "narrator", say: "But the Keeper does not fall.", caption: "HE DOES NOT FALL" },
      ],
      sfx: [[.6, "whoosh"], [1.35, "boom"], [2.15, "slam"], [3.9, "charge"], [4.5, "whoosh"]],
    },
  ],
};
