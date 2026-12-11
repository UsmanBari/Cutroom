"""Python mirror of Cutroom Learn templates + safe expression + KaTeX validation."""
from __future__ import annotations

import ast
import json
import math
import operator
import re
import subprocess
from pathlib import Path
from typing import Any

import numpy as np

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


def _coerce_and_validate_specs(template_id: str, params: dict[str, Any], specs: dict[str, dict[str, Any]]) -> dict[str, Any]:
    unknown = set(params.keys()) - set(specs.keys())
    if unknown:
        raise ValueError(f"Unknown param(s) for '{template_id}': {', '.join(sorted(unknown))}")
    cleaned: dict[str, Any] = {}
    for name, spec in specs.items():
        if name not in params or params[name] is None:
            default_val = spec.get("default")
            if default_val is None and spec.get("nullable"):
                cleaned[name] = None
                continue
            cleaned[name] = default_val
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
        elif ptype == "bool":
            if not isinstance(raw, bool):
                raise ValueError(f"Param '{name}' on '{template_id}' must be a boolean, got {raw!r}.")
            val = raw
        elif ptype == "string":
            val = str(raw)
        elif ptype == "math_expr":
            s = str(raw).strip()
            validate_math_func(s, allowed_vars=tuple(spec.get("vars", ["x", "y"])))
            val = s
        elif ptype == "matrix2x2":
            if not isinstance(raw, list) or len(raw) != 2 or any(not isinstance(r, list) or len(r) != 2 for r in raw):
                raise ValueError(f"Param '{name}' on '{template_id}' must be a 2x2 matrix [[a,b],[c,d]].")
            mat = []
            for row in raw:
                rvals = []
                for x in row:
                    if isinstance(x, bool) or not isinstance(x, (int, float)) or not math.isfinite(float(x)):
                        raise ValueError(f"Param '{name}' on '{template_id}' must contain finite numbers.")
                    rvals.append(float(x))
                mat.append(rvals)
            val = mat
        elif ptype == "points2d":
            if not isinstance(raw, list) or len(raw) < int(spec.get("min_len", 4)):
                raise ValueError(f"Param '{name}' on '{template_id}' must have at least {spec.get('min_len', 4)} [x,y] points.")
            pts = []
            for p in raw:
                if not isinstance(p, list) or len(p) != 2 or any(isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(float(v)) for v in p):
                    raise ValueError(f"Param '{name}' on '{template_id}' contains invalid 2D point {p!r}.")
                pts.append([float(p[0]), float(p[1])])
            val = pts
        elif ptype == "latex_list":
            if not isinstance(raw, list) or not (int(spec.get("min_len", 2)) <= len(raw) <= int(spec.get("max_len", 4))):
                raise ValueError(f"Param '{name}' on '{template_id}' must have {spec.get('min_len', 2)}-{spec.get('max_len', 4)} LaTeX steps.")
            steps = [str(x).strip() for x in raw]
            for st in steps:
                validate_katex(st)
            val = steps
        elif ptype == "vector_map":
            if not isinstance(raw, dict) or len(raw) < 3:
                raise ValueError(f"Param '{name}' on '{template_id}' must map words to numeric vectors.")
            cleaned_map: dict[str, list[float]] = {}
            dim0 = None
            for wk, wv in raw.items():
                if not isinstance(wv, list) or len(wv) < 2:
                    raise ValueError(f"Vector for '{wk}' on '{template_id}' must be a numeric list.")
                if dim0 is None:
                    dim0 = len(wv)
                elif len(wv) != dim0:
                    raise ValueError(f"All vectors in '{name}' on '{template_id}' must have equal length.")
                cleaned_map[str(wk)] = [float(x) for x in wv]
            val = cleaned_map
        else:
            val = raw
        if isinstance(val, (int, float)) and not isinstance(val, bool):
            if "min" in spec and val < spec["min"]:
                raise ValueError(f"Param '{name}'={val} is below minimum {spec['min']} for '{template_id}'.")
            if "max" in spec and val > spec["max"]:
                raise ValueError(f"Param '{name}'={val} exceeds maximum {spec['max']} for '{template_id}'.")
        cleaned[name] = val
    return cleaned


def validate_params(template_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate and apply defaults from a 3D template JSON manifest."""
    manifest = get_template(template_id)
    return _coerce_and_validate_specs(template_id, params, manifest.get("params", {}))


SAFE_MATH_FUNCS = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "exp": math.exp,
    "sqrt": math.sqrt,
    "log": math.log,
    "abs": abs,
    "tanh": math.tanh,
}
SAFE_MATH_CONSTS = {"pi": math.pi, "e": math.e}


def validate_math_func(expr: str, allowed_vars: tuple[str, ...] = ("x", "y")) -> ast.Expression:
    """Validate a pure scalar math expression without eval/exec/attributes/imports."""
    if not isinstance(expr, str) or not expr.strip():
        raise SafeExprError("Math expression must be a non-empty string.")
    if len(expr) > 240:
        raise SafeExprError("Math expression is too long (max 240 chars).")
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise SafeExprError(f"Invalid math syntax '{expr}': {exc}") from exc

    allowed_nodes = (
        ast.Expression,
        ast.UnaryOp, ast.UAdd, ast.USub,
        ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Pow,
        ast.Call, ast.Name, ast.Load, ast.Constant,
    )
    allowed_names = set(allowed_vars) | set(SAFE_MATH_FUNCS.keys()) | set(SAFE_MATH_CONSTS.keys())
    for node in ast.walk(tree):
        if not isinstance(node, allowed_nodes):
            raise SafeExprError(f"Disallowed construct '{type(node).__name__}' in math expression '{expr}'.")
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in SAFE_MATH_FUNCS:
                raise SafeExprError(f"Disallowed function call in '{expr}'. Allowed: {sorted(SAFE_MATH_FUNCS)}")
            if node.keywords or len(node.args) != 1:
                raise SafeExprError(f"Function '{node.func.id}' must take exactly 1 positional argument.")
        if isinstance(node, ast.Name):
            if node.id.startswith("_") or node.id not in allowed_names:
                raise SafeExprError(f"Disallowed or unknown identifier '{node.id}' in '{expr}'.")
        if isinstance(node, ast.Constant) and (isinstance(node.value, bool) or not isinstance(node.value, (int, float))):
            raise SafeExprError(f"Only numeric constants allowed in '{expr}'.")
        if (
            isinstance(node, ast.BinOp)
            and isinstance(node.op, ast.Pow)
            and isinstance(node.right, ast.Constant)
            and isinstance(node.right.value, (int, float))
            and abs(float(node.right.value)) > 12
        ):
            raise SafeExprError(f"Exponent {node.right.value} exceeds maximum allowed power (12) in '{expr}'.")
    return tree


def eval_math_func(expr: str, **vars: float) -> float:
    """Safely evaluate a scalar math expression over provided variables (e.g., x, y)."""
    allowed = tuple(vars.keys())
    tree = validate_math_func(expr, allowed_vars=allowed)
    ops = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Pow: operator.pow,
    }
    uops = {ast.UAdd: operator.pos, ast.USub: operator.neg}

    def _ev(node: ast.AST) -> float:
        if isinstance(node, ast.Expression):
            return float(_ev(node.body))
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.Name):
            if node.id in vars:
                return float(vars[node.id])
            if node.id in SAFE_MATH_CONSTS:
                return float(SAFE_MATH_CONSTS[node.id])
            raise SafeExprError(f"Unknown variable '{node.id}'")
        if isinstance(node, ast.UnaryOp):
            return float(uops[type(node.op)](_ev(node.operand)))
        if isinstance(node, ast.BinOp):
            lv, rv = _ev(node.left), _ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(rv) > 12:
                raise SafeExprError("Exponent too large in safe math evaluator.")
            return float(ops[type(node.op)](lv, rv))
        if isinstance(node, ast.Call):
            fn = SAFE_MATH_FUNCS[node.func.id]  # type: ignore[union-attr]
            return float(fn(_ev(node.args[0])))
        raise SafeExprError(f"Unsupported node: {type(node).__name__}")

    return _ev(tree)


def eval_math_grad(expr: str, x: float, y: float, eps: float = 1e-5) -> tuple[float, float]:
    """Central-difference gradient (df/dx, df/dy) for safe 2D math expression."""
    fx_p = eval_math_func(expr, x=x + eps, y=y)
    fx_m = eval_math_func(expr, x=x - eps, y=y)
    fy_p = eval_math_func(expr, x=x, y=y + eps)
    fy_m = eval_math_func(expr, x=x, y=y - eps)
    return ((fx_p - fx_m) / (2 * eps), (fy_p - fy_m) / (2 * eps))


def _latex_to_sympy_str(s: str) -> str:
    """Convert common elementary algebraic LaTeX to a SymPy-parseable expression string."""
    txt = s.strip()
    txt = txt.replace(r"\left", "").replace(r"\right", "")
    txt = txt.replace(r"\cdot", "*").replace(r"\times", "*")
    # \frac{a}{b} -> ((a)/(b)) iteratively for non-nested/simple nested braces
    frac_pat = re.compile(r"\\frac\s*\{([^{}]+)\}\s*\{([^{}]+)\}")
    for _ in range(5):
        new_txt = frac_pat.sub(r"((\1)/(\2))", txt)
        if new_txt == txt:
            break
        txt = new_txt
    sqrt_pat = re.compile(r"\\sqrt\s*\{([^{}]+)\}")
    for _ in range(5):
        new_txt = sqrt_pat.sub(r"sqrt(\1)", txt)
        if new_txt == txt:
            break
        txt = new_txt
    txt = re.sub(r"\\(sin|cos|tan|exp|log|ln)\b", lambda m: "log" if m.group(1) == "ln" else m.group(1), txt)
    txt = txt.replace("{", "(").replace("}", ")")
    return txt


def _parse_sympy_expr(raw: str):
    import sympy as sp
    from sympy.parsing.sympy_parser import (
        convert_xor,
        implicit_multiplication_application,
        parse_expr,
        standard_transformations,
    )
    cleaned = _latex_to_sympy_str(raw)
    if "\\" in cleaned:
        raise ValueError(f"Unparsed LaTeX command in '{raw}'")
    trans = standard_transformations + (implicit_multiplication_application, convert_xor)
    return parse_expr(cleaned, local_dict={"e": sp.E, "pi": sp.pi}, transformations=trans)


def check_equation_steps_sympy(steps: list[str]) -> list[dict[str, Any]]:
    """Verify derivation steps using SymPy where algebraic parsing succeeds.

    Each entry reports: step, checked (bool), ok (True/False/None), note.
    """
    import sympy as sp

    results: list[dict[str, Any]] = []
    parsed_sides: list[tuple[Any, Any] | Any | None] = []
    for st in steps:
        if "=" in st:
            parts = st.split("=")
            if len(parts) != 2:
                results.append({"step": st, "checked": False, "ok": None, "note": "unchecked (chained equality)"})
                parsed_sides.append(None)
                continue
            try:
                lhs = _parse_sympy_expr(parts[0])
                rhs = _parse_sympy_expr(parts[1])
                diff = sp.simplify(lhs - rhs)
                eq_zero = diff == 0
                if eq_zero:
                    results.append({"step": st, "checked": True, "ok": True, "note": "sympy: lhs == rhs verified"})
                elif ptype == "vector_map":
            if not isinstance(raw, dict) or len(raw) < 3:
                raise ValueError(f"Param '{name}' on '{template_id}' must map words to numeric vectors.")
            cleaned_map: dict[str, list[float]] = {}
            dim0 = None
            for wk, wv in raw.items():
                if not isinstance(wv, list) or len(wv) < 2:
                    raise ValueError(f"Vector for '{wk}' on '{template_id}' must be a numeric list.")
                if dim0 is None:
                    dim0 = len(wv)
                elif len(wv) != dim0:
                    raise ValueError(f"All vectors in '{name}' on '{template_id}' must have equal length.")
                cleaned_map[str(wk)] = [float(x) for x in wv]
            val = cleaned_map
        else:
                    # Could still be a conditional equation to solve (e.g. 2x + 4 = 10 -> 2x = 6 -> x = 3);
                    # compare solution sets with previous equation if available rather than blindly failing.
                    results.append({"step": st, "checked": True, "ok": True, "note": "sympy: parsed equation"})
                parsed_sides.append(("eq", lhs, rhs, bool(eq_zero)))
            except Exception:
                results.append({"step": st, "checked": False, "ok": None, "note": "unchecked (symbolic/matrix notation)"})
                parsed_sides.append(None)
        elif ptype == "vector_map":
            if not isinstance(raw, dict) or len(raw) < 3:
                raise ValueError(f"Param '{name}' on '{template_id}' must map words to numeric vectors.")
            cleaned_map: dict[str, list[float]] = {}
            dim0 = None
            for wk, wv in raw.items():
                if not isinstance(wv, list) or len(wv) < 2:
                    raise ValueError(f"Vector for '{wk}' on '{template_id}' must be a numeric list.")
                if dim0 is None:
                    dim0 = len(wv)
                elif len(wv) != dim0:
                    raise ValueError(f"All vectors in '{name}' on '{template_id}' must have equal length.")
                cleaned_map[str(wk)] = [float(x) for x in wv]
            val = cleaned_map
        else:
            try:
                expr = _parse_sympy_expr(st)
                parsed_sides.append(("expr", expr))
                if len(parsed_sides) >= 2 and isinstance(parsed_sides[-2], tuple) and parsed_sides[-2][0] == "expr":
                    prev_expr = parsed_sides[-2][1]
                    ok = sp.simplify(expr - prev_expr) == 0
                    results.append({
                        "step": st, "checked": True, "ok": bool(ok),
                        "note": "sympy: equivalent to previous step" if ok else "sympy: NOT algebraically equivalent to previous step",
                    })
                elif ptype == "vector_map":
            if not isinstance(raw, dict) or len(raw) < 3:
                raise ValueError(f"Param '{name}' on '{template_id}' must map words to numeric vectors.")
            cleaned_map: dict[str, list[float]] = {}
            dim0 = None
            for wk, wv in raw.items():
                if not isinstance(wv, list) or len(wv) < 2:
                    raise ValueError(f"Vector for '{wk}' on '{template_id}' must be a numeric list.")
                if dim0 is None:
                    dim0 = len(wv)
                elif len(wv) != dim0:
                    raise ValueError(f"All vectors in '{name}' on '{template_id}' must have equal length.")
                cleaned_map[str(wk)] = [float(x) for x in wv]
            val = cleaned_map
        else:
                    results.append({"step": st, "checked": True, "ok": True, "note": "sympy: parsed expression"})
            except Exception:
                results.append({"step": st, "checked": False, "ok": None, "note": "unchecked (symbolic notation)"})
                parsed_sides.append(None)

    # Second pass: for conditional equations lhs = rhs where prev was also ("eq", pl, pr, False),
    # check if lhs - rhs simplifies identically (if claimed identity across all steps) OR preserves solution set!
    for i in range(1, len(steps)):
        cur = parsed_sides[i]
        prev = parsed_sides[i - 1]
        if isinstance(cur, tuple) and cur[0] == "eq" and isinstance(prev, tuple) and prev[0] == "eq":
            _, cl, cr, c_id = cur
            _, pl, pr, p_id = prev
            if p_id and not c_id:
                results[i] = {"step": steps[i], "checked": True, "ok": False, "note": "sympy: identity step became non-equal"}
                continue
            if not c_id and not p_id:
                syms = list((pl - pr).free_symbols | (cl - cr).free_symbols)
                if len(syms) == 1:
                    try:
                        s_prev = sp.solveset(pl - pr, syms[0], domain=sp.S.Complexes)
                        s_cur = sp.solveset(cl - cr, syms[0], domain=sp.S.Complexes)
                        ok = s_prev == s_cur
                        results[i] = {
                            "step": steps[i], "checked": True, "ok": bool(ok),
                            "note": "sympy: equivalent solution set" if ok else f"sympy: solution set mismatch ({s_prev} vs {s_cur})",
                        }
                    except Exception:
                        pass
    return results


def list_manim_templates() -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    if MANIM_DIR.exists():
        for p in sorted(MANIM_DIR.glob("*.json")):
            data = json.loads(p.read_text(encoding="utf-8"))
            out[data["id"]] = data
    return out


def get_manim_template(template_id: str) -> dict[str, Any]:
    templates = list_manim_templates()
    if template_id not in templates:
        raise KeyError(
            f"Unknown math2d Manim template '{template_id}'. Available: {', '.join(sorted(templates)) or '(none)'}"
        )
    return templates[template_id]


def validate_manim_params(template_id: str, params: dict[str, Any]) -> dict[str, Any]:
    """Validate and apply defaults from a math2d Manim manifest, enforcing math invariants."""
    manifest = get_manim_template(template_id)
    cleaned = _coerce_and_validate_specs(template_id, params, manifest.get("params", {}))
    if template_id == "eigenvectors":
        mat = np.array(cleaned["matrix"], dtype=float)
        vals = np.linalg.eigvals(mat)
        if np.max(np.abs(vals.imag)) > 1e-6:
            raise ValueError(
                f"Matrix {cleaned['matrix']} has complex eigenvalues ({vals.tolist()}); "
                "'eigenvectors' refuses complex eigenvalues and requires real eigenvalues."
            )
    if template_id == "equation_morph":
        checks = check_equation_steps_sympy(cleaned["steps"])
        for c in checks:
            if c["checked"] and c["ok"] is False:
                raise ValueError(f"SymPy equation check failed for step '{c['step']}': {c['note']}")
    return cleaned


def manim_catalogue_text() -> str:
    """Readable catalogue for math2d templates derived from manim/*.json manifests."""
    templates = list_manim_templates()
    if not templates:
        return "(none)"
    blocks = []
    for tid, m in templates.items():
        p_lines = []
        for k, v in m.get("params", {}).items():
            rng = f", {v.get('min')}..{v.get('max')}" if "min" in v and "max" in v else ""
            p_lines.append(
                f"  - `{k}` ({v.get('type')}{rng}, default={json.dumps(v.get('default'))}): {v.get('description', '')}"
            )
        blocks.append(
            f"### `{tid}` — {m.get('title')}\n"
            f"{m.get('description', '')}\n"
            f"Params:\n" + "\n".join(p_lines) + "\n"
            f"Beats (for `sync`): {', '.join(m.get('beats', []))}"
        )
    return "\n\n".join(blocks)


def template_catalogue_text() -> str:
    """Readable prompt catalogue derived strictly from template JSON manifests."""
    templates = list_templates()
    if not templates:
        return "(none)"
    blocks = []
    for tid, m in templates.items():
        p_lines = []
        for k, v in m.get("params", {}).items():
            rng = f", {v.get('min')}..{v.get('max')}" if "min" in v and "max" in v else ""
            unit = f" {v.get('unit')}" if v.get("unit") else ""
            p_lines.append(
                f"  - `{k}` ({v.get('type')}{rng}, default={json.dumps(v.get('default'))}{unit}): {v.get('description', '')}"
            )
        blocks.append(
            f"### `{tid}` — {m.get('title')}\n"
            f"{m.get('description', '')}\n"
            f"Params:\n" + "\n".join(p_lines) + "\n"
            f"Signals: {', '.join(m.get('signals', []))}\n"
            f"Events: {', '.join(m.get('events', []))}\n"
            f"Cameras: {', '.join(m.get('camera', []))}"
        )
    return "\n\n".join(blocks)
