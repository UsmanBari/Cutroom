"""FastAPI backend for Cutroom."""
from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any, Literal

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from jinja2 import Environment, FileSystemLoader, select_autoescape
from PIL import Image
from pydantic import BaseModel, Field, ValidationError

from promo_studio import lesson_director, llm, styles, voice
from promo_studio.config import PROVIDER_DEFAULTS
from promo_studio.learn import registry as learn_registry
from promo_studio.schema import SIZES, Brand, Format, Storyboard

from .jobs import JobManager

ROOT = Path(__file__).resolve().parent.parent
APP_DIR = Path(__file__).resolve().parent
STATIC_DIR = APP_DIR / "static"
TEMPLATES_DIR = APP_DIR / "templates"
NODE_MODULES = ROOT / "node_modules"

VOICES = [
    {"id": "blend_spark", "label": "Spark (Energetic creator blend, US)"},
    {"id": "blend_hype", "label": "Hype (Punchy launch host blend, US)"},
    {"id": "af_nova", "label": "Nova (Bright & dynamic female, US)"},
    {"id": "am_puck", "label": "Puck (Playful & snappy male, US)"},
    {"id": "am_fenrir", "label": "Fenrir (Bold trailer male, US)"},
    {"id": "blend_story", "label": "Storyteller (Warm documentary blend)"},
    {"id": "blend_velvet", "label": "Velvet (Modern founder blend, US)"},
    {"id": "af_bella", "label": "Bella (Clear female, US)"},
    {"id": "af_heart", "label": "Heart (Warm female, US)"},
    {"id": "af_nicole", "label": "Nicole (Soft female, US)"},
    {"id": "af_sarah", "label": "Sarah (Natural female, US)"},
    {"id": "am_michael", "label": "Michael (Confident male, US)"},
    {"id": "am_adam", "label": "Adam (Deep male, US)"},
    {"id": "bf_emma", "label": "Emma (Warm female, UK)"},
    {"id": "bm_george", "label": "George (Calm male, UK)"},
]

_FOCUS_RE = re.compile(
    r"\{x\s*:\s*([0-9.]+)\s*,\s*y\s*:\s*([0-9.]+)\s*,\s*w\s*:\s*([0-9.]+)\s*,\s*h\s*:\s*([0-9.]+)\}"
)


def _slug(value: str) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "-", value.strip().lower()).strip("-")
    return s or "brand"


def _safe_filename(name: str) -> str:
    base = Path(name).name
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", base).strip("_")
    return cleaned or "file.png"


def _extract_focus(desc: str) -> dict[str, float] | None:
    m = _FOCUS_RE.search(desc or "")
    if not m:
        return None
    return {
        "x": float(m.group(1)),
        "y": float(m.group(2)),
        "w": float(m.group(3)),
        "h": float(m.group(4)),
    }


def _strip_focus_hint(desc: str) -> str:
    return re.sub(r"\s*Good focus\b.*$", "", desc or "").strip()


def _has_transparency(png_path: Path) -> bool:
    try:
        with Image.open(png_path) as im:
            if "transparency" in im.info:
                return True
            if im.mode in ("RGBA", "LA", "PA"):
                alpha = im.getchannel("A")
                lo, _ = alpha.getextrema()
                return lo < 255
    except Exception:
        return False
    return False


def _voice_model_ready() -> bool:
    return (voice.MODEL_DIR / "kokoro-v1.0.onnx").exists() and (voice.MODEL_DIR / "voices-v1.0.bin").exists()


def _seed_brands(brands_dir: Path) -> None:
    src_root = ROOT / "brands"
    if not src_root.exists():
        return
    for folder in src_root.iterdir():
        if not folder.is_dir() or not (folder / "brand.json").exists():
            continue
        dst = brands_dir / folder.name
        if not (dst / "brand.json").exists():
            shutil.copytree(folder, dst, dirs_exist_ok=True)


def _serialize_brand(brand_id: str, folder: Path) -> dict[str, Any]:
    b = Brand.load(folder)
    screens = []
    seen: set[str] = set()
    for fname, desc in b.screens.items():
        seen.add(fname)
        screens.append({
            "filename": fname,
            "description": _strip_focus_hint(desc),
            "raw_description": desc,
            "focus": _extract_focus(desc),
            "url": f"/media/brands/{brand_id}/screens/{fname}" if (folder / "screens" / fname).exists() else None,
        })
    screens_dir = folder / "screens"
    if screens_dir.exists():
        for p in sorted(screens_dir.iterdir()):
            if p.is_file() and p.name not in seen and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp"):
                screens.append({
                    "filename": p.name,
                    "description": "",
                    "raw_description": "",
                    "focus": None,
                    "url": f"/media/brands/{brand_id}/screens/{p.name}",
                })
    logo_path = folder / b.logo
    return {
        "id": brand_id,
        "name": b.name,
        "url": b.url,
        "theme": b.theme,
        "colors": b.colors.model_dump(),
        "voice": b.voice,
        "tone": b.tone,
        "audience": b.audience,
        "facts": b.facts,
        "pronounce": b.pronounce,
        "logo": b.logo,
        "logo_url": f"/media/brands/{brand_id}/{b.logo}" if logo_path.exists() else None,
        "logo_transparent": _has_transparency(logo_path) if logo_path.exists() else False,
        "screens": screens,
    }


def _passcode_guard(x_passcode: str | None = Header(default=None, alias="X-Passcode")) -> None:
    expected = os.environ.get("APP_PASSCODE", "").strip()
    if expected and (x_passcode or "") != expected:
        raise HTTPException(status_code=401, detail="Passcode required. Enter the app passcode to continue.")


def _extract_llm_config(
    request: Request,
    x_llm_key: str | None = None,
    x_llm_provider: str | None = None,
    x_llm_model: str | None = None,
    x_llm_base_url: str | None = None,
) -> llm.LLMConfig | None:
    api_key = (x_llm_key or "").strip()
    if api_key:
        proto = (request.headers.get("x-forwarded-proto") or request.url.scheme or "http").split(",")[0].strip().lower()
        raw_host = (
            request.headers.get("x-forwarded-host") or request.headers.get("host") or request.url.hostname or ""
        ).split(",")[0].strip().lower()
        if raw_host.startswith("["):
            host_only = raw_host[1: raw_host.find("]")]
        else:
            host_only = raw_host.split(":", 1)[0]
        if proto != "https" and host_only not in ("localhost", "127.0.0.1", "::1"):
            raise HTTPException(
                status_code=400,
                detail="Refusing API key over plain HTTP. Use HTTPS or localhost so your key stays encrypted in transit.",
            )
        return llm.LLMConfig(
            provider=(x_llm_provider or "gemini").strip().lower(),
            model=(x_llm_model or "").strip(),
            api_key=api_key,
            base_url=(x_llm_base_url or "").strip(),
        )
    if x_llm_provider or x_llm_model:
        return llm.LLMConfig(
            provider=(x_llm_provider or "").strip().lower(),
            model=(x_llm_model or "").strip(),
            base_url=(x_llm_base_url or "").strip(),
        )
    return None


class PlanRequest(BaseModel):
    brand_id: str
    content: str = Field(..., min_length=1)
    duration: float = Field(40, ge=15, le=90)
    format: Format = "portrait"
    style: str = styles.DEFAULT_STYLE
    intensity: str = styles.DEFAULT_INTENSITY
    voice: str = ""


class PlanLessonRequest(BaseModel):
    brand_id: str = "prism"
    topic: str = Field(..., min_length=1)
    notes: str = ""
    level: Literal["beginner", "intermediate"] = "beginner"
    duration: float = Field(45, ge=15, le=90)
    format: Format = "portrait"
    intensity: str = "cinematic"
    voice: str = ""


class VerifyLessonRequest(BaseModel):
    brand_id: str = "prism"
    topic: str = ""
    notes: str = ""
    duration: float = 45
    storyboard: dict[str, Any]


class RenderRequest(BaseModel):
    brand_id: str
    storyboard: dict[str, Any]
    safe_zone: Literal["social", "full"] = "social"
    style: str | None = None
    intensity: str | None = None
    fps: Literal[30, 60] | None = None
    llm_provider: str = ""
    llm_model: str = ""
    mode: Literal["ad", "lesson"] = "ad"
    topic: str = ""
    level: str = ""
    check_log: dict[str, Any] | None = None


class KeyTestRequest(BaseModel):
    provider: str = "gemini"
    model: str = ""
    base_url: str = ""


class TTSPreviewRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=200)
    voice: str = "blend_spark"
    speed: float = Field(1.12, ge=0.8, le=1.4)
    pronounce: dict[str, str] = Field(default_factory=dict)


def create_app(data_dir: Path | None = None, sync_jobs: bool = False) -> FastAPI:
    resolved_data = Path(data_dir or os.environ.get("CUTROOM_DATA_DIR") or (ROOT / "data"))
    resolved_data.mkdir(parents=True, exist_ok=True)
    jobs = JobManager(resolved_data, sync=sync_jobs)
    _seed_brands(jobs.brands_dir)

    tpl_env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), autoescape=select_autoescape(["html"]))
    app = FastAPI(title="Cutroom")
    app.state.jobs = jobs
    app.state.data_dir = resolved_data

    def _brand_folder(brand_id: str) -> Path:
        bid = _slug(brand_id)
        folder = (jobs.brands_dir / bid).resolve()
        if not folder.is_relative_to(jobs.brands_dir.resolve()) or not (folder / "brand.json").exists():
            raise HTTPException(status_code=404, detail=f"Brand '{brand_id}' not found.")
        return folder

    def _video_folder(video_id: str) -> Path:
        vid = _slug(video_id)
        folder = (jobs.videos_dir / vid).resolve()
        if not folder.is_relative_to(jobs.videos_dir.resolve()) or not (folder / "meta.json").exists():
            raise HTTPException(status_code=404, detail="Video not found.")
        return folder

    @app.get("/api/health")
    def api_health() -> dict[str, Any]:
        server_model = ""
        try:
            server_model = llm.resolve_config(None).model
        except llm.LLMError:
            server_model = ""
        return {
            "ok": True,
            "llm": llm.provider_name(),
            "llm_model": server_model,
            "voice_model": _voice_model_ready(),
            "passcode_required": bool(os.environ.get("APP_PASSCODE", "").strip()),
        }

    @app.get("/api/llm/defaults")
    def api_llm_defaults() -> dict[str, dict[str, str]]:
        return PROVIDER_DEFAULTS

    @app.post("/api/llm/test", dependencies=[Depends(_passcode_guard)])
    def api_llm_test(
        req: KeyTestRequest,
        request: Request,
        x_llm_key: str | None = Header(default=None, alias="X-LLM-Key"),
    ) -> Any:
        cfg = _extract_llm_config(
            request,
            x_llm_key=x_llm_key,
            x_llm_provider=req.provider,
            x_llm_model=req.model,
            x_llm_base_url=req.base_url,
        )
        if not cfg or not cfg.api_key:
            raise HTTPException(status_code=400, detail="Enter an API key first to test it.")
        try:
            return llm.test_key(cfg)
        except llm.LLMError as exc:
            raise HTTPException(status_code=400, detail=llm.redact_secret(str(exc), cfg.api_key)) from exc

    @app.get("/api/voices")
    def api_voices() -> list[dict[str, str]]:
        return VOICES

    @app.get("/api/styles")
    def api_styles() -> list[dict[str, Any]]:
        return styles.list_styles()

    @app.get("/api/intensities")
    def api_intensities() -> list[dict[str, Any]]:
        return styles.list_intensities()

    @app.get("/api/brands")
    def api_brands() -> list[dict[str, Any]]:
        out = []
        for folder in sorted(jobs.brands_dir.iterdir()):
            if folder.is_dir() and (folder / "brand.json").exists():
                out.append(_serialize_brand(folder.name, folder))
        return out

    @app.post("/api/brands", dependencies=[Depends(_passcode_guard)])
    async def api_save_brand(
        brand: str = Form(...),
        brand_id: str = Form(""),
        screen_meta: str = Form("[]"),
        logo: UploadFile | None = File(None),
        screens: list[UploadFile] = File(default=[]),
    ) -> dict[str, Any]:
        try:
            payload = json.loads(brand)
        except json.JSONDecodeError as exc:
            raise HTTPException(status_code=422, detail=f"Invalid brand JSON: {exc}") from exc

        bid = _slug(brand_id or payload.get("id") or payload.get("name") or "brand")
        folder = jobs.brands_dir / bid
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "screens").mkdir(parents=True, exist_ok=True)

        existing = Brand.load(folder).model_dump() if (folder / "brand.json").exists() else {}

        if logo and logo.filename:
            logo_bytes = await logo.read()
            logo_path = folder / "logo.png"
            logo_path.write_bytes(logo_bytes)
            payload["logo"] = "logo.png"
        elif "logo" not in payload:
            payload["logo"] = existing.get("logo", "logo.png")

        for up in screens:
            if not up.filename:
                continue
            fname = _safe_filename(up.filename)
            (folder / "screens" / fname).write_bytes(await up.read())

        try:
            meta_items = json.loads(screen_meta) if screen_meta else []
        except json.JSONDecodeError:
            meta_items = []

        screens_map: dict[str, str] = {}
        if isinstance(meta_items, list) and meta_items:
            for item in meta_items:
                fname = _safe_filename(str(item.get("filename", "")))
                if not fname or not (folder / "screens" / fname).exists():
                    continue
                desc = str(item.get("description", "")).strip()
                focus = item.get("focus")
                if isinstance(focus, dict) and all(k in focus for k in ("x", "y", "w", "h")):
                    fx = f"{{x:{float(focus['x']):.2f},y:{float(focus['y']):.2f},w:{float(focus['w']):.2f},h:{float(focus['h']):.2f}}}"
                    screens_map[fname] = f"{desc} Good focus {fx}.".strip()
                else:
                    screens_map[fname] = desc
        elif isinstance(payload.get("screens"), dict):
            screens_map = {str(k): str(v) for k, v in payload["screens"].items()}
        elif isinstance(existing.get("screens"), dict):
            screens_map = existing["screens"]

        payload["screens"] = screens_map
        payload.pop("id", None)
        merged = {**existing, **payload}
        try:
            validated = Brand.model_validate(merged)
        except ValidationError as exc:
            return JSONResponse(status_code=422, content={"detail": json.loads(exc.json())})

        (folder / "brand.json").write_text(validated.model_dump_json(indent=2), encoding="utf-8")
        return _serialize_brand(bid, folder)

    @app.post("/api/tts-preview", dependencies=[Depends(_passcode_guard)])
    def api_tts_preview(req: TTSPreviewRequest) -> Response:
        if not _voice_model_ready():
            raise HTTPException(
                status_code=400,
                detail="Voice model is not downloaded yet. Run scripts/download_models.ps1.",
            )
        key = hashlib.sha1(f"{req.voice}|{req.speed}|{req.text}|{sorted(req.pronounce.items())}".encode()).hexdigest()[:12]
        cache_dir = jobs.work_dir / ".cache" / "preview" / key
        line = voice.synth(req.text, req.voice, req.speed, cache_dir, req.pronounce)
        if not line.wav or not line.wav.exists():
            raise HTTPException(status_code=400, detail="Nothing to speak.")
        return Response(content=line.wav.read_bytes(), media_type="audio/wav")

    @app.get("/api/example/{brand_id}")
    def api_example(brand_id: str) -> dict[str, Any]:
        bid = _slug(brand_id)
        ex_dir = ROOT / "examples" / bid
        sb_path = ex_dir / "storyboard.json"
        if not sb_path.exists():
            raise HTTPException(status_code=404, detail=f"No example found for '{brand_id}'.")
        content_path = ex_dir / "content.md"
        sample_mp4 = ROOT / "out" / bid / "portrait.mp4"
        return {
            "brand_id": bid,
            "storyboard": json.loads(sb_path.read_text(encoding="utf-8")),
            "content": content_path.read_text(encoding="utf-8") if content_path.exists() else "",
            "video_url": f"/api/example/{bid}/video" if sample_mp4.exists() else None,
        }

    @app.get("/api/example/{brand_id}/video")
    def api_example_video(brand_id: str) -> FileResponse:
        bid = _slug(brand_id)
        sample_mp4 = ROOT / "out" / bid / "portrait.mp4"
        if not sample_mp4.exists():
            raise HTTPException(status_code=404, detail="Example video not rendered yet.")
        return FileResponse(sample_mp4, media_type="video/mp4")

    @app.post("/api/plan", dependencies=[Depends(_passcode_guard)])
    def api_plan(
        req: PlanRequest,
        request: Request,
        x_llm_key: str | None = Header(default=None, alias="X-LLM-Key"),
        x_llm_provider: str | None = Header(default=None, alias="X-LLM-Provider"),
        x_llm_model: str | None = Header(default=None, alias="X-LLM-Model"),
        x_llm_base_url: str | None = Header(default=None, alias="X-LLM-Base-Url"),
    ) -> dict[str, Any]:
        _brand_folder(req.brand_id)
        try:
            chosen_style = styles.get_style(req.style).id
            chosen_intensity = styles.get_intensity(req.intensity).id
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        cfg = _extract_llm_config(
            request,
            x_llm_key=x_llm_key,
            x_llm_provider=x_llm_provider,
            x_llm_model=x_llm_model,
            x_llm_base_url=x_llm_base_url,
        )
        job = jobs.enqueue_plan(
            _slug(req.brand_id),
            req.content.strip(),
            req.duration,
            req.format,
            req.voice,
            style=chosen_style,
            intensity=chosen_intensity,
            llm_config=cfg,
        )
        return {"job_id": job["id"], "job": job}

    @app.post("/api/plan-lesson", dependencies=[Depends(_passcode_guard)])
    def api_plan_lesson(
        req: PlanLessonRequest,
        request: Request,
        x_llm_key: str | None = Header(default=None, alias="X-LLM-Key"),
        x_llm_provider: str | None = Header(default=None, alias="X-LLM-Provider"),
        x_llm_model: str | None = Header(default=None, alias="X-LLM-Model"),
        x_llm_base_url: str | None = Header(default=None, alias="X-LLM-Base-Url"),
    ) -> dict[str, Any]:
        _brand_folder(req.brand_id)
        try:
            chosen_intensity = styles.get_intensity(req.intensity).id
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        cfg = _extract_llm_config(
            request,
            x_llm_key=x_llm_key,
            x_llm_provider=x_llm_provider,
            x_llm_model=x_llm_model,
            x_llm_base_url=x_llm_base_url,
        )
        job = jobs.enqueue_plan_lesson(
            _slug(req.brand_id),
            req.topic.strip(),
            notes=req.notes.strip(),
            level=req.level,
            duration=req.duration,
            fmt=req.format,
            voice_id=req.voice,
            intensity=chosen_intensity,
            llm_config=cfg,
        )
        return {"job_id": job["id"], "job": job}

    @app.post("/api/lesson/verify")
    def api_verify_lesson(req: VerifyLessonRequest) -> dict[str, Any]:
        folder = _brand_folder(req.brand_id)
        brand = Brand.load(folder)
        try:
            sb = Storyboard.model_validate(req.storyboard)
        except ValidationError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        problems, audit_log = lesson_director.verify_lesson_storyboard(
            sb, req.topic or sb.title, req.notes, brand, req.duration,
        )
        return {"ok": len(problems) == 0, "problems": problems, "check_log": audit_log}

    @app.post("/api/render", dependencies=[Depends(_passcode_guard)])
    def api_render(req: RenderRequest) -> Any:
        brand_folder = _brand_folder(req.brand_id)
        try:
            sb = Storyboard.model_validate(req.storyboard)
            chosen_style = styles.get_style(req.style or sb.style).id
            chosen_intensity = styles.get_intensity(req.intensity or sb.intensity).id
        except ValidationError as exc:
            return JSONResponse(status_code=422, content={"detail": json.loads(exc.json())})
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc

        final_check_log = req.check_log
        if req.mode == "lesson":
            brand = Brand.load(brand_folder)
            est_dur = max(15.0, min(65.0, sum(len(sc.narration.split()) / 2.6 + 0.9 for sc in sb.scenes)))
            probs, verified_log = lesson_director.verify_lesson_storyboard(
                sb, req.topic or sb.title, "", brand, est_dur,
            )
            final_check_log = verified_log
            if probs:
                raise HTTPException(
                    status_code=422,
                    detail="Accuracy checks failed: " + "; ".join(probs[:3]),
                )

        job = jobs.enqueue_render(
            _slug(req.brand_id),
            sb,
            safe_zone=req.safe_zone,
            style=chosen_style,
            intensity=chosen_intensity,
            fps=req.fps,
            llm_provider=req.llm_provider.strip(),
            llm_model=req.llm_model.strip(),
            mode=req.mode,
            topic=req.topic.strip(),
            level=req.level.strip(),
            check_log=final_check_log,
        )
        return {"job_id": job["id"], "job": job}

    def _find_learn_demo_mp4(tid: str) -> Path | None:
        direct = {
            "tower_com": [ROOT / "out/exp_tower_com/portrait.mp4", ROOT / "examples/learn/samples/tower_fall/portrait.mp4"],
            "loss_surface_ball": [ROOT / "out/exp_loss_surface_ball/portrait.mp4", ROOT / "examples/learn/samples/big_lr/portrait.mp4"],
            "bridge_load": [ROOT / "out/exp_bridge_load/portrait.mp4"],
            "classifier_boundary": [ROOT / "out/exp_classifier_boundary/portrait.mp4"],
            "embedding_space": [ROOT / "out/exp_embedding_space/portrait.mp4"],
            "linear_transform": [ROOT / "out/math2d_eigenvector/project/assets/math2d_0.mp4"],
            "eigenvectors": [ROOT / "out/math2d_eigenvector/project/assets/math2d_1.mp4", ROOT / "examples/learn/samples/eigenvector/portrait.mp4"],
            "pca_projection": [ROOT / "out/math2d_pca/project/assets/math2d_1.mp4"],
            "equation_morph": [ROOT / "out/math2d_pca/project/assets/math2d_2.mp4"],
        }
        for p in direct.get(tid, []):
            if p.exists():
                return p
        for p in sorted((ROOT / "out/.cache").rglob(f"{tid}_*.mp4")) if (ROOT / "out/.cache").exists() else []:
            return p
        return None

    @app.get("/api/learn/templates")
    def api_learn_templates() -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for tid, m in learn_registry.list_templates().items():
            demo = _find_learn_demo_mp4(tid)
            out.append({
                **m,
                "kind": "sim3d",
                "demo_video_url": f"/api/learn/demo/{tid}/video" if demo else None,
            })
        for tid, m in learn_registry.list_manim_templates().items():
            demo = _find_learn_demo_mp4(tid)
            out.append({
                **m,
                "kind": "math2d",
                "demo_video_url": f"/api/learn/demo/{tid}/video" if demo else None,
            })
        return out

    @app.get("/api/learn/demo/{template_id}/video")
    def api_learn_demo_video(template_id: str) -> FileResponse:
        tid = _slug(template_id).replace("-", "_")
        mp4 = _find_learn_demo_mp4(tid)
        if not mp4:
            raise HTTPException(status_code=404, detail=f"No demo video found for '{template_id}'.")
        return FileResponse(mp4, media_type="video/mp4")

    @app.get("/api/jobs/{job_id}")
    def api_job(job_id: str) -> dict[str, Any]:
        jid = _slug(job_id)
        job = jobs.get(jid)
        if not job:
            raise HTTPException(status_code=404, detail="Job not found.")
        return job

    @app.get("/api/videos")
    def api_videos() -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for folder in jobs.videos_dir.iterdir():
            meta_path = folder / "meta.json"
            if not folder.is_dir() or not meta_path.exists():
                continue
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            vid = meta["id"]
            rows.append({
                **meta,
                "video_url": f"/media/videos/{vid}/video.mp4",
                "thumb_url": f"/media/videos/{vid}/thumb.jpg",
                "frames_url": f"/media/videos/{vid}/frames.png",
                "share_url": f"/v/{vid}",
            })
        rows.sort(key=lambda r: r.get("created_at", ""), reverse=True)
        return rows

    @app.get("/api/videos/{video_id}")
    def api_video(video_id: str) -> dict[str, Any]:
        folder = _video_folder(video_id)
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        sb = json.loads((folder / "storyboard.json").read_text(encoding="utf-8"))
        vid = meta["id"]
        return {
            "meta": meta,
            "storyboard": sb,
            "video_url": f"/media/videos/{vid}/video.mp4",
            "thumb_url": f"/media/videos/{vid}/thumb.jpg",
            "frames_url": f"/media/videos/{vid}/frames.png",
            "share_url": f"/v/{vid}",
        }

    @app.delete("/api/videos/{video_id}", dependencies=[Depends(_passcode_guard)])
    def api_delete_video(video_id: str) -> dict[str, bool]:
        folder = _video_folder(video_id)
        shutil.rmtree(folder)
        return {"deleted": True}

    @app.get("/media/{rel_path:path}")
    def media_file(rel_path: str) -> FileResponse:
        target = (jobs.data_dir / rel_path).resolve()
        if not target.is_relative_to(jobs.data_dir.resolve()) or not target.is_file():
            raise HTTPException(status_code=404, detail="Media file not found.")
        return FileResponse(target)

    @app.get("/fonts/{pkg_path:path}")
    def font_file(pkg_path: str) -> FileResponse:
        allowed_roots = (
            (NODE_MODULES / "@fontsource-variable" / "anybody").resolve(),
            (NODE_MODULES / "@fontsource" / "schibsted-grotesk").resolve(),
        )
        target = (NODE_MODULES / pkg_path).resolve()
        if not any(target.is_relative_to(root) for root in allowed_roots) or not target.is_file():
            raise HTTPException(status_code=404, detail="Font file not found.")
        return FileResponse(target)

    @app.get("/static/{rel_path:path}")
    def static_file(rel_path: str) -> FileResponse:
        target = (STATIC_DIR / rel_path).resolve()
        if not target.is_relative_to(STATIC_DIR.resolve()) or not target.is_file():
            raise HTTPException(status_code=404, detail="Static file not found.")
        return FileResponse(target)

    @app.get("/v/{video_id}", response_class=HTMLResponse)
    def share_page(video_id: str, request: Request) -> HTMLResponse:
        folder = _video_folder(video_id)
        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        fmt = meta.get("format", "portrait")
        w, h = SIZES.get(fmt, (1080, 1920))
        base = str(request.base_url).rstrip("/")
        vid = meta["id"]
        tpl = tpl_env.get_template("share.html")
        html = tpl.render(
            meta=meta,
            width=meta.get("width", w),
            height=meta.get("height", h),
            share_url=f"{base}/v/{vid}",
            thumb_url=f"{base}/media/videos/{vid}/thumb.jpg",
            video_url=f"{base}/media/videos/{vid}/video.mp4",
            thumb_path=f"/media/videos/{vid}/thumb.jpg",
            video_path=f"/media/videos/{vid}/video.mp4",
        )
        return HTMLResponse(html)

    @app.get("/", response_class=HTMLResponse)
    @app.get("/brands", response_class=HTMLResponse)
    @app.get("/library", response_class=HTMLResponse)
    @app.get("/templates", response_class=HTMLResponse)
    @app.get("/settings", response_class=HTMLResponse)
    def index_page() -> HTMLResponse:
        return HTMLResponse((STATIC_DIR / "index.html").read_text(encoding="utf-8"))

    return app


app = create_app()
