"""Background FIFO job queue and state persistence for Cutroom."""
from __future__ import annotations

import json
import queue
import re
import shutil
import subprocess
import threading
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable

from promo_studio import composer, director, lesson_director, llm, styles
from promo_studio.schema import SIZES, Brand, Storyboard

STAGE_LABELS = {
    "queued": "Waiting in queue",
    "planning": "Planning storyboard",
    "voicing": "Recording the voice",
    "animating": "Drawing the Manim scene",
    "composing": "Composing timeline",
    "rendering": "Rendering frames",
    "finishing": "Finishing video",
    "done": "Done",
    "failed": "Failed",
}

_NUM_ERR = re.compile(r'Number "([^"]+)" in "([^"]*)" is not in the source content')


def _friendly_error(exc: Exception, secret: str = "") -> str:
    msg = llm.redact_secret(str(exc), secret)
    if "No LLM configured" in msg:
        return "The planner needs an AI key. Add GEMINI_API_KEY to .env or save your own key in Settings."
    if "429" in msg or "rate limit" in msg.lower() or "quota" in msg.lower():
        return "The AI provider rate limit was reached (429). Wait a minute and try again."
    m = _NUM_ERR.search(msg)
    if m:
        return (
            f"The plan used a number that isn't in your notes ({m.group(1)}). "
            "Edit the scene or add the number to your notes."
        )
    first_line = msg.strip().splitlines()[0] if msg.strip() else exc.__class__.__name__
    return llm.redact_secret(first_line[:240], secret)


def _make_thumb(mp4_path: Path, thumb_path: Path) -> None:
    for ss in ("0.4", "0"):
        p = subprocess.run(
            ["ffmpeg", "-v", "error", "-y", "-ss", ss, "-i", str(mp4_path), "-frames:v", "1", str(thumb_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if p.returncode == 0 and thumb_path.exists() and thumb_path.stat().st_size > 0:
            return
    raise RuntimeError("Could not extract thumbnail frame from rendered MP4.")


class JobManager:
    """Single-worker FIFO job queue for planning and rendering videos."""

    def __init__(self, data_dir: Path, sync: bool = False) -> None:
        self.data_dir = data_dir
        self.sync = sync
        self._lock = threading.Lock()
        self._queue: queue.Queue[tuple[str, Callable[[str], None]]] = queue.Queue()
        self._pending: list[str] = []
        self._worker: threading.Thread | None = None

    @property
    def jobs_dir(self) -> Path:
        p = self.data_dir / "jobs"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def videos_dir(self) -> Path:
        p = self.data_dir / "videos"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def brands_dir(self) -> Path:
        p = self.data_dir / "brands"
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def work_dir(self) -> Path:
        p = self.data_dir / "work"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def _ensure_worker(self) -> None:
        if self.sync:
            return
        with self._lock:
            if self._worker is None or not self._worker.is_alive():
                self._worker = threading.Thread(target=self._run_loop, name="cutroom-worker", daemon=True)
                self._worker.start()

    def _job_path(self, job_id: str) -> Path:
        return self.jobs_dir / f"{job_id}.json"

    def _save_job(self, data: dict[str, Any]) -> None:
        tmp = self._job_path(data["id"]).with_suffix(".tmp")
        tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
        tmp.replace(self._job_path(data["id"]))

    def get(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            p = self._job_path(job_id)
            if not p.exists():
                return None
            data = json.loads(p.read_text(encoding="utf-8"))
            if job_id in self._pending:
                data["queue_position"] = self._pending.index(job_id)
            else:
                data["queue_position"] = 0
            return data

    def _update(self, job_id: str, **fields: Any) -> None:
        with self._lock:
            p = self._job_path(job_id)
            data = json.loads(p.read_text(encoding="utf-8"))
            data.update(fields)
            if "state" in fields and "stage_label" not in fields:
                data["stage_label"] = STAGE_LABELS.get(fields["state"], fields["state"])
            self._save_job(data)

    def _append_log(self, job_id: str, line: str, secret: str = "") -> None:
        clean = llm.redact_secret(str(line), secret)
        with self._lock:
            p = self._job_path(job_id)
            data = json.loads(p.read_text(encoding="utf-8"))
            logs = data.get("logs", [])
            logs.append(clean)
            data["logs"] = logs[-40:]
            self._save_job(data)

    def _enqueue(self, job_type: str, fn: Callable[[str], None], secret: str = "", **extra: Any) -> dict[str, Any]:
        job_id = uuid.uuid4().hex[:12]
        data = {
            "id": job_id,
            "type": job_type,
            "state": "queued",
            "progress": 0.0,
            "queue_position": 0,
            "stage_label": STAGE_LABELS["queued"],
            "storyboard": None,
            "video_id": None,
            "error": None,
            "logs": [],
            "created_at": datetime.now(timezone.utc).isoformat(),
            **extra,
        }
        with self._lock:
            self._pending.append(job_id)
            data["queue_position"] = self._pending.index(job_id)
            self._save_job(data)
        if self.sync:
            self._execute(job_id, fn, secret=secret)
            return self.get(job_id) or data
        self._ensure_worker()
        self._queue.put((job_id, fn, secret))
        return data

    def _execute(self, job_id: str, fn: Callable[[str], None], secret: str = "") -> None:
        try:
            fn(job_id)
        except Exception as exc:
            self._append_log(job_id, f"[error] {exc}", secret=secret)
            self._update(job_id, state="failed", error=_friendly_error(exc, secret=secret))
        finally:
            with self._lock:
                if job_id in self._pending:
                    self._pending.remove(job_id)

    def _run_loop(self) -> None:
        while True:
            job_id, fn, secret = self._queue.get()
            try:
                self._execute(job_id, fn, secret=secret)
            finally:
                self._queue.task_done()

    def enqueue_plan(
        self,
        brand_id: str,
        content: str,
        duration: float,
        fmt: str,
        voice_id: str = "",
        style: str = styles.DEFAULT_STYLE,
        llm_config: llm.LLMConfig | None = None,
        intensity: str = styles.DEFAULT_INTENSITY,
    ) -> dict[str, Any]:
        style_profile = styles.get_style(style)
        inten = styles.get_intensity(intensity)
        secret = llm_config.api_key if llm_config else ""
        try:
            resolved = llm.resolve_config(llm_config)
            used_provider, used_model = resolved.provider, resolved.model
        except llm.LLMError:
            used_provider = (llm_config.provider if llm_config else "") or (llm.provider_name() or "")
            used_model = (llm_config.model if llm_config else "") or ""

        def task(job_id: str) -> None:
            self._update(job_id, state="planning", progress=0.15)
            brand = Brand.load(self.brands_dir / brand_id)

            def on_log(msg: str) -> None:
                self._append_log(job_id, msg, secret=secret)
                if "rewrite" in msg:
                    self._update(job_id, progress=0.25, stage_label=f"Rewriting copy ({style_profile.label})")
                elif "claim check" in msg:
                    self._update(job_id, progress=0.6)
                elif "critic" in msg:
                    self._update(job_id, progress=0.75)
                elif "fixing" in msg:
                    self._update(job_id, progress=0.55)

            sb = director.generate(
                content,
                brand,
                duration=duration,
                fmt=fmt,
                style=style_profile.id,
                log=on_log,
                llm_config=llm_config,
                intensity=inten.id,
            )
            if voice_id:
                sb.voice = voice_id
            self._update(
                job_id,
                state="done",
                progress=1.0,
                storyboard=json.loads(sb.model_dump_json()),
            )

        return self._enqueue(
            "plan",
            task,
            secret=secret,
            style=style_profile.id,
            style_label=style_profile.label,
            intensity=inten.id,
            intensity_label=inten.label,
            llm_provider=used_provider,
            llm_model=used_model,
        )

    def enqueue_plan_lesson(
        self,
        brand_id: str,
        topic: str,
        notes: str = "",
        level: str = "beginner",
        duration: float = 45.0,
        fmt: str = "portrait",
        voice_id: str = "",
        llm_config: llm.LLMConfig | None = None,
        intensity: str = "cinematic",
    ) -> dict[str, Any]:
        inten = styles.get_intensity(intensity)
        secret = llm_config.api_key if llm_config else ""
        try:
            resolved = llm.resolve_config(llm_config)
            used_provider, used_model = resolved.provider, resolved.model
        except llm.LLMError:
            used_provider = (llm_config.provider if llm_config else "") or (llm.provider_name() or "")
            used_model = (llm_config.model if llm_config else "") or ""

        def task(job_id: str) -> None:
            self._update(job_id, state="planning", progress=0.15, stage_label="Planning lesson")
            brand = Brand.load(self.brands_dir / brand_id)

            def on_log(msg: str) -> None:
                self._append_log(job_id, msg, secret=secret)
                if "critic" in msg:
                    self._update(job_id, progress=0.75, stage_label="Auditing accuracy & teaching")
                elif "fixing" in msg:
                    self._update(job_id, progress=0.55, stage_label="Refining lesson storyboard")

            sb, check_log = lesson_director.generate_lesson(
                topic.strip(),
                notes=notes.strip(),
                level=level,
                brand=brand,
                duration=duration,
                fmt=fmt,
                intensity=inten.id,
                voice=voice_id,
                log=on_log,
                llm_config=llm_config,
            )
            self._update(
                job_id,
                state="done",
                progress=1.0,
                storyboard=json.loads(sb.model_dump_json()),
                check_log=check_log,
            )

        return self._enqueue(
            "plan_lesson",
            task,
            secret=secret,
            mode="lesson",
            topic=topic.strip(),
            level=level,
            style="clear",
            style_label="Clear",
            intensity=inten.id,
            intensity_label=inten.label,
            llm_provider=used_provider,
            llm_model=used_model,
        )

    def enqueue_render(
        self,
        brand_id: str,
        sb: Storyboard,
        safe_zone: str = "social",
        style: str | None = None,
        llm_provider: str = "",
        llm_model: str = "",
        intensity: str | None = None,
        fps: int | None = None,
        mode: str = "ad",
        topic: str = "",
        level: str = "",
        check_log: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        sb_copy = Storyboard.model_validate(sb.model_dump())
        style_profile = styles.get_style(style or sb_copy.style)
        sb_copy.style = style_profile.id
        inten = styles.get_intensity(intensity or sb_copy.intensity)
        sb_copy.intensity = inten.id
        if fps:
            sb_copy.fps = fps
        out_fps = composer.resolve_fps(sb_copy, inten.id, fps)

        def task(job_id: str) -> None:
            brand = Brand.load(self.brands_dir / brand_id)
            run_dir = self.work_dir / job_id
            run_dir.mkdir(parents=True, exist_ok=True)
            self._update(job_id, state="voicing", progress=0.05)

            def on_log(msg: str) -> None:
                self._append_log(job_id, msg)
                if msg.startswith("[voice]"):
                    self._update(job_id, state="voicing", progress=0.1)
                elif msg.startswith("[manim]"):
                    self._update(job_id, state="animating", progress=0.25)
                elif msg.startswith("[compose]"):
                    self._update(job_id, state="composing", progress=0.4)

            built = composer.build(
                sb_copy, brand, run_dir, log=on_log, safe_zone=safe_zone, style=style_profile.id,
                intensity=inten.id, fps=out_fps,
            )
            self._update(job_id, state="rendering", progress=0.45)

            def on_progress(frac: float) -> None:
                overall = 0.45 + 0.45 * max(0.0, min(1.0, frac))
                self._update(
                    job_id,
                    state="rendering",
                    progress=round(overall, 4),
                    stage_label=f"Rendering frames {round(frac * 100)}%",
                )

            mp4_tmp = run_dir / f"{sb_copy.format}.mp4"
            composer.render(built, mp4_tmp, quality="looks", log=on_log, progress=on_progress)

            self._update(job_id, state="finishing", progress=0.92)
            W, H = SIZES[sb_copy.format]
            frames_tmp = run_dir / "frames.png"
            thumb_tmp = run_dir / "thumb.jpg"
            composer.contact_sheet(mp4_tmp, built.timeline, frames_tmp, W, H)
            _make_thumb(mp4_tmp, thumb_tmp)

            video_id = uuid.uuid4().hex[:10]
            vid_dir = self.videos_dir / video_id
            vid_dir.mkdir(parents=True, exist_ok=True)
            sb_copy.save(vid_dir / "storyboard.json")
            shutil.copy2(mp4_tmp, vid_dir / "video.mp4")
            shutil.copy2(thumb_tmp, vid_dir / "thumb.jpg")
            shutil.copy2(frames_tmp, vid_dir / "frames.png")
            shutil.copy2(run_dir / "timeline.json", vid_dir / "timeline.json")

            meta = {
                "id": video_id,
                "title": sb_copy.title,
                "mode": mode,
                "topic": topic,
                "level": level,
                "brand": brand_id,
                "brand_name": brand.name,
                "format": sb_copy.format,
                "safe_zone": safe_zone,
                "style": style_profile.id,
                "style_label": style_profile.label,
                "intensity": inten.id,
                "intensity_label": inten.label,
                "fps": out_fps,
                "llm_provider": llm_provider,
                "llm_model": llm_model,
                "check_log": check_log,
                "width": W,
                "height": H,
                "duration": round(built.total, 2),
                "timeline": built.timeline,
                "created_at": datetime.now(timezone.utc).isoformat(),
                "status": "done",
            }
            (vid_dir / "meta.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")
            shutil.rmtree(run_dir, ignore_errors=True)
            self._update(
                job_id,
                state="done",
                progress=1.0,
                video_id=video_id,
                storyboard=json.loads(sb_copy.model_dump_json()),
            )

        return self._enqueue(
            "render",
            task,
            mode=mode,
            topic=topic,
            level=level,
            style=style_profile.id,
            style_label=style_profile.label,
            intensity=inten.id,
            intensity_label=inten.label,
            fps=out_fps,
            llm_provider=llm_provider,
            llm_model=llm_model,
        )
