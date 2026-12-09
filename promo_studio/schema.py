"""Storyboard and brand schemas.

The LLM director outputs a Storyboard (JSON). Every scene picks one type from a
fixed library of designed templates, so the model fills in words and numbers
while the look stays professional and consistent.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Literal, Optional, Union

from pydantic import BaseModel, Field, field_validator, model_validator

from . import styles

Transition = Literal["whip", "zoom", "fade", "cut"]


# ---------------------------------------------------------------- scenes
class _Scene(BaseModel):
    narration: str = Field("", description="Voice-over for this scene. Short, spoken English. Empty = no voice.")
    min_duration: float = Field(0, description="Optional minimum seconds on screen.")
    transition: Transition = Field("whip", description="How this scene enters.")

    @field_validator("narration")
    @classmethod
    def _strip(cls, v: str) -> str:
        return " ".join(v.split())


class Hook(_Scene):
    """Opening 0-3s. Huge kinetic words that stop the scroll."""
    type: Literal["hook"] = "hook"
    lines: list[str] = Field(..., min_length=1, max_length=3, description="1-3 short lines, max ~4 words each.")
    emphasis: list[str] = Field(default_factory=list, description="Words/phrases inside `lines` to colour with the accent.")


class Stat(_Scene):
    """One big number that counts up. The number MUST come from the source content."""
    type: Literal["stat"] = "stat"
    value: float
    decimals: int = 0
    prefix: str = ""
    suffix: str = ""
    label: str = Field(..., description="What the number means, max ~8 words.")
    kicker: str = Field("", description="Small line above the number.")


class Pain(_Scene):
    """Problem list: items appear then get struck through."""
    type: Literal["pain"] = "pain"
    title: str
    items: list[str] = Field(..., min_length=2, max_length=4)
    strike: bool = True


class BrandReveal(_Scene):
    """Logo reveal with a one-line tagline. Usually right after the problem."""
    type: Literal["brand"] = "brand"
    pre: str = Field("Meet", description="Small word before the logo, e.g. 'Meet' / 'Introducing'.")
    tagline: str = ""


class Focus(BaseModel):
    x: float = Field(..., ge=0, le=1)
    y: float = Field(..., ge=0, le=1)
    w: float = Field(..., gt=0, le=1)
    h: float = Field(..., gt=0, le=1)

    @model_validator(mode="after")
    def _inside(self):
        self.w = min(self.w, 1 - self.x)
        self.h = min(self.h, 1 - self.y)
        return self


class Screen(_Scene):
    """Product screenshot in a browser frame. Camera pushes into `focus`, ring + callout."""
    type: Literal["screen"] = "screen"
    asset: str = Field(..., description="File name from the brand's screens/ folder.")
    headline: str = Field(..., description="Benefit, max ~7 words.")
    callout: str = Field("", description="Short label next to the highlighted area, max ~5 words.")
    focus: Optional[Focus] = Field(None, description="Region to zoom into, as fractions of the screenshot.")
    eyebrow: str = Field("", description="Tiny label above headline, e.g. 'For teachers'.")


class FeatureItem(BaseModel):
    icon: Literal["check", "bolt", "chart", "users", "book", "target", "clock", "shield", "spark", "chat", "school", "parent"] = "check"
    title: str
    text: str = ""


class Features(_Scene):
    type: Literal["features"] = "features"
    title: str
    items: list[FeatureItem] = Field(..., min_length=2, max_length=4)


class Chart(_Scene):
    """Animated line or bar chart. Values MUST come from the source content."""
    type: Literal["chart"] = "chart"
    kind: Literal["line", "bar"] = "line"
    headline: str
    labels: list[str] = Field(..., min_length=2, max_length=8)
    values: list[float] = Field(..., min_length=2, max_length=8)
    unit: str = ""

    @model_validator(mode="after")
    def _same_len(self):
        if len(self.labels) != len(self.values):
            raise ValueError("labels and values must have the same length")
        return self


class ManimScene(_Scene):
    """3Blue1Brown-style concept animation rendered with Manim.

    template="flow": steps animate as a connected pipeline (no code needed).
    template="custom": a coder agent writes Manim code from `brief` (needs an LLM).
    """
    type: Literal["manim"] = "manim"
    template: Literal["flow", "custom"] = "flow"
    title: str = ""
    steps: list[str] = Field(default_factory=list, max_length=5)
    brief: str = ""
    code: str = Field("", description="Filled in by the coder agent for template=custom.")

    @model_validator(mode="after")
    def _check(self):
        if self.template == "flow" and len(self.steps) < 2:
            raise ValueError("flow template needs 2-5 steps")
        if self.template == "custom" and not (self.brief or self.code):
            raise ValueError("custom template needs a brief")
        return self


class CTA(_Scene):
    type: Literal["cta"] = "cta"
    headline: str
    sub: str = ""
    button: str = ""
    url: str = ""


Scene = Annotated[
    Union[Hook, Stat, Pain, BrandReveal, Screen, Features, Chart, ManimScene, CTA],
    Field(discriminator="type"),
]

Format = Literal["portrait", "landscape", "square"]
SIZES = {"portrait": (1080, 1920), "landscape": (1920, 1080), "square": (1080, 1080)}


class Storyboard(BaseModel):
    title: str
    format: Format = "portrait"
    style: str = Field(styles.DEFAULT_STYLE, description="Copy and visual style id (as_written, clear, witty, story).")
    intensity: str = Field(styles.DEFAULT_INTENSITY, description="Motion intensity: calm, standard or cinematic.")
    fps: Optional[Literal[30, 60]] = Field(None, description="Frame rate; empty = intensity default (cinematic 60, else 30).")
    voice: str = Field("", description="Kokoro voice id; empty = brand default.")
    speed: float = Field(1.05, ge=0.7, le=1.4)
    captions: bool = True
    music: str = Field("auto", description="'auto' (generated bed), 'none', or a file in the brand's music/ folder.")
    scenes: list[Scene] = Field(..., min_length=3, max_length=12)

    @field_validator("style")
    @classmethod
    def _valid_style(cls, v: str) -> str:
        return styles.get_style(v).id

    @field_validator("intensity")
    @classmethod
    def _valid_intensity(cls, v: str) -> str:
        return styles.get_intensity(v).id

    @model_validator(mode="after")
    def _shape(self):
        if self.scenes[-1].type != "cta":
            raise ValueError("the last scene must be a 'cta'")
        return self

    @classmethod
    def load(cls, path: str | Path) -> "Storyboard":
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))

    def save(self, path: str | Path) -> None:
        Path(path).write_text(self.model_dump_json(indent=2), encoding="utf-8")


# ---------------------------------------------------------------- brand
class Colors(BaseModel):
    bg: str = "#F4F7FF"        # page background
    bg2: str = "#E6EEFF"       # gradient partner / blobs
    ink: str = "#0B1B44"       # main text
    muted: str = "#5B6B8C"     # secondary text
    primary: str = "#2F6FED"   # brand main
    accent: str = "#8BD450"    # highlight words, rings
    accent2: str = "#3FB6A8"   # second accent
    card: str = "#FFFFFF"
    danger: str = "#E5484D"


class Brand(BaseModel):
    name: str
    url: str = ""
    theme: Literal["light", "dark"] = "light"
    colors: Colors = Colors()
    font_display: str = "outfit"
    font_body: str = "inter"
    logo: str = "logo.png"
    mark: str = ""
    voice: str = "af_heart"
    pronounce: dict[str, str] = Field(default_factory=dict, description="Name -> IPA for words the voice says wrong, e.g. {'Jugnu': 'dʒˈʊɡnuː'}")
    tone: str = "Confident, warm, simple English. No hype words."
    audience: str = ""
    facts: list[str] = Field(default_factory=list, description="Approved claims the director may use.")
    screens: dict[str, str] = Field(default_factory=dict, description="screens/ file -> what it shows (+ notable regions)")

    root: Path = Field(Path("."), exclude=True)

    @classmethod
    def load(cls, folder: str | Path) -> "Brand":
        folder = Path(folder)
        b = cls.model_validate_json((folder / "brand.json").read_text(encoding="utf-8"))
        b.root = folder
        return b


def storyboard_json_schema() -> str:
    return json.dumps(Storyboard.model_json_schema(), indent=1)
