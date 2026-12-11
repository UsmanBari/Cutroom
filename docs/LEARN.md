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

## 3D Experiment Library

Each template under `promo_studio/learn/templates/<id>.{js,json}` pairs a deterministic three.js + Rapier render with live signals bound to `eqcard`:

1. **`tower_com`** — Bevelled low-poly blocks, base contact highlight pad, live vertical centre-of-mass projection until collapse (`x-bar > base_edge`), and full Rapier rigid-body topple. Demo: `examples/learn/tower_com_demo.json`.
   ![tower_com contact sheet](learn_shots/tower_com.png)
2. **`loss_surface_ball`** — Low-poly vertex-colored terrain built from a 2D function via the safe AST math parser (`evalMathFunc`). Executes discrete `x <- x - eta * grad(f)` updates, firing `overshoot` when curvature causes real divergence (`loss` increases). Demo: `examples/learn/loss_surface_ball_demo.json`.
   ![loss_surface_ball contact sheet](learn_shots/loss_surface_ball.png)
3. **`bridge_load`** *(simplified physics)* — 6-bay low-poly truss with a moving deck load and per-member teal-to-red stress heatmap. Member stress uses a **simplified simply-supported Euler-Bernoulli influence bending moment model** (`sigma_i = (P / break_load) * 4 * u * (1 - u)`), handing off to Rapier rigid-body debris collapse once midspan utilization reaches `1.0`. All eqcards mark `"simplified model"`. Demo: `examples/learn/bridge_load_demo.json`.
   ![bridge_load contact sheet](learn_shots/bridge_load.png)
4. **`classifier_boundary`** — Seeded two-class 3D feature pillars swept by a rotating normal `(w1, w2)` with an optional translucent logistic sigmoid probability surface (`sigmoid_surface: true`), highlighting misclassified points and reporting live `accuracy`. Demo: `examples/learn/classifier_boundary_demo.json`.
   ![classifier_boundary contact sheet](learn_shots/classifier_boundary.png)
5. **`embedding_space`** — 69-word subset of Stanford **GloVe 6B** 300d vectors bundled under `assets/learn/cc0/glove/glove_6b_subset.json` (PDDL Public Domain; see `assets/learn/cc0/glove/LICENSE.txt`) laid out in 3D via SVD PCA. Evaluates real 300D cosine similarity for `a - b + c` (returning the true nearest neighbour without faking, e.g. `king - man + woman -> queen` at `cos = 0.690`). Demo: `examples/learn/embedding_space_demo.json`.
   ![embedding_space contact sheet](learn_shots/embedding_space.png)

## Automated Lesson Planner (`make-lesson`)

Generate a verified Lesson short from any topic (and optional notes):

```bash
python -m promo_studio make-lesson --topic "Why can a big learning rate break training?" --level intermediate --duration 38 --out examples/learn/samples/big_lr
```

- **Planner (`promo_studio/lesson_director.py` + `prompts/lesson_director.md`)**: structures every short as **hook question → intuition → experiment → reveal → one-line takeaway**, grounded in `sim3d`/`math2d` manifests and few-shot demos.
- **Accuracy & truth pipeline**:
  1. Compiles every formula in strict KaTeX and checks identities with SymPy where parseable.
  2. Executes `promo_studio/learn/precompute_audit.mjs` in Node at plan time to confirm template events/outcomes (`overshoot`, `release`/`fallen`, `broken`, `nearest`) actually match storyboard claims.
  3. Traces every digit/number in narration and on-screen text to source notes, chosen params, Node-precomputed signals, or numpy/sympy outputs (`check_log.json`).
  4. Runs an LLM teaching critic rubric (`prompts/lesson_critic.md`) checking misconception risk, undefined terms, unanswered hooks, and unclear takeaways, iterating up to 3 rounds.
- **Generated samples (`examples/learn/samples/`)**: `tower_fall/`, `big_lr/`, `eigenvector/` (each containing `storyboard.json`, `portrait.mp4`, `portrait_frames.png`, `check_log.json`).

## Web App Lesson Mode & `/templates` Gallery

- **Mode switch (`Ad | Lesson`)**: On `/`, switching to `Lesson` swaps the form to `Topic`, optional `Notes`, `Level` (`Beginner` / `Intermediate`), and a **Visual look** palette picker (**Graduate-ML Dark** default, **Prism Daylight** selectable, plus **Aurora Pop**, **Solar Studio**, **Clean Blue**, **Midnight Tech**), calling `POST /api/plan-lesson` with `"Plan lesson"`. Ad mode stays unchanged.
- **Studio voices & multi-mood audio**: Ships custom blended Kokoro style embeddings (`blend_spark`, `blend_hype`, `blend_story`, `blend_velvet`) processed through a broadcast vocal presence chain (85 Hz rumble filter, 2.5–6 kHz presence lift, soft-knee warmth) with an instant **Listen** preview button (`POST /api/tts-preview`), paired with beat-1 procedural studio soundtracks (`curious`, `upbeat`, `cinematic`) and transition accents.
- **Sunlit 3D world & light-paper Manim**: Light palettes (`prism`, `aurora`, `jugnu`) render Three.js + Rapier 3D scenes in a sunlit low-poly daylight stage and Manim 2D math scenes on warm editorial paper (`PALETTE_LIGHT`) with frosted white equation and caption pills; dark palettes (`sunset`, `kaelybr`) render in luminous cosmic indigo (`PALETTE_DARK`).
- **Storyboard strip & param editor**: Scene cards display template IDs and parameter summaries (for example, `tower_com · d up to 0.30`). Selecting a `sim3d`, `math2d`, or `split` card opens manifest-driven parameter inputs (`min`/`max`/allowed values validated client-side) that run synchronous accuracy re-verification (`POST /api/lesson/verify`).
- **Accuracy panel & render gate**: Shows each `check_log` item (`traced` from Node/numpy/sympy/params, `unchecked`, or `failed`). Red failures block `POST /api/render` (server returns HTTP `422`) and disable **Make video** until resolved or re-verified.
- **`/templates` gallery**: Lists all 11 verified templates (`sim3d` + `math2d`) with muted looping demo videos served from `GET /api/learn/demo/{template_id}/video`, parameter tables, and a **Try in Lesson studio** shortcut that prefills the topic on `/`.
- **Library & share page**: Saved Lesson videos store `mode`, `topic`, `level`, and `check_log` in `meta.json`, showing a `Lesson` badge + topic in `/library` and `/v/<id>` (and in `og:description`).

![Lesson mode form](learn_shots/web_lesson_form.png)
![Lesson storyboard strip & accuracy checks](learn_shots/web_lesson_strip.png)
![Templates gallery](learn_shots/web_templates_gallery.png)
