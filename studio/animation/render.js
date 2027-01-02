// Render shots to MP4 with headless Chromium + FFmpeg.
//   node render.js                 whole Reel -> out/reel.mp4
//   node render.js s02             one shot   -> out/s02.mp4
//   node render.js s02 --preview   fast half-size, 15 fps check
//   node render.js --check         assert the characters really move
"use strict";
const fs = require("fs"), path = require("path"), { spawn, execFileSync } = require("child_process");
const { chromium } = require("playwright");

const here = __dirname, out = path.join(here, "out"), RATE = 44100;
const args = process.argv.slice(2), preview = args.includes("--preview"), only = args.find(a => !a.startsWith("--"));

// Synthesised effects, so there is nothing to license.
function sound(name) {
  const dur = { step: .18, slam: .5, boom: 1.6, whoosh: .45, charge: 1.2 }[name];
  const n = Math.round(dur * RATE), a = new Float32Array(n);
  let low = 0, seed = 7;
  for (let i = 0; i < n; i++) {
    const t = i / RATE, k = t / dur; seed = (seed * 16807) % 2147483647;
    const noise = seed / 1073741824 - 1;
    low += (noise - low) * (name === "whoosh" ? .04 + .25 * Math.sin(Math.PI * k) : name === "boom" ? .03 : .08);
    a[i] = name === "whoosh" ? low * Math.sin(Math.PI * k) * .9
      : name === "charge" ? (Math.sin(2 * Math.PI * (140 * t + 260 * t * t)) * .18 + low * .2) * k
      : (low * 2.2 + Math.sin(2 * Math.PI * (name === "step" ? 90 : 55 - 20 * k) * t) * .7) * Math.exp(-t * (name === "boom" ? 3 : 14)) * (name === "step" ? .45 : 1);
  }
  return a;
}

function readWav(file) { // any input -> mono float samples via ffmpeg
  const b = execFileSync("ffmpeg", ["-v", "error", "-i", file, "-f", "f32le", "-ac", "1", "-ar", String(RATE), "-"], { maxBuffer: 1 << 28 });
  return new Float32Array(b.buffer, b.byteOffset, b.length / 4);
}

function mixAudio(shots, file) {
  const total = shots.reduce((s, x) => s + x.seconds, 0), mix = new Float32Array(Math.round(total * RATE));
  const add = (data, at, gain) => { const o = Math.round(at * RATE); for (let i = 0; i < data.length && o + i < mix.length; i++) mix[o + i] += data[i] * gain; };
  for (let i = 0; i < mix.length; i++) { const t = i / RATE; mix[i] = (Math.sin(t * 2 * Math.PI * 55) + Math.sin(t * 2 * Math.PI * 82.5) * .6) * .045 * (1 + Math.sin(t * .9) * .4); }
  let start = 0, voices = 0, missing = 0;
  for (const shot of shots) {
    for (const [at, name] of shot.sfx || []) add(sound(name), start + at, .6);
    (shot.lines_of_speech || []).forEach((line, i) => {
      const f = path.join(here, "voice", `${shot.id}-${i}.wav`);
      if (!fs.existsSync(f)) return missing++;
      const data = readWav(f), length = data.length / RATE;
      if (line.at + length > shot.seconds + .05) throw new Error(`${shot.id} line ${i} is ${length.toFixed(2)}s and runs past the shot`);
      add(data, start + line.at, 1); voices++;
    });
    start += shot.seconds;
  }
  const wav = Buffer.alloc(44 + mix.length * 2);
  wav.write("RIFF"); wav.writeUInt32LE(36 + mix.length * 2, 4); wav.write("WAVEfmt ", 8); wav.writeUInt32LE(16, 16);
  wav.writeUInt16LE(1, 20); wav.writeUInt16LE(1, 22); wav.writeUInt32LE(RATE, 24); wav.writeUInt32LE(RATE * 2, 28);
  wav.writeUInt16LE(2, 32); wav.writeUInt16LE(16, 34); wav.write("data", 36); wav.writeUInt32LE(mix.length * 2, 40);
  mix.forEach((v, i) => wav.writeInt16LE(Math.round(Math.max(-1, Math.min(1, v)) * 32767), 44 + i * 2));
  fs.writeFileSync(file, wav);
  if (missing) console.warn(`warning: ${missing} spoken lines have no voice file (captions only). Run: python3 voice.py`);
  return voices;
}

async function openPage() {
  const browser = await chromium.launch(process.env.CHROME_PATH ? { executablePath: process.env.CHROME_PATH } : {});
  const page = await browser.newPage();
  page.on("pageerror", e => { throw e; });
  await page.setContent('<canvas width="1080" height="1920"></canvas>');
  for (const f of ["engine.js", "demo.js"]) await page.addScriptTag({ path: path.join(here, f) });
  return { browser, page };
}

const frame = (page, shot, t, lock, scale) => page.evaluate(([id, t, lock, scale]) => {
  const full = document.querySelector("canvas");
  drawFrame(full.getContext("2d"), REEL, REEL.shots.find(s => s.id === id), t, lock);
  if (scale === 1) return full.toDataURL("image/jpeg", .95).split(",")[1];
  const small = document.createElement("canvas"); small.width = 1080 * scale; small.height = 1920 * scale;
  small.getContext("2d").drawImage(full, 0, 0, small.width, small.height);
  return small.toDataURL("image/jpeg", .85).split(",")[1];
}, [shot, t, lock, scale]);

async function check(page, reel) {
  // With the camera locked, each character's joints must travel: a still image or a pan would fail.
  const moved = await page.evaluate(() => REEL.shots.flatMap(shot => shot.actors.map(a => {
    const joints = t => { const k = skeleton(...track(a.path, t), a.face, actorPose(a, t), a.s), r = k.hip;
      return [k.head, k.armF[2], k.armB[2], k.legF[2], k.legB[2]].map(p => [p[0] - r[0], p[1] - r[1]]); };
    let most = 0;
    for (let t = 0; t < shot.seconds; t += .1) joints(t).forEach((p, i) => { const q = joints(0)[i]; most = Math.max(most, Math.hypot(p[0] - q[0], p[1] - q[1])); });
    return { shot: shot.id, who: a.who, px: Math.round(most) };
  })));
  for (const m of moved) { console.log(`${m.shot} ${m.who}: limbs move up to ${m.px}px relative to the body`); if (m.px < 80) throw new Error("character is not animating"); }
  const a = await frame(page, reel.shots[0].id, 1.0, true, .5), b = await frame(page, reel.shots[0].id, 1.2, true, .5);
  if (a === b) throw new Error("locked-camera frames are identical");
  console.log("locked-camera frames differ: ok");
}

(async () => {
  const { browser, page } = await openPage();
  try {
    const reel = await page.evaluate(() => REEL);
    if (args.includes("--check")) return await check(page, reel);
    const shots = only ? reel.shots.filter(s => s.id === only) : reel.shots;
    if (!shots.length) throw new Error(`no shot ${only}`);
    fs.mkdirSync(out, { recursive: true });
    const name = (only || "reel") + (preview ? "-preview" : ""), file = path.join(out, name + ".mp4"), audio = path.join(out, name + ".wav");
    const fps = preview ? 15 : reel.fps, voices = mixAudio(shots, audio);
    const ff = spawn("ffmpeg", ["-y", "-v", "error", "-f", "image2pipe", "-framerate", String(fps), "-i", "-", "-i", audio,
      "-af", "loudnorm=I=-14:TP=-1.5", "-ar", "48000", "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
      "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart", file], { stdio: ["pipe", "inherit", "inherit"] });
    const done = new Promise((ok, bad) => ff.on("close", code => code ? bad(new Error("ffmpeg failed")) : ok()));
    const begun = Date.now();
    for (const shot of shots) for (let i = 0; i < shot.seconds * fps; i++)
      if (!ff.stdin.write(Buffer.from(await frame(page, shot.id, i / fps, false, preview ? .5 : 1), "base64")))
        await new Promise(r => ff.stdin.once("drain", r));
    ff.stdin.end(); await done; fs.unlinkSync(audio);
    console.log(`${file}  (${voices} voice lines, ${((Date.now() - begun) / 1000).toFixed(0)}s to render)`);
  } finally { await browser.close(); }
})().catch(e => { console.error(e.message); process.exit(1); });
