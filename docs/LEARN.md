# Cutroom Learn

Cutroom Learn generates 30–60 second vertical educational shorts (1080×1920) combining low-poly **three.js + Rapier** physics experiments, **KaTeX** equation cards driven live by simulation signals, **Manim** 2D maths visuals, and **Kokoro** word-synced captions.

---

## Layout Bands (9:16 Portrait)

Every Learn scene separates cards, 3D simulations, captions, and chapter HUD into disjoint vertical bands so captions never overlap cards or 3D subjects:

| Band | `safe_zone="full"` (`l=72, r=72`) | `safe_zone="social"` (`l=96, r=168`) | Contents |
|---|---|---|---|
| Top card | `y: 180–800` | `y: 220–740` | `eqcard`, `ui` card, `stat` |
| 3D subject | `y: 820–1520` | `y: 760–1260` | Projected camera target box |
| Caption | `y: 1530–1760` | `y: 1275–1445` | Subtitles only |
| Chapter HUD | `y: 1780–1860` | `y: 1460–1525` | `[01 / N] // label` and rail |

Camera rigs read `ctx.band` and frame the subject's world-space height analytically inside `[subjectTop, subjectBottom]`. `composer.check_learn_bands(built)` verifies both DOM card/caption bounding rects and projected 3D `THREE.Box3` corners in headless Chromium.

---

## Scene Types

### `sim3d`
Runs a parameterised template from `promo_studio/learn/templates/<id>.js`.
- `template`: template id (validated against `<id>.json` manifest)
- `params`: validated against manifest types and min/max bounds
- `camera`: one of the template's declared rigs (e.g. `pull_back_on_event:release`, `orbit_slow`)
- `sync`: optional `{event_name: spoken_word}` alignment map

### `eqcard`
KaTeX formula card bound to simulation signals (via safe AST/recursive-descent evaluator in `promo_studio/learn/registry.py` and `promo_studio/learn/runtime/expr.js` — no `eval()`):
- `title`: micro-header (`// will this tower fall?`)
- `latex`: display KaTeX expression (validated at plan/check time using local Node `katex`)
- `sliders`: up to 3 sliders (`label_latex`, `signal`, `min`, `max`, `fmt`)
- `readouts`: up to 3 numeric readouts (`label_latex`, `signal`, `fmt`, `warn_when`)
- `status`: ordered list of `{when, text, tone}` rules (`ok`, `bad`, `warn`)

### `split`
Graduate-ML split layout combining one top `card` (`eqcard`, `ui`, or `stat`) in the upper band and one `sim3d` in the lower subject band, driving slider/readout/status updates strictly from the values returned each frame by `tpl.frame(t, ctx, state)`.

---

## Experiment Template Contract (`promo_studio/learn/templates/<id>.js` + `.json`)

Every 3D template exports:
```js
export default {
  id: "tower_com",
  title: "Centre of mass tower",
  params: { n_blocks: { type: "int", min: 3, max: 8, default: 6 }, ... },
  signals: ["d", "com_x", "base_edge", "fallen"],
  events: ["slide_start", "release", "settled"],
  camera: ["pull_back_on_event:release", "orbit_slow"],
  async setup(ctx, params) { /* deterministic RNG + precomputed physics */ },
  frame(t, ctx, state) { /* pure function of t; render & return signal dict */ },
};
```

A matching `promo_studio/learn/templates/<id>.json` manifest mirrors `params`, `signals`, `events`, `camera`, `description`, and `example_storyboard` so the Python validator and LLM director never need to execute JS during schema checks.

### Adding a New Template
1. Write `promo_studio/learn/templates/<id>.js` importing shared helpers from `../runtime/index.js` (seeded RNG, 120 Hz Rapier precompute, low-poly world kit, band-aware camera rig). Frame output and physics must be deterministic functions of `t`.
2. Add `promo_studio/learn/templates/<id>.json` matching the manifest schema.
3. Add a demo storyboard in `examples/learn/<id>_demo.json` and unit tests verifying params, signals, and determinism.

## 2D Math Templates (`math2d`, Manim)

`math2d` renders 3Blue1Brown-style 2D visual proofs directly to portrait `1080×1920` (or landscape) MP4 clips layered behind synced captions and HUD.

- **Environment fallback**: `promo_studio/learn/manim/environment.py` checks `latex` / `pdflatex` on `PATH`; if absent, logs MiKTeX / TeX Live install steps and falls back to local KaTeX rendering via Node + Chrome.
- **Templates** (`promo_studio/learn/manim/*.json` + `.py`):
  1. `linear_transform`: `NumberPlane`, $\hat{i}$ (yellow), $\hat{j}$ (teal), `ApplyMatrix`, optional unit-square determinant.
  2. `eigenvectors`: real-eigenvalue invariance via `numpy.linalg.eig`; refuses complex eigenvalues.
  3. `circle_to_ellipse`: unit circle to ellipse with singular axes computed via `numpy.linalg.svd`.
  4. `pca_projection`: 2D scatter projected orthogonally onto `PC1` with computed explained variance ratio.
  5. `gradient_descent_2d`: iso-contours and steepest-descent path evaluated via the AST-safe math parser (`eval_math_func`).
  6. `equation_morph`: 2–4 derivation steps checked via `sympy` (`check_equation_steps_sympy`) where parseable.
- **Cache & sync**: Beats in `sync` align to Kokoro word timestamps; clips cache by SHA-256 of template, validated params, resolution, fps, quality (`-ql/-qm/-qh`), safe zone, and beat timings.
- **Safety**: `manim` with `template="custom"` is disallowed by `director.check()` unless explicitly requested (`allow_custom=True`).
