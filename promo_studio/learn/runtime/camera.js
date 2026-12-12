import * as THREE from "three";
import { gsap } from "gsap";

export function smoothstep01(u) {
  const k = gsap.utils.clamp(0, 1, u);
  return k * k * (3 - 2 * k);
}

// Projects a world-space THREE.Box3 to screen pixel bounds [minX, maxX, minY, maxY].
export function projectBoxToScreen(cam, box, W, H) {
  const pts = [
    new THREE.Vector3(box.min.x, box.min.y, box.min.z),
    new THREE.Vector3(box.min.x, box.min.y, box.max.z),
    new THREE.Vector3(box.min.x, box.max.y, box.min.z),
    new THREE.Vector3(box.min.x, box.max.y, box.max.z),
    new THREE.Vector3(box.max.x, box.min.y, box.min.z),
    new THREE.Vector3(box.max.x, box.min.y, box.max.z),
    new THREE.Vector3(box.max.x, box.max.y, box.min.z),
    new THREE.Vector3(box.max.x, box.max.y, box.max.z),
  ];
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const p of pts) {
    p.project(cam);
    const sx = (p.x * 0.5 + 0.5) * W;
    const sy = (-p.y * 0.5 + 0.5) * H;
    if (sx < minX) minX = sx;
    if (sx > maxX) maxX = sx;
    if (sy < minY) minY = sy;
    if (sy > maxY) maxY = sy;
  }
  return { minX, maxX, minY, maxY };
}

// Analytical FOV framing keeping the 3D subject cleanly inside ctx.band ([subjectTop, subjectBottom]).
export function updateCameraRig(cam, t, opts = {}) {
  const releaseAt = opts.releaseAt ?? 4.0;
  const rig = opts.rig || "pull_back_on_event:release";
  const calm = !!opts.calm;
  const isEdge = rig === "edge_closeup" || rig === "side_angle";
  const pull = rig.startsWith("pull_back") ? smoothstep01((t - releaseAt) / 1.5) : 0;
  const orbitRate = calm ? 0.025 : (isEdge ? 0.032 : 0.045);
  const ang = (opts.baseAngle ?? (isEdge ? 0.36 : -0.42)) + t * orbitRate;

  let rad = (opts.radius ?? 16.5) + pull * 0.8;
  let lookY = (opts.lookY ?? 3.4) + pull * 0.2;
  let camY = (opts.camY ?? 4.2) + pull * 0.6;

  if (opts.band && opts.height) {
    const H = opts.height;
    const bandH = Math.max(200, opts.band.subjectBottom - opts.band.subjectTop);
    const bandMid = (opts.band.subjectTop + opts.band.subjectBottom) / 2;
    const subjH = opts.subjectHeight ?? 3.72;
    const subjMidY = opts.subjectCenterY ?? 1.86;
    const fill = opts.bandFill ?? 0.68;
    const worldH = subjH / ((bandH * fill) / H);
    const tanHalf = Math.tan(((cam.fov || 40) * Math.PI) / 360);
    const edgeScale = isEdge ? 0.86 : 1.0;
    rad = (worldH / (2 * tanHalf)) * (opts.radiusScale ?? edgeScale) + pull * (opts.pullRadius ?? 0.8);
    if (Array.isArray(opts.punchTimes) && opts.punchTimes.length && !calm) {
      let punchMul = 1.0;
      for (const item of opts.punchTimes) {
        const pt = typeof item === "number" ? item : item.t;
        const amt = typeof item === "number" ? 0.10 : (item.amount ?? 0.10);
        const dt = t - pt;
        if (dt >= 0 && dt <= 0.72) {
          const u = dt < 0.25 ? smoothstep01(dt / 0.25) : 1 - smoothstep01((dt - 0.25) / 0.47);
          punchMul = Math.min(punchMul, 1 - amt * u);
        }
      }
      rad *= punchMul;
    }
    const normOffset = bandMid / H - 0.5;
    lookY = subjMidY + normOffset * worldH + pull * 0.15;
    camY = Math.max(opts.minCamY ?? 4.2, lookY + (opts.camElev ?? 0.8) + pull * 0.4);
  }

  const lx = (opts.lookX ?? (isEdge ? 0.50 : 0.65)) + pull * (opts.pullLookX ?? 1.4);
  cam.position.set(lx + Math.sin(ang) * rad, camY, Math.cos(ang) * rad);
  cam.lookAt(lx, lookY, opts.lookZ ?? 0);
  cam.updateProjectionMatrix();
}
