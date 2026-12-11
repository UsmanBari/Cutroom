# Cutroom

The engine lives in the `promo_studio` Python package. The web app spec is in `docs/FRONTEND_SPEC.md`.

**Content in → 30–60 second marketing short out.**
Give it product notes for any brand (Jugnu, ETL Online, Acme One …). An AI director writes the
story and a renderer builds a polished, voiced, captioned video from designed templates:
HyperFrames for motion graphics and Manim for 3Blue1Brown-style explainers.

```
content.md ──► Director (LLM) ──► storyboard.json ──► Voice (Kokoro) ──► Composer ──► HyperFrames ──► MP4
                 │  schema check                          │  timings          │  scenes, captions,
                 │  fact check (no invented numbers)       │                   │  camera moves, music,
                 └─ critic review → fix (max 3 rounds)     └─ Manim clips ─────┘  whooshes, loudness
```

## Why it looks good every time

- **The LLM writes words, not code.** It picks scenes from a fixed library of designed templates
  (hook, pain, stat, brand, screen, features, chart, manim, cta). The look stays consistent and
  renders don't break.
- **Story rules built in:** hook → problem → reveal → proof → CTA, one idea per scene, short on-screen text.
- **No made-up claims:** every number on screen must appear in your source content or the brand's
  approved facts. Otherwise the director is sent back to fix it.
- **Phone-safe layout:** in the `social` safe zone, every word stays clear of the TikTok, Reels
  and Shorts buttons (x 120–888, y 288–1248 on 1080×1920). Captions sit at the bottom of that band,
  and frame 0 is a readable thumbnail.
- **Real product shots:** screenshots go in a browser frame. The camera pushes into the region that
  matters, rings it, and adds a callout.
- **Sound:** a free Kokoro voice-over, a generated royalty-free music bed that ducks under the voice,
  whooshes on cuts, and loudness set to -14 LUFS (the social standard).
- **Captions:** word-by-word highlight, 1–3 words per group, one group on screen at a time.
- **QA:** an optional HyperFrames layout/contrast check, a one-frame-per-scene contact sheet, and an
  optional vision-LLM review.

## Setup (once)

Needs Python 3.11+, Node 22+, FFmpeg and Chrome (HyperFrames finds it).
On Linux, Manim also needs `sudo apt install libpango1.0-dev libcairo2-dev pkg-config`; on Windows the pip wheels are enough.

```bash
pip install -r requirements.txt
npm install
./scripts/download_models.sh          # Kokoro voice model (~350 MB). Windows: scripts\download_models.ps1
cp .env.example .env                  # then add a key (Gemini is free)
```

For the AI director, put one key in `.env` (or bring your own API key in the web app's **Settings** page):
- `GEMINI_API_KEY`: free at aistudio.google.com/apikey
- `ANTHROPIC_API_KEY`: Claude (`claude-sonnet-5-5` default)
- `OPENAI_API_KEY` (+ `PROMO_LLM=openai`, optional `OPENAI_BASE_URL`): OpenAI or any compatible API

`PROMO_MODEL` overrides the model.

## Output styles

Pick a style with `--style` on the CLI or the **Style** selector in the web app (`clear` is the default):

| Style | Copy behaviour | Visual & audio feel |
|---|---|---|
| `as_written` | Keeps your exact words verbatim, split into scenes (skips copy rewrite) | Calm voice (`1.02x`), cut transitions, softer music |
| `clear` | Rewrites into plain, direct English | Balanced voice (`1.05x`), whip transitions |
| `witty` | Rewrites with a punchy hook, short rhythmic lines, and light wordplay | Faster voice (`1.12x`), snappy pacing (`0.88x`), larger hook & captions, energetic music |
| `story` | Rewrites into a 3-act arc: relatable tension, turn, and resolution | Measured voice (`0.98x`), fade transitions, extra breathing room (`1.08x`) |

Numeric and factual claim checks (`prompts/claims.md`) run on every style—metaphors are allowed in `witty`/`story`, while invented numbers, guarantees, and unstated capabilities are rejected across all styles. In `as_written` mode, a deterministic verbatim check verifies every narration line is a substring of your source text.

To add a fifth style:
1. Add one `StyleProfile` entry to `STYLES` in `promo_studio/styles.py`.
2. Add the matching `promo_studio/prompts/style_<id>.md` prompt file. No director changes are needed.

## Intensity dial (`calm` | `standard` | `cinematic`)

Independent of copy style, pick a motion/atmosphere **intensity** with `--intensity` on the CLI or in the web app (`standard` is default). Every render runs `style x intensity`:

| Intensity | Motion & atmosphere | Defaults |
|---|---|---|
| `calm` | Fewer effects, no particle field or grid, no scramble/split kinetic effects, no chapter HUD, slower holds & softer music | 30 fps |
| `standard` | Today's clean motion, whips, captions and subtle backdrop dots | 30 fps |
| `cinematic` | Full grid + deterministic particle field + vignette, 3D UI perspective tilt, `[01 / 04]` chapter HUD + progress rail, narrative argument arc | 60 fps (`--fps 60`) |

> Note: Rendering at `--fps 60` doubles captured frames and takes roughly twice as long as 30 fps.

## Bring-your-own API key (Settings page)

Open **Settings** (`/settings`) in the web app to pick a provider (`Gemini`, `Anthropic (Claude)`, `OpenAI-compatible`), adjust the model or base URL, and paste your developer API key.
- Keys are stored in `localStorage` in your browser only and sent per request via `X-LLM-Key`.
- The server holds the key in memory only for the duration of the planning job, never writes it to disk/logs/errors, and refuses keys sent over plain HTTP unless the host is `localhost`.
- If no browser key is sent, Cutroom falls back to the server `.env` key.
- Provider defaults live in one place: `promo_studio/config.py`.

## Use

```bash
# Full auto: content -> video
python -m promo_studio make --brand brands/jugnu --content examples/jugnu/content.md --duration 35 --out out/jugnu

# Plan with a specific style (as_written | clear | witty | story)
python -m promo_studio make --brand brands/jugnu --content examples/jugnu/content.md --style witty --duration 35 --out out/jugnu

# Plan only (review or edit the storyboard first)
python -m promo_studio plan --brand brands/jugnu --content examples/jugnu/content.md --out out/jugnu

# Render a storyboard you wrote or edited (no LLM needed)
python -m promo_studio render --brand brands/jugnu --storyboard examples/jugnu/storyboard.json --out out/jugnu
```

Useful flags:

| Flag | What it does |
|---|---|
| `--format portrait\|landscape\|square` | 9:16 Reels/Shorts, 16:9 YouTube/LinkedIn, 1:1 feed |
| `--style as_written\|clear\|witty\|story` | copy rewrite + visual/pacing preset (default `clear`) |
| `--intensity calm\|standard\|cinematic` | motion intensity layer combined with `--style` (default `standard`) |
| `--fps 30\|60` | output frame rate (`cinematic` defaults to `60`; roughly 2x slower to render) |
| `--safe-zone social\|full` | `social` keeps text clear of app UI. `full` uses more of the frame (LinkedIn, website, ads) |
| `--quality draft\|looks\|delivery` | faster previews, or higher quality |
| `--no-voice` | silent preview, with timing estimated from the words |
| `--check` | HyperFrames layout, contrast and safe-zone check before rendering |
| `--review` | a vision LLM looks at one frame per scene and lists visual problems |

Each run writes the following to `--out`:

| File | What it is |
|---|---|
| `portrait.mp4` | the video |
| `storyboard.json` | the plan; edit it and re-render |
| `portrait_frames.png` | one frame per scene, for review |
| `timeline.json` | scene timings |
| `project/` | the HyperFrames source; open it with `npx hyperframes preview project` to tweak by hand |

Voice, Manim clips and the music bed are cached in `out/.cache`, so a re-render only redoes what changed.

## Add a new brand (ETL Online, Acme One …)

```
brands/etl/
  brand.json      # name, url, colours, fonts, voice, tone, audience, approved facts, screens
  logo.png        # transparent PNG
  screens/*.png   # product screenshots (1920x1080 works best)
  music/*.wav     # optional: your own licensed track ("music": "track.wav" in the storyboard)
```

In `brand.json → screens`, describe each screenshot and give a **focus hint**: the region worth
zooming into, as fractions `{x, y, w, h}`. The director uses these hints to aim the camera.
Copy `brands/jugnu/brand.json` as a starting point.

If the voice says a name wrong, add its sound in IPA under `pronounce` in `brand.json`, for example
`"pronounce": {"Jugnu": "dʒˈʊɡnuː"}`. That's "joog-noo", not "jag-no".

Voices (Kokoro): `af_heart` (default, warm female), `af_bella`, `am_michael`, `am_adam`,
`bf_emma`, `bm_george` and more.

## Scene library

| type | Use it for |
|---|---|
| `hook` | First 2–3 s. Huge words, with one emphasised word |
| `pain` | The problem: items get struck through |
| `stat` | One real number counting up |
| `brand` | Logo reveal + tagline |
| `manim` | 3b1b-style "how it works": `template: flow` (built-in) or `custom` (a coder agent writes Manim code, renders it, reads the error and fixes it, up to 3 tries) |
| `screen` | Screenshot + camera push + ring + callout |
| `features` | 2–4 icon cards |
| `chart` | Animated line/bar chart (real numbers only) |
| `kinetic` | 1–3 giant words (`reveal`, `strike`, `outline`, `split`, `scramble`) |
| `ui` | Animated UI mockup composed of `doc`, `fields`, `chat`, `review`, `stat_card`, `chips` with connector lines (`illustrative: true` adds a `sample data` badge) |
| `chaos` | Drifting labelled chips resolving into an ordered `grid`, `collapse`, or remaining floating (`none`) |
| `statement` | Large centred closing question or statement, with optional `[bracket]` accent |
| `cta` | Logo, headline, button, URL (videos end with `cta` or `statement`) |

### `ui` component spec & adding a component

Each `ui` scene renders 1–4 components in a responsive grid (with optional `connections` pairs and an `active` focus index), inside dark (`theme: "dark"`) or light themes (`surface: "light"` flips to a clean light contrast plate):

| `kind` | Key fields | Purpose |
|---|---|---|
| `doc` | `title`, `tag`, `lines[]`, `highlight` | Document snippet with a highlighted key line |
| `fields` | `title`, `status`, `rows[{label, value, badge, tone}]` | Extracted fields panel with status/confidence badges |
| `chat` | `title`, `messages[{role, text, tag}]`, `floating_tags[]` | Live typing user/assistant exchange + failure tags |
| `review` | `title`, `label`, `value`, `flag`, `tone` | Flagged human-review check card |
| `stat_card` | `title`, `value`, `sub`, `chips[{label, value}]` | Metric highlight card with micro stat chips |
| `chips` | `title`, `tags[]`, `active_tag` | Wrapped row of category/signal pills |

Rule: any numbers, names or metrics inside `ui` or `chaos` must come from source notes / approved facts, or the scene must set `"illustrative": true` (rendered with a `sample data` corner tag; narration still never invents facts).

To add a scene type or `ui` component:
1. Add the Pydantic model (`Scene` or `UIComponent` union) to `promo_studio/schema.py`.
2. Add the layout helper to `promo_studio/composer.py` and HTML/GSAP macros to `promo_studio/templates/scenes.html.j2` (or `_ui_comp` inside `scenes.html.j2`) plus CSS tokens to `promo_studio/templates/base.html.j2`.
3. Update text extraction/checks in `promo_studio/director.py` and document it in `promo_studio/prompts/director.md`.

## Code map

| File | Job |
|---|---|
| `promo_studio/config.py` | central LLM provider defaults (`PROVIDER_DEFAULTS`) |
| `promo_studio/styles.py` | output style registry (`StyleProfile`: copy prompts + visual/audio presets) |
| `promo_studio/schema.py` | Storyboard + Brand models (the contract between the LLM and the renderer) |
| `promo_studio/director.py` | LLM director: copy rewrite → draft → validate → verbatim/fact/claim check → critic → fix |
| `promo_studio/voice.py` | Kokoro TTS, durations, word timings |
| `promo_studio/manim_scenes.py` | Manim flow template + custom coder agent with a repair loop |
| `promo_studio/composer.py` | timing, layout maths, camera moves, captions, transitions → HyperFrames project |
| `promo_studio/audio.py` | music bed, whooshes, ducking, -14 LUFS mix |
| `promo_studio/templates/` | the designed scene templates (HTML/CSS + GSAP) |
| `promo_studio/lesson_director.py` | topic-to-lesson planner, Node/SymPy precompute, accuracy critic |
| `promo_studio/learn/` | Three.js + Rapier 3D scenes, Manim 2D math scenes, registries & runtime |
| `tests/` | director, web app, math2d, 3D experiment, and lesson verification tests |

## Cutroom Learn (`Ad | Lesson`)

Cutroom also ships **Cutroom Learn**, a deterministic educational video mode with 11 parameterised simulation and math templates (5 Three.js + Rapier 3D scenes and 6 Manim 2D math scenes), Kokoro word-synced inline KaTeX captions, SymPy/Node precompute verification, and a `Lesson` studio mode + `/templates` demo gallery in the web app. See [docs/LEARN.md](docs/LEARN.md) for architecture, templates, `make-lesson` CLI usage, and verification rules.

## Known limits (v1)

- Kokoro is English only. Urdu needs another TTS (see the research notes).
- Caption word timings are estimated from the voice length (no transcription model). They stay
  close for short lines.
- Rendering is CPU-bound: a 40 s 1080×1920 video takes about 4–6 min on 2 cores. More cores is
  faster (`--workers` is auto).
