import { createFocusBox } from "./focus_box.js";
import { estimateVoiceSeconds } from "./strip.js";

const TRANSITIONS = ["whip", "zoom", "fade", "cut"];
const ICONS = [
  "check",
  "bolt",
  "chart",
  "users",
  "book",
  "target",
  "clock",
  "shield",
  "spark",
  "chat",
  "school",
  "parent",
];

function fieldWrap(labelText, inputEl) {
  const wrap = document.createElement("div");
  wrap.className = "field";
  const label = document.createElement("label");
  if (!inputEl.id) inputEl.id = `ed_${Math.random().toString(36).slice(2, 8)}`;
  label.htmlFor = inputEl.id;
  label.textContent = labelText;
  wrap.append(label, inputEl);
  return wrap;
}

function textInput(val, onInput, placeholder = "") {
  const el = document.createElement("input");
  el.type = "text";
  el.value = val ?? "";
  el.placeholder = placeholder;
  el.addEventListener("input", () => onInput(el.value));
  return el;
}

function numberInput(val, onInput, step = "any") {
  const el = document.createElement("input");
  el.type = "number";
  el.step = step;
  el.value = val ?? 0;
  el.addEventListener("input", () => onInput(el.value === "" ? 0 : Number(el.value)));
  return el;
}

function selectInput(options, val, onChange) {
  const el = document.createElement("select");
  for (const opt of options) {
    const o = document.createElement("option");
    if (typeof opt === "string") {
      o.value = opt;
      o.textContent = opt;
    } else {
      o.value = opt.value;
      o.textContent = opt.label;
    }
    el.appendChild(o);
  }
  el.value = val ?? "";
  el.addEventListener("change", () => onChange(el.value));
  return el;
}

function renderStringList({ label, items, minItems, maxItems, onChange }) {
  const box = document.createElement("div");
  box.className = "field";

  const head = document.createElement("div");
  head.className = "label-row";
  const lbl = document.createElement("label");
  lbl.textContent = label;
  const addBtn = document.createElement("button");
  addBtn.type = "button";
  addBtn.className = "btn btn-secondary btn-sm";
  addBtn.textContent = "Add line";
  head.append(lbl, addBtn);

  const list = document.createElement("div");
  list.className = "chip-list";

  function sync() {
    list.replaceChildren();
    addBtn.disabled = items.length >= maxItems;
    items.forEach((val, idx) => {
      const row = document.createElement("div");
      row.className = "chip-row";
      const inp = textInput(val, (v) => {
        items[idx] = v;
        onChange(items);
      });
      inp.setAttribute("aria-label", `${label} ${idx + 1}`);
      const rm = document.createElement("button");
      rm.type = "button";
      rm.className = "btn btn-secondary btn-sm";
      rm.textContent = "Remove";
      rm.disabled = items.length <= minItems;
      rm.addEventListener("click", () => {
        items.splice(idx, 1);
        sync();
        onChange(items);
      });
      row.append(inp, rm);
      list.appendChild(row);
    });
  }

  addBtn.addEventListener("click", () => {
    if (items.length < maxItems) {
      items.push("");
      sync();
      onChange(items);
    }
  });

  sync();
  box.append(head, list);
  return box;
}

export function renderEditor({
  container,
  titleEl,
  voiceMeterEl,
  storyboard,
  sceneIndex,
  brand,
  targetDuration,
  onMutate,
  focusFirst = false,
}) {
  container.replaceChildren();

  if (!storyboard || !storyboard.scenes?.length) {
    titleEl.textContent = "Scene editor";
    voiceMeterEl.textContent = "No storyboard loaded yet.";
    const p = document.createElement("p");
    p.className = "empty-copy";
    p.textContent = "Select a scene block above to edit its wording, voice-over, or screenshot focus box.";
    container.appendChild(p);
    return;
  }

  const { voSeconds } = estimateVoiceSeconds(storyboard.scenes);
  voiceMeterEl.textContent = `${voSeconds} s of voice for a ${targetDuration} s video`;

  const idx = Math.max(0, Math.min(storyboard.scenes.length - 1, sceneIndex));
  const sc = storyboard.scenes[idx];
  titleEl.textContent = `Scene ${idx + 1} of ${storyboard.scenes.length} — ${sc.type}`;

  const emit = () => {
    const meter = estimateVoiceSeconds(storyboard.scenes);
    voiceMeterEl.textContent = `${meter.voSeconds} s of voice for a ${targetDuration} s video`;
    if (onMutate) onMutate();
  };

  // Common narration + transition + min_duration
  const topGrid = document.createElement("div");
  topGrid.className = "editor-grid";

  const narrArea = document.createElement("textarea");
  narrArea.rows = 3;
  narrArea.value = sc.narration || "";
  narrArea.addEventListener("input", () => {
    sc.narration = narrArea.value;
    emit();
  });

  const metaStack = document.createElement("div");
  metaStack.className = "editor-stack";
  const transSelect = selectInput(TRANSITIONS, sc.transition || "whip", (v) => {
    sc.transition = v;
    emit();
  });
  const minDurInp = numberInput(sc.min_duration || 0, (v) => {
    sc.min_duration = Math.max(0, v);
    emit();
  }, "0.1");
  metaStack.append(
    fieldWrap("Transition", transSelect),
    fieldWrap("Minimum seconds", minDurInp)
  );

  topGrid.append(fieldWrap("Narration (voice-over)", narrArea), metaStack);
  container.appendChild(topGrid);

  // Scene-specific fields
  const specStack = document.createElement("div");
  specStack.className = "editor-stack";

  if (sc.type === "hook") {
    sc.lines = sc.lines || [""];
    specStack.appendChild(
      renderStringList({
        label: "Hook lines (1 to 3 short lines)",
        items: sc.lines,
        minItems: 1,
        maxItems: 3,
        onChange: () => emit(),
      })
    );
    const emphInp = textInput((sc.emphasis || []).join(", "), (v) => {
      sc.emphasis = v.split(",").map((s) => s.trim()).filter(Boolean);
      emit();
    }, "Words to highlight, comma separated");
    specStack.appendChild(fieldWrap("Emphasised words", emphInp));
  } else if (sc.type === "pain") {
    specStack.appendChild(fieldWrap("Title", textInput(sc.title, (v) => { sc.title = v; emit(); })));
    sc.items = sc.items || ["", ""];
    specStack.appendChild(
      renderStringList({
        label: "Problem items (2 to 4)",
        items: sc.items,
        minItems: 2,
        maxItems: 4,
        onChange: () => emit(),
      })
    );
    const chkWrap = document.createElement("label");
    chkWrap.className = "checkbox-label";
    const chk = document.createElement("input");
    chk.type = "checkbox";
    chk.checked = sc.strike !== false;
    chk.addEventListener("change", () => {
      sc.strike = chk.checked;
      emit();
    });
    chkWrap.append(chk, document.createTextNode("Strike through items"));
    specStack.appendChild(chkWrap);
  } else if (sc.type === "stat") {
    const g = document.createElement("div");
    g.className = "editor-grid";
    g.append(
      fieldWrap("Kicker", textInput(sc.kicker, (v) => { sc.kicker = v; emit(); })),
      fieldWrap("Label", textInput(sc.label, (v) => { sc.label = v; emit(); })),
      fieldWrap("Value", numberInput(sc.value, (v) => { sc.value = v; emit(); })),
      fieldWrap("Decimals", numberInput(sc.decimals || 0, (v) => { sc.decimals = Math.max(0, Math.round(v)); emit(); }, "1")),
      fieldWrap("Prefix", textInput(sc.prefix, (v) => { sc.prefix = v; emit(); })),
      fieldWrap("Suffix", textInput(sc.suffix, (v) => { sc.suffix = v; emit(); }))
    );
    specStack.appendChild(g);
  } else if (sc.type === "brand") {
    const g = document.createElement("div");
    g.className = "editor-grid";
    g.append(
      fieldWrap("Lead-in word", textInput(sc.pre, (v) => { sc.pre = v; emit(); })),
      fieldWrap("Tagline", textInput(sc.tagline, (v) => { sc.tagline = v; emit(); }))
    );
    specStack.appendChild(g);
  } else if (sc.type === "manim") {
    const g = document.createElement("div");
    g.className = "editor-grid";
    g.append(
      fieldWrap("Template", selectInput(["flow", "custom"], sc.template || "flow", (v) => {
        sc.template = v;
        renderEditor({ container, titleEl, voiceMeterEl, storyboard, sceneIndex: idx, brand, targetDuration, onMutate });
        emit();
      })),
      fieldWrap("Title", textInput(sc.title, (v) => { sc.title = v; emit(); }))
    );
    specStack.appendChild(g);
    if ((sc.template || "flow") === "flow") {
      sc.steps = sc.steps || ["Step 1", "Step 2"];
      specStack.appendChild(
        renderStringList({
          label: "Flow steps (2 to 5)",
          items: sc.steps,
          minItems: 2,
          maxItems: 5,
          onChange: () => emit(),
        })
      );
    } else {
      const briefArea = document.createElement("textarea");
      briefArea.rows = 3;
      briefArea.value = sc.brief || "";
      briefArea.addEventListener("input", () => { sc.brief = briefArea.value; emit(); });
      specStack.appendChild(fieldWrap("Animation brief", briefArea));
    }
  } else if (sc.type === "screen") {
    const screens = brand?.screens || [];
    const options = screens.map((s) => ({
      value: s.filename,
      label: s.description ? `${s.filename} — ${s.description}` : s.filename,
    }));
    if (sc.asset && !options.some((o) => o.value === sc.asset)) {
      options.unshift({ value: sc.asset, label: sc.asset });
    }
    const screenLookup = Object.fromEntries(screens.map((s) => [s.filename, s]));

    const g = document.createElement("div");
    g.className = "editor-grid";

    let focusWidget = null;
    const assetSelect = selectInput(options, sc.asset || "", (val) => {
      sc.asset = val;
      const match = screenLookup[val];
      if (match?.focus && !sc.focus) {
        sc.focus = { ...match.focus };
      }
      if (focusWidget) {
        focusWidget.setImage(match?.url || "");
        focusWidget.setFocus(sc.focus || null);
      }
      emit();
    });

    g.append(
      fieldWrap("Screenshot", assetSelect),
      fieldWrap("Eyebrow", textInput(sc.eyebrow, (v) => { sc.eyebrow = v; emit(); })),
      fieldWrap("Headline", textInput(sc.headline, (v) => { sc.headline = v; emit(); })),
      fieldWrap("Callout", textInput(sc.callout, (v) => { sc.callout = v; emit(); }))
    );
    specStack.appendChild(g);

    const activeScreen = screenLookup[sc.asset];
    focusWidget = createFocusBox({
      imageUrl: activeScreen?.url || "",
      focus: sc.focus || null,
      onChange: (box) => {
        sc.focus = box;
        emit();
      },
    });
    specStack.appendChild(focusWidget.element);
  } else if (sc.type === "features") {
    specStack.appendChild(fieldWrap("Title", textInput(sc.title, (v) => { sc.title = v; emit(); })));
    sc.items = sc.items || [
      { icon: "check", title: "", text: "" },
      { icon: "bolt", title: "", text: "" },
    ];

    const head = document.createElement("div");
    head.className = "label-row";
    const lbl = document.createElement("label");
    lbl.textContent = "Feature items (2 to 4)";
    const addBtn = document.createElement("button");
    addBtn.type = "button";
    addBtn.className = "btn btn-secondary btn-sm";
    addBtn.textContent = "Add item";
    head.append(lbl, addBtn);

    const list = document.createElement("div");
    list.className = "chip-list";

    function syncFeatures() {
      list.replaceChildren();
      addBtn.disabled = sc.items.length >= 4;
      sc.items.forEach((item, k) => {
        const row = document.createElement("div");
        row.className = "feature-row";
        const ic = selectInput(ICONS, item.icon || "check", (v) => { item.icon = v; emit(); });
        ic.setAttribute("aria-label", `Feature ${k + 1} icon`);
        const tInp = textInput(item.title, (v) => { item.title = v; emit(); }, "Title");
        tInp.setAttribute("aria-label", `Feature ${k + 1} title`);
        const dInp = textInput(item.text, (v) => { item.text = v; emit(); }, "Description");
        dInp.setAttribute("aria-label", `Feature ${k + 1} description`);
        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "btn btn-secondary btn-sm";
        rm.textContent = "Remove";
        rm.disabled = sc.items.length <= 2;
        rm.addEventListener("click", () => {
          sc.items.splice(k, 1);
          syncFeatures();
          emit();
        });
        row.append(ic, tInp, dInp, rm);
        list.appendChild(row);
      });
    }
    addBtn.addEventListener("click", () => {
      if (sc.items.length < 4) {
        sc.items.push({ icon: "check", title: "", text: "" });
        syncFeatures();
        emit();
      }
    });
    syncFeatures();
    specStack.append(head, list);
  } else if (sc.type === "chart") {
    const g = document.createElement("div");
    g.className = "editor-grid";
    g.append(
      fieldWrap("Kind", selectInput(["line", "bar"], sc.kind || "line", (v) => { sc.kind = v; emit(); })),
      fieldWrap("Headline", textInput(sc.headline, (v) => { sc.headline = v; emit(); })),
      fieldWrap("Unit", textInput(sc.unit, (v) => { sc.unit = v; emit(); }))
    );
    specStack.appendChild(g);

    sc.labels = sc.labels || ["A", "B"];
    sc.values = sc.values || [10, 20];
    const list = document.createElement("div");
    list.className = "chip-list";
    function syncChart() {
      list.replaceChildren();
      sc.labels.forEach((lab, k) => {
        const row = document.createElement("div");
        row.className = "chart-row";
        const lInp = textInput(lab, (v) => { sc.labels[k] = v; emit(); }, "Label");
        const vInp = numberInput(sc.values[k] ?? 0, (v) => { sc.values[k] = v; emit(); });
        const rm = document.createElement("button");
        rm.type = "button";
        rm.className = "btn btn-secondary btn-sm";
        rm.textContent = "Remove";
        rm.disabled = sc.labels.length <= 2;
        rm.addEventListener("click", () => {
          sc.labels.splice(k, 1);
          sc.values.splice(k, 1);
          syncChart();
          emit();
        });
        row.append(lInp, vInp, rm);
        list.appendChild(row);
      });
    }
    syncChart();
    specStack.appendChild(list);
  } else if (sc.type === "cta") {
    const g = document.createElement("div");
    g.className = "editor-grid";
    g.append(
      fieldWrap("Headline", textInput(sc.headline, (v) => { sc.headline = v; emit(); })),
      fieldWrap("Subheadline", textInput(sc.sub, (v) => { sc.sub = v; emit(); })),
      fieldWrap("Button text", textInput(sc.button, (v) => { sc.button = v; emit(); })),
      fieldWrap("URL", textInput(sc.url, (v) => { sc.url = v; emit(); }))
    );
    specStack.appendChild(g);
  }

  container.appendChild(specStack);
  if (focusFirst) {
    narrArea.focus();
  }
}
