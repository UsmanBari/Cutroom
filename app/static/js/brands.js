import { apiFetch, readError } from "./api.js";
import { createFocusBox } from "./focus_box.js";

function checkPngAlpha(file) {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas");
      const w = Math.min(256, img.naturalWidth || 1);
      const h = Math.min(256, img.naturalHeight || 1);
      c.width = w;
      c.height = h;
      const ctx = c.getContext("2d");
      ctx.drawImage(img, 0, 0, w, h);
      const data = ctx.getImageData(0, 0, w, h).data;
      let transparent = false;
      for (let i = 3; i < data.length; i += 4) {
        if (data[i] < 250) {
          transparent = true;
          break;
        }
      }
      URL.revokeObjectURL(url);
      resolve(transparent);
    };
    img.onerror = () => {
      URL.revokeObjectURL(url);
      resolve(true);
    };
    img.src = url;
  });
}

export function initBrands({ getBrands, getVoices, onSaved }) {
  const navList = document.getElementById("brands-nav-list");
  const form = document.getElementById("brand-form");
  const newBtn = document.getElementById("brand-new-btn");
  const nameInp = document.getElementById("bf-name");
  const urlInp = document.getElementById("bf-url");
  const bgInp = document.getElementById("bf-bg");
  const inkInp = document.getElementById("bf-ink");
  const primaryInp = document.getElementById("bf-primary");
  const accentInp = document.getElementById("bf-accent");
  const swatchEl = document.getElementById("brand-swatch");
  const logoInp = document.getElementById("bf-logo");
  const logoPrev = document.getElementById("bf-logo-preview");
  const logoWarn = document.getElementById("bf-logo-warning");
  const voiceSel = document.getElementById("bf-voice");
  const toneInp = document.getElementById("bf-tone");
  const audInp = document.getElementById("bf-audience");
  const factsArea = document.getElementById("bf-facts");
  const addPronBtn = document.getElementById("bf-add-pron");
  const pronList = document.getElementById("bf-pron-list");
  const screensInp = document.getElementById("bf-screens");
  const screensList = document.getElementById("bf-screens-list");
  const errEl = document.getElementById("brand-error");
  const statusEl = document.getElementById("brand-status");

  let activeBrandId = "";
  let pronPairs = [];
  let screenEntries = []; // {filename, description, focus, url, file?}
  let pendingLogoFile = null;

  function updateSwatch() {
    swatchEl.style.backgroundColor = bgInp.value;
    swatchEl.style.color = inkInp.value;
    const hl = swatchEl.querySelector(".swatch-hl");
    const cta = swatchEl.querySelector(".swatch-cta");
    if (hl) hl.style.backgroundColor = accentInp.value;
    if (cta) cta.style.backgroundColor = primaryInp.value;
    for (const inp of [bgInp, inkInp, primaryInp, accentInp]) {
      const hex = document.querySelector(`.colour-hex[data-for="${inp.id}"]`);
      if (hex) hex.textContent = inp.value.toUpperCase();
    }
  }

  for (const inp of [bgInp, inkInp, primaryInp, accentInp]) {
    inp.addEventListener("input", updateSwatch);
  }

  function renderProns() {
    pronList.replaceChildren();
    pronPairs.forEach((pair, idx) => {
      const row = document.createElement("div");
      row.className = "pron-row";

      const wordInp = document.createElement("input");
      wordInp.type = "text";
      wordInp.placeholder = "Word (e.g. Jugnu)";
      wordInp.value = pair.word;
      wordInp.addEventListener("input", () => { pair.word = wordInp.value; });

      const ipaInp = document.createElement("input");
      ipaInp.type = "text";
      ipaInp.placeholder = "IPA (e.g. dʒˈʊɡnuː)";
      ipaInp.value = pair.ipa;
      ipaInp.addEventListener("input", () => { pair.ipa = ipaInp.value; });

      const hearBtn = document.createElement("button");
      hearBtn.type = "button";
      hearBtn.className = "btn btn-secondary btn-sm";
      hearBtn.textContent = "Hear it";
      hearBtn.addEventListener("click", async () => {
        if (!pair.word.trim()) return;
        hearBtn.disabled = true;
        errEl.hidden = true;
        try {
          const resp = await apiFetch("/api/tts-preview", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify({
              text: pair.word.trim(),
              voice: voiceSel.value || "af_heart",
              pronounce: pair.ipa.trim() ? { [pair.word.trim()]: pair.ipa.trim() } : {},
            }),
          });
          if (!resp.ok) {
            errEl.textContent = await readError(resp);
            errEl.hidden = false;
            return;
          }
          const blob = await resp.blob();
          const audioUrl = URL.createObjectURL(blob);
          const audio = new Audio(audioUrl);
          audio.onended = () => URL.revokeObjectURL(audioUrl);
          await audio.play();
        } catch (err) {
          errEl.textContent = err.message || "Audio preview failed.";
          errEl.hidden = false;
        } finally {
          hearBtn.disabled = false;
        }
      });

      const rmBtn = document.createElement("button");
      rmBtn.type = "button";
      rmBtn.className = "btn btn-secondary btn-sm";
      rmBtn.textContent = "Remove";
      rmBtn.addEventListener("click", () => {
        pronPairs.splice(idx, 1);
        renderProns();
      });

      row.append(wordInp, ipaInp, hearBtn, rmBtn);
      pronList.appendChild(row);
    });
  }

  function renderScreens() {
    screensList.replaceChildren();
    screenEntries.forEach((sc, idx) => {
      const box = document.createElement("div");
      box.className = "screen-item";

      const head = document.createElement("div");
      head.className = "screen-item-head";
      const fname = document.createElement("span");
      fname.textContent = sc.filename;
      const rmBtn = document.createElement("button");
      rmBtn.type = "button";
      rmBtn.className = "btn btn-secondary btn-sm";
      rmBtn.textContent = "Remove";
      rmBtn.addEventListener("click", () => {
        if (sc.objectUrl) URL.revokeObjectURL(sc.objectUrl);
        screenEntries.splice(idx, 1);
        renderScreens();
      });
      head.append(fname, rmBtn);

      const descInp = document.createElement("input");
      descInp.type = "text";
      descInp.placeholder = "What this screen shows";
      descInp.value = sc.description || "";
      descInp.addEventListener("input", () => { sc.description = descInp.value; });

      const focusWidget = createFocusBox({
        imageUrl: sc.url,
        focus: sc.focus,
        onChange: (next) => { sc.focus = next; },
      });

      box.append(head, descInp, focusWidget.element);
      screensList.appendChild(box);
    });
  }

  function loadBrand(brand) {
    errEl.hidden = true;
    statusEl.hidden = true;
    pendingLogoFile = null;
    logoInp.value = "";
    screensInp.value = "";

    if (!brand) {
      activeBrandId = "";
      nameInp.value = "";
      urlInp.value = "";
      bgInp.value = "#F4F7FF";
      inkInp.value = "#0B1B44";
      primaryInp.value = "#2F6FED";
      accentInp.value = "#8BD450";
      voiceSel.value = getVoices()[0]?.id || "af_heart";
      toneInp.value = "Confident, warm, simple English. No hype words.";
      audInp.value = "";
      factsArea.value = "";
      pronPairs = [];
      screenEntries = [];
      logoPrev.hidden = true;
      logoWarn.hidden = true;
    } else {
      activeBrandId = brand.id;
      nameInp.value = brand.name || "";
      urlInp.value = brand.url || "";
      bgInp.value = brand.colors?.bg || "#F4F7FF";
      inkInp.value = brand.colors?.ink || "#0B1B44";
      primaryInp.value = brand.colors?.primary || "#2F6FED";
      accentInp.value = brand.colors?.accent || "#8BD450";
      voiceSel.value = brand.voice || "af_heart";
      toneInp.value = brand.tone || "";
      audInp.value = brand.audience || "";
      factsArea.value = (brand.facts || []).join("\n");
      pronPairs = Object.entries(brand.pronounce || {}).map(([word, ipa]) => ({ word, ipa }));
      screenEntries = (brand.screens || []).map((s) => ({
        filename: s.filename,
        description: s.description || "",
        focus: s.focus ? { ...s.focus } : null,
        url: s.url || "",
      }));
      if (brand.logo_url) {
        logoPrev.src = brand.logo_url;
        logoPrev.hidden = false;
        logoWarn.hidden = brand.logo_transparent !== false;
      } else {
        logoPrev.hidden = true;
        logoWarn.hidden = true;
      }
    }

    updateSwatch();
    renderProns();
    renderScreens();
    renderSidebar();
  }

  function renderSidebar() {
    const brands = getBrands();
    navList.replaceChildren();
    for (const b of brands) {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = b.id === activeBrandId ? "brand-nav-btn is-active" : "brand-nav-btn";
      btn.textContent = b.name;
      btn.addEventListener("click", () => loadBrand(b));
      li.appendChild(btn);
      navList.appendChild(li);
    }
  }

  newBtn.addEventListener("click", () => loadBrand(null));

  addPronBtn.addEventListener("click", () => {
    pronPairs.push({ word: "", ipa: "" });
    renderProns();
  });

  logoInp.addEventListener("change", async () => {
    const file = logoInp.files?.[0];
    if (!file) return;
    pendingLogoFile = file;
    const objUrl = URL.createObjectURL(file);
    logoPrev.src = objUrl;
    logoPrev.hidden = false;
    const hasAlpha = await checkPngAlpha(file);
    logoWarn.hidden = hasAlpha;
  });

  screensInp.addEventListener("change", () => {
    const files = Array.from(screensInp.files || []);
    for (const file of files) {
      const safeName = file.name.replace(/[^a-zA-Z0-9._-]+/g, "_");
      const objUrl = URL.createObjectURL(file);
      const existingIdx = screenEntries.findIndex((s) => s.filename === safeName);
      const next = {
        filename: safeName,
        description: existingIdx >= 0 ? screenEntries[existingIdx].description : "",
        focus: existingIdx >= 0 ? screenEntries[existingIdx].focus : null,
        url: objUrl,
        objectUrl: objUrl,
        file,
      };
      if (existingIdx >= 0) {
        screenEntries[existingIdx] = next;
      } else {
        screenEntries.push(next);
      }
    }
    renderScreens();
  });

  form.addEventListener("submit", async (ev) => {
    ev.preventDefault();
    errEl.hidden = true;
    statusEl.hidden = true;

    const name = nameInp.value.trim();
    if (!name) {
      errEl.textContent = "Enter a brand name before saving.";
      errEl.hidden = false;
      return;
    }

    const pronounce = {};
    for (const pair of pronPairs) {
      if (pair.word.trim() && pair.ipa.trim()) {
        pronounce[pair.word.trim()] = pair.ipa.trim();
      }
    }

    const brandPayload = {
      name,
      url: urlInp.value.trim(),
      colors: {
        bg: bgInp.value,
        ink: inkInp.value,
        primary: primaryInp.value,
        accent: accentInp.value,
      },
      voice: voiceSel.value || "af_heart",
      tone: toneInp.value.trim(),
      audience: audInp.value.trim(),
      facts: factsArea.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean),
      pronounce,
    };

    const fd = new FormData();
    fd.append("brand", JSON.stringify(brandPayload));
    if (activeBrandId) fd.append("brand_id", activeBrandId);
    if (pendingLogoFile) fd.append("logo", pendingLogoFile);

    const screenMeta = screenEntries.map((s) => ({
      filename: s.filename,
      description: s.description || "",
      focus: s.focus || null,
    }));
    fd.append("screen_meta", JSON.stringify(screenMeta));
    for (const s of screenEntries) {
      if (s.file) {
        fd.append("screens", s.file, s.filename);
      }
    }

    const resp = await apiFetch("/api/brands", { method: "POST", body: fd });
    if (!resp.ok) {
      errEl.textContent = await readError(resp);
      errEl.hidden = false;
      return;
    }
    const saved = await resp.json();
    statusEl.textContent = `Saved ${saved.name}.`;
    statusEl.hidden = false;
    if (onSaved) await onSaved(saved);
    loadBrand(saved);
  });

  return {
    refresh(selectedId) {
      voiceSel.replaceChildren();
      for (const v of getVoices()) {
        const opt = document.createElement("option");
        opt.value = v.id;
        opt.textContent = v.label;
        voiceSel.appendChild(opt);
      }
      const brands = getBrands();
      const target = brands.find((b) => b.id === (selectedId || activeBrandId)) || brands[0] || null;
      loadBrand(target);
    },
  };
}
