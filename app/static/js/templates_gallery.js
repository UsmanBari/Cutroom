import { apiFetch, readError } from "./api.js";

function starterStoryboardForTemplate(tpl) {
  if (tpl.kind === "sim3d") {
    const snippet = tpl.example_storyboard || (tpl.examples && tpl.examples[0]?.scene);
    return {
      title: tpl.title || tpl.id,
      format: "portrait",
      style: "clear",
      intensity: "cinematic",
      fps: 30,
      captions: true,
      chapter_hud: true,
      rail: ["CONCEPT", "EXPERIMENT", "TAKEAWAY"],
      scenes: [
        {
          type: "hook",
          chapter: "question",
          lines: [tpl.title || tpl.id],
          emphasis: [],
          narration: `Let us explore ${(tpl.title || tpl.id).toLowerCase()} step by step.`,
        },
        snippet || {
          type: "sim3d",
          template: tpl.id,
          params: {},
          narration: tpl.description || "Watch the experiment unfold.",
        },
        {
          type: "statement",
          chapter: "takeaway",
          text: tpl.title || tpl.id,
          highlight: "",
          sub: tpl.description || "",
          narration: "You can edit every parameter above and re-verify checks right away.",
        },
      ],
    };
  }

  return {
    title: tpl.title || tpl.id,
    format: "portrait",
    style: "clear",
    intensity: "cinematic",
    fps: 30,
    captions: "learn",
    chapter_hud: true,
    rail: ["SETUP", "PROOF", "TAKEAWAY"],
    scenes: [
      {
        type: "hook",
        chapter: "question",
        lines: [tpl.title || tpl.id],
        emphasis: [],
        narration: `Let us visualize ${(tpl.title || tpl.id).toLowerCase()}.`,
      },
      {
        type: "math2d",
        template: tpl.id,
        chapter: "math",
        params: {},
        narration: tpl.description || "Watch the coordinate geometry transform smoothly.",
      },
      {
        type: "statement",
        chapter: "takeaway",
        text: tpl.title || tpl.id,
        highlight: "",
        sub: tpl.description || "",
        narration: "Edit any matrix or function parameter and re-verify before rendering.",
      },
    ],
  };
}

export function initTemplatesGallery({ onUseTemplate }) {
  const grid = document.getElementById("templates-list");

  async function refresh() {
    if (!grid) return;
    grid.replaceChildren();
    const resp = await apiFetch("/api/learn/templates");
    if (!resp.ok) {
      const p = document.createElement("p");
      p.className = "library-empty";
      p.textContent = await readError(resp);
      grid.appendChild(p);
      return;
    }
    const items = await resp.json();
    for (const tpl of items) {
      const card = document.createElement("article");
      card.className = "tpl-card";

      const vWrap = document.createElement("div");
      vWrap.className = "tpl-video-wrap";
      if (tpl.demo_video_url) {
        const vid = document.createElement("video");
        vid.src = tpl.demo_video_url;
        vid.autoplay = true;
        vid.loop = true;
        vid.muted = true;
        vid.playsInline = true;
        vid.preload = "metadata";
        vWrap.appendChild(vid);
      } else {
        const empty = document.createElement("span");
        empty.style.color = "#93A7C0";
        empty.style.fontSize = "13px";
        empty.textContent = "Preview not rendered yet";
        vWrap.appendChild(empty);
      }

      const body = document.createElement("div");
      body.className = "tpl-body";

      const top = document.createElement("div");
      top.className = "tpl-top";
      const h = document.createElement("h2");
      h.className = "tpl-title";
      h.textContent = tpl.title || tpl.id;
      const badge = document.createElement("span");
      badge.className = "tpl-kind";
      badge.textContent = `${tpl.kind} · ${tpl.id}`;
      top.append(h, badge);

      const desc = document.createElement("p");
      desc.className = "tpl-desc";
      desc.textContent = tpl.description || "";

      const plist = document.createElement("ul");
      plist.className = "tpl-params";
      for (const [pname, spec] of Object.entries(tpl.params || {})) {
        const li = document.createElement("li");
        const kSpan = document.createElement("code");
        kSpan.textContent = pname;
        const vSpan = document.createElement("span");
        const rangeTxt = spec.min !== undefined && spec.max !== undefined ? `${spec.min}..${spec.max}` : spec.type;
        vSpan.textContent = `${rangeTxt} (default ${JSON.stringify(spec.default)})`;
        li.append(kSpan, vSpan);
        plist.appendChild(li);
      }

      const foot = document.createElement("div");
      foot.className = "tpl-foot";
      const useBtn = document.createElement("button");
      useBtn.type = "button";
      useBtn.className = "btn btn-secondary btn-sm";
      useBtn.textContent = "Try in Lesson studio";
      useBtn.addEventListener("click", () => {
        if (onUseTemplate) {
          onUseTemplate(tpl, starterStoryboardForTemplate(tpl));
        }
      });
      foot.appendChild(useBtn);

      body.append(top, desc, plist, foot);
      card.append(vWrap, body);
      grid.appendChild(card);
    }
  }

  return { refresh };
}
