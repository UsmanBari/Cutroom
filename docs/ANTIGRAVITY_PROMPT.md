You are working in the folder that contains this repo (`cutroom`). It turns product notes into
30–60 second marketing videos. The pipeline works: an LLM director writes a storyboard, the Kokoro
voice reads it, Manim draws a concept scene and HyperFrames renders the MP4. Read `README.md`,
`docs/FRONTEND_SPEC.md` and the code in `promo_studio/` before changing anything.

I'm on Windows. Do the phases in order. After each phase, tell me what you did and what you checked,
then continue. Don't skip a check. If something fails, fix the cause, not the symptom.

## Phase 1: set up and prove the engine runs on this laptop
1. Check that these tools are installed: Python 3.11 or 3.12, Node 22+, Git, FFmpeg (on PATH).
   Install anything missing with winget (e.g. `winget install Gyan.FFmpeg`, `winget install OpenJS.NodeJS.LTS`).
2. Create a virtual env `.venv`, activate it, and run `pip install -r requirements.txt`.
3. Run `npm install`, then `npx hyperframes doctor`, and fix whatever it reports (it needs Chrome).
4. Run `scripts\download_models.ps1` (Kokoro voice model, ~350 MB, into `models\`).
5. Copy `.env.example` to `.env`. Leave the key empty for now; I'll paste my Gemini key myself.
6. Smoke test without the LLM:
   `python -m promo_studio render --brand brands/jugnu --storyboard examples/jugnu/storyboard.json --out out/jugnu`
   It must create `out/jugnu/portrait.mp4` (~42 s, 1080x1920) and `out/jugnu/portrait_frames.png`.
   Open the frames image and check that every scene looks right (text inside the frame, captions at the bottom,
   no overlaps). Fix any Windows-only problems (paths, encodings, `.cmd` binaries) in the code.
7. Run `pytest`. Both tests must pass.

## Phase 2: build the web app
Build exactly what `docs/FRONTEND_SPEC.md` describes: a FastAPI backend in `app/` plus a plain HTML/CSS/JS
frontend served by it (no React, no build step).
- Follow the design tokens, typography, layout and copy in the spec closely. The storyboard strip is the hero.
  Don't add generic SaaS styling: no card grids, no gradients, no all-caps labels, no emoji, no arrows in button text.
- Install fonts with npm (`@fontsource-variable/anybody`, `@fontsource/schibsted-grotesk`) and serve them locally.
- Use the existing engine (`director.generate`, `composer.build`, `composer.render`, `composer.contact_sheet`)
  and the existing schema. Don't rewrite the engine. Add a `log`/progress callback where you need stage updates.
- One render at a time (queue). Show the queue position and the stage in the UI.
- Add API tests with FastAPI's TestClient and a fake LLM (see `tests/test_director.py`).
- Start with `python -m app` → http://localhost:8000.

Checks for Phase 2 (do each one and show me the result):
- Open the UI. "Open the Jugnu example plan" → Make video → the video plays in the page, and `/v/<id>`
  opens a share page whose HTML has og:title, og:image and og:video tags.
- Take screenshots of the home page (desktop 1440 px and mobile 390 px), the strip while rendering,
  and the share page. Compare them against the spec and fix anything that looks generic or broken.
- Keyboard: Tab reaches every control, the focus ring is visible, and the strip blocks work with the arrow keys.

## Phase 3: push to GitHub
The empty repo already exists: **https://github.com/UsmanBari/cutroom**. It belongs to my **UsmanBari**
account (not usmanbari-ub, which my global git config uses).
1. Run `git init` (if needed), then set the identity for THIS repo only:
   `git config user.name "UsmanBari"` and `git config user.email "usmanbari2005@gmail.com"`.
2. Check that `.gitignore` excludes: `node_modules/`, `models/`, `out/`, `data/videos/`, `data/jobs/`, `.venv/`,
   `.env`, `__pycache__/`. Make sure no key or `.env` file is staged (`git status` and check).
3. Commit everything else with a clear message, then add the remote `https://github.com/UsmanBari/cutroom.git`,
   set the branch to `main` and push. If the push asks to sign in, sign in as **UsmanBari**
   (Git Credential Manager will open a browser).
4. Set the GitHub repo description and topics with `gh` if it's installed (sign in as UsmanBari):
   description: "Turn product notes into 30–60 second marketing videos. An AI director plans it; HyperFrames, Manim and a free Kokoro voice render it."
   topics: ai-video, marketing, manim, hyperframes, gsap, fastapi, kokoro-tts, llm-agents
5. Show me the final repo URL and `git log --oneline`.
