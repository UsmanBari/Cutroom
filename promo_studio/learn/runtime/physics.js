import RAPIER from "@dimforge/rapier3d-compat";

// Precompute Rapier physics at 120 Hz once at init, returning per-frame [x, y, z, qx, qy, qz, qw] tuples.
export async function precomputeRapier({
  gravity = { x: 0, y: -9.81, z: 0 },
  hz = 120,
  fps = 30,
  simDuration = 6.0,
  buildWorld,
}) {
  await RAPIER.init();
  const world = new RAPIER.World(gravity);
  world.timestep = 1 / hz;
  const bodies = buildWorld(world, RAPIER);
  const frames = Math.ceil(simDuration * fps) + 2;
  const sub = Math.max(1, Math.round(hz / fps));
  const track = [];
  for (let f = 0; f < frames; f++) {
    track.push(
      bodies.map((b) => {
        const p = b.translation();
        const q = b.rotation();
        return [p.x, p.y, p.z, q.x, q.y, q.z, q.w];
      }),
    );
    for (let s = 0; s < sub; s++) world.step();
  }
  return track;
}
