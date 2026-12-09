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

For the AI director, put one key in `.env`:
- `GEMINI_API_KEY`: free at aistudio.google.com/apikey
- `ANTHROPIC_API_KEY`: Claude
- `OPENAI_API_KEY` (+ `PROMO_LLM=openai`, optional `OPENAI_BASE_URL`): OpenAI or any compatible API

`PROMO_MODEL` overrides the model.

## Use

```bash
# Full auto: content -> video
python -m promo_studio make --brand brands/jugnu --content examples/jugnu/content.md --duration 35 --out out/jugnu

# Plan only (review or edit the storyboard first)
python -m promo_studio plan --brand brands/jugnu --content examples/jugnu/content.md --out out/jugnu

# Render a storyboard you wrote or edited (no LLM needed)
python -m promo_studio render --brand brands/jugnu --storyboard examples/jugnu/storyboard.json --out out/jugnu
```

Useful flags:

| Flag | What it does |
|---|---|
| `--format portrait\|landscape\|square` | 9:16 Reels/Shorts, 16:9 YouTube/LinkedIn, 1:1 feed |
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
| `cta` | Logo, headline, button, URL (always last) |

To add a scene type:
1. Add a model to `schema.py`.
2. Add `<type>_html` and `<type>_js` macros to `templates/scenes.html.j2`.
3. Describe it in `prompts/director.md`.

## Code map

| File | Job |
|---|---|
| `promo_studio/schema.py` | Storyboard + Brand models (the contract between the LLM and the renderer) |
| `promo_studio/director.py` | LLM director: draft → validate → fact check → critic → fix |
| `promo_studio/voice.py` | Kokoro TTS, durations, word timings |
| `promo_studio/manim_scenes.py` | Manim flow template + custom coder agent with a repair loop |
| `promo_studio/composer.py` | timing, layout maths, camera moves, captions, transitions → HyperFrames project |
| `promo_studio/audio.py` | music bed, whooshes, ducking, -14 LUFS mix |
| `promo_studio/templates/` | the designed scene templates (HTML/CSS + GSAP) |
| `tests/` | director loop test with a fake LLM |

## Known limits (v1)

- Kokoro is English only. Urdu needs another TTS (see the research notes).
- Caption word timings are estimated from the voice length (no transcription model). They stay
  close for short lines.
- Rendering is CPU-bound: a 40 s 1080×1920 video takes about 4–6 min on 2 cores. More cores is
  faster (`--workers` is auto).
