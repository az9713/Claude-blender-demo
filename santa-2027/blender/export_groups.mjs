// Export world-matrix + visibility tracks for the character rig groups (non-mesh Object3Ds),
// so Blender can hang new, detailed character models on the same motion.
import * as THREE from 'three';
import fs from 'fs';
import { createWorld, DURATION } from '../src/core.js';
const FPS = +(process.env.FPS || 30), OUT = process.env.OUT || 'blender/data';
const w = createWorld(THREE); w.update(0); w.scene.updateMatrixWorld(true);
const groups = []; let deerN = 0;
w.scene.traverse((o) => {
  if (o.isMesh || o.isPoints || o.isLine || o.isSprite || o.isLight || o.isCamera || o === w.scene) return;
  const path = []; for (let p = o; p && p !== w.scene; p = p.parent) path.unshift(p.name || p.type);
  const ps = path.join('/');
  if (!/^SleighRig\/Group\/(Sleigh|Santa)|^Group\/Reindeer/.test(ps)) return;
  if (/Head\/Group$/.test(ps) && ps.includes('Santa')) return; // dizzy-star halo
  let inst = 0; if (ps === 'Group/Reindeer') inst = deerN++; else if (ps.startsWith('Group/Reindeer')) inst = deerN - 1;
  groups.push({ path: ps, inst, ref: o });
});
const NF = Math.round(DURATION * FPS) + 1;
const M = new Float32Array(NF * groups.length * 16), V = new Uint8Array(NF * groups.length);
const visOf = (o) => { let v = o.visible; for (let p = o.parent; p; p = p.parent) v = v && p.visible; return v; };
for (let f = 0; f < NF; f++) {
  w.update(f / FPS); w.scene.updateMatrixWorld(true);
  groups.forEach((g, i) => { M.set(g.ref.matrixWorld.elements, (f * groups.length + i) * 16); V[f * groups.length + i] = visOf(g.ref) ? 1 : 0; });
}
fs.writeFileSync(`${OUT}/groups.json`, JSON.stringify({ fps: FPS, nf: NF, groups: groups.map(({ path, inst }) => ({ path, inst })) }));
fs.writeFileSync(`${OUT}/groups_m.bin`, Buffer.from(M.buffer)); fs.writeFileSync(`${OUT}/groups_v.bin`, Buffer.from(V.buffer));
console.log(groups.map((g, i) => i + ' ' + g.path + ' #' + g.inst).join('\n'));
