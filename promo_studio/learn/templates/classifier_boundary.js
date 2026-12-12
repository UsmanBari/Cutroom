import * as THREE from "three";
import { gsap } from "gsap";
import {
  createBevelBoxGeometry,
  createRng,
  projectBoxToScreen,
  setupLowPolyWorld,
  smoothstep01,
  updateCameraRig,
} from "../runtime/index.js";

export function generateClassPoints(seed, nPoints) {
  const rnd = createRng(seed);
  const half = Math.floor(nPoints / 2);
  const pts = [];
  const trueTheta = 0.65;
  const nx = Math.cos(trueTheta), nz = Math.sin(trueTheta);
  const tx = -nz, tz = nx;
  for (let i = 0; i < nPoints; i++) {
    const cls = i < half ? 1 : 0;
    const perp = (cls === 1 ? 1 : -1) * (0.48 + rnd() * 1.45);
    const along = (rnd() - 0.5) * 3.8;
    pts.push({
      x1: nx * perp + tx * along,
      x2: nz * perp + tz * along,
      y: cls,
    });
  }
  return pts;
}

export default {
  id: "classifier_boundary",
  title: "Linear & logistic decision boundary",
  params: {
    angle_start: { type: "float", min: -3.14, max: 3.14, default: -1.35, unit: "rad", description: "Initial weight angle theta" },
    angle_end: { type: "float", min: -3.14, max: 3.14, default: 0.65, unit: "rad", description: "Final weight angle theta" },
    bias: { type: "float", min: -1.5, max: 1.5, default: 0.0, unit: "", description: "Boundary bias term b" },
    sigmoid_surface: { type: "bool", default: true, unit: "", description: "Show translucent 3D logistic sigmoid probability surface" },
    n_points: { type: "int", min: 8, max: 40, default: 24, unit: "pts", description: "Number of two-class data points" },
    sweep_start: { type: "float", min: 0.2, max: 3.0, default: 0.9, unit: "s", description: "Seconds when boundary sweep begins" },
    sweep_end: { type: "float", min: 1.5, max: 8.5, default: 5.2, unit: "s", description: "Seconds when sweep finishes" },
    seed: { type: "int", min: 1, max: 9999, default: 23, unit: "", description: "Deterministic RNG seed for point cloud" },
  },
  signals: ["w1", "w2", "accuracy"],
  events: ["sweep_start", "best_fit", "sweep_end"],
  camera: ["orbit_slow", "pull_back_on_event:best_fit"],

  async setup(ctx, rawParams = {}) {
    const p = {
      angle_start: rawParams.angle_start ?? -1.35,
      angle_end: rawParams.angle_end ?? 0.65,
      bias: rawParams.bias ?? 0.0,
      sigmoid_surface: rawParams.sigmoid_surface ?? true,
      n_points: rawParams.n_points ?? 24,
      sweep_start: rawParams.sweep_start ?? 0.9,
      sweep_end: rawParams.sweep_end ?? 5.2,
      seed: rawParams.seed ?? 23,
      rig: ctx.cameraRig || "orbit_slow",
    };
    const rnd = createRng(p.seed);
    const scene = new THREE.Scene();
    setupLowPolyWorld(scene, rnd);
    const cam = new THREE.PerspectiveCamera(40, ctx.width / ctx.height, 0.1, 100);

    // Feature space slate deck
    const deck = new THREE.Mesh(
      createBevelBoxGeometry(5.6, 0.18, 5.6, 0.05),
      new THREE.MeshStandardMaterial({ color: "#152338", flatShading: true, roughness: 0.8 }),
    );
    deck.position.y = 0.09;
    deck.receiveShadow = true;
    scene.add(deck);

    const pts = generateClassPoints(p.seed, p.n_points);
    const markers = [];
    const geoA = createBevelBoxGeometry(0.28, 0.85, 0.28, 0.04);
    const geoB = new THREE.CylinderGeometry(0.16, 0.16, 0.50, 8);
    const ringGeo = new THREE.RingGeometry(0.20, 0.27, 20);
    ringGeo.rotateX(-Math.PI / 2);

    for (const pt of pts) {
      const col = pt.y === 1 ? "#F2C94C" : "#3BC9DB";
      const h = pt.y === 1 ? 0.85 : 0.50;
      const mesh = new THREE.Mesh(
        pt.y === 1 ? geoA : geoB,
        new THREE.MeshStandardMaterial({ color: col, flatShading: true, roughness: 0.45 }),
      );
      mesh.position.set(pt.x1, 0.18 + h / 2, pt.x2);
      mesh.castShadow = mesh.receiveShadow = true;
      const errRing = new THREE.Mesh(
        ringGeo,
        new THREE.MeshBasicMaterial({ color: "#FF5A5F", side: THREE.DoubleSide }),
      );
      errRing.position.set(pt.x1, 0.205, pt.x2);
      errRing.visible = false;
      scene.add(mesh, errRing);
      markers.push({ pt, mesh, errRing });
    }

    // Translucent decision wall w1*x + w2*z + b = 0
    const wallGroup = new THREE.Group();
    const wall = new THREE.Mesh(
      new THREE.BoxGeometry(0.06, 1.55, 5.3),
      new THREE.MeshBasicMaterial({ color: "#FFFFFF", transparent: true, opacity: 0.42 }),
    );
    wall.position.y = 0.96;
    const baseLine = new THREE.Mesh(
      new THREE.BoxGeometry(0.10, 0.04, 5.45),
      new THREE.MeshBasicMaterial({ color: "#FF5A5F" }),
    );
    baseLine.position.y = 0.21;
    wallGroup.add(wall, baseLine);
    scene.add(wallGroup);

    // Normal arrow indicating positive class (+w)
    const normalArrow = new THREE.Mesh(
      new THREE.ConeGeometry(0.13, 0.36, 8),
      new THREE.MeshBasicMaterial({ color: "#F2C94C" }),
    );
    normalArrow.rotation.z = -Math.PI / 2;
    normalArrow.position.set(0.55, 0.96, 0);
    wallGroup.add(normalArrow);

    // Optional logistic sigmoid probability sheet y = S_H / (1 + exp(-k*(w1*x + w2*z + b)))
    let sigGeo = null, sigMesh = null;
    if (p.sigmoid_surface) {
      sigGeo = new THREE.PlaneGeometry(5.2, 5.2, 22, 22);
      sigGeo.rotateX(-Math.PI / 2);
      sigMesh = new THREE.Mesh(
        sigGeo,
        new THREE.MeshStandardMaterial({
          color: "#3BC9DB",
          transparent: true,
          opacity: 0.34,
          flatShading: true,
          side: THREE.DoubleSide,
          roughness: 0.4,
        }),
      );
      scene.add(sigMesh);
    }

    return { p, scene, cam, deck, markers, wallGroup, sigGeo, sigMesh };
  },

  frame(t, ctx, state) {
    const { p, scene, cam, deck, markers, wallGroup, sigGeo, sigMesh } = state;
    const u = smoothstep01((t - p.sweep_start) / Math.max(0.1, p.sweep_end - p.sweep_start));
    const theta = gsap.utils.interpolate(p.angle_start, p.angle_end, u);
    const w1 = Math.cos(theta);
    const w2 = Math.sin(theta);

    // Position wall along w1*x1 + w2*x2 + bias = 0
    wallGroup.position.set(-p.bias * w1, 0, -p.bias * w2);
    wallGroup.rotation.y = -theta;

    let correct = 0;
    for (const m of markers) {
      const score = w1 * m.pt.x1 + w2 * m.pt.x2 + p.bias;
      const pred = score >= 0 ? 1 : 0;
      const ok = pred === m.pt.y;
      if (ok) correct += 1;
      m.errRing.visible = !ok;
    }
    const accuracy = (correct / markers.length) * 100.0;

    if (sigGeo && sigMesh) {
      const pos = sigGeo.attributes.position;
      for (let i = 0; i < pos.count; i++) {
        const vx = pos.getX(i);
        const vz = pos.getZ(i);
        const zVal = 1.0 / (1.0 + Math.exp(-(w1 * vx + w2 * vz + p.bias) * 2.4));
        pos.setY(i, 0.24 + zVal * 1.35);
      }
      pos.needsUpdate = true;
      sigGeo.computeVertexNormals();
    }

    updateCameraRig(cam, t, {
      releaseAt: p.sweep_end,
      rig: p.rig,
      band: ctx.band,
      height: ctx.height,
      subjectHeight: 3.1,
      subjectCenterY: 0.9,
      bandFill: 0.66,
      radiusScale: 1.15,
      lookX: 0.0,
      lookZ: 0.0,
      baseAngle: -0.52,
      camElev: 2.1,
      punchTimes: [p.sweep_end],
      calm: ctx.calm,
    });
    ctx.renderer.render(scene, cam);

    let screenBox = null;
    if (ctx.checkBand) {
      const box = new THREE.Box3().setFromObject(deck);
      box.expandByObject(wallGroup);
      screenBox = projectBoxToScreen(cam, box, ctx.width, ctx.height);
    }

    return { w1, w2, accuracy, _box: screenBox };
  },
};
