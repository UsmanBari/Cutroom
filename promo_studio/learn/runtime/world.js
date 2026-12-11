import * as THREE from "three";

// Low-poly stylised stage: flat-shaded jittered terrain, cone trees, rocks, grid, lights and fog.
export function setupLowPolyWorld(scene, rnd, opts = {}) {
  const bg = opts.bg || "#0B1220";
  const gridColor = opts.gridColor || "#3BC9DB";
  scene.background = new THREE.Color(bg);
  scene.fog = new THREE.Fog(bg, opts.fogNear ?? 14, opts.fogFar ?? 42);

  const hemi = new THREE.HemisphereLight("#9EC9FF", "#0E1A24", 0.9);
  const sun = new THREE.DirectionalLight("#FFE7C2", 2.2);
  sun.position.set(-6, 12, 8);
  sun.castShadow = true;
  sun.shadow.mapSize.set(1024, 1024);
  Object.assign(sun.shadow.camera, { left: -8, right: 8, top: 8, bottom: -8, near: 1, far: 40 });
  scene.add(hemi, sun);

  const g = new THREE.PlaneGeometry(70, 70, 46, 46);
  const pos = g.attributes.position;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i), y = pos.getY(i), r = Math.hypot(x, y);
    // Keep center stage & foreground camera corridor (-y -> +z world) flat so distant cameras never clip hills.
    const hill = (r < 6 || y < -1.5) ? 0 : (rnd() * 0.5 + Math.max(0, r - 9) * 0.12) * (0.6 + rnd());
    pos.setZ(i, hill);
  }
  g.computeVertexNormals();
  const ground = new THREE.Mesh(
    g,
    new THREE.MeshStandardMaterial({ color: "#1B3A3F", flatShading: true, roughness: 1 }),
  );
  ground.rotation.x = -Math.PI / 2;
  ground.receiveShadow = true;
  scene.add(ground);

  const grid = new THREE.GridHelper(12, 24, gridColor, gridColor);
  grid.material.transparent = true;
  grid.material.opacity = 0.22;
  grid.position.y = 0.005;
  scene.add(grid);

  const leaf = new THREE.MeshStandardMaterial({ color: "#2F7D5B", flatShading: true });
  const leaf2 = new THREE.MeshStandardMaterial({ color: "#3E9A6A", flatShading: true });
  const bark = new THREE.MeshStandardMaterial({ color: "#5B3B2A", flatShading: true });
  for (let k = 0; k < 46; k++) {
    const a = rnd() * Math.PI * 2;
    const r = 10 + rnd() * 22;
    const s = 0.8 + rnd() * 1.3;
    const tree = new THREE.Group();
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.08 * s, 0.12 * s, 0.6 * s, 5), bark);
    trunk.position.y = 0.3 * s;
    const crown = new THREE.Mesh(new THREE.ConeGeometry(0.6 * s, 1.6 * s, 6), rnd() > 0.5 ? leaf : leaf2);
    crown.position.y = 1.35 * s;
    crown.rotation.y = rnd() * 3;
    trunk.castShadow = crown.castShadow = true;
    tree.add(trunk, crown);
    tree.position.set(Math.cos(a) * r, 0, Math.sin(a) * r - 6);
    if (tree.position.z > 2) continue;
    scene.add(tree);
  }

  const rockMat = new THREE.MeshStandardMaterial({ color: "#41505E", flatShading: true });
  for (let k = 0; k < 14; k++) {
    const rock = new THREE.Mesh(new THREE.DodecahedronGeometry(0.25 + rnd() * 0.5, 0), rockMat);
    const a = rnd() * Math.PI * 2;
    const r = 4.5 + rnd() * 6;
    rock.position.set(Math.cos(a) * r, 0.1, Math.sin(a) * r);
    rock.rotation.set(rnd() * 3, rnd() * 3, 0);
    rock.castShadow = true;
    scene.add(rock);
  }

  return { hemi, sun, ground, grid };
}
