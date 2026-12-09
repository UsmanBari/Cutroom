"""Output styles: copy profiles + visual presets.

Adding a new style means adding one StyleProfile entry to STYLES and one
prompts/style_<id>.md file — no changes to the director are needed.
"""
from __future__ import annotations

from dataclasses import dataclass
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
        voice_speed=1.02,
        default_transition="cut",
        transition_dur=0.35,
        caption_scale=0.98,
        caption_anim="slide",
        hook_scale=0.94,
        duration_mult=0.96,
        music_level=0.35,
        duck_to=0.14,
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
        voice_speed=1.05,
        default_transition="whip",
        transition_dur=0.45,
        caption_scale=1.0,
        caption_anim="pop",
        hook_scale=1.0,
        duration_mult=1.0,
        music_level=0.55,
        duck_to=0.22,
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
        voice_speed=1.12,
        default_transition="whip",
        transition_dur=0.32,
        caption_scale=1.08,
        caption_anim="pop",
        hook_scale=1.08,
        duration_mult=0.88,
        music_level=0.68,
        duck_to=0.28,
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
        voice_speed=0.98,
        default_transition="fade",
        transition_dur=0.6,
        caption_scale=0.96,
        caption_anim="fade",
        hook_scale=0.96,
        duration_mult=1.08,
        music_level=0.45,
        duck_to=0.16,
    ),
}

DEFAULT_STYLE = "clear"


def get_style(style_id: str | None) -> StyleProfile:
    key = (style_id or DEFAULT_STYLE).strip().lower()
    if key not in STYLES:
        raise ValueError(f"Unknown style '{style_id}'. Choose one of: {', '.join(STYLES)}")
    return STYLES[key]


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
