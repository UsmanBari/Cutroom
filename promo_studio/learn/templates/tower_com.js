import * as THREE from "three";
import { gsap } from "gsap";
import { createBevelBoxGeometry, createRng, precomputeRapier, projectBoxToScreen, setupLowPolyWorld, updateCameraRig } from "../runtime/index.js";

const BW = 1.0, BH = 0.62, BD = 1.0;

export default {
  id: "tower_com",
  title: "Centre of mass tower",
  params: {
    n_blocks: { type: "int", min: 3, max: 8, default: 6, unit: "blocks", description: "Number of stacked blocks" },
    d_max: { type: "float", min: 0.0, max: 0.5, default: 0.30, unit: "m", description: "Per-block horizontal overhang step" },
    seed: { type: "int", min: 1, max: 9999, default: 7, unit: "", description: "Deterministic world RNG seed" },
    release_at: { type: "float", min: 1.5, max: 8.0, default: 4.0, unit: "s", description: "Time when overhang release begins" },
    slide_start: { type: "float", min: 0.2, max: 3.0, default: 0.8, unit: "s", description: "Time when overhang sliding starts" },
    slide_end: { type: "float", min: 1.0, max: 7.5, default: 3.8, unit: "s", description: "Time when max overhang is reached" },
  },
  signals: ["d", "com_x", "base_edge", "fallen"],
  events: ["slide_start", "release", "settled"],
  camera: ["pull_back_on_event:release", "orbit_slow", "edge_closeup"],

  async setup(ctx, rawParams = {}) {
    const p = {
      n_blocks: rawParams.n_blocks ?? 6,
      d_max: rawParams.d_max ?? 0.30,
      seed: rawParams.seed ?? 7,
      slide_start: rawParams.slide_start ?? 0.8,
      slide_end: rawParams.slide_end ?? 3.8,
      release_at: rawParams.release_at ?? 4.0,
      duration: ctx.duration ?? 9.0,
      fps: ctx.fps ?? 30,
      rig: ctx.cameraRig || "pull_back_on_event:release",
    };
    const rnd = createRng(p.seed);
    const scene = new THREE.Scene();
    setupLowPolyWorld(scene, rnd);

    const cam = new THREE.PerspectiveCamera(40, ctx.width / ctx.height, 0.1, 100);

    const track = await precomputeRapier({
      fps: p.fps,
      simDuration: Math.max(1.5, p.duration - p.release_at),
      buildWorld(world, RAPIER) {
        world.createCollider(RAPIER.ColliderDesc.cuboid(30, 0.5, 30).setTranslation(0, -0.5, 0).setFriction(0.9));
        const bodies = [];
        for (let i = 0; i < p.n_blocks; i++) {
          const body = world.createRigidBody(
            RAPIER.RigidBodyDesc.dynamic()
              .setTranslation(i * p.d_max, BH / 2 + i * BH, 0)
              .setCanSleep(false),
          );
          world.createCollider(
            RAPIER.ColliderDesc.cuboid(BW / 2, BH / 2, BD / 2)
              .setFriction(0.7)
              .setRestitution(0.05)
              .setDensity(1),
            body,
          );
          bodies.push(body);
        }
        return bodies;
      },
    });

    const blockGeo = createBevelBoxGeometry(BW, BH, BD, 0.045);
    const blockMats = [
      new THREE.MeshStandardMaterial({ color: "#F2C94C", flatShading: true, roughness: 0.65, metalness: 0.05 }),
      new THREE.MeshStandardMaterial({ color: "#3BC9DB", flatShading: true, roughness: 0.65, metalness: 0.05 }),
    ];
    const blocks = [];
    for (let i = 0; i < p.n_blocks; i++) {
      const mesh = new THREE.Mesh(blockGeo, blockMats[i % 2]);
      mesh.castShadow = mesh.receiveShadow = true;
      const edges = new THREE.LineSegments(
        new THREE.EdgesGeometry(blockGeo, 24),
        new THREE.LineBasicMaterial({ color: "#0B1220", transparent: true, opacity: 0.45 }),
      );
      mesh.add(edges);
      scene.add(mesh);
      blocks.push(mesh);
    }

    // Ground contact highlight + whole-tower COM indicator (amber/slate) + critical sub-stack COM indicator (coral/teal)
    const contactPad = new THREE.Mesh(
      new THREE.PlaneGeometry(BW + 0.24, BD + 0.24),
      new THREE.MeshBasicMaterial({ color: "#3BC9DB", transparent: true, opacity: 0.30, side: THREE.DoubleSide }),
    );
    contactPad.rotation.x = -Math.PI / 2;
    contactPad.position.set(0, 0.01, 0);

    const com = new THREE.Mesh(
      new THREE.SphereGeometry(0.095, 16, 12),
      new THREE.MeshBasicMaterial({ color: "#CBD5E1" }),
    );
    const comGroundDot = new THREE.Mesh(
      new THREE.CircleGeometry(0.09, 20),
      new THREE.MeshBasicMaterial({ color: "#CBD5E1", transparent: true, opacity: 0.85, side: THREE.DoubleSide }),
    );
    comGroundDot.rotation.x = -Math.PI / 2;
    comGroundDot.position.y = 0.014;
    const comLineGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]);
    const comLine = new THREE.Line(
      comLineGeo,
      new THREE.LineDashedMaterial({ color: "#94A3B8", dashSize: 0.14, gapSize: 0.08 }),
    );
    const edgeBar = new THREE.Mesh(
      new THREE.BoxGeometry(0.045, 0.022, BD + 0.45),
      new THREE.MeshBasicMaterial({ color: "#FFFFFF" }),
    );
    edgeBar.position.set(BW / 2, 0.014, 0);

    // Critical sub-stack (the upper k blocks over the tightest supporting block)
    const subCom = new THREE.Mesh(
      new THREE.SphereGeometry(0.125, 16, 12),
      new THREE.MeshBasicMaterial({ color: "#FF5A5F" }),
    );
    const subSupportDot = new THREE.Mesh(
      new THREE.CircleGeometry(0.11, 20),
      new THREE.MeshBasicMaterial({ color: "#FF5A5F", transparent: true, opacity: 0.92, side: THREE.DoubleSide }),
    );
    subSupportDot.rotation.x = -Math.PI / 2;
    const subLineGeo = new THREE.BufferGeometry().setFromPoints([new THREE.Vector3(), new THREE.Vector3()]);
    const subLine = new THREE.Line(
      subLineGeo,
      new THREE.LineDashedMaterial({ color: "#FF5A5F", dashSize: 0.14, gapSize: 0.08 }),
    );
    const critEdgeBar = new THREE.Mesh(
      new THREE.BoxGeometry(0.055, 0.028, BD + 0.48),
      new THREE.MeshBasicMaterial({ color: "#F2C94C" }),
    );
    scene.add(contactPad, com, comGroundDot, comLine, edgeBar, subCom, subSupportDot, subLine, critEdgeBar);

    function analyzePositions(xs, ys) {
      let sumX = 0;
      for (let i = 0; i < p.n_blocks; i++) sumX += xs[i];
      const wholeX = sumX / p.n_blocks;
      let worstOh = Math.abs(wholeX);
      let worstLvl = 0;
      let worstSup = -1; // -1 = ground, >=0 = block index
      let worstSubX = wholeX;
      let worstSubY = (ys ? ys[Math.floor(p.n_blocks / 2)] : BH * p.n_blocks * 0.5);

      for (let s = 0; s < p.n_blocks - 1; s++) {
        let sx = 0;
        let sy = 0;
        const cnt = p.n_blocks - 1 - s;
        for (let j = s + 1; j < p.n_blocks; j++) {
          sx += xs[j];
          sy += ys ? ys[j] : BH / 2 + j * BH;
        }
        const subX = sx / cnt;
        const subY = sy / cnt;
        const oh = Math.abs(subX - xs[s]);
        if (oh > worstOh + 1e-9 || (Math.abs(oh - worstOh) <= 1e-9 && worstSup === -1)) {
          worstOh = oh;
          worstLvl = s + 1;
          worstSup = s;
          worstSubX = subX;
          worstSubY = subY;
        }
      }
      return { wholeX, worstOh, worstLvl, worstSup, worstSubX, worstSubY };
    }

    const relXs = Array.from({ length: p.n_blocks }, (_, i) => i * p.d_max);
    const releaseAnalysis = analyzePositions(relXs, null);
    let maxTrackTilt = 0;
    for (let fr = 0; fr < track.length; fr++) {
      for (let i = 0; i < track[fr].length; i++) {
        const qw = Math.min(1, Math.abs(track[fr][i][6] ?? 1));
        const ang = 2 * Math.acos(qw);
        if (ang > maxTrackTilt) maxTrackTilt = ang;
      }
    }
    const willCollapse = releaseAnalysis.worstOh > BW / 2 || maxTrackTilt > 0.14;

    return {
      p,
      scene,
      cam,
      track,
      blocks,
      contactPad,
      com,
      comGroundDot,
      comLine,
      comLineGeo,
      edgeBar,
      subCom,
      subSupportDot,
      subLine,
      subLineGeo,
      critEdgeBar,
      analyzePositions,
      willCollapse,
      quat: new THREE.Quaternion(),
      comVec: new THREE.Vector3(),
      comX: (d) => d * (p.n_blocks - 1) / 2,
    };
  },

  frame(t, ctx, state) {
    const {
      p, scene, cam, track, blocks, contactPad,
      com, comGroundDot, comLine, comLineGeo, edgeBar,
      subCom, subSupportDot, subLine, subLineGeo, critEdgeBar,
      analyzePositions, willCollapse, quat, comVec,
    } = state;
    const span = Math.max(0.1, p.slide_end - p.slide_start);
    const u = gsap.utils.clamp(0, 1, (t - p.slide_start) / span);
    const d = p.d_max * (u < 0.5 ? 2 * u * u : 1 - Math.pow(-2 * u + 2, 2) / 2);

    const posXs = new Array(p.n_blocks);
    const posYs = new Array(p.n_blocks);
    if (t < p.release_at) {
      for (let i = 0; i < p.n_blocks; i++) {
        const bx = i * d;
        const by = BH / 2 + i * BH;
        blocks[i].position.set(bx, by, 0);
        blocks[i].quaternion.identity();
        posXs[i] = bx;
        posYs[i] = by;
      }
    } else {
      const fr = Math.min(track.length - 1, Math.max(0, Math.round((t - p.release_at) * p.fps)));
      track[fr].forEach((s, i) => {
        blocks[i].position.set(s[0], s[1], s[2]);
        blocks[i].quaternion.copy(quat.set(s[3], s[4], s[5], s[6]));
        posXs[i] = s[0];
        posYs[i] = s[1];
      });
    }

    comVec.set(0, 0, 0);
    blocks.forEach((b) => comVec.add(b.position));
    comVec.divideScalar(p.n_blocks);
    com.position.copy(comVec);
    comGroundDot.position.set(comVec.x, 0.014, comVec.z);
    comLineGeo.setFromPoints([comVec.clone(), new THREE.Vector3(comVec.x, 0.014, comVec.z)]);
    comLine.computeLineDistances();

    const geomXs = Array.from({ length: p.n_blocks }, (_, i) => i * d);
    const geom = analyzePositions(geomXs, null);
    const cur = analyzePositions(posXs, posYs);
    const currentComX = geom.wholeX;
    const baseEdge = BW / 2;
    const pastWhole = Math.abs(geom.wholeX) > baseEdge;
    const pastWorst = geom.worstOh > baseEdge;

    // Critical sub-stack COM marker projecting directly onto its supporting block's top face
    const supX = cur.worstSup >= 0 ? posXs[cur.worstSup] : 0;
    const supTopY = cur.worstSup >= 0 ? posYs[cur.worstSup] + BH / 2 + 0.016 : 0.018;
    subCom.position.set(cur.worstSubX, cur.worstSubY, 0);
    subSupportDot.position.set(cur.worstSubX, supTopY, 0);
    subLineGeo.setFromPoints([subCom.position.clone(), new THREE.Vector3(cur.worstSubX, supTopY, 0)]);
    subLine.computeLineDistances();
    critEdgeBar.position.set(supX + baseEdge, supTopY, 0);

    const critColor = pastWorst ? "#FF5A5F" : "#3BC9DB";
    subCom.material.color.set(critColor);
    subSupportDot.material.color.set(critColor);
    subLine.material.color.set(critColor);
    critEdgeBar.material.color.set(pastWorst ? "#FF5A5F" : "#F2C94C");

    // Whole-tower ground COM dot stays slate-white inside base or amber outside ground base
    com.material.color.set(pastWhole ? "#F59E0B" : "#CBD5E1");
    comGroundDot.material.color.set(pastWhole ? "#F59E0B" : "#CBD5E1");
    edgeBar.material.color.set(pastWorst ? "#FF5A5F" : "#FFFFFF");
    contactPad.material.color.set(pastWorst ? "#FF5A5F" : "#3BC9DB");

    // Keep COM projection markers visible until collapse separates the stack
    const showCom = t < p.release_at + 0.35;
    com.visible = comGroundDot.visible = comLine.visible = showCom;
    subCom.visible = subSupportDot.visible = subLine.visible = showCom;

    const isClose = p.rig === "edge_closeup";
    updateCameraRig(cam, t, {
      releaseAt: p.release_at,
      rig: p.rig,
      band: ctx.band,
      height: ctx.height,
      subjectHeight: isClose ? 2.15 : p.n_blocks * BH,
      subjectCenterY: isClose ? 0.65 : (p.n_blocks * BH) / 2,
      bandFill: isClose ? 0.54 : 0.68,
      lookX: isClose ? 0.48 : 0.65,
      baseAngle: isClose ? 0.34 : -0.42,
      radiusScale: isClose ? 0.68 : 1.0,
      minCamY: isClose ? 1.85 : 4.2,
      camElev: isClose ? 0.68 : 0.8,
      pullRadius: isClose ? 0.0 : 0.8,
      punchTimes: pastWorst ? [p.release_at, p.release_at + 1.35] : [p.slide_end],
      calm: ctx.calm,
    });
    ctx.renderer.render(scene, cam);

    let screenBox = null;
    if (ctx.checkBand) {
      const box = new THREE.Box3();
      if (isClose) {
        box.expandByObject(edgeBar);
        box.expandByObject(critEdgeBar);
        box.expandByObject(contactPad);
        box.expandByObject(subSupportDot);
        blocks.slice(0, Math.min(2, blocks.length)).forEach((b) => box.expandByObject(b));
      } else {
        blocks.forEach((b) => box.expandByObject(b));
      }
      screenBox = projectBoxToScreen(cam, box, ctx.width, ctx.height);
    }

    const fallen = t >= p.release_at && willCollapse ? 1 : 0;
    return {
      d,
      com_x: currentComX,
      worst_overhang: geom.worstOh,
      worst_level: geom.worstLvl,
      base_edge: baseEdge,
      fallen,
      _box: screenBox,
    };
  },
};
