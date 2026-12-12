import * as THREE from "three";
import { gsap } from "gsap";
import {
  createBevelBoxGeometry,
  createRng,
  precomputeRapier,
  projectBoxToScreen,
  setupLowPolyWorld,
  updateCameraRig,
} from "../runtime/index.js";

const SPAN = 6.0;
const HALF = SPAN / 2;
const N_BAYS = 6;
const BAY_W = SPAN / N_BAYS;
const DECK_Y = 1.7;
const TRUSS_H = 0.82;

function stressColor(s) {
  const u = Math.max(0, Math.min(1, s));
  if (u < 0.55) {
    return new THREE.Color("#3BC9DB").lerp(new THREE.Color("#F2C94C"), u / 0.55);
  }
  return new THREE.Color("#F2C94C").lerp(new THREE.Color("#FF5A5F"), (u - 0.55) / 0.45);
}

// Simply-supported Euler-Bernoulli influence bending moment M(x_m; x_L) / M_cap (simplified static model).
export function memberStress(loadMass, breakLoad, loadX, memberX) {
  const uL = Math.max(0, Math.min(1, (loadX + HALF) / SPAN));
  const uM = Math.max(0, Math.min(1, (memberX + HALF) / SPAN));
  const mNorm = uM <= uL ? 4 * (1 - uL) * uM : 4 * uL * (1 - uM);
  const ratio = (loadMass / Math.max(0.1, breakLoad)) * mNorm;
  return Math.max(0, Math.min(1.6, ratio));
}

function makeStrut(a, b, r, mat) {
  const v = b.clone().sub(a);
  const mesh = new THREE.Mesh(new THREE.CylinderGeometry(r, r, v.length(), 6), mat);
  mesh.position.copy(a).lerp(b, 0.5);
  mesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), v.normalize());
  mesh.castShadow = mesh.receiveShadow = true;
  return mesh;
}

export default {
  id: "bridge_load",
  title: "Bridge truss stress & collapse (simplified model)",
  params: {
    load_mass: { type: "float", min: 0.4, max: 4.5, default: 2.4, unit: "t", description: "Mass of moving load crossing the span" },
    break_load: { type: "float", min: 0.8, max: 4.0, default: 2.0, unit: "t", description: "Critical midspan breaking load threshold" },
    move_start: { type: "float", min: 0.2, max: 3.0, default: 0.8, unit: "s", description: "Seconds when load starts crossing" },
    move_end: { type: "float", min: 2.0, max: 8.5, default: 5.8, unit: "s", description: "Seconds when crossing completes" },
    seed: { type: "int", min: 1, max: 9999, default: 19, unit: "", description: "Deterministic world RNG seed" },
  },
  signals: ["load", "max_stress", "broken"],
  events: ["load_enter", "midspan", "break_beam"],
  camera: ["pull_back_on_event:break_beam", "orbit_slow"],

  async setup(ctx, rawParams = {}) {
    const p = {
      load_mass: rawParams.load_mass ?? 2.4,
      break_load: rawParams.break_load ?? 2.0,
      move_start: rawParams.move_start ?? 0.8,
      move_end: rawParams.move_end ?? 5.8,
      seed: rawParams.seed ?? 19,
      duration: ctx.duration ?? 9.0,
      fps: ctx.fps ?? 30,
      rig: ctx.cameraRig || "pull_back_on_event:break_beam",
    };
    const rnd = createRng(p.seed);
    const scene = new THREE.Scene();
    setupLowPolyWorld(scene, rnd);
    const cam = new THREE.PerspectiveCamera(40, ctx.width / ctx.height, 0.1, 100);

    // Find deterministic timestamp when midspan simplified bending stress >= 1.0 (if overloaded)
    const spanT = Math.max(0.2, p.move_end - p.move_start);
    let breakAt = 999.0;
    let breakLoadX = 0.0;
    const samples = 240;
    for (let s = 0; s <= samples; s++) {
      const tt = p.move_start + (s / samples) * spanT;
      const u = s / samples;
      const lx = -HALF + 0.35 + u * (SPAN - 0.7);
      const st = memberStress(p.load_mass, p.break_load, lx, lx);
      if (st >= 1.0) {
        breakAt = tt;
        breakLoadX = lx;
        break;
      }
    }

    // Rapier collapse precompute when beam breaks at breakAt
    const track = await precomputeRapier({
      fps: p.fps,
      simDuration: breakAt < p.duration ? Math.max(1.2, p.duration - breakAt) : 0.2,
      buildWorld(world, RAPIER) {
        world.createCollider(RAPIER.ColliderDesc.cuboid(20, 0.5, 20).setTranslation(0, -0.5, 0).setFriction(0.8));
        world.createCollider(RAPIER.ColliderDesc.cuboid(0.55, DECK_Y / 2, 0.9).setTranslation(-HALF - 0.55, DECK_Y / 2, 0));
        world.createCollider(RAPIER.ColliderDesc.cuboid(0.55, DECK_Y / 2, 0.9).setTranslation(HALF + 0.55, DECK_Y / 2, 0));
        const bodies = [];
        for (let i = 0; i < N_BAYS; i++) {
          const cx = -HALF + (i + 0.5) * BAY_W;
          const b = world.createRigidBody(
            RAPIER.RigidBodyDesc.dynamic()
              .setTranslation(cx, DECK_Y, 0)
              .setLinvel(cx < breakLoadX ? -0.35 : 0.35, -0.2, 0)
              .setAngvel({ x: 0, y: 0, z: cx < breakLoadX ? 0.8 : -0.8 }),
          );
          world.createCollider(RAPIER.ColliderDesc.cuboid(BAY_W / 2 - 0.03, 0.1, 0.55).setDensity(1.5).setFriction(0.6), b);
          bodies.push(b);
        }
        const loadBody = world.createRigidBody(
          RAPIER.RigidBodyDesc.dynamic().setTranslation(breakLoadX, DECK_Y + 0.38, 0).setLinvel(0, -0.8, 0),
        );
        world.createCollider(RAPIER.ColliderDesc.cuboid(0.36, 0.26, 0.36).setDensity(3.0).setFriction(0.6), loadBody);
        bodies.push(loadBody);
        return bodies;
      },
    });

    // Bridge abutment piers
    const pierGeo = createBevelBoxGeometry(1.1, DECK_Y, 1.5, 0.06);
    const pierMat = new THREE.MeshStandardMaterial({ color: "#32445C", flatShading: true, roughness: 0.85 });
    const leftPier = new THREE.Mesh(pierGeo, pierMat);
    leftPier.position.set(-HALF - 0.55, DECK_Y / 2, 0);
    const rightPier = new THREE.Mesh(pierGeo, pierMat);
    rightPier.position.set(HALF + 0.55, DECK_Y / 2, 0);
    leftPier.castShadow = leftPier.receiveShadow = rightPier.castShadow = rightPier.receiveShadow = true;
    scene.add(leftPier, rightPier);

    // Bridge bays: each bay holds deck + front/back truss chords & diagonals with per-member heatmap color
    const bayGroups = [];
    const members = [];
    const deckGeo = createBevelBoxGeometry(BAY_W - 0.04, 0.16, 1.05, 0.03);
    for (let i = 0; i < N_BAYS; i++) {
      const cx = -HALF + (i + 0.5) * BAY_W;
      const g = new THREE.Group();
      g.position.set(cx, DECK_Y, 0);
      const deckMat = new THREE.MeshStandardMaterial({ color: "#3BC9DB", flatShading: true, roughness: 0.55 });
      const deckMesh = new THREE.Mesh(deckGeo, deckMat);
      deckMesh.castShadow = deckMesh.receiveShadow = true;
      g.add(deckMesh);
      members.push({ x: cx, mat: deckMat, boost: 1.0 });

      for (const zSide of [-0.46, 0.46]) {
        const hw = BAY_W / 2;
        const pBL = new THREE.Vector3(-hw, 0.06, zSide);
        const pBR = new THREE.Vector3(hw, 0.06, zSide);
        const pTM = new THREE.Vector3(0, TRUSS_H, zSide);
        const m1 = new THREE.MeshStandardMaterial({ color: "#3BC9DB", flatShading: true, roughness: 0.55 });
        const m2 = new THREE.MeshStandardMaterial({ color: "#3BC9DB", flatShading: true, roughness: 0.55 });
        const m3 = new THREE.MeshStandardMaterial({ color: "#3BC9DB", flatShading: true, roughness: 0.55 });
        g.add(makeStrut(pBL, pTM, 0.045, m1), makeStrut(pBR, pTM, 0.045, m2));
        if (i < N_BAYS - 1) {
          g.add(makeStrut(pTM, new THREE.Vector3(BAY_W, TRUSS_H, zSide), 0.045, m3));
        }
        members.push({ x: cx - BAY_W * 0.2, mat: m1, boost: 0.92 });
        members.push({ x: cx + BAY_W * 0.2, mat: m2, boost: 0.92 });
        members.push({ x: cx + BAY_W * 0.5, mat: m3, boost: 1.05 });
      }
      scene.add(g);
      bayGroups.push(g);
    }

    // Moving load block
    const loadGeo = createBevelBoxGeometry(0.72, 0.52, 0.72, 0.05);
    const loadMesh = new THREE.Mesh(
      loadGeo,
      new THREE.MeshStandardMaterial({ color: "#F2C94C", flatShading: true, roughness: 0.45, metalness: 0.1 }),
    );
    loadMesh.castShadow = true;
    scene.add(loadMesh);

    return {
      p,
      scene,
      cam,
      track,
      bayGroups,
      members,
      loadMesh,
      leftPier,
      rightPier,
      breakAt,
      quat: new THREE.Quaternion(),
    };
  },

  frame(t, ctx, state) {
    const { p, scene, cam, track, bayGroups, members, loadMesh, leftPier, rightPier, breakAt, quat } = state;
    const broken = breakAt < 900 && t >= breakAt;
    const spanT = Math.max(0.2, p.move_end - p.move_start);
    const effT = broken ? breakAt : t;
    const u = gsap.utils.clamp(0, 1, (effT - p.move_start) / spanT);
    const loadX = -HALF + 0.35 + u * (SPAN - 0.7);
    const sagMax = broken ? 0.0 : 0.16 * Math.min(1.2, p.load_mass / p.break_load);

    let maxStress = 0;
    for (const m of members) {
      const st = memberStress(p.load_mass, p.break_load, loadX, m.x) * m.boost;
      if (st > maxStress) maxStress = st;
      m.mat.color.copy(stressColor(broken ? Math.max(st, 0.85) : st));
    }

    if (!broken) {
      for (let i = 0; i < N_BAYS; i++) {
        const cx = -HALF + (i + 0.5) * BAY_W;
        const uM = (cx + HALF) / SPAN;
        const sag = sagMax * Math.sin(Math.PI * uM);
        bayGroups[i].position.set(cx, DECK_Y - sag, 0);
        bayGroups[i].quaternion.identity();
      }
      const uL = (loadX + HALF) / SPAN;
      const loadSag = sagMax * Math.sin(Math.PI * uL);
      loadMesh.position.set(loadX, DECK_Y + 0.36 - loadSag, 0);
      loadMesh.quaternion.identity();
    } else {
      const fr = Math.min(track.length - 1, Math.max(0, Math.round((t - breakAt) * p.fps)));
      for (let i = 0; i < N_BAYS; i++) {
        const s = track[fr][i];
        bayGroups[i].position.set(s[0], s[1], s[2]);
        bayGroups[i].quaternion.copy(quat.set(s[3], s[4], s[5], s[6]));
      }
      const ls = track[fr][N_BAYS];
      loadMesh.position.set(ls[0], ls[1], ls[2]);
      loadMesh.quaternion.copy(quat.set(ls[3], ls[4], ls[5], ls[6]));
    }

    updateCameraRig(cam, t, {
      releaseAt: breakAt < 900 ? breakAt : 999,
      rig: p.rig,
      band: ctx.band,
      height: ctx.height,
      subjectHeight: 3.4,
      subjectCenterY: 1.4,
      bandFill: 0.65,
      radiusScale: 1.18,
      lookX: 0.0,
      lookZ: 0.0,
      baseAngle: -0.35,
      camElev: 1.15,
      punchTimes: breakAt < 900 ? [breakAt] : [p.move_end],
      calm: ctx.calm,
    });
    ctx.renderer.render(scene, cam);

    let screenBox = null;
    if (ctx.checkBand) {
      const box = new THREE.Box3();
      bayGroups.forEach((g) => box.expandByObject(g));
      box.expandByObject(leftPier);
      box.expandByObject(rightPier);
      screenBox = projectBoxToScreen(cam, box, ctx.width, ctx.height);
    }

    return {
      load: p.load_mass,
      max_stress: maxStress,
      broken: broken ? 1 : 0,
      _box: screenBox,
    };
  },
};
