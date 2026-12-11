"""promo-studio command line.

  python -m promo_studio make   --brand brands/jugnu --content examples/jugnu/content.md --duration 35
  python -m promo_studio plan   --brand brands/jugnu --content examples/jugnu/content.md   # storyboard only
  python -m promo_studio render --brand brands/jugnu --storyboard examples/jugnu/storyboard.json
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import composer, director, lesson_director, llm, styles
from .schema import SIZES, Brand, Storyboard


def _read_content(arg: str) -> str:
    p = Path(arg)
    return p.read_text(encoding="utf-8") if p.exists() else arg


def _review(sheet: Path, sb: Storyboard) -> dict:
    """Vision QA: an LLM looks at one frame per scene and lists visual problems."""
    sys_p = ("You are a senior motion designer doing QA on frames from a short marketing video (one frame per scene, "
             "left to right). List only real visual problems: overlapping or cut-off text, unreadable text, empty or "
             "broken frames, bad contrast, off-brand looks. Return JSON {\"ok\": bool, \"problems\": [\"scene N: ...\"]}.")
    reply = llm.complete(sys_p, "Storyboard:\n" + sb.model_dump_json(indent=1), images=[sheet], max_tokens=1500)
    return llm.extract_json(reply)


def run(args) -> int:
    t_start = time.time()
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if args.cmd == "learn-test":
        built = composer.build_learn_test(args.template, out, duration=args.duration if args.duration != 35 else 9.0, fps=args.fps or 30)
        mp4 = composer.render(built, out / "portrait.mp4", quality=args.quality)
        W, H = SIZES["portrait"]
        sheet = composer.contact_sheet(mp4, built.timeline, out / "portrait_frames.png", W, H)
        print(f"[done] {mp4}  ({built.total:.1f}s video, rendered in {time.time() - t_start:.1f}s)")
        print(f"[done] review frames -> {sheet}")
        return 0

    if args.cmd == "make-lesson":
        brand_path = args.brand or "brands/kaelybr"
        brand = Brand.load(brand_path)
        notes_text = _read_content(args.notes) if args.notes else ""
        fmt = args.format or "portrait"
        inten_id = args.intensity or "cinematic"
        sb, check_log = lesson_director.generate_lesson(
            args.topic,
            notes=notes_text,
            level=args.level,
            brand=brand,
            duration=args.duration,
            fmt=fmt,
            intensity=inten_id,
            rounds=args.rounds,
            critic=not args.no_critic,
        )
        if args.fps:
            sb.fps = args.fps
        sb.save(out / "storyboard.json")
        print(f"[lesson] storyboard -> {out / 'storyboard.json'}")
        fps = composer.resolve_fps(sb, sb.intensity, args.fps)
        built = composer.build(
            sb, brand, out, no_voice=args.no_voice, safe_zone=args.safe_zone,
            style=sb.style, intensity=sb.intensity, fps=fps, quality=args.quality,
        )
        band_res = None
        if composer.find_headless_chrome():
            band_res = composer.check_learn_bands(built)
            check_log["band_audit"] = band_res
            print(f"[lesson] learn bands ok={band_res.get('ok')} violations={len(band_res.get('violations', []))}")
        (out / "check_log.json").write_text(json.dumps(check_log, indent=1), encoding="utf-8")
        mp4 = composer.render(built, out / f"{sb.format}.mp4", quality=args.quality)
        W, H = SIZES[sb.format]
        sheet = composer.contact_sheet(mp4, built.timeline, out / f"{sb.format}_frames.png", W, H)
        print(f"[done] {mp4}  ({built.total:.1f}s video, built in {time.time() - t_start:.0f}s)")
        print(f"[done] check log -> {out / 'check_log.json'}")
        print(f"[done] review frames -> {sheet}")
        return 0

    brand = Brand.load(args.brand)

    if args.storyboard:
        sb = Storyboard.load(args.storyboard)
        if args.format:
            sb.format = args.format
    else:
        source = _read_content(args.content)
        sb = director.generate(source, brand, duration=args.duration, fmt=args.format or "portrait",
                               style=args.style or styles.DEFAULT_STYLE, rounds=args.rounds, critic=not args.no_critic,
                               intensity=args.intensity or styles.DEFAULT_INTENSITY)
    if args.style and args.storyboard:
        sb.style = styles.get_style(args.style).id
    if args.intensity:
        sb.intensity = styles.get_intensity(args.intensity).id
    if args.fps:
        sb.fps = args.fps
    sb.save(out / "storyboard.json")
    print(f"[plan] storyboard -> {out / 'storyboard.json'}")
    if args.cmd == "plan":
        return 0

    fps = composer.resolve_fps(sb, sb.intensity, args.fps)
    if fps == 60:
        print("[warn] 60 fps: rendering takes roughly twice as long as 30 fps.")
    built = composer.build(sb, brand, out, no_voice=args.no_voice, safe_zone=args.safe_zone,
                           style=args.style or sb.style, intensity=sb.intensity, fps=fps, quality=args.quality)
    if args.check:
        res = composer.check(built)
        (out / "check.json").write_text(json.dumps(res, indent=1), encoding="utf-8")
        print(f"[check] status={res.get('status', res.get('ok', '?'))} -> {out / 'check.json'}")
    mp4 = composer.render(built, out / f"{sb.format}.mp4", quality=args.quality)
    W, H = SIZES[sb.format]
    sheet = composer.contact_sheet(mp4, built.timeline, out / f"{sb.format}_frames.png", W, H)
    print(f"[done] {mp4}  ({built.total:.1f}s video, built in {time.time() - t_start:.0f}s)")
    print(f"[done] review frames -> {sheet}")
    if args.review and llm.available():
        rev = _review(sheet, sb)
        (out / "review.json").write_text(json.dumps(rev, indent=1), encoding="utf-8")
        print("[review] " + ("OK" if rev.get("ok") else "; ".join(rev.get("problems", []))))
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="promo_studio", description="Content in -> marketing short out.")
    ap.add_argument("cmd", choices=["make", "plan", "render", "learn-test", "make-lesson"])
    ap.add_argument("--brand", help="brand folder (brand.json, logo, screens/)")
    ap.add_argument("--template", default="tower_com", help="learn 3D template id for learn-test")
    ap.add_argument("--topic", help="lesson topic for make-lesson")
    ap.add_argument("--notes", help="optional lesson notes text or file path for make-lesson")
    ap.add_argument("--level", default="beginner", choices=["beginner", "intermediate"],
                    help="lesson audience level for make-lesson")
    ap.add_argument("--content", help="text or a file with the product content")
    ap.add_argument("--storyboard", help="skip the director and render this storyboard JSON")
    ap.add_argument("--duration", type=float, default=35)
    ap.add_argument("--format", choices=["portrait", "landscape", "square"])
    ap.add_argument("--style", choices=list(styles.STYLES.keys()), default=None,
                    help="copy and visual style (as_written, clear, witty, story)")
    ap.add_argument("--intensity", choices=list(styles.INTENSITIES.keys()), default=None,
                    help="motion intensity: calm (toned down), standard (default), cinematic")
    ap.add_argument("--fps", type=int, choices=[30, 60], default=None,
                    help="frame rate (default 30; cinematic defaults to 60). 60 fps renders take ~2x longer.")
    ap.add_argument("--out", default="out/run")
    ap.add_argument("--quality", default="looks", choices=["draft", "looks", "delivery"])
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--no-critic", action="store_true")
    ap.add_argument("--no-voice", action="store_true", help="silent preview (no TTS)")
    ap.add_argument("--safe-zone", default="social", choices=["social", "full"],
                    help="social: keep text clear of TikTok/Reels/Shorts UI; full: LinkedIn/web/ads")
    ap.add_argument("--check", action="store_true", help="run HyperFrames layout/contrast check before rendering")
    ap.add_argument("--review", action="store_true", help="vision-LLM QA of the rendered frames")
    args = ap.parse_args(argv)
    if args.cmd in ("make", "plan", "render") and not args.brand:
        ap.error(f"{args.cmd} needs --brand")
    if args.cmd in ("make", "plan") and not (args.content or args.storyboard):
        ap.error("make/plan need --content (or --storyboard)")
    if args.cmd == "render" and not args.storyboard:
        ap.error("render needs --storyboard")
    if args.cmd == "make-lesson" and not args.topic:
        ap.error("make-lesson needs --topic")
    return run(args)


if __name__ == "__main__":
    sys.exit(main())
