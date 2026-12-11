# Cutroom web app: build spec

A web app on top of the `promo_studio` engine. Someone pastes product content, the app plans a
30–60 s marketing video, they can tweak the plan, and it renders the MP4. Each video gets a
shareable page.

It runs locally first (`http://localhost:8000`). Later the same app can sit behind a Cloudflare Tunnel
or on a VPS. Keep it one server: FastAPI serves both the API and the frontend. No frontend build step
(plain HTML + CSS + vanilla JS modules).

---

## 1. Backend (FastAPI): `app/server.py`

Run with: `python -m app` (uvicorn on port 8000).

### Storage (local disk, no database)
```
data/
  brands/<brand_id>/      brand.json, logo.png, screens/*.png   (the existing brands/ folder is seeded here on first run)
  videos/<video_id>/      storyboard.json, video.mp4, thumb.jpg, frames.png, meta.json
  jobs/<job_id>.json      job state
```
`meta.json`: `{id, title, brand, format, duration, created_at, status}`.

### Jobs
- One background worker thread with a FIFO queue, because rendering uses the whole CPU. Show the queue position.
- Job states: `queued → planning → voicing → animating → composing → rendering → finishing → done | failed`.
- Pass a `log` callback into `director.generate` and `composer.build` to move between stages. For the render
  stage, read HyperFrames' progress from its output (run it without `--quiet`, parse the percentage) and report `progress` 0–1.
- On failure, save a short human-readable `error` plus the last 40 log lines.

### Endpoints
| Method | Path | What it does |
|---|---|---|
| GET | `/api/health` | `{ok, llm: "gemini"/"anthropic"/"openai"/null, voice_model: bool}`. The UI uses this to show setup problems. |
| GET | `/api/brands` | list brands (id, name, colors, logo url, screens with descriptions) |
| POST | `/api/brands` | create/update a brand (multipart: `brand` JSON + `logo` + `screens[]` + per-screen description and focus box) |
| GET | `/api/voices` | Kokoro voice ids with a friendly label |
| POST | `/api/plan` | `{brand_id, content, duration, format, style}` (+ optional `X-LLM-Key`, `X-LLM-Provider`, `X-LLM-Model`, `X-LLM-Base-Url` headers) → job |
| POST | `/api/render` | `{brand_id, storyboard, safe_zone, style, llm_provider, llm_model}` → job. Validates with `Storyboard.model_validate` first and returns 422 with field errors |
| GET | `/api/styles` | style registry (`as_written`, `clear`, `witty`, `story`) with descriptions |
| GET | `/api/llm/defaults` | central provider defaults from `promo_studio/config.py` |
| POST | `/api/llm/test` | test a browser-supplied API key (`X-LLM-Key` header; refused over plain HTTP unless localhost) |
| GET | `/api/jobs/{id}` | `{state, progress, queue_position, storyboard?, video_id?, error?}` (the UI polls every 1 s) |
| GET | `/api/videos` | library, newest first |
| GET | `/api/videos/{id}` | meta + storyboard |
| DELETE | `/api/videos/{id}` | delete (passcode required) |
| GET | `/media/...` | static files from `data/` (videos, thumbs, logos, screens) |
| GET | `/v/{id}` | **share page, rendered on the server** with Open Graph tags (`og:title`, `og:image` = thumb, `og:video` = mp4, `og:type=video.other`, Twitter player card), so the link unfurls with a preview in WhatsApp, LinkedIn and Slack |

### Access
- Optional `APP_PASSCODE` in `.env`. If it's set, plan/render/brand/delete calls need the `X-Passcode` header,
  and the UI asks for it once (kept in localStorage). Share pages are always public.

### Thumbnails
`ffmpeg -ss 0.4 -i video.mp4 -frames:v 1 thumb.jpg`. Frame 0 is the hook, so it makes a good thumbnail.

---

## 2. Frontend design

### Concept: an editor's light table
The app should feel like a calm editing room, not a SaaS dashboard. **The one memorable element is the
storyboard strip:** a horizontal timeline where each scene is a block. Each block's **width = its duration**,
and its colour = scene type. A red **playhead** moves across it while the video is made. Everything else
stays quiet and disciplined.

### Tokens
| Name | Hex | Use |
|---|---|---|
| table | `#E6EBEF` | page background (light-table grey) |
| paper | `#F7F9FA` | panels, inputs |
| ink | `#16202C` | text, primary buttons |
| graphite | `#5A6675` | secondary text |
| rule | `#CBD3DA` | 1 px borders |
| playhead | `#F0384B` | playhead, progress, focus ring, active state. Use it ONLY for "now/live" |

Scene-type colours, used only in the strip and its legend, muted and distinct:
hook `#3D5AFE`, pain `#C2410C`, stat `#0E7490`, brand `#16202C`, manim `#6D28D9`, screen `#2F855A`,
features `#B7791F`, chart `#2B6CB0`, cta `#BE185D`.

### Type
- Display: **Anybody** (`@fontsource-variable/anybody`; it has a width axis). Big headings use a condensed
  width (`font-stretch: 70%`) at weight 800, for a timecode/slate feel.
- Text: **Schibsted Grotesk** (`@fontsource/schibsted-grotesk`), 16 px base, 1.5 line-height.
- Timecodes and durations: Schibsted with `font-variant-numeric: tabular-nums`. Do **not** use a monospace font.
- Scale: 13 / 16 / 20 / 28 / 44 / 72.
- Sentence case everywhere. No all-caps labels, no eyebrow labels above headings, no "·" meta strings,
  no "→" on buttons, no one-word colour accents in headlines.

### Layout (desktop; left-aligned, 12-column, max width 1280)
```
┌──────────────────────────────────────────────────────────────────────────┐
│ Cutroom                                              Library   Brands    │
├───────────────────────────────────────────┬──────────────────────────────┤
│ Turn product notes into a short ad.        │  ┌────────┐                 │
│                                            │  │ 9:16   │  live phone     │
│ Brand  [ Jugnu AI          ▾]  New brand   │  │ preview│  frame: plays   │
│ ┌────────────────────────────────────────┐ │  │        │  the latest     │
│ │ Paste what the product does, who it's  │ │  │        │  video, or the  │
│ │ for, and any real numbers…             │ │  │        │  example        │
│ └────────────────────────────────────────┘ │  └────────┘                 │
│ Length (30 45 60)  Format (9:16 16:9 1:1)  │                             │
│ Voice [Heart ▾]          [ Plan video ]    │                             │
├───────────────────────────────────────────┴──────────────────────────────┤
│ 00:00   |hook|  pain  |brand|   manim   | screen | screen | feat | cta |  ← strip
│          ▲ playhead                                         00:42          │
├──────────────────────────────────────────────────────────────────────────┤
│ Scene editor: click a block → edit its fields (narration, headline,       │
│ callout, focus box on the screenshot) in a panel under the strip           │
│                                              [ Make video ]                │
└──────────────────────────────────────────────────────────────────────────┘
```
- Mobile: single column. Form first, then the strip; the strip scrolls horizontally with snap. The phone preview moves under the strip.
- Spacing on an 8 px grid. Border radius: 6 px for inputs and buttons, 14 px only for the phone frame.
  No identical card grids and no drop shadows except the phone frame.

### The strip (the hero interaction)
- Rendered as a flex row. Each block shows its scene type name, a 2-line text preview and its duration
  (e.g. `4.6 s`). A time ruler above shows ticks every second and labels every 5 s.
- **While planning:** blocks are empty and dashed, and the playhead sweeps slowly. When the plan arrives,
  the blocks fill in left to right in one orchestrated 600 ms reveal. This is the only page-load style animation.
- **While rendering:** the playhead's position = render progress, the passed blocks get a subtle
  scan-line texture, and the stage name ("Recording the voice", "Drawing the Manim scene",
  "Rendering frames 61%") sits at the playhead in red.
- **When done:** the strip becomes a scrubber for the video. Clicking a block seeks to that scene.
- Keyboard: blocks are buttons, arrow keys move between them, and Enter opens the editor.

### Scene editor
- The fields depend on the scene type (read them from the schema): text inputs and textareas, plus 1–3 line chips for hook lines.
- Screen scenes: show the screenshot with the focus box drawn on it; **drag to draw a new focus box**
  (pointer events, saved as fractions x/y/w/h). Pick the screenshot from the brand's screens.
- Live word count against the target length ("38 s of voice for a 40 s video").
- Edits change the storyboard JSON in memory; "Make video" posts it.

### Brand builder (`/brands`)
- Name, URL, 4 colour pickers (bg, ink, primary, accent) with a small live swatch of a scene
  using them, logo upload (PNG, with a transparency check warning), voice, tone,
  audience, approved facts (one per line), pronunciation pairs (word → IPA, with a "Hear it" button
  that calls `/api/tts-preview`).
- Screens: upload several; each gets a description field and the same drag-to-draw focus box.

### Settings (`/settings`)
- Provider (`Gemini`, `Anthropic (Claude)`, `OpenAI-compatible` with base URL), editable model prefilled from `promo_studio/config.py` (`claude-sonnet-5-5` for Anthropic), password API key field (stored only in browser `localStorage`, never echoed back), **Test key** button, and plain-English note explaining that a developer console API key is required (not a Claude Pro or ChatGPT Plus subscription).
- Chosen style and `provider / model` are shown on the job/preview card, in `/library`, and chosen style is shown on `/v/{id}`.

### Controls on Make a video
- **Posting to**: `Reels / TikTok / Shorts` (`social`) or `WhatsApp / LinkedIn / website` (`full`).
- **Style**: `As written`, `Clear`, `Witty`, `Story` with plain one-line descriptions.
- **Intensity**: `Calm`, `Standard`, `Cinematic` with plain one-line descriptions, paired with **Frame rate** (`Auto`, `30 fps`, `60 fps`) — shows a plain note whenever 60 fps is active ("60 fps is smoother, but renders take about twice as long.").
- Chosen style, intensity, frame rate, and `provider / model` are shown on the preview/job badges, `/library`, and `/v/{id}`.

### Library (`/library`)
- A list, not a card grid: thumbnail (9:16 crop), title, brand, length, date, Copy link, Download.

### Share page (`/v/{id}`)
- Minimal: the video, centred and large, on the table colour; the title; Download MP4; Copy link.
  A small "Made with Cutroom" link to the app. Must look good on a phone (this is what people open from WhatsApp).

### Copy (plain, active voice)
- Primary buttons: **Plan video**, **Make video**, **Copy link**, **Download MP4**. After a copy: "Link copied".
- Empty library: "No videos yet. Paste some product notes above to make the first one."
- No LLM key: "The planner needs an AI key. Add GEMINI_API_KEY to the .env file and restart." Also offer
  "Open the Jugnu example plan" so rendering can still be tried.
- Errors say what failed and what to do, e.g. "The plan used a number that isn't in your notes (10x). Edit scene 1 or add the number to your notes."

### Quality floor
- Responsive to 360 px, visible focus ring (2 px playhead red), `prefers-reduced-motion` turns off the
  sweep and the reveal, WCAG AA contrast, all icons have labels, no layout shift while polling.

---

## 3. Done when
- `python -m app` serves the UI. "Open the Jugnu example plan" → Make video → the MP4 plays, and `/v/<id>`
  shows the share page with OG tags.
- With `GEMINI_API_KEY` set: pasting `examples/jugnu/content.md` → Plan video → a valid plan appears in the strip.
- A new brand made in the brand builder can plan and render a video.
- `pytest` passes (add API tests with FastAPI's TestClient, using a fake LLM like `tests/test_director.py`).

## Cutroom Learn Extension

- **Top-bar mode switch (`Ad | Lesson`)**: Preserves Ad mode verbatim while switching the studio form to Lesson inputs (`Topic`, optional `Notes`, `Level`: Beginner / Intermediate / Technical) and calling `POST /api/plan-lesson`.
- **Lesson strip cards & manifest param editor**: Scene cards surface template summaries; inspecting a Lesson scene reveals manifest-driven inputs for `sim3d.params` and `math2d.params` with live range enforcement and `POST /api/lesson/verify` re-checking.
- **Accuracy panel**: Renders `check_log` status pills (`verified`, `unchecked`, `failed`) beside the strip and blocks **Make video** / `POST /api/render` (`422`) when any failed check is present.
- **`/templates` gallery**: Fourth nav route displaying looping muted demo MP4 previews (`GET /api/learn/demo/{id}/video`), parameter metadata, and a **Try in Lesson studio** jump back to `/` with `Lesson` preselected.
