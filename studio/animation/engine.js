// 2D rig engine. Everything is a pure function of time, so any frame can be previewed on its own.
"use strict";
const W = 1920, H = 1080, GROUND = 930;
const INK = "#0b0d12";
const lerp = (a, b, k) => a + (b - a) * k;
const clamp = (v, a = 0, b = 1) => Math.max(a, Math.min(b, v));
const ease = k => (k < .5 ? 4 * k * k * k : 1 - (-2 * k + 2) ** 3 / 2);
const rand = n => { const s = Math.sin(n * 127.1 + 311.7) * 43758.5453; return s - Math.floor(s); };
const rad = d => d * Math.PI / 180;

// Angles in degrees: 0 hangs straight down, positive swings toward where the character faces.
const POSES = {
  idle:    { lean: 3,  head: 0,  armF: [18, 35],  armB: [-14, 30], legF: [14, -8],  legB: [-14, -6], drop: 0 },
  guard:   { lean: 14, head: 4,  armF: [55, 95],  armB: [25, 110], legF: [34, -42], legB: [-28, -22], drop: 34 },
  windup:  { lean: -16, head: 8, armF: [-100, 70], armB: [62, 40], legF: [42, -55], legB: [-34, -12], drop: 40 },
  strike:  { lean: 30, head: -6, armF: [96, 4],   armB: [-55, 55], legF: [58, -62], legB: [-46, -4], drop: 50 },
  kick:    { lean: -22, head: 10, armF: [-30, 50], armB: [58, 45], legF: [96, -6],  legB: [-8, -14], drop: 8 },
  cast:    { lean: 12, head: 0,  armF: [90, 8],   armB: [70, 40],  legF: [26, -20], legB: [-30, -10], drop: 16 },
  recoil:  { lean: -30, head: -18, armF: [-45, 35], armB: [-80, 20], legF: [48, -30], legB: [-4, -62], drop: 44 },
};

const mix = (a, b, k) => Array.isArray(a) ? a.map((v, i) => lerp(v, b[i], k))
  : typeof a === "object" ? Object.fromEntries(Object.keys(a).map(n => [n, mix(a[n], b[n], k)]))
  : lerp(a, b, k);

// Procedural run cycle: a reusable preset like the poses above.
function runPose(t, speed = 2.6) {
  const p = t * speed * Math.PI * 2, leg = o => [52 * Math.sin(p + o), -20 - 70 * Math.max(0, Math.cos(p + o))];
  return { lean: 24, head: -4, armF: [-48 * Math.sin(p), 80], armB: [48 * Math.sin(p), 80],
           legF: leg(0), legB: leg(Math.PI), drop: 18 - 16 * Math.abs(Math.cos(p)) };
}
const poseOf = (name, t) => name === "run" ? runPose(t) : POSES[name];

// Keys: [[time, value, ...], ...] sorted by time.
function segment(keys, t) {
  let i = 0;
  while (i < keys.length - 2 && t >= keys[i + 1][0]) i++;
  const a = keys[i], b = keys[i + 1] || a;
  return [a, b, ease(clamp((t - a[0]) / ((b[0] - a[0]) || 1)))];
}
const track = (keys, t) => { const [a, b, k] = segment(keys, t); return mix(a[1], b[1], k); };
const actorPose = (actor, t) => {
  const [a, b, k] = segment(actor.poses, t);
  const p = mix(poseOf(a[1], t), poseOf(b[1], t), k);
  p.lean += 1.5 * Math.sin(t * 2.4 + actor.seed);   // breathing
  return p;
};

function skeleton(x, y, face, p, s) {
  const dir = (from, deg, len) => [from[0] + face * Math.sin(rad(deg)) * len * s, from[1] + Math.cos(rad(deg)) * len * s];
  const legLen = (l) => Math.cos(rad(l[0])) * 150 + Math.cos(rad(l[0] + l[1])) * 150;
  const hip = [x, y - (Math.max(legLen(p.legF), legLen(p.legB)) + 22 - p.drop * .2) * s];
  const neck = [hip[0] + face * Math.sin(rad(p.lean)) * 190 * s, hip[1] - Math.cos(rad(p.lean)) * 190 * s];
  const limb = (root, ang, a, b) => { const mid = dir(root, ang[0], a); return [root, mid, dir(mid, ang[0] + ang[1], b)]; };
  const sh = o => [neck[0] + face * o * s, neck[1] + 34 * s];
  return { hip, neck, head: [neck[0] + face * Math.sin(rad(p.lean + p.head)) * 46 * s, neck[1] - Math.cos(rad(p.lean + p.head)) * 46 * s],
           armF: limb(sh(26), p.armF, 118, 112), armB: limb(sh(-26), p.armB, 118, 112),
           legF: limb([hip[0] + face * 20 * s, hip[1]], p.legF, 150, 150), legB: limb([hip[0] - face * 20 * s, hip[1]], p.legB, 150, 150) };
}

// ---------- drawing ----------
function shape(c, pts, fill, shade, line = 7) {
  c.beginPath(); pts.forEach((p, i) => i ? c.lineTo(...p) : c.moveTo(...p)); c.closePath();
  c.fillStyle = fill; c.fill();
  if (shade) { // one hard cel shadow, offset inside the silhouette
    c.save(); c.clip(); c.translate(-14, 12); c.beginPath();
    pts.forEach((p, i) => i ? c.lineTo(p[0] + 26, p[1]) : c.moveTo(p[0] + 26, p[1]));
    c.closePath(); c.fillStyle = shade; c.globalCompositeOperation = "source-atop"; c.globalAlpha = .55;
    c.fill("evenodd"); c.restore();
  }
  c.lineWidth = line; c.strokeStyle = INK; c.lineJoin = "round"; c.stroke();
}
function bone(c, a, b, wa, wb, fill, shade) {
  const dx = b[0] - a[0], dy = b[1] - a[1], n = Math.hypot(dx, dy) || 1, nx = -dy / n, ny = dx / n;
  shape(c, [[a[0] + nx * wa, a[1] + ny * wa], [b[0] + nx * wb, b[1] + ny * wb],
            [b[0] - nx * wb, b[1] - ny * wb], [a[0] - nx * wa, a[1] - ny * wa]], fill, null);
  c.beginPath(); c.moveTo(a[0] - nx * wa * .45, a[1] - ny * wa * .45); c.lineTo(b[0] - nx * wb * .45, b[1] - ny * wb * .45);
  c.lineWidth = wb * .8; c.strokeStyle = shade; c.lineCap = "round"; c.stroke();
}
function dot(c, p, r, fill, line = 6) {
  c.beginPath(); c.arc(p[0], p[1], r, 0, 7); c.fillStyle = fill; c.fill();
  if (line) { c.lineWidth = line; c.strokeStyle = INK; c.stroke(); }
}
function glow(c, p, r, color, alpha = 1) {
  const g = c.createRadialGradient(p[0], p[1], 0, p[0], p[1], r);
  g.addColorStop(0, color); g.addColorStop(1, "rgba(0,0,0,0)");
  c.save(); c.globalCompositeOperation = "lighter"; c.globalAlpha = alpha; c.fillStyle = g;
  c.fillRect(p[0] - r, p[1] - r, r * 2, r * 2); c.restore();
}

// Cloth and chain lag behind by sampling where the body was a moment earlier.
const rootAt = (actor, t) => track(actor.path, t);

function brinewarden(c, actor, t, k) {
  const { face, s } = actor, vx = (rootAt(actor, t)[0] - rootAt(actor, t - .12)[0]);
  const armour = "#3f8f7c", dark = "#1f4f47", bronze = "#b8863b", bronzeD = "#6f4a1e";
  const cape = [], drag = clamp(Math.abs(vx) / 120);
  for (let i = 0; i <= 6; i++) {
    const f = i / 6, flap = Math.sin(t * 9 - i) * 26 * f * (.35 + drag);
    cape.push([k.neck[0] - face * (30 + f * (90 + 190 * drag)) * s, k.neck[1] + (20 + f * (300 - 190 * drag)) * s + flap * s]);
  }
  const hem = cape[6];
  shape(c, [[k.neck[0] + face * 20 * s, k.neck[1]], ...cape, [hem[0] + face * 45 * s, hem[1] - 8 * s], [hem[0] + face * 60 * s, hem[1] + 28 * s],
            [hem[0] + face * 92 * s, hem[1] - 22 * s], [k.hip[0] - face * 20 * s, k.hip[1]]], "#a5262f", "#5e1119");
  const arm = (a, fill, sh) => { bone(c, a[0], a[1], 34 * s, 24 * s, fill, sh); bone(c, a[1], a[2], 28 * s, 34 * s, bronze, bronzeD); dot(c, a[1], 16 * s, bronze, 5); dot(c, a[2], 27 * s, bronze); };
  const leg = (l, fill, sh) => { bone(c, l[0], l[1], 42 * s, 28 * s, fill, sh); bone(c, l[1], l[2], 32 * s, 40 * s, fill, sh); shape(c, [[l[1][0] - 24 * s, l[1][1] - 18 * s], [l[1][0] + face * 34 * s, l[1][1]], [l[1][0] - 20 * s, l[1][1] + 24 * s]], bronze, bronzeD, 5);
    shape(c, [[l[2][0] - face * 34 * s, l[2][1] - 16 * s], [l[2][0] + face * 58 * s, l[2][1] - 8 * s], [l[2][0] + face * 66 * s, l[2][1] + 22 * s], [l[2][0] - face * 36 * s, l[2][1] + 22 * s]], "#2b3b40"); };
  arm(k.armB, dark, "#163a34"); leg(k.legB, dark, "#163a34"); leg(k.legF, armour, dark);
  const { neck: n, hip: h } = k;
  shape(c, [[n[0] - 78 * s, n[1] + 6 * s], [n[0] + 82 * s, n[1] + 6 * s], [n[0] + face * 20 * s + 66 * s, n[1] + 92 * s], [h[0] + 46 * s, h[1] + 8 * s], [h[0] - 46 * s, h[1] + 8 * s], [n[0] + face * 10 * s - 68 * s, n[1] + 96 * s]], armour, dark);
  shape(c, [[h[0] - 52 * s, h[1] - 16 * s], [h[0] + 52 * s, h[1] - 16 * s], [h[0] + 44 * s, h[1] + 20 * s], [h[0] - 44 * s, h[1] + 20 * s]], bronze, bronzeD);
  const chest = [(n[0] + h[0]) / 2 + face * 16 * s, n[1] + 62 * s];
  dot(c, chest, 24 * s, bronze); dot(c, chest, 11 * s, "#ffc259", 3); glow(c, chest, 60 * s, "#ffb13b", .5);
  shape(c, [[n[0] - 30 * s, n[1] - 18 * s], [n[0] + 34 * s, n[1] - 18 * s], [n[0] + 46 * s, n[1] + 16 * s], [n[0] - 44 * s, n[1] + 16 * s]], bronze, bronzeD, 6); // gorget
  // helmet
  const hd = k.head, fx = v => hd[0] + face * v * s, fy = v => hd[1] + v * s;
  shape(c, [[fx(-18), fy(-62)], [fx(14), fy(-122)], [fx(26), fy(-64)]], bronze, bronzeD);
  shape(c, [[fx(-58), fy(8)], [fx(-48), fy(-48)], [fx(-6), fy(-72)], [fx(46), fy(-54)], [fx(68), fy(-6)], [fx(52), fy(48)], [fx(-34), fy(50)]], armour, dark);
  shape(c, [[fx(0), fy(-22)], [fx(68), fy(-14)], [fx(62), fy(8)], [fx(6), fy(4)]], "#ffb02e", null, 5);
  glow(c, [fx(42), fy(-7)], 90 * s, "#ff9d1c", .75);
  dot(c, [fx(-22), fy(14)], 13 * s, bronze, 4);
    arm(k.armF, armour, dark);
  c.beginPath(); c.ellipse(k.armF[0][0], k.armF[0][1] + 4 * s, 34 * s, 30 * s, 0, Math.PI, 0); c.closePath();
  c.fillStyle = bronze; c.fill(); c.lineWidth = 6; c.strokeStyle = INK; c.stroke();
  // anchor chain: wraps the right gauntlet, tail follows where the hand was
  for (let i = 0; i < 4; i++) dot(c, [lerp(k.armF[1][0], k.armF[2][0], .3 + i * .22), lerp(k.armF[1][1], k.armF[2][1], .3 + i * .22)], 15 * s, "#8d97a3", 5);
  let prev = k.armF[2];
  for (let i = 1; i <= 7; i++) {
    const tt = t - i * .028, q = skeleton(...rootAt(actor, tt), face, actorPose(actor, tt), s).armF[2];
    const p = [q[0] - face * i * 5 * s, q[1] + i * 19 * s];
    c.beginPath(); c.ellipse((p[0] + prev[0]) / 2, (p[1] + prev[1]) / 2, 17 * s, 9 * s, Math.atan2(p[1] - prev[1], p[0] - prev[0]), 0, 7);
    c.lineWidth = 11 * s; c.strokeStyle = INK; c.stroke(); c.lineWidth = 5 * s; c.strokeStyle = "#a7b1bd"; c.stroke(); prev = p;
  }
  shape(c, [[prev[0] - 10 * s, prev[1]], [prev[0] + 10 * s, prev[1]], [prev[0] + 40 * s, prev[1] + 30 * s], [prev[0] + 14 * s, prev[1] + 30 * s], [prev[0], prev[1] + 46 * s], [prev[0] - 14 * s, prev[1] + 30 * s], [prev[0] - 40 * s, prev[1] + 30 * s]], "#8d97a3", null, 5);
}

function keeper(c, actor, t, k) {
  const { face, s } = actor, coat = "#2c3550", coatD = "#171d30";
  const arm = (a, fill) => { bone(c, a[0], a[1], 24 * s, 18 * s, fill, coatD); bone(c, a[1], a[2], 22 * s, 12 * s, fill, coatD);
    for (let i = -1; i <= 1; i++) bone(c, a[2], [a[2][0] + face * 34 * s, a[2][1] + i * 18 * s + 10 * s], 7 * s, 2 * s, "#b9c9c4", "#7f948f"); };
  const leg = l => { bone(c, l[0], l[1], 24 * s, 17 * s, coatD, INK); bone(c, l[1], l[2], 17 * s, 14 * s, coatD, INK);
    shape(c, [[l[2][0] - face * 20 * s, l[2][1] - 6 * s], [l[2][0] + face * 62 * s, l[2][1] + 20 * s], [l[2][0] - face * 20 * s, l[2][1] + 22 * s]], "#101522"); };
  arm(k.armB, coatD); leg(k.legB); leg(k.legF);
  const { neck: n, hip: h } = k, sway = Math.sin(t * 4) * 16 * s, knee = h[1] + 190 * s;
  shape(c, [[n[0] - 60 * s, n[1]], [n[0] + 60 * s, n[1]], [h[0] + face * 44 * s, h[1]], [h[0] + face * 96 * s + sway, knee], [h[0] + face * 40 * s + sway, knee - 34 * s],
            [h[0] + sway, knee + 30 * s], [h[0] - face * 52 * s + sway, knee - 20 * s], [h[0] - face * 130 * s + sway * 2, knee + 14 * s], [h[0] - face * 46 * s, h[1]]], coat, coatD);
  [[.25, 30], [.5, -26], [.72, 8], [.9, -34]].forEach(([f, o], i) => dot(c, [lerp(n[0], h[0], f) + o * s, lerp(n[1], h[1], f) + 18 * s], (9 + i % 2 * 5) * s, "#c8c2ac", 3));
  const hd = k.head, fx = v => hd[0] + face * v * s, fy = v => hd[1] + v * s;
  shape(c, [[fx(-34), fy(44)], [fx(-40), fy(-34)], [fx(42), fy(-34)], [fx(36), fy(44)]], "#05070d");
  dot(c, [fx(6), fy(2)], 8 * s, "#eafffb", 0); dot(c, [fx(32), fy(2)], 8 * s, "#eafffb", 0);
  glow(c, [fx(20), fy(2)], 74 * s, "#8ffff0", .8);
  shape(c, [[fx(-98), fy(-26)], [fx(-48), fy(-38)], [fx(-36), fy(-104)], [fx(38), fy(-96)], [fx(50), fy(-38)], [fx(104), fy(-18)], [fx(0), fy(-30)]], coat, coatD);
  arm(k.armF, coat);
}
const CHARACTERS = { brinewarden, keeper };

function background(c, cam, t) {
  const g = c.createLinearGradient(0, 0, 0, H);
  g.addColorStop(0, "#0e5a6e"); g.addColorStop(.6, "#08283c"); g.addColorStop(1, "#04101c");
  c.fillStyle = g; c.fillRect(0, 0, W, H);
  for (let i = 0; i < 6; i++) { // light shafts
    const x = i * 380 - cam.x * .1 % 380 + Math.sin(t * .6 + i) * 40;
    c.save(); c.globalCompositeOperation = "lighter"; c.globalAlpha = .055; c.fillStyle = "#7ff3ff";
    c.beginPath(); c.moveTo(x, 0); c.lineTo(x + 150, 0); c.lineTo(x - 130, H); c.lineTo(x - 420, H); c.fill(); c.restore();
  }
  const layer = (depth, draw) => { c.save(); c.translate(-(cam.x - W / 2) * depth, -(cam.y - H / 2) * depth); draw(); c.restore(); };
  layer(.25, () => { // distant drowned lighthouse with a turning lamp
    shape(c, [[1330, 900], [1370, 260], [1480, 260], [1520, 900]], "#0b3346", null, 0);
    shape(c, [[1355, 265], [1425, 190], [1495, 265]], "#0b3346", null, 0);
    const a = Math.sin(t * 1.3);
    c.save(); c.globalCompositeOperation = "lighter"; c.globalAlpha = .12; c.fillStyle = "#ffe9a8";
    c.beginPath(); c.moveTo(1425, 250); c.lineTo(1425 + a * 1500, 40); c.lineTo(1425 + a * 1500, 420); c.fill(); c.restore();
    glow(c, [1425, 252], 90, "#ffe08a", .9);
  });
  layer(.55, () => { for (let i = -2; i < 9; i++) { const x = i * 430 + rand(i) * 120, top = 380 + rand(i + 9) * 280;
    shape(c, [[x, 960], [x + 14, top + 30], [x + 30, top], [x + 62, top + 44], [x + 90, top + 12], [x + 110, 960]], "#0d3a46", "#06222c", 6); } });
  layer(1, () => {
    shape(c, [[-900, GROUND + 14], [2900, GROUND + 14], [2900, 1500], [-900, 1500]], "#122b33", null, 8);
    for (let i = 0; i < 46; i++) { const x = -800 + i * 80 + rand(i) * 50, y = GROUND + 30 + rand(i + 3) * 110, r = 10 + rand(i + 5) * 28;
      shape(c, [[x - r, y], [x - r * .3, y - r * .7], [x + r, y - r * .2], [x + r * .6, y + r * .4]], "#1c414a", null, 4); }
  });
}

function effect(c, e, t) {
  const a = t - e.at;
  if (a < 0) return;
  const [x, y] = e.pos || [0, 0];
  if (e.type === "dust" && a < .9) for (let i = 0; i < 9; i++) {
    const k = a / .9; c.globalAlpha = (1 - k) * .8;
    dot(c, [x + (rand(i + e.at) - .5) * 190 * (1 + k * 2), y - rand(i) * 70 * k - 8], 10 + 30 * k * rand(i + 2), "#5f8a8c", 0); c.globalAlpha = 1;
  }
  if (e.type === "bolt" && a < e.dur) {
    const p = [lerp(x, e.to[0], a / e.dur), lerp(y, e.to[1], a / e.dur)];
    for (let i = 5; i >= 0; i--) { const q = [p[0] - (e.to[0] - x) * i * .04, p[1] + Math.sin(a * 40 + i) * 12]; glow(c, q, 130 - i * 16, "#6dffe9", .8); }
    dot(c, p, 34, "#f2fffd", 0);
  }
  if (e.type === "charge" && a < e.dur) { glow(c, e.pos, 50 + 190 * a / e.dur, "#6dffe9", .9);
    for (let i = 0; i < 14; i++) { const q = (a * 2 + rand(i)) % 1, r = (1 - q) * 220, g = rand(i + 7) * 7; dot(c, [x + Math.cos(g) * r, y + Math.sin(g) * r], 5, "#d6fffa", 0); } }
  if (e.type === "blast" && a < 1.9) {
    for (let i = 0; i < 16; i++) { const ang = rand(i + 1) * 7, d = (60 + rand(i + 4) * 260) * (1 - Math.exp(-a * 3)); // smoke
      c.globalAlpha = clamp(1 - a / 1.9) * .75;
      dot(c, [x + Math.cos(ang) * d, y + Math.sin(ang) * d * .6 - a * 90], 34 + 70 * rand(i + 8) * clamp(a * 2), i % 3 ? "#2c4750" : "#486a70", 0); c.globalAlpha = 1; }
    if (a < .5) { glow(c, [x, y], 120 + a * 900, "#ffffff", 1 - a * 2); glow(c, [x, y], 200 + a * 700, "#ffae3a", 1 - a * 2);
      c.beginPath(); c.ellipse(x, y, 60 + a * 1500, 30 + a * 760, 0, 0, 7); c.lineWidth = 34 * (1 - a * 2); c.strokeStyle = "#dffffb"; c.stroke(); }
    for (let i = 0; i < 30; i++) { // debris with gravity
      const ang = -rand(i) * Math.PI * 1.15 + .2, v = 500 + rand(i + 2) * 900, px = x + Math.cos(ang) * v * a, py = Math.min(GROUND + 30 + rand(i) * 40, y + Math.sin(ang) * v * a + 1100 * a * a);
      const r = 8 + rand(i + 6) * 20, sp = a * 12 * (rand(i) - .5);
      shape(c, [0, 2.1, 4.4].map(o => [px + Math.cos(o + sp) * r, py + Math.sin(o + sp) * r]), i % 4 ? "#31555c" : "#ffb648", null, 4);
    }
  }
}

function speedLines(c, strength, t, focus) {
  c.save(); c.globalAlpha = strength * .4; c.fillStyle = "#eafcff";
  for (let i = 0; i < 60; i++) {
    const a = rand(i + Math.floor(t * 15)) * 7, r0 = 520 + rand(i) * 420, w = .008 + rand(i + 2) * .012;
    c.beginPath(); c.moveTo(focus[0] + Math.cos(a) * r0, focus[1] + Math.sin(a) * r0);
    c.lineTo(focus[0] + Math.cos(a - w) * 1900, focus[1] + Math.sin(a - w) * 1900);
    c.lineTo(focus[0] + Math.cos(a + w) * 1900, focus[1] + Math.sin(a + w) * 1900); c.fill();
  }
  c.restore();
}

// The 16:9 animation picture. lockCamera is for the movement check.
function drawShot(c, shot, t, lockCamera) {
  const cam = lockCamera ? { x: W / 2, y: H / 2, z: 1 } : track(shot.camera, t);
  let shake = 0;
  for (const [at, power] of shot.shakes || []) if (t >= at && t < at + .5 && !lockCamera) shake += power * (1 - (t - at) / .5);
  background(c, cam, t);
  c.save();
  c.translate(W / 2 + Math.sin(t * 91) * shake, H / 2 + Math.cos(t * 77) * shake);
  c.scale(cam.z, cam.z); c.translate(-cam.x, -cam.y);
  for (const actor of shot.actors) {
    const [x, y] = rootAt(actor, t);
    c.save(); c.globalAlpha = .4; c.beginPath(); c.ellipse(x, GROUND + 22, 150 * actor.s, 24, 0, 0, 7); c.fillStyle = "#000"; c.fill(); c.restore();
    CHARACTERS[actor.who](c, actor, t, skeleton(x, y, actor.face, actorPose(actor, t), actor.s));
  }
  for (const e of shot.effects || []) effect(c, e, t);
  c.restore();
  for (let i = 0; i < 40; i++) { // bubbles in front
    const y = H + 40 - ((t * (60 + rand(i) * 120) + rand(i + 1) * H * 1.2) % (H + 80));
    c.beginPath(); c.arc(rand(i + 2) * W + Math.sin(t * 2 + i) * 14, y, 2 + rand(i + 3) * 7, 0, 7); c.strokeStyle = "rgba(200,250,255,.35)"; c.lineWidth = 2; c.stroke();
  }
  for (const [at, len] of shot.lines || []) if (t >= at && t < at + len) speedLines(c, 1 - (t - at) / len, t, [W / 2, H / 2]);
  for (const at of shot.flashes || []) if (t >= at && t < at + .14) { c.fillStyle = `rgba(255,255,255,${.9 * (1 - (t - at) / .14)})`; c.fillRect(0, 0, W, H); }
}

// The full 1080x1920 frame: black, hook headline, 16:9 strip, keyword captions.
function drawFrame(c, reel, shot, t, lockCamera) {
  c.fillStyle = "#000"; c.fillRect(0, 0, 1080, 1920);
  c.save(); c.beginPath(); c.rect(0, 656, 1080, 608); c.clip(); c.translate(0, 656); c.scale(1080 / W, 1080 / W);
  drawShot(c, shot, t, lockCamera); c.restore();
  const text = (str, y, size, color) => { c.font = `900 ${size}px "DejaVu Sans", Arial, sans-serif`; c.textAlign = "center"; c.lineJoin = "round";
    c.lineWidth = size * .18; c.strokeStyle = "#000"; c.strokeText(str, 540, y, 1000); c.fillStyle = color; c.fillText(str, 540, y, 1000); };
  text(reel.headline, 570, 66, "#fff");
  for (const l of shot.lines_of_speech || []) if (t >= l.at && t < l.at + l.show) {
    const pop = 1 + .25 * (1 - clamp((t - l.at) / .15));
    if (l.who !== "narrator") text(l.who.toUpperCase(), 1360, 34, l.who === "keeper" ? "#8ffff0" : "#ffb02e");
    text(l.caption, 1440, 70 * pop, "#fff");
  }
}
