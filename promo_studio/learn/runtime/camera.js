import { gsap } from "gsap";

export function smoothstep01(u) {
  const k = gsap.utils.clamp(0, 1, u);
  return k * k * (3 - 2 * k);
}

// Default camera rigs keeping vertical 9:16 subjects positioned cleanly in the lower subject band.
export function updateCameraRig(cam, t, opts = {}) {
  const releaseAt = opts.releaseAt ?? 4.0;
  const rig = opts.rig || "pull_back_on_event:release";
  const calm = !!opts.calm;
  const pull = rig.startsWith("pull_back") ? smoothstep01((t - releaseAt) / 1.5) : 0;
  const orbitRate = calm ? 0.025 : 0.045;
  const ang = (opts.baseAngle ?? -0.42) + t * orbitRate;
  const rad = (opts.radius ?? 16.5) + pull * 0.8;
  const lx = (opts.lookX ?? 0.8) + pull * 1.6;
  const ly = (opts.lookY ?? 3.4) + pull * 0.2;
  cam.position.set(lx + Math.sin(ang) * rad, (opts.camY ?? 4.2) + pull * 0.6, Math.cos(ang) * rad);
  cam.lookAt(lx, ly, opts.lookZ ?? 0);
  cam.updateProjectionMatrix();
}
