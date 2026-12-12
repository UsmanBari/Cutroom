import * as THREE from "three";
import { gsap } from "gsap";
import {
  createRng,
  evalMathFunc,
  evalMathGrad,
  projectBoxToScreen,
  setupLowPolyWorld,
  smoothstep01,
  updateCameraRig,
} from "../runtime/index.js";

const DOMAIN = 3.2;
const SCALE_H = 0.24;
const FLOOR_Y = 0.12;

function toWorldZ(loss) {
  return FLOOR_Y + SCALE_H * Math.max(-1.0, Math.min(12.5, loss));
}

function lerpHex(a, b, t) {
  const c1 = new THREE.Color(a);
  const c2 = new THREE.Color(b);
  return c1.lerp(c2, Math.max(0, Math.min(1, t)));
}

export default {
  id: "loss_surface_ball",
  title: "Loss surface gradient descent",
  params: {
    expr: { type: "math_expr", vars: ["x", "y"], default: "0.35*x**2 + 1.15*y**2", unit: "", description: "2D scalar loss f(x, y) evaluated via safe parser" },
    x0: { type: "float", min: -3.0, max: 3.0, default: 2.5, unit: "", description: "Initial x coordinate" },
    y0: { type: "float", min: -3.0, max: 3.0, default: 1.8, unit: "", description: "Initial y coordinate" },
    eta: { type: "float", min: 0.02, max: 1.4, default: 0.35, unit: "", description: "Learning rate eta" },
    steps: { type: "int", min: 2, max: 12, default: 8, unit: "steps", description: "Number of gradient descent steps" },
    start_at: { type: "float", min: 0.2, max: 3.0, default: 0.9, unit: "s", description: "Seconds when descent begins" },
    step_dt: { type: "float", min: 0.3, max: 1.2, default: 0.65, unit: "s", description: "Seconds per gradient step" },
    seed: { type: "int", min: 1, max: 9999, default: 11, unit: "", description: "Deterministic world RNG seed" },
  },
  signals: ["step", "loss", "eta", "x", "y", "overshot"],
  events: ["start", "overshoot", "converged"],
  camera: ["pull_back_on_event:overshoot", "orbit_slow"],

  async setup(ctx, rawParams = {}) {
    const p = {
      expr: rawParams.expr ?? "0.35*x**2 + 1.15*y**2",
      x0: rawParams.x0 ?? 2.5,
      y0: rawParams.y0 ?? 1.8,
      eta: rawParams.eta ?? 0.35,
      steps: rawParams.steps ?? 8,
      start_at: rawParams.start_at ?? 0.9,
      step_dt: rawParams.step_dt ?? 0.65,
      seed: rawParams.seed ?? 11,
      duration: ctx.duration ?? 9.0,
      rig: ctx.cameraRig || "pull_back_on_event:overshoot",
    };
    const rnd = createRng(p.seed);
    const scene = new THREE.Scene();
    setupLowPolyWorld(scene, rnd);
    const cam = new THREE.PerspectiveCamera(40, ctx.width / ctx.height, 0.1, 100);

    // Real discrete gradient descent trajectory (unclamped up to 1e4 so true divergence grows every step)
    const traj = [];
    let cx = p.x0;
    let cy = p.y0;
    const initR = Math.hypot(p.x0, p.y0);
    let overshootStep = null;
    for (let k = 0; k <= p.steps; k++) {
      const fval = evalMathFunc(p.expr, { x: cx, y: cy });
      traj.push({ step: k, x: cx, y: cy, loss: fval });
      if (k > 0 && overshootStep === null) {
        if (fval > traj[k - 1].loss * 1.04 || Math.hypot(cx, cy) > Math.max(DOMAIN + 0.5, initR * 1.05)) {
          overshootStep = k;
        }
      }
      if (k < p.steps) {
        const [gx, gy] = evalMathGrad(p.expr, cx, cy);
        const nx = cx - p.eta * gx;
        const ny = cy - p.eta * gy;
        cx = Math.max(-1e4, Math.min(1e4, nx));
        cy = Math.max(-1e4, Math.min(1e4, ny));
      }
    }
    const overshootAt = overshootStep !== null ? p.start_at + (overshootStep - 0.5) * p.step_dt : 999.0;

    // Low-poly flat-shaded loss terrain mesh over [-DOMAIN, DOMAIN]^2
    const segs = 32;
    const planeGeo = new THREE.PlaneGeometry(DOMAIN * 2, DOMAIN * 2, segs, segs);
    planeGeo.rotateX(-Math.PI / 2);
    const pos = planeGeo.attributes.position;
    const heights = [];
    let minL = Infinity, maxL = -Infinity;
    for (let i = 0; i < pos.count; i++) {
      const vx = pos.getX(i);
      const vz = pos.getZ(i);
      const lv = evalMathFunc(p.expr, { x: vx, y: vz });
      heights.push(lv);
      if (lv < minL) minL = lv;
      if (lv > maxL) maxL = lv;
    }
    const spanL = Math.max(0.5, Math.min(maxL, minL + 12.0) - minL);
    const cols = new Float32Array(pos.count * 3);
    for (let i = 0; i < pos.count; i++) {
      const wy = toWorldZ(heights[i] - minL);
      pos.setY(i, wy);
      const u = Math.max(0, Math.min(1, (heights[i] - minL) / spanL));
      const c = u < 0.45
        ? lerpHex("#153B5B", "#3BC9DB", u / 0.45)
        : (u < 0.8 ? lerpHex("#3BC9DB", "#F2C94C", (u - 0.45) / 0.35) : lerpHex("#F2C94C", "#FF5A5F", (u - 0.8) / 0.2));
      cols[i * 3] = c.r;
      cols[i * 3 + 1] = c.g;
      cols[i * 3 + 2] = c.b;
    }
    planeGeo.setAttribute("color", new THREE.BufferAttribute(cols, 3));
    planeGeo.computeVertexNormals();

    const surface = new THREE.Mesh(
      planeGeo,
      new THREE.MeshStandardMaterial({
        vertexColors: true,
        flatShading: true,
        roughness: 0.68,
        metalness: 0.08,
        side: THREE.DoubleSide,
      }),
    );
    surface.castShadow = surface.receiveShadow = true;

    const wire = new THREE.Mesh(
      planeGeo,
      new THREE.MeshBasicMaterial({ color: "#0B1220", wireframe: true, transparent: true, opacity: 0.22 }),
    );
    wire.position.y = 0.008;

    const ball = new THREE.Mesh(
      new THREE.SphereGeometry(0.19, 20, 14),
      new THREE.MeshStandardMaterial({ color: "#F2C94C", emissive: "#553B00", roughness: 0.35, flatShading: true }),
    );
    ball.castShadow = true;

    // Pre-build trail segments + node markers (shown progressively with t)
    const trailSegs = [];
    const stepNodes = [];
    const nodeGeo = new THREE.OctahedronGeometry(0.08, 0);
    for (let k = 0; k < traj.length; k++) {
      const pt = traj[k];
      const wx = Math.max(-DOMAIN, Math.min(DOMAIN, pt.x));
      const wz = Math.max(-DOMAIN, Math.min(DOMAIN, pt.y));
      const wy = toWorldZ(pt.loss - minL) + 0.16;
      const m = new THREE.Mesh(nodeGeo, new THREE.MeshBasicMaterial({ color: k >= (overshootStep ?? 999) ? "#FF5A5F" : "#F2C94C" }));
      m.position.set(wx, wy, wz);
      m.visible = k === 0;
      scene.add(m);
      stepNodes.push(m);
      if (k > 0) {
        const p0 = traj[k - 1];
        const v0 = new THREE.Vector3(Math.max(-DOMAIN, Math.min(DOMAIN, p0.x)), toWorldZ(p0.loss - minL) + 0.16, Math.max(-DOMAIN, Math.min(DOMAIN, p0.y)));
        const v1 = new THREE.Vector3(wx, wy, wz);
        const segLen = v0.distanceTo(v1);
        const segMesh = new THREE.Mesh(
          new THREE.CylinderGeometry(0.042, 0.042, Math.max(0.01, segLen), 6),
          new THREE.MeshBasicMaterial({ color: k >= (overshootStep ?? 999) ? "#FF5A5F" : "#F2C94C", transparent: true, opacity: 0.9 }),
        );
        segMesh.position.copy(v0).lerp(v1, 0.5);
        segMesh.quaternion.setFromUnitVectors(new THREE.Vector3(0, 1, 0), v1.clone().sub(v0).normalize());
        segMesh.visible = false;
        scene.add(segMesh);
        trailSegs.push(segMesh);
      }
    }

    scene.add(surface, wire, ball);

    return {
      p,
      scene,
      cam,
      surface,
      ball,
      traj,
      minL,
      overshootStep,
      overshootAt,
      trailSegs,
      stepNodes,
    };
  },

  frame(t, ctx, state) {
    const { p, scene, cam, surface, ball, traj, minL, overshootStep, overshootAt, trailSegs, stepNodes } = state;
    const elapsed = Math.max(0, t - p.start_at);
    const rawIdx = elapsed / p.step_dt;
    const k0 = Math.min(p.steps, Math.floor(rawIdx));
    const k1 = Math.min(p.steps, k0 + 1);
    const alpha = smoothstep01(rawIdx - k0);

    const p0 = traj[k0];
    const p1 = traj[k1];
    const bx = gsap.utils.interpolate(Math.max(-DOMAIN, Math.min(DOMAIN, p0.x)), Math.max(-DOMAIN, Math.min(DOMAIN, p1.x)), alpha);
    const bz = gsap.utils.interpolate(Math.max(-DOMAIN, Math.min(DOMAIN, p0.y)), Math.max(-DOMAIN, Math.min(DOMAIN, p1.y)), alpha);
    const y0w = toWorldZ(p0.loss - minL) + 0.19;
    const y1w = toWorldZ(p1.loss - minL) + 0.19;
    const hop = k0 < k1 ? Math.sin(alpha * Math.PI) * 0.28 : 0;
    ball.position.set(bx, gsap.utils.interpolate(y0w, y1w, alpha) + hop, bz);

    const isOvershot = overshootStep !== null && k0 >= overshootStep;
    ball.material.color.set(isOvershot ? "#FF5A5F" : "#F2C94C");
    ball.material.emissive.set(isOvershot ? "#661216" : "#553B00");

    for (let i = 0; i < stepNodes.length; i++) {
      stepNodes[i].visible = i <= k0;
    }
    for (let i = 0; i < trailSegs.length; i++) {
      trailSegs[i].visible = i + 1 <= k0;
    }

    updateCameraRig(cam, t, {
      releaseAt: overshootAt,
      rig: p.rig,
      band: ctx.band,
      height: ctx.height,
      subjectHeight: 3.6,
      subjectCenterY: 1.35,
      bandFill: 0.66,
      lookX: 0.0,
      lookZ: 0.0,
      baseAngle: -0.58,
      camElev: 1.85,
      punchTimes: overshootStep !== null ? [overshootAt] : [p.start_at + p.steps * p.step_dt],
      calm: ctx.calm,
    });
    ctx.renderer.render(scene, cam);

    let screenBox = null;
    if (ctx.checkBand) {
      const box = new THREE.Box3().setFromObject(surface);
      box.expandByObject(ball);
      screenBox = projectBoxToScreen(cam, box, ctx.width, ctx.height);
    }

    return {
      step: k0,
      loss: p0.loss,
      eta: p.eta,
      x: p0.x,
      y: p0.y,
      overshot: isOvershot ? 1 : 0,
      _box: screenBox,
    };
  },
};
