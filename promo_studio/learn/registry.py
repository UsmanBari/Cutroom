"""Python mirror of Cutroom Learn templates + safe expression + KaTeX validation."""
from __future__ import annotations

import ast
import json
import operator
import subprocess
from pathlib import Path
from typing import Any

LEARN_DIR = Path(__file__).resolve().parent
ROOT = LEARN_DIR.parent.parent
TEMPLATES_DIR = LEARN_DIR / "templates"
MANIM_DIR = LEARN_DIR / "manim"

_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
}
_UNARYOPS = {
    ast.UAdd: operator.pos,
    ast.USub: operator.neg,
    ast.Not: operator.not_,
}
_CMPOPS = {
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
}

# Fixed vertical portrait layout bands (y_top, y_bottom in 1080x1920 pixels).
LEARN_BANDS = {
    "full": {
        "top_card": (180, 800),
        "subject": (820, 1520),
        "caption": (1530, 1760),
        "hud": (1780, 1860),
        "margin": (72, 72),
    },
    "social": {
        "top_card": (220, 740),
        "subject": (760, 1260),
        "caption": (1275, 1445),
        "hud": (1460, 1525),
        "margin": (96, 168),
    },
}


class SafeExprError(ValueError):
    """Raised when a signal expression is unsafe or invalid."""


def validate_expr(expr: str, allowed_vars: set[str] | None = None) -> ast.Expression:
    if not isinstance(expr, str) or not expr.strip():
        raise SafeExprError("Expression must be a non-empty string.")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise SafeExprError(f"Invalid expression syntax '{expr}': {exc}") from exc

    allowed_nodes = (
        ast.Expression,
        ast.BoolOp,
        ast.And,
        ast.Or,
        ast.UnaryOp,
        ast.UAdd,
        ast.USub,
        ast.Not,
        ast.BinOp,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
        ast.Compare,
        ast.Lt,
        ast.LtE,
        ast.Gt,
        ast.GtE,
        ast.Eq,
        ast.NotEq,
        ast.Name,
        ast.Load,
        ast.Constant,
    )
    for node in ast.walk(tree):
        if not isinstance(node, allowed_nodes):
            raise SafeExprError(f"Disallowed construct '{type(node).__name__}' in '{expr}'.")
        if isinstance(node, ast.Name):
            if node.id.startswith("_"):
                raise SafeExprError(f"Disallowed identifier '{node.id}' in '{expr}'.")
            if allowed_vars is not None and node.id not in allowed_vars:
                raise SafeExprError(f"Unknown signal '{node.id}' in '{expr}'. Allowed: {sorted(allowed_vars)}")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float, bool)):
            raise SafeExprError(f"Only numeric/boolean constants allowed in '{expr}'.")
    return tree


def safe_eval_expr(expr: str, env: dict[str, float | int | bool], allowed_vars: set[str] | None = None) -> float | bool:
    """Evaluate a pure signal expression without Python eval()."""
    tree = validate_expr(expr, allowed_vars=allowed_vars if allowed_vars is not None else set(env.keys()))

    def _eval(node: ast.AST) -> Any:
        if isinstance(node, ast.Expression):
            return _eval(node.body)
        if isinstance(node, ast.Constant):
            return node.value
        if isinstance(node, ast.Name):
            return env[node.id]
        if isinstance(node, ast.UnaryOp):
            return _UNARYOPS[type(node.op)](_eval(node.operand))
        if isinstance(node, ast.BinOp):
            return _BINOPS[type(node.op)](_eval(node.left), _eval(node.right))
        if isinstance(node, ast.BoolOp):
            if isinstance(node.op, ast.And):
                res = True
                for v in node.values:
                    res = res and bool(_eval(v))
                return res
            res = False
            for v in node.values:
                res = res or bool(_eval(v))
            return res
        if isinstance(node, ast.Compare):
            left = _eval(node.left)
            for op, comp in zip(node.ops, node.comparators):
                right = _eval(comp)
                if not _CMPOPS[type(op)](left, right):
                    return False
                left = right
            return True
        raise SafeExprError(f"Unsupported node: {type(node).__name__}")

    return _eval(tree)


def validate_katex(latex: str) -> None:
    """Run Node KaTeX compiler in strict mode to verify LaTeX renders without error."""
    if not isinstance(latex, str) or not latex.strip():
        raise ValueError("LaTeX expression cannot be empty.")
    script = (
        "const path = require('path');"
        "const katex = require(path.resolve(process.cwd(), 'node_modules/katex'));"
        "try {"
        "  katex.renderToString(process.argv[1], { throwOnError: true, strict: false });"
        "} catch (e) { console.error(e.message || String(e)); process.exit(1); }"
    )
    proc = subprocess.run(["node", "-e", script, latex], capture_output=True, text=True, cwd=ROOT)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout).strip()
        raise ValueError(f"KaTeX error in '{latex}': {err}")


def list_templates() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if TEMPLATES_DIR.exists():
        for p in sorted(TEMPLATES_DIR.glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            out[data["id"]] = data
    return out


def get_template(template_id: str) -> dict[str, Any]:
    templates = list_templates()
    if template_id not in templates:
        raise KeyError(f"Unknown Learn template '{template_id}'. Available: {', '.join(sorted(templates)) or '(none)'}")
    return templates[template_id]


def validate_params(template_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate and apply defaults from a template JSON manifest."""
    manifest = get_template(template_id)
    specs = manifest.get("params", {})
    unknown = set(params.keys()) - set(specs.keys())
    if unknown:
        raise ValueError(f"Unknown param(s) for '{template_id}': {', '.join(sorted(unknown))}")
    cleaned: dict[str, Any] = {}
    for name, spec in specs.items():
        if name not in params:
            cleaned[name] = spec.get("default")
            continue
        raw = params[name]
        ptype = spec.get("type", "float")
        if ptype == "int":
            if isinstance(raw, bool) or not isinstance(raw, (int, float)) or int(raw) != float(raw):
                raise ValueError(f"Param '{name}' on '{template_id}' must be an int, got {raw!r}.")
            val: Any = int(raw)
        elif ptype == "float":
            if isinstance(raw, bool) or not isinstance(raw, (int, float)):
                raise ValueError(f"Param '{name}' on '{template_id}' must be numeric, got {raw!r}.")
            val = float(raw)
        elif ptype == "string":
            val = str(raw)
        else:
            val = raw
        if isinstance(val, (int, float)):
            if "min" in spec and val < spec["min"]:
                raise ValueError(f"Param '{name}'={val} is below minimum {spec['min']} for '{template_id}'.")
            if "max" in spec and val > spec["max"]:
                raise ValueError(f"Param '{name}'={val} exceeds maximum {spec['max']} for '{template_id}'.")
        cleaned[name] = val
    return cleaned


def template_catalogue_text() -> str:
    """Readable prompt catalogue derived strictly from template JSON manifests."""
    templates = list_templates()
    if not templates:
        return "(none)"
    blocks = []
    for tid, m in templates.items():
        p_lines = [
            f"  - `{k}` ({v.get('type')}, {v.get('min')}..{v.get('max')}, default={v.get('default')} {v.get('unit','')}): {v.get('description','')}"
            for k, v in m.get("params", {}).items()
        ]
        blocks.append(
            f"### `{tid}` — {m.get('title')}\n"
            f"{m.get('description', '')}\n"
            f"Params:\n" + "\n".join(p_lines) + "\n"
            f"Signals: {', '.join(m.get('signals', []))}\n"
            f"Events: {', '.join(m.get('events', []))}\n"
            f"Cameras: {', '.join(m.get('camera', []))}"
        )
    return "\n\n".join(blocks)
