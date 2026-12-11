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

export function formatSignal(value, fmt = ".2f") {
  if (typeof value !== "number" || Number.isNaN(value)) return String(value ?? "");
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
    const val = Number(sig[rd.signal] ?? 0);
    const numEl = cardEl.querySelector(`[data-rd-val="${idx}"]`);
    if (numEl) {
      numEl.textContent = formatSignal(val, rd.fmt);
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
