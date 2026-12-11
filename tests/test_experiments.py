"""Tests for Prompt 05: param validation, signal math parity, and deterministic headless frames across all 5 3D templates."""
from __future__ import annotations

import hashlib
import json
import math
import subprocess
from pathlib import Path

import numpy as np
import pytest

from promo_studio import composer
from promo_studio.learn import registry as learn_registry
from promo_studio.schema import Brand, Storyboard

ROOT = Path(__file__).resolve().parent.parent


def test_five_experiment_manifests_and_params():
    templates = learn_registry.list_templates()
    expected = {"tower_com", "loss_surface_ball", "bridge_load", "classifier_boundary", "embedding_space"}
    assert expected.issubset(templates.keys())

    for tid in expected:
        m = templates[tid]
        assert len(m.get("examples", [])) >= 2, f"{tid} manifest must provide >= 2 example snippets"
        defaults = learn_registry.validate_params(tid, {})
        assert isinstance(defaults, dict)

    with pytest.raises(ValueError, match="Disallowed"):
        learn_registry.validate_params("loss_surface_ball", {"expr": "__import__('os').system('x')"})

    with pytest.raises(ValueError, match="below minimum"):
        learn_registry.validate_params("bridge_load", {"load_mass": 0.05})


def _python_tower_signals(params: dict, t: float) -> dict:
    p = learn_registry.validate_params("tower_com", params)
    u = max(0.0, min(1.0, (t - p["slide_start"]) / max(0.1, p["slide_end"] - p["slide_start"])))
    ease = 2 * u * u if u < 0.5 else 1 - ((-2 * u + 2) ** 2) / 2
    d = p["d_max"] * ease
    com_x = d * (p["n_blocks"] - 1) / 2.0
    return {"d": d, "com_x": com_x}


def _python_loss_signals(params: dict, t: float) -> dict:
    p = learn_registry.validate_params("loss_surface_ball", params)
    cx, cy = p["x0"], p["y0"]
    traj = []
    overshoot_step = None
    for k in range(p["steps"] + 1):
        loss = learn_registry.eval_math_func(p["expr"], x=cx, y=cy)
        traj.append({"step": k, "x": cx, "y": cy, "loss": loss})
        if k > 0 and overshoot_step is None and (loss > traj[k - 1]["loss"] * 1.04 or math.hypot(cx, cy) > 3.55):
            overshoot_step = k
        if k < p["steps"]:
            gx, gy = learn_registry.eval_math_grad(p["expr"], cx, cy)
            cx = max(-4.8, min(4.8, cx - p["eta"] * gx))
            cy = max(-4.8, min(4.8, cy - p["eta"] * gy))
    step = min(p["steps"], int(max(0.0, t - p["start_at"]) // p["step_dt"]))
    pt = traj[step]
    return {
        "step": step,
        "loss": pt["loss"],
        "x": pt["x"],
        "y": pt["y"],
        "overshot": 1 if (overshoot_step is not None and step >= overshoot_step) else 0,
    }


def _python_bridge_signals(params: dict, t: float) -> dict:
    p = learn_registry.validate_params("bridge_load", params)
    span, half, n_bays = 6.0, 3.0, 6
    bay_w = span / n_bays
    span_t = max(0.2, p["move_end"] - p["move_start"])

    def m_stress(lx: float, mx: float) -> float:
        u_l = max(0.0, min(1.0, (lx + half) / span))
        u_m = max(0.0, min(1.0, (mx + half) / span))
        mn = 4 * (1 - u_l) * u_m if u_m <= u_l else 4 * u_l * (1 - u_m)
        return max(0.0, min(1.6, (p["load_mass"] / max(0.1, p["break_load"])) * mn))

    break_at = 999.0
    for s in range(241):
        tt = p["move_start"] + (s / 240.0) * span_t
        lx = -half + 0.35 + (s / 240.0) * (span - 0.7)
        if m_stress(lx, lx) >= 1.0:
            break_at = tt
            break
    broken = break_at < 900 and t >= break_at
    eff_t = break_at if broken else t
    u = max(0.0, min(1.0, (eff_t - p["move_start"]) / span_t))
    load_x = -half + 0.35 + u * (span - 0.7)
    member_specs = []
    for i in range(n_bays):
        cx = -half + (i + 0.5) * bay_w
        member_specs.append((cx, 1.0))
        for _ in (-0.46, 0.46):
            member_specs.append((cx - bay_w * 0.2, 0.92))
            member_specs.append((cx + bay_w * 0.2, 0.92))
            member_specs.append((cx + bay_w * 0.5, 1.05))
    max_st = max(m_stress(load_x, mx) * boost for mx, boost in member_specs)
    return {"load": p["load_mass"], "max_stress": max_st, "broken": 1 if broken else 0}


def _js_rng(seed: int):
    state = max(1, int(abs(seed)) % 2147483647) or 7

    def rnd():
        nonlocal state
        state = (state * 16807) % 2147483647
        return (state - 1) / 2147483646.0

    return rnd


def _python_classifier_signals(params: dict, t: float) -> dict:
    p = learn_registry.validate_params("classifier_boundary", params)
    rnd = _js_rng(p["seed"])
    half = p["n_points"] // 2
    true_theta = 0.65
    nx, nz = math.cos(true_theta), math.sin(true_theta)
    tx, tz = -nz, nx
    pts = []
    for i in range(p["n_points"]):
        cls = 1 if i < half else 0
        perp = (1 if cls == 1 else -1) * (0.48 + rnd() * 1.45)
        along = (rnd() - 0.5) * 3.8
        pts.append((nx * perp + tx * along, nz * perp + tz * along, cls))
    k = max(0.0, min(1.0, (t - p["sweep_start"]) / max(0.1, p["sweep_end"] - p["sweep_start"])))
    u = k * k * (3 - 2 * k)
    theta = p["angle_start"] + (p["angle_end"] - p["angle_start"]) * u
    w1, w2 = math.cos(theta), math.sin(theta)
    correct = sum(1 for x1, x2, y in pts if (1 if (w1 * x1 + w2 * x2 + p["bias"]) >= 0 else 0) == y)
    return {"w1": w1, "w2": w2, "accuracy": (correct / len(pts)) * 100.0}


def _probe_dual_timestamps(exe: str, proj_dir: Path, timestamps: list[float], scene_id: str = "s0", grab_png: bool = True) -> tuple[list[dict], list[dict]]:
    """Evaluate two fresh page loads in one Chromium instance for speed and determinism checks."""
    script = r"""
const fs = require('fs'), path = require('path'), http = require('http'), crypto = require('crypto');
const pc = require(path.resolve(process.cwd(), 'node_modules/puppeteer-core'));
const [exe, root, tsJson, sceneId, grabPng] = process.argv.slice(1);
const times = JSON.parse(tsJson);
(async () => {
  const mime = { '.html':'text/html', '.js':'text/javascript', '.css':'text/css', '.woff2':'font/woff2' };
  const srv = http.createServer((req, res) => {
    const cleanUrl = (req.url || '/').split('?')[0];
    const f = path.join(root, cleanUrl === '/' ? 'index.html' : cleanUrl);
    if (!fs.existsSync(f) || !fs.statSync(f).isFile()) { res.statusCode = 404; res.end(); return; }
    res.setHeader('Content-Type', mime[path.extname(f)] || 'application/octet-stream');
    res.end(fs.readFileSync(f));
  });
  await new Promise(r => srv.listen(0, '127.0.0.1', r));
  const b = await pc.launch({ executablePath: exe, headless: true, args: ['--no-sandbox', '--enable-webgl'] });
  const runs = [];
  for (let pass = 0; pass < 2; pass++) {
    const p = await b.newPage();
    await p.setViewport({ width: 1080, height: 1920, deviceScaleFactor: 1 });
    await p.goto('http://127.0.0.1:' + srv.address().port + '/?checkBand=1', { waitUntil: 'networkidle0' });
    await p.waitForFunction(() => window.__ready === true, { timeout: 25000 });
    const out = [];
    for (const t of times) {
      await p.evaluate((ts) => { window.__tl.seek(ts, false); }, t);
      const sig = await p.evaluate((sid) => window.__learnSignals[sid] || null, sceneId);
      let sha = '';
      if (grabPng === '1') {
        const buf = await p.screenshot({ type: 'png' });
        sha = crypto.createHash('sha256').update(buf).digest('hex');
      }
      out.push({ t, sig, sha });
    }
    runs.push(out);
    await p.close();
  }
  await b.close(); srv.close();
  console.log(JSON.stringify(runs));
})();
"""
    proc = subprocess.run(
        ["node", "-e", script, exe, str(proj_dir.resolve()), json.dumps(timestamps), scene_id, "1" if grab_png else "0"],
        capture_output=True, text=True, cwd=ROOT, timeout=90,
    )
    assert proc.returncode == 0, proc.stderr or proc.stdout
    res = json.loads(proc.stdout.strip().splitlines()[-1])
    return res[0], res[1]


@pytest.mark.parametrize("demo_name", [
    "tower_com_demo.json",
    "loss_surface_ball_demo.json",
    "bridge_load_demo.json",
    "classifier_boundary_demo.json",
    "embedding_space_demo.json",
])
def test_all_five_demos_bands_determinism_and_signals(tmp_path, demo_name):
    chrome = composer.find_headless_chrome()
    if not chrome:
        pytest.skip("Headless Chrome not installed")

    brand = Brand.load(ROOT / "brands/kaelybr")
    sb = Storyboard.load(ROOT / "examples/learn" / demo_name)
    built = composer.build(sb, brand, tmp_path / "run1", no_voice=True, safe_zone="full", log=lambda *a: None)

    audit = composer.check_learn_bands(built, samples=4)
    assert audit["ok"], f"{demo_name} band violation: {audit['violations']}"

    ts = [0.8, 3.0, 5.2]
    run1, run2 = _probe_dual_timestamps(chrome, built.project, ts, "s0", grab_png=True)
    assert [r["sha"] for r in run1] == [r["sha"] for r in run2], f"Non-deterministic frames for {demo_name}"

    sc0 = sb.scenes[0]
    tid = sc0.sim.template
    params = sc0.sim.params
    for r in run1:
        sig = r["sig"]
        assert sig is not None
        if tid == "tower_com":
            exp = _python_tower_signals(params, r["t"])
            assert abs(sig["com_x"] - exp["com_x"]) < 1e-4
        elif tid == "loss_surface_ball":
            exp = _python_loss_signals(params, r["t"])
            assert sig["step"] == exp["step"]
            assert abs(sig["loss"] - exp["loss"]) < 1e-4
            assert abs(sig["x"] - exp["x"]) < 1e-4
            if r["t"] > 4.5:
                assert sig["overshot"] == 1
        elif tid == "bridge_load":
            exp = _python_bridge_signals(params, r["t"])
            assert abs(sig["max_stress"] - exp["max_stress"]) < 1e-3
            assert sig["broken"] == exp["broken"]
        elif tid == "classifier_boundary":
            exp = _python_classifier_signals(params, r["t"])
            assert abs(sig["w1"] - exp["w1"]) < 1e-4
            assert abs(sig["accuracy"] - exp["accuracy"]) < 1e-3
        elif tid == "embedding_space" and r["t"] > 5.0:
            glove = json.loads((ROOT / "assets/learn/cc0/glove/glove_6b_subset.json").read_text(encoding="utf-8"))
            vecs = glove["vectors"]
            q = np.array(vecs["king"]) - np.array(vecs["man"]) + np.array(vecs["woman"])
            qn = q / np.linalg.norm(q)
            best_w, best_sim = max(
                ((w, float(np.dot(qn, np.array(v) / np.linalg.norm(v)))) for w, v in vecs.items() if w not in {"king", "man", "woman"}),
                key=lambda kv: kv[1],
            )
            assert sig["nearest"] == best_w == "queen"
            assert abs(sig["cosine_sim"] - best_sim) < 1e-3


def test_embedding_space_honest_not_queen_when_vectors_differ(tmp_path):
    chrome = composer.find_headless_chrome()
    if not chrome:
        pytest.skip("Headless Chrome not installed")

    brand = Brand.load(ROOT / "brands/kaelybr")
    # Rig custom orthogonal vectors where king - man + woman lands on 'not_queen', NOT 'queen'.
    custom = {
        "king": [1.0, 0.0, 0.0, 0.0],
        "man": [0.0, 1.0, 0.0, 0.0],
        "woman": [0.0, 0.0, 1.0, 0.0],
        "queen": [0.0, 0.0, 0.0, 1.0],      # cosine ~ 0.0 with [1, -1, 1, 0]
        "not_queen": [1.0, -1.0, 1.0, 0.0], # cosine = 1.0!
    }
    sb = Storyboard(
        title="Honest vectors test",
        scenes=[
            {
                "type": "split",
                "narration": "Check the real nearest neighbour.",
                "card": {
                    "type": "eqcard",
                    "title": "// honest vector search",
                    "latex": "\\text{king} - \\text{man} + \\text{woman}",
                    "readouts": [
                        {"label_latex": "\\text{nearest}", "signal": "nearest", "fmt": "s"},
                        {"label_latex": "\\cos\\theta", "signal": "cosine_sim", "fmt": ".2f"},
                    ],
                    "status": [{"when": "step_stage >= 0", "text": "computed live", "tone": "ok"}],
                },
                "sim": {
                    "type": "sim3d",
                    "template": "embedding_space",
                    "params": {"word_a": "king", "word_b": "man", "word_c": "woman", "vectors_override": custom},
                },
            },
            {"type": "kinetic", "text": "Honest maths.", "narration": "No hardcoded queen."},
            {"type": "statement", "text": "Real vectors decide.", "narration": "Always trust the geometry."},
        ],
    )
    built = composer.build(sb, brand, tmp_path / "honest", no_voice=True, log=lambda *a: None)
    probe, _ = _probe_dual_timestamps(chrome, built.project, [5.5], "s0", grab_png=False)
    assert probe[0]["sig"]["nearest"] == "not_queen"
    assert abs(probe[0]["sig"]["cosine_sim"] - 1.0) < 1e-4
