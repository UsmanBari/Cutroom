import * as THREE from "three";
import gloveData from "../../../assets/learn/cc0/glove/glove_6b_subset.json";
import {
  createRng,
  makeTextSprite,
  projectBoxToScreen,
  setupLowPolyWorld,
  smoothstep01,
  updateCameraRig,
} from "../runtime/index.js";

function normalizeVec(v) {
  let s = 0;
  for (let i = 0; i < v.length; i++) s += v[i] * v[i];
  const n = Math.sqrt(s) || 1;
  return v.map((x) => x / n);
}

function dot(a, b) {
  let s = 0;
  for (let i = 0; i < a.length; i++) s += a[i] * b[i];
  return s;
}

export function solveNearestAnalogy(queryVec, vectors, excludeSet) {
  const qn = normalizeVec(queryVec);
  let bestWord = "";
  let bestSim = -2;
  for (const [w, raw] of Object.entries(vectors)) {
    if (excludeSet.has(w)) continue;
    const sim = dot(qn, normalizeVec(raw));
    if (sim > bestSim) {
      bestSim = sim;
      bestWord = w;
    }
  }
  return { nearest: bestWord, cosine_sim: bestSim };
}

function buildCylinderArrow(p0, p1, color) {
  const g = new THREE.Group();
  const dir = p1.clone().sub(p0);
  const len = Math.max(0.05, dir.length());
  const shaft = new THREE.Mesh(
    new THREE.CylinderGeometry(0.032, 0.032, Math.max(0.02, len - 0.16), 8),
    new THREE.MeshBasicMaterial({ color }),
  );
  const u = dir.clone().normalize();
  shaft.position.copy(p0).addScaledVector(u, (len - 0.16) * 0.5);
  shaft.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), u);

  const tip = new THREE.Mesh(
    new THREE.ConeGeometry(0.09, 0.22, 8),
    new THREE.MeshBasicMaterial({ color }),
  );
  tip.position.copy(p0).addScaledVector(u, len - 0.11);
  tip.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), u);
  g.add(shaft, tip);
  return g;
}

export default {
  id: "embedding_space",
  title: "Semantic embedding analogy space",
  params: {
    word_a: { type: "string", default: "king", unit: "", description: "Starting concept word a" },
    word_b: { type: "string", default: "man", unit: "", description: "Subtracted concept word b" },
    word_c: { type: "string", default: "woman", unit: "", description: "Added concept word c" },
    subtract_at: { type: "float", min: 0.4, max: 3.5, default: 1.2, unit: "s", description: "Seconds when -b vector shift begins" },
    add_at: { type: "float", min: 1.0, max: 5.5, default: 2.8, unit: "s", description: "Seconds when +c vector shift begins" },
    match_at: { type: "float", min: 2.0, max: 7.5, default: 4.4, unit: "s", description: "Seconds when analogy lands on nearest neighbour" },
    vectors_override: { type: "vector_map", default: null, nullable: true, unit: "", description: "Optional custom word -> vector map overriding bundled GloVe subset" },
    seed: { type: "int", min: 1, max: 9999, default: 31, unit: "", description: "Deterministic world RNG seed" },
  },
  signals: ["cosine_sim", "nearest", "step_stage"],
  events: ["show_cloud", "subtract", "add_c", "match"],
  camera: ["orbit_slow", "pull_back_on_event:match"],

  async setup(ctx, rawParams = {}) {
    const p = {
      word_a: rawParams.word_a ?? "king",
      word_b: rawParams.word_b ?? "man",
      word_c: rawParams.word_c ?? "woman",
      subtract_at: rawParams.subtract_at ?? 1.2,
      add_at: rawParams.add_at ?? 2.8,
      match_at: rawParams.match_at ?? 4.4,
      vectors_override: rawParams.vectors_override ?? null,
      seed: rawParams.seed ?? 31,
      rig: ctx.cameraRig || "orbit_slow",
    };

    const vectors = p.vectors_override || gloveData.vectors;
    for (const w of [p.word_a, p.word_b, p.word_c]) {
      if (!vectors[w]) {
        throw new Error(`Word '${w}' is not present in embedding vocabulary.`);
      }
    }

    const va = vectors[p.word_a];
    const vb = vectors[p.word_b];
    const vc = vectors[p.word_c];
    const dim = va.length;
    const subVec = new Array(dim);
    const fullVec = new Array(dim);
    for (let i = 0; i < dim; i++) {
      subVec[i] = va[i] - vb[i];
      fullVec[i] = va[i] - vb[i] + vc[i];
    }
    const exclude = new Set([p.word_a, p.word_b, p.word_c]);
    const finalMatch = solveNearestAnalogy(fullVec, vectors, exclude);

    // 3D display coordinates (precomputed PCA3D for bundled GloVe, or leading 3 coords normalized for custom override)
    const coords = {};
    if (!p.vectors_override && gloveData.pca3d) {
      for (const [w, xyz] of Object.entries(gloveData.pca3d)) {
        coords[w] = new THREE.Vector3(xyz[0], 1.75 + xyz[1] * 0.42, xyz[2]);
      }
    } else {
      for (const [w, vec] of Object.entries(vectors)) {
        const x = vec[0] ?? 0;
        const y = vec[1] ?? 0;
        const z = vec[2] ?? 0;
        coords[w] = new THREE.Vector3(x * 2.1, 1.75 + y * 0.9, z * 2.1);
      }
    }

    const rnd = createRng(p.seed);
    const scene = new THREE.Scene();
    setupLowPolyWorld(scene, rnd);
    const cam = new THREE.PerspectiveCamera(40, ctx.width / ctx.height, 0.1, 100);

    const gemGroup = new THREE.Group();
    const gemGeo = new THREE.OctahedronGeometry(0.11, 0);
    const hlGeo = new THREE.OctahedronGeometry(0.17, 0);
    const keySet = new Set([p.word_a, p.word_b, p.word_c, finalMatch.nearest]);
    const ctxLabels = new Set(["paris", "tokyo", "lion", "apple", "matrix"]);
    const placedLabels = [];
    const wordGems = {};

    for (const [w, pos] of Object.entries(coords)) {
      const isKey = keySet.has(w);
      let col = "#4973A8";
      if (w === p.word_a) col = "#F2C94C";
      else if (w === p.word_b) col = "#FF5A5F";
      else if (w === p.word_c) col = "#3BC9DB";
      else if (w === finalMatch.nearest) col = "#51CF66";
      const mesh = new THREE.Mesh(
        isKey ? hlGeo : gemGeo,
        new THREE.MeshStandardMaterial({
          color: col,
          emissive: isKey ? col : "#12243B",
          emissiveIntensity: isKey ? 0.35 : 0.18,
          flatShading: true,
          roughness: 0.35,
        }),
      );
      mesh.position.copy(pos);
      gemGroup.add(mesh);
      wordGems[w] = mesh;

      if (isKey || ctxLabels.has(w)) {
        const sp = makeTextSprite(w, {
          color: isKey ? "#F4F7FA" : "#9BB2CE",
          bg: isKey ? "rgba(11,18,32,0.94)" : "rgba(11,18,32,0.62)",
          border: isKey ? col : "rgba(73,115,168,0.38)",
          worldHeight: isKey ? 0.36 : 0.25,
        });
        let yOff = isKey ? 0.32 : 0.22;
        for (const prev of placedLabels) {
          if (Math.hypot(prev.x - pos.x, prev.z - pos.z) < 0.9 && Math.abs((pos.y + yOff) - prev.y) < 0.34) {
            yOff = -0.34;
            break;
          }
        }
        sp.position.set(pos.x, pos.y + yOff, pos.z);
        placedLabels.push(sp.position.clone());
        gemGroup.add(sp);
      }
    }
    scene.add(gemGroup);

    const pa = coords[p.word_a];
    const pb = coords[p.word_b];
    const pc = coords[p.word_c];
    const pTarget = coords[finalMatch.nearest];
    const midPt = pa.clone().lerp(pb, -0.45);
    midPt.y = Math.max(0.8, Math.min(2.8, midPt.y));

    const arrowSub = buildCylinderArrow(pa, midPt, "#FF5A5F");
    const arrowAdd = buildCylinderArrow(midPt, pTarget, "#3BC9DB");
    arrowSub.visible = false;
    arrowAdd.visible = false;
    scene.add(arrowSub, arrowAdd);

    const halo = new THREE.Mesh(
      new THREE.TorusGeometry(0.28, 0.025, 8, 24),
      new THREE.MeshBasicMaterial({ color: "#51CF66" }),
    );
    halo.position.copy(pTarget);
    halo.visible = false;
    scene.add(halo);

    return {
      p,
      scene,
      cam,
      vectors,
      exclude,
      va,
      subVec,
      fullVec,
      finalMatch,
      gemGroup,
      arrowSub,
      arrowAdd,
      halo,
      dim,
    };
  },

  frame(t, ctx, state) {
    const { p, scene, cam, vectors, exclude, va, subVec, fullVec, gemGroup, arrowSub, arrowAdd, halo, dim } = state;
    const uSub = smoothstep01((t - p.subtract_at) / Math.max(0.2, p.add_at - p.subtract_at));
    const uAdd = smoothstep01((t - p.add_at) / Math.max(0.2, p.match_at - p.add_at));

    const curVec = new Array(dim);
    for (let i = 0; i < dim; i++) {
      const mid = va[i] + uSub * (subVec[i] - va[i]);
      curVec[i] = mid + uAdd * (fullVec[i] - mid);
    }
    const live = solveNearestAnalogy(curVec, vectors, exclude);

    arrowSub.visible = t >= p.subtract_at;
    arrowAdd.visible = t >= p.add_at;
    const matched = t >= p.match_at;
    halo.visible = matched;
    if (matched) {
      halo.rotation.y = t * 2.2;
      halo.rotation.x = Math.sin(t * 1.8) * 0.4;
    }

    const stage = t < p.subtract_at ? 0 : (t < p.add_at ? 1 : (t < p.match_at ? 2 : 3));

    updateCameraRig(cam, t, {
      releaseAt: p.match_at,
      rig: p.rig,
      band: ctx.band,
      height: ctx.height,
      subjectHeight: 3.1,
      subjectCenterY: 1.75,
      bandFill: 0.72,
      radiusScale: 0.80,
      lookX: 0.0,
      lookZ: 0.0,
      baseAngle: -0.45,
      camElev: 1.25,
      punchTimes: [p.match_at],
      calm: ctx.calm,
    });
    ctx.renderer.render(scene, cam);

    let screenBox = null;
    if (ctx.checkBand) {
      const box = new THREE.Box3().setFromObject(gemGroup);
      screenBox = projectBoxToScreen(cam, box, ctx.width, ctx.height);
    }

    return {
      cosine_sim: live.cosine_sim,
      nearest: live.nearest,
      step_stage: stage,
      _box: screenBox,
    };
  },
};
