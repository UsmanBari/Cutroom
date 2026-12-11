"""Output styles: copy profiles + visual presets.

Adding a new style means adding one StyleProfile entry to STYLES and one
prompts/style_<id>.md file — no changes to the director are needed.
"""
from __future__ import annotations

from dataclasses import dataclass, replace
from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"


@dataclass(frozen=True)
class StyleProfile:
    id: str
    label: str
    description: str
    prompt_file: str
    rewrite: bool
    words_per_scene: str
    hook_rules: str
    preferred_mix: str
    preferred_order: str
    # Phase 2 visual presets
    voice_speed: float = 1.05
    default_transition: str = "whip"
    transition_dur: float = 0.45
    caption_scale: float = 1.0
    caption_anim: str = "pop"
    hook_scale: float = 1.0
    duration_mult: float = 1.0
    music_level: float = 0.55
    duck_to: float = 0.22
    music_mood: str = "curious"

    def prompt_text(self) -> str:
        return (PROMPTS_DIR / self.prompt_file).read_text(encoding="utf-8")


STYLES: dict[str, StyleProfile] = {
    "as_written": StyleProfile(
        id="as_written",
        label="As written",
        description="Your exact wording, split into scenes without rewriting.",
        prompt_file="style_as_written.md",
        rewrite=False,
        words_per_scene="Use the user's exact sentences verbatim, split cleanly across scenes.",
        hook_rules="Pick a short 1-3 line phrase taken directly from the opening or key line of the source.",
        preferred_mix="pain, brand, screen, features, stat, chart, cta",
        preferred_order="hook -> problem/context -> reveal -> proof/screens -> cta",
        voice_speed=1.06,
        default_transition="cut",
        transition_dur=0.35,
        caption_scale=0.98,
        caption_anim="slide",
        hook_scale=0.94,
        duration_mult=0.96,
        music_level=0.35,
        duck_to=0.14,
        music_mood="curious",
    ),
    "clear": StyleProfile(
        id="clear",
        label="Clear",
        description="Plain, direct language with calm pacing.",
        prompt_file="style_clear.md",
        rewrite=True,
        words_per_scene="8-16 words per scene, plain everyday English, zero fluff.",
        hook_rules="Direct question or concrete statement, 1-3 short lines, max ~4 words per line.",
        preferred_mix="hook, pain, brand, manim or screen, features, cta",
        preferred_order="hook -> problem -> brand -> how it works / screens -> features -> cta",
        voice_speed=1.11,
        default_transition="whip",
        transition_dur=0.45,
        caption_scale=1.0,
        caption_anim="pop",
        hook_scale=1.0,
        duration_mult=1.0,
        music_level=0.55,
        duck_to=0.22,
        music_mood="curious",
    ),
    "witty": StyleProfile(
        id="witty",
        label="Witty",
        description="Punchy hook, sharp short lines, and light wordplay.",
        prompt_file="style_witty.md",
        rewrite=True,
        words_per_scene="5-12 crisp words per scene. Short sentences, rhythmic contrast, memorable tagline.",
        hook_rules="Scroll-stopping pattern interrupt or clever contrast, 1-3 punchy lines, max ~4 words per line.",
        preferred_mix="hook, pain, brand, screen, stat or features, cta",
        preferred_order="hook -> sharp pain -> punchy reveal -> quick proof -> snappy cta",
        voice_speed=1.16,
        default_transition="whip",
        transition_dur=0.32,
        caption_scale=1.08,
        caption_anim="pop",
        hook_scale=1.08,
        duration_mult=0.88,
        music_level=0.68,
        duck_to=0.28,
        music_mood="upbeat",
    ),
    "story": StyleProfile(
        id="story",
        label="Story",
        description="A relatable arc: tension, the turn, and the resolution.",
        prompt_file="style_story.md",
        rewrite=True,
        words_per_scene="10-18 conversational words per scene, flowing from one beat into the next.",
        hook_rules="Relatable moment or human tension in 1-3 short lines, max ~4 words per line.",
        preferred_mix="hook, pain, brand, manim, screen, cta",
        preferred_order="hook (relatable moment) -> pain (escalation) -> brand (the turn) -> proof (resolution) -> cta",
        voice_speed=1.08,
        default_transition="fade",
        transition_dur=0.6,
        caption_scale=0.96,
        caption_anim="fade",
        hook_scale=0.96,
        duration_mult=1.08,
        music_level=0.45,
        duck_to=0.16,
        music_mood="cinematic",
    ),
}

DEFAULT_STYLE = "clear"


def get_style(style_id: str | None) -> StyleProfile:
    key = (style_id or DEFAULT_STYLE).strip().lower()
    if key not in STYLES:
        raise ValueError(f"Unknown style '{style_id}'. Choose one of: {', '.join(STYLES)}")
    return STYLES[key]


# ---------------------------------------------------------------- intensity
# A second axis, independent of copy style. A rendered video uses style x intensity.
# `standard` is a no-op so existing videos look exactly as before.


@dataclass(frozen=True)
class IntensityProfile:
    id: str
    label: str
    description: str
    duration_mult: float = 1.0      # multiplies the style's scene holds
    transition_mult: float = 1.0    # multiplies the style's transition length
    music_mult: float = 1.0         # multiplies the style's music level
    default_transition: str = ""    # "" = keep the style's own default
    atmosphere: str = "default"     # off | default | grid | full (grid + particles + vignette)
    kinetic_effects: tuple[str, ...] = ("reveal", "strike", "outline", "split", "scramble")
    perspective: bool = False       # simple 3D tilt on ui compositions
    hud_default: bool = False       # planner adds a chapter HUD by default
    fps: int = 30
    planner_note: str = ""


INTENSITIES: dict[str, IntensityProfile] = {
    "calm": IntensityProfile(
        id="calm",
        label="Calm",
        description="Fewer effects, slower transitions and longer holds.",
        duration_mult=1.12,
        transition_mult=1.35,
        music_mult=0.7,
        default_transition="fade",
        atmosphere="off",
        kinetic_effects=("reveal", "strike"),
        planner_note=("Calm intensity: fewer, longer scenes. Kinetic scenes may only use effect "
                      "'reveal' or 'strike'. No chaos scene unless it really helps. No chapter HUD."),
    ),
    "standard": IntensityProfile(
        id="standard",
        label="Standard",
        description="Today's look: clean motion with a few accents.",
        planner_note="Standard intensity: use new scene types only where they clearly fit.",
    ),
    "cinematic": IntensityProfile(
        id="cinematic",
        label="Cinematic",
        description="Kinetic type, particles, chapter markers and 60 fps.",
        duration_mult=0.94,
        transition_mult=0.8,
        music_mult=1.1,
        default_transition="zoom",
        atmosphere="full",
        perspective=True,
        hud_default=True,
        fps=60,
        planner_note=("Cinematic intensity: build a short argument with kinetic type, ui mockups, a chaos "
                      "scene and a closing statement. Add a chapter HUD (3-4 chapters)."),
    ),
}

DEFAULT_INTENSITY = "standard"


def get_intensity(intensity_id: str | None) -> IntensityProfile:
    key = (intensity_id or DEFAULT_INTENSITY).strip().lower()
    if key not in INTENSITIES:
        raise ValueError(f"Unknown intensity '{intensity_id}'. Choose one of: {', '.join(INTENSITIES)}")
    return INTENSITIES[key]


def combine(style_id: str | None, intensity_id: str | None) -> StyleProfile:
    """Style x intensity -> one effective profile (standard returns the style unchanged)."""
    st = get_style(style_id)
    it = get_intensity(intensity_id)
    if it.id == "standard":
        return st
    trans = st.default_transition
    if it.default_transition and st.default_transition in ("whip", "zoom"):
        trans = it.default_transition
    return replace(
        st,
        duration_mult=round(st.duration_mult * it.duration_mult, 3),
        transition_dur=round(st.transition_dur * it.transition_mult, 3),
        music_level=round(min(1.0, st.music_level * it.music_mult), 3),
        default_transition=trans,
        caption_anim="fade" if it.id == "calm" else st.caption_anim,
    )


def list_intensities() -> list[dict]:
    return [{"id": i.id, "label": i.label, "description": i.description, "fps": i.fps} for i in INTENSITIES.values()]


def list_styles() -> list[dict]:
    return [
        {
            "id": s.id,
            "label": s.label,
            "description": s.description,
            "voice_speed": s.voice_speed,
            "default_transition": s.default_transition,
            "duration_mult": s.duration_mult,
        }
        for s in STYLES.values()
    ]
