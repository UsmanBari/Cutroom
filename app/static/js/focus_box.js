export function createFocusBox({ imageUrl, focus, onChange }) {
  const root = document.createElement("div");
  root.className = "focus-widget";

  const head = document.createElement("div");
  head.className = "focus-head";

  const coords = document.createElement("span");
  const clearBtn = document.createElement("button");
  clearBtn.type = "button";
  clearBtn.className = "btn btn-secondary btn-sm";
  clearBtn.textContent = "Clear focus";

  head.append(coords, clearBtn);

  const canvas = document.createElement("div");
  canvas.className = "focus-canvas";
  canvas.setAttribute("role", "img");
  canvas.setAttribute("aria-label", "Drag on screenshot to set camera focus box");

  const img = document.createElement("img");
  img.alt = "Product screenshot";
  if (imageUrl) img.src = imageUrl;

  const rect = document.createElement("div");
  rect.className = "focus-rect";

  canvas.append(img, rect);
  root.append(head, canvas);

  let current = focus ? { ...focus } : null;
  let dragging = null;

  function renderRect() {
    if (!current || current.w <= 0 || current.h <= 0) {
      rect.hidden = true;
      coords.textContent = "Drag on the image to highlight a region";
      clearBtn.hidden = true;
      return;
    }
    rect.hidden = false;
    clearBtn.hidden = false;
    rect.style.left = `${(current.x * 100).toFixed(2)}%`;
    rect.style.top = `${(current.y * 100).toFixed(2)}%`;
    rect.style.width = `${(current.w * 100).toFixed(2)}%`;
    rect.style.height = `${(current.h * 100).toFixed(2)}%`;
    coords.textContent = `Focus x ${current.x.toFixed(2)}, y ${current.y.toFixed(2)}, w ${current.w.toFixed(2)}, h ${current.h.toFixed(2)}`;
  }

  function pointFrac(ev) {
    const box = canvas.getBoundingClientRect();
    const x = Math.max(0, Math.min(1, (ev.clientX - box.left) / Math.max(1, box.width)));
    const y = Math.max(0, Math.min(1, (ev.clientY - box.top) / Math.max(1, box.height)));
    return { x, y };
  }

  canvas.addEventListener("pointerdown", (ev) => {
    if (!imageUrl) return;
    ev.preventDefault();
    canvas.setPointerCapture(ev.pointerId);
    const pt = pointFrac(ev);
    dragging = { startX: pt.x, startY: pt.y };
  });

  canvas.addEventListener("pointermove", (ev) => {
    if (!dragging) return;
    const pt = pointFrac(ev);
    const x = Math.min(dragging.startX, pt.x);
    const y = Math.min(dragging.startY, pt.y);
    const w = Math.max(0.02, Math.abs(pt.x - dragging.startX));
    const h = Math.max(0.02, Math.abs(pt.y - dragging.startY));
    current = {
      x: Number(x.toFixed(3)),
      y: Number(y.toFixed(3)),
      w: Number(Math.min(1 - x, w).toFixed(3)),
      h: Number(Math.min(1 - y, h).toFixed(3)),
    };
    renderRect();
  });

  function finishDrag(ev) {
    if (!dragging) return;
    dragging = null;
    if (canvas.hasPointerCapture(ev.pointerId)) {
      canvas.releasePointerCapture(ev.pointerId);
    }
    if (current && onChange) {
      onChange({ ...current });
    }
  }

  canvas.addEventListener("pointerup", finishDrag);
  canvas.addEventListener("pointercancel", finishDrag);

  clearBtn.addEventListener("click", () => {
    current = null;
    renderRect();
    if (onChange) onChange(null);
  });

  renderRect();

  return {
    element: root,
    setImage(url) {
      imageUrl = url || "";
      img.src = imageUrl;
    },
    setFocus(nextFocus) {
      current = nextFocus ? { ...nextFocus } : null;
      renderRect();
    },
  };
}
