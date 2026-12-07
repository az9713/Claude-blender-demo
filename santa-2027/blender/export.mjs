// Export the prototype scene for Blender: static geometry/materials/textures to
// scene.json + geo.bin, and per-frame state (30 fps) to anim.json + anim.bin.
import * as THREE from 'three';
import fs from 'fs';
import { createWorld, DURATION } from '../src/core.js';
const FPS = +(process.env.FPS || 30), OUT = process.env.OUT || 'blender/data';
fs.mkdirSync(OUT, { recursive: true });
const w = createWorld(THREE);
const chunks = []; let off = 0;
const put = (arr) => { const b = Buffer.from(arr.buffer, arr.byteOffset, arr.byteLength); const o = off; chunks.push(b); off += b.length; const pad = (4 - (b.length % 4)) % 4; if (pad) { chunks.push(Buffer.alloc(pad)); off += pad; } return o; };
const f32 = (a) => put(new Float32Array(a)), u32 = (a) => put(new Uint32Array(a)), u8 = (a) => put(new Uint8Array(a));
const hex = (c) => (c ? [c.r, c.g, c.b] : null);
const mats = new Map(), texs = new Map(), objs = [];
const texRef = (t) => {
  if (!t) return null; if (texs.has(t)) return texs.get(t).id;
  const img = t.image; if (!img || !img.data) return null;
  const id = texs.size; texs.set(t, { id, w: img.width, h: img.height, srgb: t.colorSpace === THREE.SRGBColorSpace, off: u8(img.data), n: img.data.length, flipY: t.flipY });
  return id;
};
const matRef = (m) => {
  if (mats.has(m)) return mats.get(m).id;
  const d = { id: mats.size, type: m.type, name: m.name, color: hex(m.color), emissive: hex(m.emissive), emissiveIntensity: m.emissiveIntensity, roughness: m.roughness, metalness: m.metalness,
    opacity: m.opacity, transparent: m.transparent, side: m.side, vertexColors: m.vertexColors, flatShading: !!m.flatShading, blending: m.blending, depthWrite: m.depthWrite, fog: m.fog,
    map: texRef(m.map), uniforms: m.uniforms ? Object.fromEntries(Object.entries(m.uniforms).map(([k, v]) => [k, v.value?.isColor ? hex(v.value) : typeof v.value === 'number' ? v.value : null])) : null };
  mats.set(m, d); return d.id;
};
const visOf = (o) => { let v = o.visible; for (let p = o.parent; p; p = p.parent) v = v && p.visible; return v; };
w.update(0); w.scene.updateMatrixWorld(true);
w.scene.traverse((o) => {
  if (!(o.isMesh || o.isPoints || o.isLine || o.isSprite)) return;
  const g = o.geometry, A = g.attributes, geo = {};
  for (const [k, a] of Object.entries(A)) {
    const arr = a.isInterleavedBufferAttribute ? Float32Array.from({ length: a.count * a.itemSize }, (_, i) => a.getComponent(Math.floor(i / a.itemSize), i % a.itemSize)) : a.array;
    geo[k] = { off: f32(Array.from(arr)), n: a.count, size: a.itemSize };
  }
  if (g.index) geo.index = { off: u32(Array.from(g.index.array)), n: g.index.count };
  const path = []; for (let p = o; p && p !== w.scene; p = p.parent) path.unshift(p.name || p.type);
  objs.push({ id: objs.length, name: o.name || '', path: path.join('/'), kind: o.isPoints ? 'points' : o.isLine ? 'line' : o.isSprite ? 'sprite' : 'mesh',
    geo, groups: g.groups, mat: Array.isArray(o.material) ? o.material.map(matRef) : matRef(o.material), renderOrder: o.renderOrder, ref: o });
});
// per-frame sampling
const NF = Math.round(DURATION * FPS) + 1;
const M = objs.map(() => new Float32Array(NF * 16)), V = objs.map(() => new Uint8Array(NF));
const matList = [...mats.keys()], MO = matList.map(() => new Float32Array(NF * 7));
const lights = []; w.scene.traverse((o) => { if (o.isLight) lights.push(o); });
const L = lights.map(() => new Float32Array(NF * 8)), CAM = new Float32Array(NF * 8);
const uni = {}; const UN = ['uTime', 'uCloud', 'uExit', 'uSweep'];
for (const o of objs) if (o.kind === 'points') uni[o.id] = new Float32Array(NF * UN.length);
for (let f = 0; f < NF; f++) {
  const t = f / FPS; w.update(t); w.scene.updateMatrixWorld(true); w.camera.updateMatrixWorld(true);
  objs.forEach((o, i) => { M[i].set(o.ref.matrixWorld.elements, f * 16); V[i][f] = visOf(o.ref) ? 1 : 0; if (uni[o.id]) UN.forEach((k, j) => { uni[o.id][f * UN.length + j] = o.ref.material.uniforms[k]?.value ?? 0; }); });
  matList.forEach((m, i) => MO[i].set([m.opacity, ...(m.color ? [m.color.r, m.color.g, m.color.b] : [0, 0, 0]), ...(m.emissive ? [m.emissive.r, m.emissive.g, m.emissive.b] : [0, 0, 0])], f * 7));
  lights.forEach((l, i) => { const p = new THREE.Vector3(); l.getWorldPosition(p); L[i].set([p.x, p.y, p.z, l.intensity, l.color.r, l.color.g, l.color.b, l.visible ? 1 : 0], f * 8); });
  const c = w.camera, q = c.getWorldQuaternion(new THREE.Quaternion()), p = c.getWorldPosition(new THREE.Vector3());
  CAM.set([p.x, p.y, p.z, q.x, q.y, q.z, q.w, c.fov], f * 8);
}
// compress: constant tracks become one value
const anim = { fps: FPS, nf: NF, duration: DURATION, objs: [], mats: [], lights: [], uniforms: UN };
const same = (a, n) => { for (let f = 1; f < a.length / n; f++) for (let k = 0; k < n; k++) if (Math.abs(a[f * n + k] - a[k]) > 1e-5) return false; return true; };
objs.forEach((o, i) => {
  const e = { id: i };
  e.m = same(M[i], 16) ? { const: Array.from(M[i].subarray(0, 16)) } : { off: f32(Array.from(M[i])) };
  e.v = same(V[i], 1) ? { const: V[i][0] } : { off: u8(Array.from(V[i])) };
  if (uni[o.id]) e.u = { off: f32(Array.from(uni[o.id])) };
  anim.objs.push(e);
});
matList.forEach((m, i) => { anim.mats.push(same(MO[i], 7) ? { const: Array.from(MO[i].subarray(0, 7)) } : { off: f32(Array.from(MO[i])) }); });
lights.forEach((l, i) => { anim.lights.push({ type: l.type, ground: hex(l.groundColor), dist: l.distance, decay: l.decay, track: same(L[i], 8) ? { const: Array.from(L[i].subarray(0, 8)) } : { off: f32(Array.from(L[i])) } }); });
anim.cam = { off: f32(Array.from(CAM)) };
const scene = { objs: objs.map(({ ref, ...o }) => o), mats: [...mats.values()], texs: [...texs.values()], fog: { color: hex(w.scene.fog.color), density: w.scene.fog.density } };
fs.writeFileSync(`${OUT}/scene.json`, JSON.stringify(scene));
fs.writeFileSync(`${OUT}/anim.json`, JSON.stringify(anim));
fs.writeFileSync(`${OUT}/data.bin`, Buffer.concat(chunks));
console.log('objs', objs.length, 'mats', mats.size, 'texs', texs.size, 'frames', NF, 'moving', anim.objs.filter((e) => e.m.off !== undefined).length, 'bin MB', (off / 1e6).toFixed(1));
