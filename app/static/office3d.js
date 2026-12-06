// Kantor 3D: tiap karyawan AI punya ruangan; avatar bergerak sesuai status tugasnya.
// Ada tugas -> duduk di mejanya. Selesai -> ambil kopi di kantin lalu duduk santai.
import * as THREE from "three";
import { OrbitControls } from "three/addons/controls/OrbitControls.js";

export const TYPE = { riset_topik: "Riset topik", tulis_naskah: "Menulis naskah", voiceover: "Rekam suara",
  render_video: "Render video", konsep_objek: "Konsep objek", rakit_objek: "Rakit video" };
export const MODE = { work: ["Bekerja", "#16a34a"], wait: ["Menunggu keputusanmu", "#d97706"],
  fail: ["Tugas gagal", "#dc2626"], idle: ["Santai", "#9ca3af"] };
// Ruangan per agent: posisi pojok pulau, warna lantai/dinding, isi ruangan.
export const ROOMS = {
  periset: { at: [-12, -12], name: "Ruang Riset", floor: "#e2cfa9", wall: "#f5f1e8", shirt: "#2b2632", hair: "#2b1d14", decor: riset },
  penulis: { at: [12, -12], name: "Ruang Naskah", floor: "#cfe0ef", wall: "#f4f6f8", shirt: "#b91c1c", hair: "#3a2a1a", decor: naskah },
  narator: { at: [-12, 12], name: "Studio Suara", floor: "#5b4a7d", wall: "#efe9f7", shirt: "#f9a8d4", hair: "#111", decor: studio },
  editor: { at: [12, 12], name: "Ruang Edit", floor: "#3b4656", wall: "#eef1f4", shirt: "#1e3a5f", hair: "#1f1a17", decor: edit },
};
const V = (x, z) => new THREE.Vector3(x, 0, z);
const HUB = V(0, 0);
// Tempat santai. via = titik lorong sebelum duduk supaya tidak menabrak meja.
const COUNTERS = [{ pos: V(17.6, -1.2), face: Math.PI / 2, via: V(15.5, -1.2) }, { pos: V(17.6, 1.2), face: Math.PI / 2, via: V(15.5, 1.2) }];
const SEATS = [];

let renderer, scene, camera, controls, stage, labels, clock, ray, people = {}, state = null, sel = null, leds = [], onPick = () => {};
const mats = {};
const mat = (c, o = {}) => mats[c + JSON.stringify(o)] ??= new THREE.MeshStandardMaterial({ color: c, roughness: .85, ...o });

function mesh(geo, c, x, y, z, parent, o) {
  const m = new THREE.Mesh(geo, typeof c === "string" ? mat(c, o) : c);
  m.position.set(x, y, z); m.castShadow = m.receiveShadow = true; parent.add(m); return m;
}
// box dengan y = alas
const box = (w, h, d, c, x, y, z, p = scene, o) => mesh(new THREE.BoxGeometry(w, h, d), c, x, y + h / 2, z, p, o);
const cyl = (rt, rb, h, c, x, y, z, p = scene, seg = 16) => mesh(new THREE.CylinderGeometry(rt, rb, h, seg), c, x, y + h / 2, z, p);
const ball = (r, c, x, y, z, p = scene) => mesh(new THREE.SphereGeometry(r, 16, 12), c, x, y, z, p);

function textSprite(text, w = 7) {
  const cv = document.createElement("canvas"); cv.width = 512; cv.height = 96;
  const g = cv.getContext("2d");
  g.fillStyle = "rgba(255,255,255,.92)"; g.beginPath(); g.roundRect(4, 8, 504, 80, 40); g.fill();
  g.fillStyle = "#1f2937"; g.font = "700 54px system-ui,sans-serif"; g.textAlign = "center"; g.textBaseline = "middle";
  g.fillText(text, 256, 50);
  const t = new THREE.CanvasTexture(cv); t.colorSpace = THREE.SRGBColorSpace;
  const s = new THREE.Sprite(new THREE.SpriteMaterial({ map: t, depthWrite: false }));
  s.scale.set(w, w * 96 / 512, 1); return s;
}

// ---------- pulau, taman, kantin ----------
function island() {
  box(46, 1.2, 46, "#86c96f", 0, -1.2, 0);
  box(44, 2, 44, "#9a6b45", 0, -3.2, 0);
  box(40, 2, 40, "#7f5638", 0, -5.2, 0);
  box(9, .06, 44, "#e9e1d0", 0, 0, 0); box(44, .06, 9, "#e9e1d0", 0, 0, 0);
  cyl(3.4, 3.4, .08, "#d8cbb2", 0, .02, 0, scene, 32); cyl(2.2, 2.2, .1, "#cdbd9f", 0, .02, 0, scene, 32);
  // taman santai: pohon besar + bangku di lengan barat, kolam di ujung lorong
  tree(-16, 0, 1.6); cyl(2.6, 2.6, .25, "#8b6a4c", -16, 0, 0, scene, 24);
  bench(-11, -3.3, 0); bench(-11, 3.3, Math.PI); bench(0, -15.8, 0); bench(0, 15.8, Math.PI);
  cyl(2.2, 2.2, .12, "#6cc0ea", 0, .02, -19, scene, 28); cyl(2.5, 2.5, .08, "#bfae93", 0, 0, -19, scene, 28);
  cyl(2.2, 2.2, .12, "#6cc0ea", 0, .02, 19, scene, 28); cyl(2.5, 2.5, .08, "#bfae93", 0, 0, 19, scene, 28);
  canteen();
  for (const [x, z] of [[-21, -6], [-3, 21.5], [4, -21.5], [-21, 21], [21, -21], [21, 21], [-21, -21], [-21, 6], [5, 21]])
    tree(x, z, .8 + ((x * 7 + z * 3) % 5 + 5) % 5 * .1);
  for (const [x, z] of [[4, 3], [-4, -3], [3, -4.2], [-3, 4.2], [-7, -4.2], [-7, 4.2], [4, 12], [-4, -12]]) lamp(x, z);
}
function tree(x, z, s = 1) {
  cyl(.25 * s, .35 * s, 2.4 * s, "#7a5232", x, 0, z);
  const c = ["#4caf50", "#5cbf60", "#3f9d48", "#f39c4a", "#e8b04a"][Math.abs(Math.round(x + z)) % 5];
  ball(1.5 * s, c, x, 2.9 * s, z); ball(1.1 * s, c, x + .8 * s, 2.5 * s, z + .4 * s); ball(1 * s, c, x - .6 * s, 3.4 * s, z - .3 * s);
}
// bangku: duduk menghadap arah rot (0 = +z). Dua tempat duduk per bangku.
function bench(x, z, rot) {
  const g = new THREE.Group(); g.position.set(x, 0, z); g.rotation.y = rot; scene.add(g);
  box(2.4, .12, .7, "#b07a47", 0, .5, 0, g); box(2.4, .55, .1, "#b07a47", 0, .62, -.32, g);
  box(.1, .5, .6, "#555", -1.05, 0, 0, g); box(.1, .5, .6, "#555", 1.05, 0, 0, g);
  const dir = Math.cos(rot) >= 0 ? 1 : -1;
  for (const dx of [-.6, .6]) SEATS.push({ pos: V(x + dx * dir, z), face: rot, via: V(x + dx * dir, z + dir * 1.6), area: "taman" });
}
function canteen() {
  // lantai, atap terbuka, konter kopi di ujung timur
  box(15, .1, 8.4, "#f3e3c3", 13, 0, 0);
  // atap hanya di atas konter supaya yang duduk tetap terlihat
  for (const [x, z] of [[16.4, -4], [16.4, 4], [20.2, -4], [20.2, 4]]) cyl(.12, .12, 3.2, "#8b5e3c", x, 0, z, scene, 8);
  for (let i = 0; i < 6; i++) box(4.2, .12, 1.45, i % 2 ? "#f97316" : "#fff7ed", 18.3, 3.2, -3.6 + i * 1.45);
  for (const [x, z] of [[6.5, -3.8], [6.5, 3.8]]) { cyl(.3, .25, .5, "#d97757", x, 0, z, scene, 10); ball(.5, "#4caf50", x, .95, z); }
  box(1.2, 1.1, 5, "#8b5e3c", 19, .1, 0); box(1.3, .08, 5.1, "#e5e7eb", 19, 1.2, 0);
  box(.6, .7, .6, "#374151", 19.1, 1.28, -1.6); box(.6, .7, .6, "#374151", 19.1, 1.28, 1.6); // mesin kopi
  for (const z of [-1.6, 1.6]) cyl(.08, .08, .14, "#fff", 18.7, 1.4, z + .15, scene, 8);
  for (let i = 0; i < 4; i++) cyl(.12, .1, .2, "#fff", 19, 1.28, -.6 + i * .4, scene, 8);
  box(1.3, 1.4, .1, "#1f2937", 19.8, 1.6, 0); // papan menu
  const sign = textSprite("Kantin"); sign.position.set(18.3, 4.6, 0); scene.add(sign);
  // meja bundar + 2 bangku per meja; duduk menghadap meja
  for (const x of [9, 13.5]) for (const z of [-2.4, 2.4]) {
    cyl(.75, .75, .06, "#fafafa", x, .9, z, scene, 20); cyl(.08, .2, .9, "#6b7280", x, 0, z, scene, 8);
    for (const s of [-1, 1]) {
      cyl(.3, .3, .55, "#f97316", x + s * 1.05, 0, z, scene, 12);
      SEATS.push({ pos: V(x + s * 1.05, z), face: -s * Math.PI / 2, via: V(x + s * 1.05, 0), area: "kantin", table: V(x, z) });
    }
  }
}
function lamp(x, z) { cyl(.07, .1, 2.6, "#3a3f47", x, 0, z, scene, 8); ball(.22, mat("#fff8d6", { emissive: "#ffe9a8", emissiveIntensity: .8 }), x, 2.75, z); }

// ---------- ruangan ----------
// koordinat lokal: pintu di x=-7, meja di sisi +x. s=1 untuk ruangan di x positif, s=-1 diputar 180°.
function toWorld(r, lx, lz) { const s = Math.sign(r.at[0]); return V(r.at[0] + s * lx, r.at[1] + s * lz); }
function buildRoom(r) {
  const s = Math.sign(r.at[0]), g = new THREE.Group();
  g.position.set(r.at[0], 0, r.at[1]); g.rotation.y = s > 0 ? 0 : Math.PI; scene.add(g);
  box(14, .12, 14, r.floor, 0, 0, 0, g);
  // dinding yang menghadap kamera dibuat pendek supaya isi ruangan terlihat
  const tall = 2.6, low = .7, hi = n => (n[0] * s > 0 || n[1] * s > 0) ? low : tall;
  const wall = (w, d, x, z, n) => { box(w, hi(n), d, r.wall, x, .12, z, g); box(w + .05, .1, d + .05, "#cbbfa8", x, .12 + hi(n), z, g); };
  wall(.3, 14.3, 7, 0, [1, 0]);
  wall(.3, 5.7, -7, 4.15, [-1, 0]); wall(.3, 5.7, -7, -4.15, [-1, 0]);
  wall(14.3, .3, 0, 7, [0, 1]); wall(14.3, .3, 0, -7, [0, -1]);
  for (const z of [-3.5, 3.5]) if (hi([1, 0]) === tall) box(.34, 1.1, 2.4, mat("#bfe3f5", { emissive: "#9fd3ef", emissiveIntensity: .25 }), 7, 1.1, z, g);
  // meja kerja, kursi, monitor
  box(1.6, .08, 3.2, "#f2f2f2", 3.6, 1, 0, g); box(1.5, 1, .1, "#d1d5db", 3.6, 0, -1.5, g); box(1.5, 1, .1, "#d1d5db", 3.6, 0, 1.5, g);
  box(.1, .7, 1.4, "#1f2937", 4.1, 1.08, 0, g); box(.3, .1, .4, "#1f2937", 4.15, 1.08, 0, g);
  const screen = box(.02, .6, 1.3, new THREE.MeshStandardMaterial({ color: "#0f172a", emissive: "#60a5fa", emissiveIntensity: .05 }), 4.04, 1.13, 0, g);
  box(.5, .03, 1, "#374151", 3.3, 1.08, 0, g);
  const chair = new THREE.Group(); chair.position.set(2.3, 0, 0); g.add(chair);
  cyl(.06, .06, .5, "#333", 0, 0, 0, chair, 8); box(.8, .12, .8, r.shirt, 0, .5, 0, chair); box(.12, .8, .8, r.shirt, -.4, .6, 0, chair);
  r.decor(g, r);
  const sign = textSprite(r.name); sign.position.copy(toWorld(r, -7.4, 0)).setY(4.3); scene.add(sign);
  return { screen, seat: toWorld(r, 2.3, 0), stand: toWorld(r, 2.6, 1.4), doorIn: toWorld(r, -5.8, 0),
    doorOut: toWorld(r, -8.6, 0), waitAt: toWorld(r, -8.6, 1.6), face: s > 0 ? Math.PI / 2 : -Math.PI / 2 };
}
function shelf(g, x, z, rotY = 0) {
  const b = new THREE.Group(); b.position.set(x, 0, z); b.rotation.y = rotY; g.add(b);
  box(2.4, 2.2, .5, "#8b5e3c", 0, .12, 0, b);
  const cs = ["#ef4444", "#3b82f6", "#10b981", "#f59e0b", "#8b5cf6"];
  for (let row = 0; row < 3; row++) for (let i = 0; i < 6; i++)
    box(.28, .45, .35, cs[(i + row * 2) % 5], -.9 + i * .36, .32 + row * .65, .1, b);
}
function plant(g, x, z) { cyl(.3, .22, .5, "#d97757", x, .12, z, g, 10); ball(.5, "#4caf50", x, 1.05, z, g); ball(.35, "#5cbf60", x + .2, 1.4, z, g); }
function riset(g) {
  shelf(g, -2, -6.5); shelf(g, 1, -6.5);
  box(.1, 1.6, 3, "#ffffff", 6.7, 1, -4, g); box(.12, .1, 2.2, "#3b82f6", 6.64, 1.5, -4.4, g); box(.12, .7, .25, "#10b981", 6.64, 1.2, -3.1, g); box(.12, 1, .25, "#f59e0b", 6.64, 1.2, -3.6, g);
  cyl(1, 1, .06, "#a37a52", -1.5, .8, 3, g); cyl(.1, .1, .8, "#555", -1.5, 0, 3, g, 8); box(.6, .04, .4, "#fff", -1.5, .87, 3, g);
  plant(g, 6, 6); plant(g, -6, -6);
}
function naskah(g) {
  shelf(g, -1, -6.5); box(1.2, 1, .8, "#6b7280", 5.8, .12, -6, g); cyl(.15, .15, .3, "#fff", 5.8, 1.12, -6, g, 10);
  for (let i = 0; i < 5; i++) box(.5, .02, .35, "#fff", 3.4 + (i % 2) * .2, 1.09 + i * .02, -1 + (i % 3) * .15, g);
  box(3, .5, 1.2, "#2563eb", -2, .12, 4.5, g); box(3, .7, .3, "#2563eb", -2, .5, 5.1, g);
  plant(g, 6, 6); plant(g, -6, 6);
}
function studio(g) {
  for (let i = 0; i < 5; i++) box(.15, 1, 1, i % 2 ? "#7c3aed" : "#c084fc", 6.75, .7 + (i % 2) * .9, -5 + i * 1.3, g);
  cyl(.04, .04, 1.4, "#111", 3.2, 1.08, 0, g, 8); ball(.14, "#222", 3.2, 2.5, 0, g);
  box(.04, 1.8, 4, mat("#bae6fd", { transparent: true, opacity: .35 }), -1, .12, -4.5, g);
  box(.8, .9, .8, "#1f2937", -4, .12, -5.5, g); box(.8, .9, .8, "#1f2937", -4, .12, 5.5, g);
  cyl(.25, .25, .05, "#9ca3af", -4, .8, -5.1, g, 12); cyl(.25, .25, .05, "#9ca3af", -4, .8, 5.9, g, 12);
  plant(g, 6, 6);
}
function edit(g) {
  box(.1, 1.6, 2.8, "#0f172a", 6.7, 1.2, 4, g); box(.04, 1.4, 2.6, mat("#1e293b", { emissive: "#f472b6", emissiveIntensity: .35 }), 6.62, 1.3, 4, g);
  box(1, 2.4, 1, "#111827", 5.8, .12, -5.8, g); box(1, 2.4, 1, "#111827", 4.5, .12, -5.8, g);
  for (const x of [5.8, 4.5]) for (let i = 0; i < 6; i++)
    leds.push(box(.08, .08, .02, mat("#22c55e", { emissive: "#22c55e", emissiveIntensity: 1 }).clone(), x - .3 + (i % 3) * .2, .5 + Math.floor(i / 3) * .9, -5.29, g));
  box(.1, .5, 1, "#1f2937", 4.1, 1.08, 1.4, g);
  box(3, .5, 1.2, "#374151", -2, .12, 4.5, g); box(3, .7, .3, "#374151", -2, .5, 5.1, g);
  plant(g, -6, -6);
}

// ---------- karyawan ----------
// Penampilan tiap karyawan. Agent baru tanpa entri di sini memakai gaya umum.
const GOLD = "#d4a017";
const LOOKS = {
  // Dewi: perempuan, gothic & metal
  periset: { female: true, skin: "#f3dccd", top: "#16141b", sleeve: "#16141b", skirt: "#1d1a24", legs: "#2b2632", shoe: "#0b0b0d",
    shoeH: .32, hair: "#0d0d10", hairStyle: "long", lips: "#5b21b6", extras: ["choker", "studs", "spikes", "trim"] },
  // Sinta: perempuan, harajuku
  narator: { female: true, skin: "#f6d2b8", top: "#c4b5fd", sleeve: "#86efac", skirt: "#f9a8d4", legs: "stripe", shoe: "#f472b6",
    shoeH: .28, hair: "#f472b6", hairStyle: "twin", lips: "#e11d48", extras: ["bow", "heart", "headphones"] },
  // Hendra: laki-laki, rapi
  editor: { skin: "#e3a77f", top: "#1e3a5f", sleeve: "#1e3a5f", pants: "#1f2937", shoe: "#111111", hair: "#1c1917",
    hairStyle: "neat", extras: ["shirt", "tie", "belt", "glasses"] },
  // Agus: laki-laki, baju zirah merah-emas ala superhero
  penulis: { skin: "#b91c1c", hand: GOLD, top: "#b91c1c", sleeve: "#b91c1c", pants: "#b91c1c", shoe: GOLD, hairStyle: "helmet",
    extras: ["armor"] },
};
const glow = c => mat(c, { emissive: c, emissiveIntensity: 1.6 });

function avatar(r, key) {
  const L = LOOKS[key] || { skin: "#e8b48a", top: r.shirt, sleeve: r.shirt, pants: "#334155", shoe: "#1f2937", hair: r.hair, hairStyle: "short", extras: [] };
  const has = x => L.extras.includes(x), g = new THREE.Group();
  const hips = new THREE.Group(); hips.position.y = .85; g.add(hips);
  const legs = [-.16, .16].map(x => {
    const l = new THREE.Group(); l.position.set(x, 0, 0); hips.add(l);
    if (L.legs === "stripe") { // kaus kaki panjang bergaris
      box(.2, .3, .24, L.skin, 0, -.3, 0, l); box(.2, .55, .24, "#ffffff", 0, -.85, 0, l);
      for (let i = 0; i < 4; i++) box(.215, .06, .255, "#f472b6", 0, -.78 + i * .13, 0, l);
    } else box(.22, .85, .26, L.female ? L.legs : L.pants, 0, -.85, 0, l);
    box(.26, L.shoeH || .12, .36, L.shoe, 0, -.85, .05, l);
    if (has("armor")) box(.25, .14, .29, GOLD, 0, -.5, 0, l); // pelindung lutut
    return l;
  });
  if (L.female) { // rok
    mesh(new THREE.CylinderGeometry(.34, .56, .56, 18), L.skirt, 0, -.2, 0, hips);
    if (has("trim")) mesh(new THREE.CylinderGeometry(.565, .6, .07, 18), "#6d28d9", 0, -.47, 0, hips);
  }
  const body = mesh(new THREE.CapsuleGeometry(.33, .45, 4, 12), L.top, 0, 1.38, 0, g);
  if (L.female) body.scale.set(.9, 1, .9);
  const arms = [-.45, .45].map(x => {
    const a = new THREE.Group(); a.position.set(x, 1.6, 0); g.add(a);
    box(.16, .62, .18, L.sleeve, 0, -.6, 0, a); ball(.09, L.hand || L.skin, 0, -.65, 0, a);
    if (has("armor")) { ball(.16, GOLD, 0, 0, 0, a); box(.18, .22, .2, GOLD, 0, -.55, 0, a); }
    if (has("spikes")) for (const dz of [-.06, .06]) mesh(new THREE.ConeGeometry(.04, .16, 8), "#d1d5db", 0, .1, dz, a);
    return a;
  });
  const cup = cyl(.09, .07, .2, "#fff", 0, -.8, .08, arms[1], 10); cup.visible = false;
  const book = box(.42, .06, .32, "#2563eb", .2, -.78, .12, arms[0]); book.visible = false;
  const phone = box(.1, .2, .03, "#111827", 0, -.82, .1, arms[1]); phone.visible = false;
  const head = ball(.34, L.hairStyle === "helmet" ? "#b91c1c" : L.skin, 0, 2.1, 0, g);
  const cap = () => mesh(new THREE.SphereGeometry(.36, 16, 10, 0, Math.PI * 2, 0, Math.PI / 2), L.hair, 0, 2.14, -.02, g);
  const eyes = () => { for (const x of [-.12, .12]) ball(.04, "#111", x, 2.12, .31, g); };
  if (L.hairStyle === "helmet") {
    box(.46, .46, .12, GOLD, 0, 1.86, .31, g); // pelat muka
    for (const x of [-.11, .11]) box(.13, .045, .03, glow("#67e8f9"), x, 2.13, .37, g);
    box(.12, .1, .5, "#991b1b", 0, 2.38, -.05, g); // jambul helm
  } else {
    cap(); eyes();
    if (L.lips) box(.12, .03, .02, L.lips, 0, 1.96, .32, g);
    if (L.hairStyle === "neat") { box(.5, .1, .3, L.hair, -.04, 2.36, .12, g).rotation.z = -.15; } // belah samping
    if (L.hairStyle === "long") { // rambut hitam panjang + poni
      box(.66, 1, .18, L.hair, 0, 1.4, -.24, g);
      for (const x of [-.32, .32]) box(.1, .7, .26, L.hair, x, 1.55, -.02, g);
      box(.56, .12, .12, L.hair, 0, 2.24, .25, g);
    }
    if (L.hairStyle === "twin") { // cepol dua + kuncir
      for (const x of [-.3, .3]) { ball(.17, L.hair, x, 2.43, -.04, g); mesh(new THREE.CapsuleGeometry(.08, .45, 4, 8), L.hair, x * 1.3, 1.95, -.08, g); }
      box(.56, .12, .12, L.hair, 0, 2.25, .25, g);
    }
  }
  if (has("glasses")) { for (const x of [-.12, .12]) box(.15, .1, .02, mat("#111", { transparent: true, opacity: .75 }), x, 2.07, .34, g); box(.1, .02, .02, "#111", 0, 2.12, .34, g); }
  if (has("bow")) { for (const x of [-.1, .1]) box(.16, .12, .05, "#fde047", x, 2.38, .2, g); ball(.05, "#fde047", 0, 2.44, .21, g); }
  if (has("heart")) { ball(.07, "#f43f5e", -.05, 1.58, .31, g); ball(.07, "#f43f5e", .05, 1.58, .31, g); }
  if (has("headphones")) mesh(new THREE.TorusGeometry(.2, .05, 8, 20), "#34d399", 0, 1.84, .02, g).rotation.x = Math.PI / 2;
  if (has("choker")) { mesh(new THREE.TorusGeometry(.17, .03, 8, 20), "#0b0b0d", 0, 1.86, 0, g).rotation.x = Math.PI / 2; ball(.04, "#d1d5db", 0, 1.84, .18, g); }
  if (has("studs")) { cyl(.31, .31, .09, "#0b0b0d", 0, .98, 0, g, 16); for (let i = -3; i <= 3; i++) ball(.03, "#d1d5db", Math.sin(i * .3) * .31, 1.025, Math.cos(i * .3) * .31, g); }
  if (has("shirt")) box(.22, .44, .04, "#f8fafc", 0, 1.32, .3, g);
  if (has("tie")) box(.07, .38, .03, "#b91c1c", 0, 1.36, .325, g);
  if (has("belt")) cyl(.335, .335, .07, "#111111", 0, .98, 0, g, 16);
  if (has("armor")) {
    box(.42, .26, .08, GOLD, 0, 1.0, .27, g); // pelat perut
    cyl(.34, .34, .08, GOLD, 0, .93, 0, g, 16);
    mesh(new THREE.CylinderGeometry(.1, .1, .05, 20), glow("#67e8f9"), 0, 1.62, .32, g).rotation.x = Math.PI / 2; // reaktor dada
  }
  g.scale.setScalar(1.4);
  g.traverse(o => o.userData.who = key);
  scene.add(g);
  return { g, legs, arms, body, head, cup, book, phone, speed: 3.2, act: null, partner: null, path: [], mode: null, sitting: false, wait: 0, phase: Math.random() * 6, spot: null, step: null };
}

const inRoom = (p, v) => Math.abs(v.x - p.roomDef.at[0]) < 7 && Math.abs(v.z - p.roomDef.at[1]) < 7;
// rute lewat titik pusat supaya tidak menembus dinding ruangan lain
function route(p, to, toVia) {
  const from = p.g.position, pts = [], home = p.room;
  if (inRoom(p, from) && inRoom(p, to)) return [to.clone()];
  if (p.spot) pts.push(p.spot.via);
  if (inRoom(p, from)) pts.push(home.doorIn, home.doorOut);
  pts.push(HUB);
  if (inRoom(p, to)) pts.push(home.doorOut, home.doorIn);
  // tetap di lengan taman yang sama (mis. konter -> meja kantin): tidak perlu lewat pusat
  const a = arm(p.spot ? p.spot.via : from);
  if (a !== "C" && a === arm(toVia || to) && !inRoom(p, from) && !inRoom(p, to)) pts.splice(pts.indexOf(HUB), 1);
  if (toVia) pts.push(toVia);
  pts.push(to);
  return pts.map(v => v.clone());
}
function arm(v) {
  if (Math.abs(v.z) < 4.6 && Math.abs(v.x) > 4.6) return v.x > 0 ? "E" : "W";
  if (Math.abs(v.x) < 4.6 && Math.abs(v.z) > 4.6) return v.z > 0 ? "S" : "N";
  return "C";
}
function free(list) { const f = list.filter(s => !s.taken); return f[Math.floor(Math.random() * f.length)]; }
function leaveSpot(p) { if (p.spot) p.spot.taken = null; }
function go(p, to, via, step, instant, spot = null) {
  stand(p);
  const path = route(p, to, via);
  leaveSpot(p); p.spot = spot; if (spot) spot.taken = p.key;
  p.step = step; p.speed = 3.2;
  if (instant) { p.g.position.copy(to); p.path = []; arrive(p); } else p.path = path;
}
function goSpot(p, spot, step, instant) { go(p, spot.pos, spot.via, step, instant, spot); }
// jalur antar titik taman: pindah lengan taman lewat pusat
const gpath = (from, to) => { const a = arm(from), b = arm(to); return a !== "C" && b !== "C" && a !== b ? [HUB.clone(), to.clone()] : [to.clone()]; };
const spot = (x, z, face = 0) => ({ pos: V(x, z), via: V(x, z), face });
const STROLL = [V(0, 9), V(2.5, 14), V(-2.5, 13), V(0, -9), V(-2.5, -14), V(2.5, -13), V(-8, 0), V(-13, 0), V(7, 0), V(15, 0), V(2, 2), V(-2, -2), V(3, 17), V(-3, -17)];
const PONDS = [spot(3.2, -19, -Math.PI / 2), spot(-3.2, -19, Math.PI / 2), spot(3.2, 19, -Math.PI / 2), spot(-3.2, 19, Math.PI / 2)];
const PLAZA = [spot(2.2, 2.2), spot(-2.2, -2.2), spot(-7, 0), spot(0, 8), spot(0, -8), spot(-11.5, 0), spot(2.2, -2.2)];
const ACT_TEXT = { coffee: "Ambil kopi", stroll: "Jalan-jalan", pond: "Lihat ikan di kolam", read: "Baca buku", phone: "Main HP", stretch: "Peregangan" };
const ACTS = [["coffee", 3], ["stroll", 4], ["pond", 2], ["chat", 3], ["read", 2], ["phone", 2], ["stretch", 1]];

function props(p, name) { for (const k of ["cup", "book", "phone"]) p[k].visible = k === name; }
function setAct(p, act, text) {
  p.act = act; p.actText = text || ACT_TEXT[act];
  const sub = p.label?.querySelector(".o3-sub"); if (sub && p.mode === "idle") sub.textContent = p.actText;
}
function endChat(p) {
  const q = p.partner; p.partner = null;
  if (q && q.partner === p) { q.partner = null; q.wait = Math.min(q.wait, .5); }
}
function idlePeers(p) { return Object.values(people).filter(q => q !== p && q.mode === "idle" && !q.partner && q.act !== "coffee"); }
// pilih kegiatan santai berikutnya, jangan sama dengan sebelumnya
function nextAct(p, instant) {
  endChat(p);
  const ok = ([a]) => a !== p.act && (a !== "chat" || (!instant && idlePeers(p).length)) && (!instant || a !== "stroll");
  const pool = ACTS.filter(ok), sum = pool.reduce((s, [, w]) => s + w, 0);
  let r = Math.random() * sum, act = pool[0][0];
  for (const [a, w] of pool) if ((r -= w) < 0) { act = a; break; }
  props(p, null);
  if (act === "coffee") {
    const c = !instant && free(COUNTERS);
    if (c) { setAct(p, "coffee"); return goSpot(p, c, "counter"); }
    const s = free(SEATS); props(p, "cup"); setAct(p, "coffee", "Ngopi santai");
    return s ? goSpot(p, s, "seat", instant) : nextAct(p, instant);
  }
  if (act === "read") { const s = free(SEATS); if (!s) return nextAct(p, instant); props(p, "book"); setAct(p, "read"); return goSpot(p, s, "seat", instant); }
  if (act === "pond") { const s = free(PONDS); if (!s) return nextAct(p, instant); setAct(p, "pond"); return goSpot(p, s, "look", instant); }
  if (act === "phone" || act === "stretch") {
    const s = free(PLAZA); if (!s) return nextAct(p, instant);
    if (act === "phone") props(p, "phone");
    s.face = Math.random() * Math.PI * 2; setAct(p, act); return goSpot(p, s, "look", instant);
  }
  if (act === "chat") {
    const peers = idlePeers(p), q = peers[Math.floor(Math.random() * peers.length)], m = free(PLAZA);
    if (!q || !m) return nextAct(p, instant);
    endChat(q); props(q, null);
    p.partner = q; q.partner = p;
    setAct(p, "chat", `Ngobrol dengan ${q.name}`); setAct(q, "chat", `Ngobrol dengan ${p.name}`);
    const dur = 12 + Math.random() * 10;
    go(p, m.pos.clone().add(V(.85, 0)), m.via, "look", false, m); p.lookFace = -Math.PI / 2;
    go(q, m.pos.clone().add(V(-.85, 0)), m.via, "look"); q.lookFace = Math.PI / 2;
    p.wait = q.wait = dur; return;
  }
  // jalan-jalan: rangkaian 3-5 titik taman dengan langkah santai
  setAct(p, "stroll");
  const pts = [...STROLL].sort(() => Math.random() - .5).slice(0, 3 + Math.floor(Math.random() * 3));
  go(p, pts[0], null, "stroll");
  for (let i = 1; i < pts.length; i++) p.path.push(...gpath(pts[i - 1], pts[i]));
  p.speed = 2;
}
function plan(p, mode, instant) {
  p.mode = mode;
  if (mode !== "idle") { endChat(p); props(p, null); }
  if (mode === "work") go(p, p.room.seat, null, "desk", instant);
  else if (mode === "wait") go(p, p.room.waitAt, null, "door", instant);
  else if (mode === "fail") go(p, p.room.stand, null, "fail", instant);
  else { p.act = null; nextAct(p, instant); }
}
function sit(p, face) { p.sitting = true; p.g.rotation.y = face; p.g.position.y = -.42; p.legs.forEach(l => l.rotation.x = -Math.PI / 2); }
function stand(p) { if (!p.sitting) return; p.sitting = false; p.g.position.y = 0; p.legs.forEach(l => l.rotation.x = 0); }
function arrive(p) {
  if (p.step === "desk") sit(p, p.room.face);
  else if (p.step === "door") p.g.rotation.y = p.room.face + Math.PI;
  else if (p.step === "fail") p.g.rotation.y = p.room.face;
  else if (p.step === "counter") { p.g.rotation.y = p.spot.face; p.wait = 2.5; }
  else if (p.step === "seat") { sit(p, p.spot.face); p.wait = 18 + Math.random() * 25; }
  else if (p.step === "look") {
    p.g.rotation.y = p.lookFace ?? p.spot?.face ?? p.g.rotation.y; p.lookFace = null; p.baseFace = p.g.rotation.y;
    if (p.act !== "chat") p.wait = 10 + Math.random() * 12;
  } else p.wait = 1;
}
function step(p, dt, t) {
  const swing = k => { p.legs[0].rotation.x = Math.sin(t * 9 * p.speed / 3.2) * .6 * k; p.legs[1].rotation.x = -p.legs[0].rotation.x;
    p.arms[0].rotation.x = -p.legs[0].rotation.x * .8; if (!p.cup.visible) p.arms[1].rotation.x = p.legs[0].rotation.x * .8; };
  p.arms[0].rotation.z = 0; p.arms[1].rotation.z = 0;
  if (p.path.length) {
    const tgt = p.path[0], d = new THREE.Vector3().subVectors(tgt, p.g.position).setY(0), len = d.length(), v = p.speed * dt;
    if (p.cup.visible) p.arms[1].rotation.x = -.9;
    if (len <= v) { p.g.position.x = tgt.x; p.g.position.z = tgt.z; p.path.shift(); if (!p.path.length) { swing(0); arrive(p); } }
    else { p.g.position.addScaledVector(d.normalize(), v); p.g.rotation.y = Math.atan2(d.x, d.z); swing(1); }
    return;
  }
  p.body.position.y = 1.38 + Math.sin(t * 2 + p.phase) * .02;
  const ease = (a, to) => a.rotation.x += (to - a.rotation.x) * .1;
  if (p.step === "desk") { // mengetik
    p.arms[0].rotation.x = -1.2 + Math.sin(t * 14 + p.phase) * .12; p.arms[1].rotation.x = -1.2 + Math.cos(t * 13 + p.phase) * .12;
    return;
  }
  if (p.cup.visible) { ease(p.arms[1], (t + p.phase) % 6 < 1.2 ? -2.3 : -.9); ease(p.arms[0], 0); } // menyeruput kopi
  else if (p.book.visible) { ease(p.arms[0], -1.1); ease(p.arms[1], -1.1); p.arms[0].rotation.z = .35; p.arms[1].rotation.z = -.35; }
  else if (p.phone.visible) { ease(p.arms[1], -1.4 + Math.sin(t * 10) * .04); ease(p.arms[0], 0); }
  else if (p.act === "stretch" && p.step === "look") { // tangan ke atas lalu turun
    const k = (Math.sin(t * 1.6 + p.phase) + 1) / 2;
    p.arms[0].rotation.x = p.arms[1].rotation.x = 0; p.arms[0].rotation.z = -2.8 * k; p.arms[1].rotation.z = 2.8 * k;
    p.body.position.y = 1.38 + k * .06;
  } else if (p.act === "chat" && p.partner && !p.partner.path.length) { // gantian bicara sambil bergerak
    const talking = Math.floor((t + (p.key < p.partner.key ? 0 : 2.2)) / 2.2) % 2 === 0;
    ease(p.arms[1], talking ? -.9 + Math.sin(t * 6) * .4 : 0); ease(p.arms[0], talking ? -.4 : 0);
  } else { ease(p.arms[0], 0); ease(p.arms[1], 0); }
  if (p.act === "pond" && p.step === "look") p.g.rotation.y = p.baseFace + Math.sin(t * .5 + p.phase) * .35; // melihat-lihat
  if (p.step === "door") p.arms[1].rotation.z = Math.sin(t * 4) > .6 ? 2.4 : 0; // melambai
  if (p.mode !== "idle" || (p.wait -= dt) > 0) return;
  if (p.step === "counter") { props(p, "cup"); setAct(p, "coffee", "Ngopi santai"); const s = free(SEATS); if (s) return goSpot(p, s, "seat"); }
  nextAct(p);
}

// ---------- kamera & label ----------
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
export function info(s, key) {
  const a = s.agents.find(x => x.key === key), mine = s.tasks.filter(t => t.agent_key === key);
  const running = mine.find(t => t.status === "running"), queued = mine.find(t => t.status === "queued");
  const pending = s.decisions.filter(t => t.agent_key === key);
  const mode = a.status === "working" || running ? "work" : pending.length ? "wait" : mine[0]?.status === "failed" ? "fail" : "idle";
  const detail = running ? TYPE[running.type] || running.type : mode === "wait" ? `${pending.length} keputusan`
    : mode === "fail" ? TYPE[mine[0].type] || mine[0].type : queued ? "Antre: " + (TYPE[queued.type] || queued.type) : "";
  return { a, mine, pending, mode, detail };
}
let fly = null;
const HOME = { pos: new THREE.Vector3(46, 44, 46), target: new THREE.Vector3(0, -2, 0) };
export function select(key) {
  sel = key;
  const p = people[key];
  if (p) fly = { target: p.g.position.clone().setY(1), t: 0 };
}

function frame() {
  requestAnimationFrame(frame);
  if (!stage.offsetParent) return; // disembunyikan
  const dt = Math.min(clock.getDelta(), .1), t = clock.elapsedTime;
  for (const p of Object.values(people)) step(p, dt, t);
  leds.forEach((m, i) => m.material.emissiveIntensity = Math.sin(t * 3 + i * 1.7) > 0 ? 1.2 : .1);
  if (fly) { // geser kamera pelan ke karyawan terpilih
    fly.t = Math.min(1, fly.t + dt * 1.5);
    const off = new THREE.Vector3().subVectors(camera.position, controls.target);
    controls.target.lerp(fly.target, fly.t * .2);
    if (off.length() > 30) off.setLength(off.length() - (off.length() - 28) * fly.t * .1);
    camera.position.copy(controls.target).add(off);
    if (fly.t >= 1) fly = null;
  }
  controls.update();
  renderer.render(scene, camera);
  const w = stage.clientWidth, h = stage.clientHeight, v = new THREE.Vector3();
  for (const [k, p] of Object.entries(people)) {
    v.copy(p.g.position).setY(p.g.position.y + 3.9).project(camera);
    p.label.style.display = v.z > 1 ? "none" : "";
    p.label.style.transform = `translate(-50%,-100%) translate(${(v.x + 1) / 2 * w}px,${(1 - v.y) / 2 * h}px)`;
    p.label.classList.toggle("on", k === sel);
  }
}

function init(root) {
  stage = root.querySelector(".o3-stage"); labels = root.querySelector(".o3-labels");
  try { renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true }); }
  catch { stage.insertAdjacentHTML("afterbegin", '<p class="mut" style="padding:20px">Browser ini tidak mendukung WebGL, tampilan 3D tidak bisa dibuka. Klik "Sembunyikan 3D" untuk tampilan biasa.</p>'); return false; }
  renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
  renderer.shadowMap.enabled = true; renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  stage.prepend(renderer.domElement);
  scene = new THREE.Scene();
  camera = new THREE.PerspectiveCamera(32, 1, .5, 400); camera.position.copy(HOME.pos);
  controls = new OrbitControls(camera, renderer.domElement);
  controls.target.copy(HOME.target);
  controls.enableDamping = true; controls.maxPolarAngle = 1.3; controls.minDistance = 12; controls.maxDistance = 110;
  controls.addEventListener("start", () => fly = null);
  scene.add(new THREE.HemisphereLight("#ffffff", "#6b8f5e", 1.9));
  const sun = new THREE.DirectionalLight("#fff4e0", 2.4); sun.position.set(18, 40, 12); sun.castShadow = true;
  sun.shadow.mapSize.set(2048, 2048); Object.assign(sun.shadow.camera, { left: -30, right: 30, top: 30, bottom: -30, far: 120 });
  sun.shadow.bias = -.0005; scene.add(sun);
  island();
  for (const r of Object.values(ROOMS)) r.room = buildRoom(r);
  clock = new THREE.Clock(); ray = new THREE.Raycaster();
  new ResizeObserver(() => { const w = stage.clientWidth, h = stage.clientHeight; renderer.setSize(w, h); camera.aspect = w / h; camera.updateProjectionMatrix(); }).observe(stage);
  let down;
  renderer.domElement.addEventListener("pointerdown", e => down = [e.clientX, e.clientY]);
  renderer.domElement.addEventListener("pointerup", e => {
    if (!down || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
    const b = renderer.domElement.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2((e.clientX - b.left) / b.width * 2 - 1, -(e.clientY - b.top) / b.height * 2 + 1), camera);
    const hit = ray.intersectObjects(Object.values(people).map(p => p.g), true)[0];
    if (hit) onPick(hit.object.userData.who);
  });
  root.querySelector("[data-cam=home]").onclick = () => { fly = null; camera.position.copy(HOME.pos); controls.target.copy(HOME.target); };
  root.querySelector("[data-cam=in]").onclick = () => zoom(.8);
  root.querySelector("[data-cam=out]").onclick = () => zoom(1.25);
  root.querySelector("[data-cam=spin]").onclick = e => { controls.autoRotate = !controls.autoRotate; e.currentTarget.classList.toggle("pri", controls.autoRotate); };
  frame();
  return true;
}
function zoom(f) {
  const off = new THREE.Vector3().subVectors(camera.position, controls.target).multiplyScalar(f);
  off.setLength(Math.min(controls.maxDistance, Math.max(controls.minDistance, off.length())));
  camera.position.copy(controls.target).add(off);
}

let ready = null;
// pick(key) dipanggil saat karyawan diklik di 3D
export function update(s, pick) {
  if (pick) onPick = pick;
  if (ready === null) ready = init(document.getElementById("office"));
  if (!ready) return;
  state = s;
  const first = !Object.keys(people).length;
  s.agents.forEach((a, i) => {
    let p = people[a.key];
    if (!p) {
      // agent tambahan tanpa ruangan memakai ruangan yang ada dengan warna baju berbeda
      const base = ROOMS[a.key] || Object.values(ROOMS)[i % 4];
      const r = ROOMS[a.key] ? base : { ...base, shirt: `hsl(${i * 67 % 360} 65% 50%)` };
      p = people[a.key] = Object.assign(avatar(r, a.key), { key: a.key, room: base.room, roomDef: base });
      p.label = document.createElement("button"); p.label.className = "o3-label"; p.label.onclick = () => onPick(a.key);
      labels.append(p.label);
    }
    const { mode, detail } = info(s, a.key), [txt, col] = MODE[mode];
    p.name = a.name;
    const sub = detail || (mode === "idle" ? p.actText || txt : txt);
    const html = `<span class="o3-dot" style="background:${col}"></span><b>${esc(a.name)}</b><span class="o3-sub">${esc(sub)}</span>${mode === "wait" ? '<span class="o3-bang">!</span>' : ""}`;
    if (p.html !== html) p.label.innerHTML = p.html = html;
    if (p.mode !== mode) plan(p, mode, first);
    if (mode === "idle" && !detail) p.label.querySelector(".o3-sub").textContent = p.actText || txt;
    p.room.screen.material.emissiveIntensity = mode === "work" ? 1.1 : .05;
  });
}
