import { apiFetch, readError } from "./api.js";

export function initLibrary({ onOpenStoryboard }) {
  const listEl = document.getElementById("library-list");

  async function refresh() {
    listEl.replaceChildren();
    const resp = await apiFetch("/api/videos");
    if (!resp.ok) {
      const p = document.createElement("p");
      p.className = "library-empty";
      p.textContent = await readError(resp);
      listEl.appendChild(p);
      return;
    }
    const videos = await resp.json();
    if (!videos.length) {
      const p = document.createElement("p");
      p.className = "library-empty";
      p.textContent = "No videos yet. Paste some product notes above to make the first one.";
      listEl.appendChild(p);
      return;
    }

    for (const vid of videos) {
      const row = document.createElement("div");
      row.className = "library-row";

      const img = document.createElement("img");
      img.className = "library-thumb";
      img.src = vid.thumb_url;
      img.alt = vid.title;

      const title = document.createElement("div");
      title.className = "library-title";
      if (vid.mode === "lesson") {
        const tag = document.createElement("span");
        tag.className = "lesson-tag";
        tag.textContent = "Lesson";
        title.append(tag, document.createTextNode(vid.title));
      } else {
        title.textContent = vid.title;
      }

      const brand = document.createElement("div");
      brand.className = "library-cell";
      brand.textContent = vid.mode === "lesson" && vid.topic ? vid.topic : (vid.brand_name || vid.brand);

      const styleCell = document.createElement("div");
      styleCell.className = "library-cell";
      styleCell.textContent = [vid.style_label || vid.style || "Clear", vid.intensity_label].filter(Boolean).join(" · ");

      const safeZone = document.createElement("div");
      safeZone.className = "library-cell";
      safeZone.textContent = vid.safe_zone === "full" ? "WhatsApp / LinkedIn / website" : "Reels / TikTok / Shorts";

      const modelCell = document.createElement("div");
      modelCell.className = "library-cell";
      modelCell.textContent = [vid.llm_provider, vid.llm_model].filter(Boolean).join(" / ") || "Server default";

      const dur = document.createElement("div");
      dur.className = "library-cell";
      dur.textContent = `${Number(vid.duration || 0).toFixed(1)} s`;

      const date = document.createElement("div");
      date.className = "library-cell";
      const d = vid.created_at ? new Date(vid.created_at) : null;
      date.textContent = d && !Number.isNaN(d.getTime()) ? d.toLocaleDateString() : "";

      const actions = document.createElement("div");
      actions.className = "library-actions";

      const copyBtn = document.createElement("button");
      copyBtn.type = "button";
      copyBtn.className = "btn btn-secondary btn-sm";
      copyBtn.textContent = "Copy link";
      copyBtn.addEventListener("click", async () => {
        const shareAbs = new URL(vid.share_url, window.location.origin).href;
        try {
          await navigator.clipboard.writeText(shareAbs);
          copyBtn.textContent = "Link copied";
          window.setTimeout(() => { copyBtn.textContent = "Copy link"; }, 2000);
        } catch {
          window.prompt("Copy link:", shareAbs);
        }
      });

      const dl = document.createElement("a");
      dl.className = "btn btn-secondary btn-sm";
      dl.href = vid.video_url;
      dl.download = `${vid.id}.mp4`;
      dl.textContent = "Download MP4";

      const openBtn = document.createElement("button");
      openBtn.type = "button";
      openBtn.className = "btn btn-secondary btn-sm";
      openBtn.textContent = "Edit plan";
      openBtn.addEventListener("click", async () => {
        const detailResp = await apiFetch(`/api/videos/${vid.id}`);
        if (detailResp.ok && onOpenStoryboard) {
          const detail = await detailResp.json();
          onOpenStoryboard(detail);
        }
      });

      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "btn btn-danger btn-sm";
      delBtn.textContent = "Delete";
      delBtn.addEventListener("click", async () => {
        const delResp = await apiFetch(`/api/videos/${vid.id}`, { method: "DELETE" });
        if (delResp.ok) {
          refresh();
        }
      });

      actions.append(copyBtn, dl, openBtn, delBtn);
      row.append(img, title, brand, styleCell, safeZone, modelCell, dur, date, actions);
      listEl.appendChild(row);
    }
  }

  return { refresh };
}
