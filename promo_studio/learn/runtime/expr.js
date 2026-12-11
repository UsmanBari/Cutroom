// Zero-eval safe expression evaluator + single number formatter + DOM card binder for eqcard scenes.

function tokenize(expr) {
  const toks = [];
  const re = /\s*(<=|>=|==|!=|<|>|\+|-|\*|\/|\(|\)|&&|\|\||[0-9]+(?:\.[0-9]+)?|[A-Za-z_][A-Za-z0-9_]*)\s*/g;
  let idx = 0;
  let m;
  while ((m = re.exec(expr)) !== null) {
    if (m.index !== idx) throw new Error(`Invalid expression token near: ${expr.slice(idx)}`);
    idx = re.lastIndex;
    toks.push(m[1]);
  }
  if (idx !== expr.length) throw new Error(`Trailing characters in expression: ${expr.slice(idx)}`);
  return toks;
}

export function evalSignalExpr(expr, env) {
  const toks = tokenize(String(expr || ""));
  let pos = 0;
  const peek = () => toks[pos];
  const take = () => toks[pos++];

  function parseOr() {
    let v = parseAnd();
    while (peek() === "or" || peek() === "||") { take(); v = Boolean(v) || Boolean(parseAnd()); }
    return v;
  }
  function parseAnd() {
    let v = parseNot();
    while (peek() === "and" || peek() === "&&") { take(); v = Boolean(v) && Boolean(parseNot()); }
    return v;
  }
  function parseNot() {
    if (peek() === "not") { take(); return !parseNot(); }
    return parseCmp();
  }
  function parseCmp() {
    let l = parseAdd();
    const ops = ["<", "<=", ">", ">=", "==", "!="];
    if (!ops.includes(peek())) return l;
    let ok = true;
    while (ops.includes(peek())) {
      const op = take();
      const r = parseAdd();
      const cmp =
        op === "<" ? l < r :
        op === "<=" ? l <= r :
        op === ">" ? l > r :
        op === ">=" ? l >= r :
        op === "==" ? l === r : l !== r;
      ok = ok && cmp;
      l = r;
    }
    return ok;
  }
  function parseAdd() {
    let v = parseMul();
    while (peek() === "+" || peek() === "-") {
      const op = take();
      const r = parseMul();
      v = op === "+" ? v + r : v - r;
    }
    return v;
  }
  function parseMul() {
    let v = parseUnary();
    while (peek() === "*" || peek() === "/") {
      const op = take();
      const r = parseUnary();
      v = op === "*" ? v * r : v / r;
    }
    return v;
  }
  function parseUnary() {
    if (peek() === "-") { take(); return -parseUnary(); }
    if (peek() === "+") { take(); return +parseUnary(); }
    return parsePrimary();
  }
  function parsePrimary() {
    const tok = take();
    if (tok === undefined) throw new Error("Unexpected end of expression");
    if (tok === "(") {
      const v = parseOr();
      if (take() !== ")") throw new Error("Missing ')'");
      return v;
    }
    if (/^[0-9]/.test(tok)) return Number(tok);
    if (tok === "true" || tok === "True") return true;
    if (tok === "false" || tok === "False") return false;
    if (Object.prototype.hasOwnProperty.call(env, tok)) return env[tok];
    return 0;
  }

  return parseOr();
}

const SAFE_MATH_FUNCS = {
  sin: Math.sin,
  cos: Math.cos,
  tan: Math.tan,
  exp: Math.exp,
  sqrt: Math.sqrt,
  log: Math.log,
  abs: Math.abs,
  tanh: Math.tanh,
};
const SAFE_MATH_CONSTS = { pi: Math.PI, e: Math.E };

// Pure recursive-descent math evaluator matching Python's registry.eval_math_func (no eval).
export function evalMathFunc(expr, env = {}) {
  const s = String(expr || "");
  if (!s.trim() || s.length > 240) throw new Error(`Invalid math expression: ${s}`);
  const toks = [];
  const re = /\s*(\*\*|[+\-*/^(),]|[0-9]+(?:\.[0-9]+)?|[A-Za-z_][A-Za-z0-9_]*)\s*/g;
  let idx = 0;
  let m;
  while ((m = re.exec(s)) !== null) {
    if (m.index !== idx) throw new Error(`Invalid math token near: ${s.slice(idx)}`);
    idx = re.lastIndex;
    toks.push(m[1]);
  }
  if (idx !== s.length) throw new Error(`Trailing math syntax: ${s.slice(idx)}`);
  let pos = 0;
  const peek = () => toks[pos];
  const take = () => toks[pos++];

  function parseAdd() {
    let v = parseMul();
    while (peek() === "+" || peek() === "-") {
      const op = take();
      const r = parseMul();
      v = op === "+" ? v + r : v - r;
    }
    return v;
  }
  function parseMul() {
    let v = parseUnary();
    while (peek() === "*" || peek() === "/") {
      const op = take();
      const r = parseUnary();
      v = op === "*" ? v * r : v / r;
    }
    return v;
  }
  function parseUnary() {
    if (peek() === "-") { take(); return -parseUnary(); }
    if (peek() === "+") { take(); return +parseUnary(); }
    return parsePow();
  }
  function parsePow() {
    const base = parsePrimary();
    if (peek() === "**" || peek() === "^") {
      take();
      const exp = parseUnary();
      if (Math.abs(exp) > 12) throw new Error("Exponent exceeds safe limit (12)");
      return Math.pow(base, exp);
    }
    return base;
  }
  function parsePrimary() {
    const tok = take();
    if (tok === undefined) throw new Error("Unexpected end of math expression");
    if (tok === "(") {
      const v = parseAdd();
      if (take() !== ")") throw new Error("Missing ')' in math expression");
      return v;
    }
    if (/^[0-9]/.test(tok)) return Number(tok);
    if (peek() === "(") {
      const fn = SAFE_MATH_FUNCS[tok];
      if (!fn) throw new Error(`Disallowed math function: ${tok}`);
      take(); // '('
      const arg = parseAdd();
      if (take() !== ")") throw new Error(`Expected ')' after call to ${tok}`);
      return fn(arg);
    }
    if (tok.startsWith("_")) throw new Error(`Disallowed identifier: ${tok}`);
    if (Object.prototype.hasOwnProperty.call(env, tok)) return Number(env[tok]);
    if (Object.prototype.hasOwnProperty.call(SAFE_MATH_CONSTS, tok)) return SAFE_MATH_CONSTS[tok];
    throw new Error(`Unknown identifier '${tok}' in math expression`);
  }

  const out = parseAdd();
  if (pos !== toks.length) throw new Error(`Unexpected token '${peek()}' in math expression`);
  return out;
}

export function evalMathGrad(expr, x, y, eps = 1e-5) {
  const gx = (evalMathFunc(expr, { x: x + eps, y }) - evalMathFunc(expr, { x: x - eps, y })) / (2 * eps);
  const gy = (evalMathFunc(expr, { x, y: y + eps }) - evalMathFunc(expr, { x, y: y - eps })) / (2 * eps);
  return [gx, gy];
}

export function formatSignal(value, fmt = ".2f") {
  if (typeof value === "string") return value;
  if (typeof value !== "number" || Number.isNaN(value)) return String(value ?? "");
  if (fmt === "s") return String(value);
  const m = String(fmt || ".2f").match(/^\.?(\d+)f$/);
  const dec = m ? Number(m[1]) : 2;
  return value.toFixed(dec);
}

// Binds simulated signal values directly onto an eqcard DOM root. Never uses separate tweens.
export function updateEqCard(cardEl, sig, cfg) {
  if (!cardEl || !sig || !cfg) return;
  (cfg.sliders || []).forEach((sl, idx) => {
    const val = Number(sig[sl.signal] ?? 0);
    const span = Math.max(1e-6, (sl.max ?? 1) - (sl.min ?? 0));
    const u = Math.max(0, Math.min(1, (val - (sl.min ?? 0)) / span));
    const fill = cardEl.querySelector(`[data-sl-fill="${idx}"]`);
    const knob = cardEl.querySelector(`[data-sl-knob="${idx}"]`);
    const numEl = cardEl.querySelector(`[data-sl-val="${idx}"]`);
    if (fill) fill.style.width = `${(u * 100).toFixed(2)}%`;
    if (knob) knob.style.left = `${(u * 100).toFixed(2)}%`;
    if (numEl) numEl.textContent = formatSignal(val, sl.fmt);
  });
  (cfg.readouts || []).forEach((rd, idx) => {
    const raw = sig[rd.signal];
    const numEl = cardEl.querySelector(`[data-rd-val="${idx}"]`);
    if (numEl) {
      if (typeof raw === "string") {
        numEl.textContent = raw;
      } else {
        const val = Number(raw ?? 0);
        numEl.textContent = formatSignal(val, rd.fmt);
      }
      const warn = rd.warn_when ? Boolean(evalSignalExpr(rd.warn_when, sig)) : false;
      numEl.classList.toggle("is-warn", warn);
    }
  });
  const pill = cardEl.querySelector("[data-eq-pill]");
  if (pill && Array.isArray(cfg.status) && cfg.status.length) {
    let matched = cfg.status[cfg.status.length - 1];
    for (const rule of cfg.status) {
      if (evalSignalExpr(rule.when, sig)) {
        matched = rule;
        break;
      }
    }
    pill.textContent = matched.text;
    pill.className = `eq-pill tone-${matched.tone || "ok"}`;
  }
}
