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

  const leaf = new THREE.MeshStandardMaterial({ color: "#2F7D5B", flatShading: true, roughness: 0.9 });
  const leaf2 = new THREE.MeshStandardMaterial({ color: "#3E9A6A", flatShading: true, roughness: 0.9 });
  const bark = new THREE.MeshStandardMaterial({ color: "#5B3B2A", flatShading: true, roughness: 0.95 });
  for (let k = 0; k < 48; k++) {
    const a = rnd() * Math.PI * 2;
    const r = 10 + rnd() * 22;
    const s = 0.8 + rnd() * 1.3;
    const tree = new THREE.Group();
    const trunk = new THREE.Mesh(new THREE.CylinderGeometry(0.08 * s, 0.13 * s, 0.65 * s, 6), bark);
    trunk.position.y = 0.32 * s;
    const matCrown = rnd() > 0.5 ? leaf : leaf2;
    const c1 = new THREE.Mesh(new THREE.ConeGeometry(0.62 * s, 1.15 * s, 6), matCrown);
    c1.position.y = 1.05 * s;
    c1.rotation.y = rnd() * 3;
    const c2 = new THREE.Mesh(new THREE.ConeGeometry(0.42 * s, 0.9 * s, 6), matCrown);
    c2.position.y = 1.65 * s;
    c2.rotation.y = rnd() * 3;
    trunk.castShadow = c1.castShadow = c2.castShadow = true;
    tree.add(trunk, c1, c2);
    tree.position.set(Math.cos(a) * r, 0, Math.sin(a) * r - 6);
    if (tree.position.z > 2) continue;
    scene.add(tree);
  }

  const rockMat = new THREE.MeshStandardMaterial({ color: "#3D4F63", flatShading: true, roughness: 0.92 });
  for (let k = 0; k < 16; k++) {
    const rock = new THREE.Mesh(new THREE.IcosahedronGeometry(0.24 + rnd() * 0.45, 0), rockMat);
    rock.scale.set(1.1 + rnd() * 0.4, 0.65 + rnd() * 0.4, 1.0 + rnd() * 0.3);
    const a = rnd() * Math.PI * 2;
    const r = 4.6 + rnd() * 6.5;
    rock.position.set(Math.cos(a) * r, 0.12, Math.sin(a) * r);
    rock.rotation.set(rnd() * 3, rnd() * 3, 0);
    rock.castShadow = rock.receiveShadow = true;
    scene.add(rock);
  }

  return { hemi, sun, ground, grid };
}

export function createBevelBoxGeometry(w, h, d, bevel = 0.045) {
  const b = Math.min(bevel, w * 0.18, h * 0.18, d * 0.18);
  const hw = w / 2 - b;
  const hh = h / 2 - b;
  const shape = new THREE.Shape();
  shape.moveTo(-hw, -hh);
  shape.lineTo(hw, -hh);
  shape.lineTo(hw, hh);
  shape.lineTo(-hw, hh);
  shape.closePath();
  const geo = new THREE.ExtrudeGeometry(shape, {
    depth: Math.max(0.01, d - 2 * b),
    bevelEnabled: true,
    bevelThickness: b,
    bevelSize: b,
    bevelSegments: 2,
    curveSegments: 2,
  });
  geo.center();
  geo.computeVertexNormals();
  return geo;
}

export function makeTextSprite(text, opts = {}) {
  const canvas = document.createElement("canvas");
  const ctx = canvas.getContext("2d");
  const fontSize = opts.fontSize || 42;
  const padX = 24, padY = 14;
  ctx.font = `700 ${fontSize}px "Schibsted Grotesk", system-ui, sans-serif`;
  const m = ctx.measureText(text);
  const cw = Math.ceil(m.width + padX * 2);
  const ch = Math.ceil(fontSize * 1.25 + padY * 2);
  canvas.width = cw;
  canvas.height = ch;
  ctx.font = `700 ${fontSize}px "Schibsted Grotesk", system-ui, sans-serif`;
  ctx.fillStyle = opts.bg || "rgba(11, 18, 32, 0.86)";
  ctx.strokeStyle = opts.border || "rgba(59, 201, 219, 0.55)";
  ctx.lineWidth = 3;
  const r = 14;
  ctx.beginPath();
  ctx.roundRect(2, 2, cw - 4, ch - 4, r);
  ctx.fill();
  ctx.stroke();
  ctx.fillStyle = opts.color || "#F4F7FA";
  ctx.textBaseline = "middle";
  ctx.textAlign = "center";
  ctx.fillText(text, cw / 2, ch / 2 + 1);
  const tex = new THREE.CanvasTexture(canvas);
  tex.colorSpace = THREE.SRGBColorSpace;
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthTest: false });
  const sp = new THREE.Sprite(mat);
  const scaleH = opts.worldHeight || 0.36;
  sp.scale.set((cw / ch) * scaleH, scaleH, 1);
  return sp;
}
