/* ClassHub — Self-Contained Vanilla JS (Zero External Dependencies) */

function showToast(message) {
  const existing = document.querySelector(".toast");
  if (existing) existing.remove();
  const el = document.createElement("div");
  el.className = "toast";
  el.textContent = message;
  document.body.appendChild(el);
  setTimeout(() => el.remove(), 2600);
}

// Toggle personal "Done" state on a post
document.addEventListener("change", async (event) => {
  const box = event.target;
  if (!box.classList || !box.classList.contains("js-done-toggle")) return;

  const postId = box.dataset.postId;
  const card = box.closest(".post-card");

  try {
    const resp = await fetch(`/posts/${postId}/toggle-done`, { method: "POST" });
    const data = await resp.json();
    if (data.ok && card) {
      card.classList.toggle("is-done", Boolean(data.is_done));
      box.checked = Boolean(data.is_done);
    }
  } catch (err) {
    showToast("Could not update status.");
  }
});

// Optional AI Auto-Categorize on /post page
document.addEventListener("click", async (event) => {
  const btn = event.target.closest("#js-ai-categorize-btn");
  if (!btn) return;

  const input = document.getElementById("js-ai-raw-text");
  const statusEl = document.getElementById("js-ai-status");
  const rawText = (input ? input.value : "").trim();

  if (!rawText) {
    if (statusEl) statusEl.textContent = "Paste or type a note above first.";
    return;
  }

  btn.disabled = true;
  const originalLabel = btn.textContent;
  btn.textContent = "Categorizing...";
  if (statusEl) statusEl.textContent = "Contacting configured AI endpoint...";

  try {
    const resp = await fetch("/api/ai/categorize", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ raw_text: rawText }),
    });
    const data = await resp.json();
    if (statusEl) statusEl.textContent = data.message || "";

    const fields = data.fields || {};
    const form = document.getElementById("unified-post-form");
    if (form && Object.keys(fields).length > 0) {
      Object.entries(fields).forEach(([key, val]) => {
        if (val === null || val === undefined || val === "") return;
        const field = form.querySelector(`[name="${key}"]`);
        if (field) field.value = String(val);
      });
      showToast("Auto-categorized! Review and click Post.");
    }
  } catch (err) {
    if (statusEl) statusEl.textContent = "AI request failed. Please fill the form manually.";
  } finally {
    btn.disabled = false;
    btn.textContent = originalLabel;
  }
});

// --- Saved Note Per-Page Paginator ---
document.addEventListener("click", (event) => {
  const prevBtn = event.target.closest(".js-pager-prev");
  const nextBtn = event.target.closest(".js-pager-next");
  if (!prevBtn && !nextBtn) return;

  const viewer = event.target.closest(".js-page-viewer");
  if (!viewer) return;

  const slides = Array.from(viewer.querySelectorAll(".js-page-slide"));
  if (slides.length <= 1) return;

  let currentIdx = slides.findIndex((el) => !el.classList.contains("hidden"));
  if (currentIdx < 0) currentIdx = 0;

  if (prevBtn) {
    currentIdx = (currentIdx - 1 + slides.length) % slides.length;
  } else if (nextBtn) {
    currentIdx = (currentIdx + 1) % slides.length;
  }

  slides.forEach((el, idx) => el.classList.toggle("hidden", idx !== currentIdx));
  const curLabel = viewer.querySelector(".js-pager-current");
  if (curLabel) curLabel.textContent = String(currentIdx + 1);
});

// --- Image Loading & Full-Res Transform Helpers ---
function loadImageFromBlobOrUrl(source) {
  return new Promise((resolve, reject) => {
    const img = new Image();
    let objectUrl = null;
    img.onload = () => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      resolve(img);
    };
    img.onerror = (err) => {
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      reject(err);
    };
    if (typeof source === "string") {
      img.src = source;
    } else {
      objectUrl = URL.createObjectURL(source);
      img.src = objectUrl;
    }
  });
}

async function exportRotatedCroppedFile(img, filename, rotationDeg, box) {
  const rad = ((rotationDeg % 360) * Math.PI) / 180;
  const swap = Math.abs(rotationDeg % 180) === 90;

  const rotW = swap ? img.naturalHeight : img.naturalWidth;
  const rotH = swap ? img.naturalWidth : img.naturalHeight;
  const rotCanvas = document.createElement("canvas");
  rotCanvas.width = rotW;
  rotCanvas.height = rotH;
  const rctx = rotCanvas.getContext("2d");
  rctx.translate(rotW / 2, rotH / 2);
  rctx.rotate(rad);
  rctx.drawImage(img, -img.naturalWidth / 2, -img.naturalHeight / 2);

  const sx = Math.max(0, Math.round(rotW * box.x));
  const sy = Math.max(0, Math.round(rotH * box.y));
  const sw = Math.max(20, Math.min(rotW - sx, Math.round(rotW * box.w)));
  const sh = Math.max(20, Math.min(rotH - sy, Math.round(rotH * box.h)));

  const outCanvas = document.createElement("canvas");
  outCanvas.width = sw;
  outCanvas.height = sh;
  const octx = outCanvas.getContext("2d");
  octx.drawImage(rotCanvas, sx, sy, sw, sh, 0, 0, sw, sh);

  return new Promise((resolve, reject) => {
    outCanvas.toBlob(
      (blob) => {
        if (!blob) return reject(new Error("Canvas export failed"));
        const outName = (filename || "page").replace(/\.[^.]+$/, "") + ".jpg";
        resolve(new File([blob], outName, { type: "image/jpeg" }));
      },
      "image/jpeg",
      0.92
    );
  });
}

function isImageFile(file) {
  if (!file) return false;
  if (file.type && file.type.startsWith("image/")) return true;
  return /\.(png|jpe?g|webp|gif|bmp)$/i.test(file.name || "");
}

// --- Shared Direct Touch & Mouse Interactive Crop/Rotate Modal (No Sliders!) ---
const CropModal = (function () {
  const modal = document.getElementById("js-crop-modal");
  const canvas = document.getElementById("js-crop-canvas");
  const rotLeftBtn = document.getElementById("js-crop-rot-left");
  const rotRightBtn = document.getElementById("js-crop-rot-right");
  const resetBtn = document.getElementById("js-crop-reset");
  const cancelBtn = document.getElementById("js-crop-cancel-btn");
  const applyBtn = document.getElementById("js-crop-apply-btn");

  if (!modal || !canvas) return null;

  let state = {
    img: null,
    filename: "page.jpg",
    rotation: 0,
    box: { x: 0, y: 0, w: 1, h: 1 },
    pad: 14,
    imgW: 1,
    imgH: 1,
    onApply: null,
    dragMode: null, // 'nw' | 'ne' | 'sw' | 'se' | 'move' | 'new'
    startPt: null,
    startBox: null,
  };

  const MIN_SIZE = 0.08;

  function clamp(val, min, max) {
    return Math.max(min, Math.min(max, val));
  }

  function getNormalizedPoint(event) {
    const rect = canvas.getBoundingClientRect();
    const scaleX = canvas.width / Math.max(1, rect.width);
    const scaleY = canvas.height / Math.max(1, rect.height);
    const px = (event.clientX - rect.left) * scaleX - state.pad;
    const py = (event.clientY - rect.top) * scaleY - state.pad;
    const x = clamp(px / Math.max(1, state.imgW), 0, 1);
    const y = clamp(py / Math.max(1, state.imgH), 0, 1);
    return { x, y };
  }

  function hitTestHandle(pt) {
    const rect = canvas.getBoundingClientRect();
    const tolX = 30 / Math.max(1, rect.width);
    const tolY = 30 / Math.max(1, rect.height);
    const { x, y, w, h } = state.box;

    if (Math.abs(pt.x - x) <= tolX && Math.abs(pt.y - y) <= tolY) return "nw";
    if (Math.abs(pt.x - (x + w)) <= tolX && Math.abs(pt.y - y) <= tolY) return "ne";
    if (Math.abs(pt.x - x) <= tolX && Math.abs(pt.y - (y + h)) <= tolY) return "sw";
    if (Math.abs(pt.x - (x + w)) <= tolX && Math.abs(pt.y - (y + h)) <= tolY) return "se";
    if (pt.x >= x && pt.x <= x + w && pt.y >= y && pt.y <= y + h) return "move";
    return "new";
  }

  function draw() {
    if (!state.img) return;
    const img = state.img;
    const swap = Math.abs(state.rotation % 180) === 90;
    const rotW = swap ? img.naturalHeight : img.naturalWidth;
    const rotH = swap ? img.naturalWidth : img.naturalHeight;

    const pad = state.pad;
    const scale = Math.min(1, 680 / Math.max(rotW, rotH));
    const iw = Math.max(1, Math.round(rotW * scale));
    const ih = Math.max(1, Math.round(rotH * scale));
    state.imgW = iw;
    state.imgH = ih;

    canvas.width = iw + pad * 2;
    canvas.height = ih + pad * 2;

    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#0f172a";
    ctx.fillRect(0, 0, canvas.width, canvas.height);

    ctx.save();
    ctx.translate(pad + iw / 2, pad + ih / 2);
    ctx.rotate(((state.rotation % 360) * Math.PI) / 180);
    ctx.drawImage(
      img,
      (-img.naturalWidth * scale) / 2,
      (-img.naturalHeight * scale) / 2,
      img.naturalWidth * scale,
      img.naturalHeight * scale
    );
    ctx.restore();

    const bx = pad + Math.round(state.box.x * iw);
    const by = pad + Math.round(state.box.y * ih);
    const bw = Math.round(state.box.w * iw);
    const bh = Math.round(state.box.h * ih);

    // Shaded mask outside crop region (within image bounds)
    ctx.fillStyle = "rgba(15, 23, 42, 0.56)";
    ctx.fillRect(pad, pad, iw, by - pad);
    ctx.fillRect(pad, by + bh, iw, pad + ih - (by + bh));
    ctx.fillRect(pad, by, bx - pad, bh);
    ctx.fillRect(bx + bw, by, pad + iw - (bx + bw), bh);

    // Subtle rule-of-thirds guides
    ctx.strokeStyle = "rgba(255, 255, 255, 0.35)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(bx + bw / 3, by);
    ctx.lineTo(bx + bw / 3, by + bh);
    ctx.moveTo(bx + (2 * bw) / 3, by);
    ctx.lineTo(bx + (2 * bw) / 3, by + bh);
    ctx.moveTo(bx, by + bh / 3);
    ctx.lineTo(bx + bw, by + bh / 3);
    ctx.moveTo(bx, by + (2 * bh) / 3);
    ctx.lineTo(bx + bw, by + (2 * bh) / 3);
    ctx.stroke();

    // Crop box border
    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.5;
    ctx.strokeRect(bx, by, bw, bh);

    // 4 Corner handles (unclipped thanks to canvas padding, easy to grab)
    const corners = [
      [bx, by],
      [bx + bw, by],
      [bx, by + bh],
      [bx + bw, by + bh],
    ];
    corners.forEach(([cx, cy]) => {
      ctx.beginPath();
      ctx.arc(cx, cy, 10, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.lineWidth = 3;
      ctx.strokeStyle = "#0284c7";
      ctx.stroke();
    });
  }

  canvas.addEventListener("pointerdown", (e) => {
    if (!state.img) return;
    e.preventDefault();
    canvas.setPointerCapture(e.pointerId);
    const pt = getNormalizedPoint(e);
    state.dragMode = hitTestHandle(pt);
    state.startPt = pt;
    state.startBox = { ...state.box };
    if (state.dragMode === "new") {
      state.box = { x: pt.x, y: pt.y, w: MIN_SIZE, h: MIN_SIZE };
      draw();
    }
  });

  canvas.addEventListener("pointermove", (e) => {
    if (!state.dragMode || !state.startPt || !state.startBox) return;
    e.preventDefault();
    const pt = getNormalizedPoint(e);
    const sb = state.startBox;
    const dx = pt.x - state.startPt.x;
    const dy = pt.y - state.startPt.y;

    if (state.dragMode === "move") {
      state.box.x = clamp(sb.x + dx, 0, 1 - sb.w);
      state.box.y = clamp(sb.y + dy, 0, 1 - sb.h);
    } else if (state.dragMode === "nw") {
      const nx = clamp(sb.x + dx, 0, sb.x + sb.w - MIN_SIZE);
      const ny = clamp(sb.y + dy, 0, sb.y + sb.h - MIN_SIZE);
      state.box = { x: nx, y: ny, w: sb.x + sb.w - nx, h: sb.y + sb.h - ny };
    } else if (state.dragMode === "ne") {
      const ny = clamp(sb.y + dy, 0, sb.y + sb.h - MIN_SIZE);
      const nw = clamp(sb.w + dx, MIN_SIZE, 1 - sb.x);
      state.box = { x: sb.x, y: ny, w: nw, h: sb.y + sb.h - ny };
    } else if (state.dragMode === "sw") {
      const nx = clamp(sb.x + dx, 0, sb.x + sb.w - MIN_SIZE);
      const nh = clamp(sb.h + dy, MIN_SIZE, 1 - sb.y);
      state.box = { x: nx, y: sb.y, w: sb.x + sb.w - nx, h: nh };
    } else if (state.dragMode === "se") {
      const nw = clamp(sb.w + dx, MIN_SIZE, 1 - sb.x);
      const nh = clamp(sb.h + dy, MIN_SIZE, 1 - sb.y);
      state.box = { x: sb.x, y: sb.y, w: nw, h: nh };
    } else if (state.dragMode === "new") {
      const x1 = Math.min(state.startPt.x, pt.x);
      const y1 = Math.min(state.startPt.y, pt.y);
      const x2 = Math.max(state.startPt.x, pt.x);
      const y2 = Math.max(state.startPt.y, pt.y);
      state.box = {
        x: x1,
        y: y1,
        w: Math.max(MIN_SIZE, x2 - x1),
        h: Math.max(MIN_SIZE, y2 - y1),
      };
    }
    draw();
  });

  function endDrag() {
    state.dragMode = null;
    state.startPt = null;
    state.startBox = null;
  }
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);

  if (rotLeftBtn) {
    rotLeftBtn.addEventListener("click", () => {
      state.rotation = (state.rotation - 90 + 360) % 360;
      state.box = { x: 0, y: 0, w: 1, h: 1 };
      draw();
    });
  }
  if (rotRightBtn) {
    rotRightBtn.addEventListener("click", () => {
      state.rotation = (state.rotation + 90) % 360;
      state.box = { x: 0, y: 0, w: 1, h: 1 };
      draw();
    });
  }
  if (resetBtn) {
    resetBtn.addEventListener("click", () => {
      state.rotation = 0;
      state.box = { x: 0, y: 0, w: 1, h: 1 };
      draw();
    });
  }

  function close() {
    modal.classList.add("hidden");
    state.img = null;
    state.onApply = null;
  }

  if (cancelBtn) cancelBtn.addEventListener("click", close);

  if (applyBtn) {
    applyBtn.addEventListener("click", async () => {
      if (!state.img || !state.onApply) return;
      const origLabel = applyBtn.textContent;
      applyBtn.disabled = true;
      applyBtn.textContent = "Applying...";
      try {
        const croppedFile = await exportRotatedCroppedFile(
          state.img,
          state.filename,
          state.rotation,
          state.box
        );
        await state.onApply(croppedFile);
        close();
      } catch (err) {
        showToast("Could not apply crop.");
      } finally {
        applyBtn.disabled = false;
        applyBtn.textContent = origLabel;
      }
    });
  }

  return {
    async open(source, filename, onApply) {
      try {
        const img = await loadImageFromBlobOrUrl(source);
        state.img = img;
        state.filename = filename || "page.jpg";
        state.rotation = 0;
        state.box = { x: 0, y: 0, w: 1, h: 1 };
        state.onApply = onApply;
        modal.classList.remove("hidden");
        draw();
      } catch (err) {
        showToast("Could not open image for cropping.");
      }
    },
  };
})();

// --- Edit Mode: Crop / Rotate an Already-Saved Page Inside a Topic ---
document.addEventListener("click", (event) => {
  const btn = event.target.closest(".js-edit-saved-crop");
  if (!btn || !CropModal) return;

  const imageUrl = btn.dataset.imageUrl;
  const saveUrl = btn.dataset.saveUrl;
  const filename = btn.dataset.filename || "page.jpg";
  if (!imageUrl || !saveUrl) return;

  const freshUrl = imageUrl + (imageUrl.includes("?") ? "&" : "?") + "t=" + Date.now();
  CropModal.open(freshUrl, filename, async (croppedFile) => {
    const fd = new FormData();
    fd.append("file", croppedFile);
    const resp = await fetch(saveUrl, { method: "POST", body: fd });
    const data = await resp.json();
    if (data.ok) {
      showToast("Page updated!");
      const url = new URL(window.location.href);
      url.searchParams.set("_v", String(Date.now()));
      window.location.replace(url.toString());
    } else {
      showToast(data.error || "Failed to save cropped page.");
    }
  });
});

// --- Global Read-Only Timetable Modal (Launchable from anywhere) ---
(function initTimetableModal() {
  const openBtn = document.getElementById("js-open-timetable-btn");
  const closeBtn = document.getElementById("js-close-timetable-btn");
  const modal = document.getElementById("js-timetable-modal");
  const body = document.getElementById("js-timetable-body");
  if (!openBtn || !modal || !body) return;

  async function openTimetable() {
    modal.classList.remove("hidden");
    body.innerHTML = '<div class="empty-state">Loading timetable...</div>';
    try {
      const resp = await fetch("/api/timetable");
      const data = await resp.json();
      const days = data.days || [];
      const periods = data.periods || [];
      const grid = data.grid || {};
      const today = data.today || "";

      let hasAny = false;
      days.forEach((d) => {
        periods.forEach((p) => {
          if (grid[d] && grid[d][String(p)]) hasAny = true;
        });
      });

      if (!hasAny) {
        body.innerHTML =
          '<div class="empty-state">No timetable has been designed yet.' +
          (data.is_admin ? ' Tap <strong>Edit Timetable</strong> above to set up the 5×9 grid.' : "") +
          "</div>";
        return;
      }

      let html = '<table class="tt-table"><thead><tr><th>P</th>';
      days.forEach((d) => {
        const cls = d === today ? ' class="tt-today"' : "";
        html += `<th${cls}>${d.slice(0, 3)}${d === today ? " ★" : ""}</th>`;
      });
      html += "</tr></thead><tbody>";

      periods.forEach((p) => {
        html += `<tr><td class="tt-period-col"><strong>P${p}</strong></td>`;
        days.forEach((d) => {
          const val = (grid[d] && grid[d][String(p)]) || "—";
          const cls = d === today ? ' class="tt-today"' : "";
          html += `<td${cls}>${val}</td>`;
        });
        html += "</tr>";
      });
      html += "</tbody></table>";
      body.innerHTML = html;
    } catch (err) {
      body.innerHTML = '<div class="alert alert-error">Could not load timetable.</div>';
    }
  }

  openBtn.addEventListener("click", openTimetable);
  if (closeBtn) closeBtn.addEventListener("click", () => modal.classList.add("hidden"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.add("hidden");
  });
})();

// --- Global Read-Only Class Assistant Chatbot Modal ---
(function initClassAssistant() {
  const openBtn = document.getElementById("js-open-chat-btn");
  const closeBtn = document.getElementById("js-close-chat-btn");
  const modal = document.getElementById("js-chat-modal");
  const form = document.getElementById("js-chat-form");
  const input = document.getElementById("js-chat-input");
  const sendBtn = document.getElementById("js-chat-send-btn");
  const messagesEl = document.getElementById("js-chat-messages");
  if (!openBtn || !modal || !form || !input || !messagesEl) return;

  function appendMessage(role, text, links) {
    const bubble = document.createElement("div");
    bubble.className = role === "user" ? "chat-msg chat-msg-user" : "chat-msg chat-msg-bot";
    bubble.textContent = text;

    if (links && links.length > 0) {
      const linkWrap = document.createElement("div");
      linkWrap.className = "chat-links";
      links.forEach((lnk) => {
        const a = document.createElement("a");
        a.href = lnk.url;
        a.className = "btn btn-sm btn-primary";
        a.textContent = lnk.label + " →";
        linkWrap.appendChild(a);
      });
      bubble.appendChild(linkWrap);
    }

    messagesEl.appendChild(bubble);
    messagesEl.scrollTop = messagesEl.scrollHeight;
  }

  async function askQuestion(question) {
    const q = (question || "").trim();
    if (!q) return;
    appendMessage("user", q);
    input.value = "";
    if (sendBtn) sendBtn.disabled = true;

    const thinking = document.createElement("div");
    thinking.className = "chat-msg chat-msg-bot text-muted";
    thinking.textContent = "Checking your notebooks & timetable...";
    messagesEl.appendChild(thinking);
    messagesEl.scrollTop = messagesEl.scrollHeight;

    try {
      const resp = await fetch("/api/chat", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message: q }),
      });
      const data = await resp.json();
      thinking.remove();
      appendMessage("bot", data.answer || "No answer available.", data.links || []);
    } catch (err) {
      thinking.remove();
      appendMessage("bot", "Could not reach the assistant right now. Please try again.");
    } finally {
      if (sendBtn) sendBtn.disabled = false;
      input.focus();
    }
  }

  openBtn.addEventListener("click", () => {
    modal.classList.remove("hidden");
    setTimeout(() => input.focus(), 100);
  });
  if (closeBtn) closeBtn.addEventListener("click", () => modal.classList.add("hidden"));
  modal.addEventListener("click", (e) => {
    if (e.target === modal) modal.classList.add("hidden");
  });

  form.addEventListener("submit", (e) => {
    e.preventDefault();
    askQuestion(input.value);
  });

  document.querySelectorAll(".js-chat-chip").forEach((chip) => {
    chip.addEventListener("click", () => askQuestion(chip.dataset.q || chip.textContent));
  });
})();

// --- Multi-Page Camera + File Upload + Rotate/Crop + Smart Topic Picker ---
(function initNotebookCapture() {
  const captureCard = document.getElementById("step-capture-card");
  if (!captureCard) return;

  const queuedFiles = [];
  let processedPages = [];
  let previewIdx = 0;

  const cameraInput = document.getElementById("js-camera-input");
  const cameraBtn = document.getElementById("js-camera-trigger-btn");
  const edocInput = document.getElementById("js-edoc-input");
  const edocBtn = document.getElementById("js-edoc-trigger-btn");
  const queueWrap = document.getElementById("js-page-queue-wrap");
  const queueEl = document.getElementById("js-page-queue");
  const countEl = document.getElementById("js-page-count");
  const processBtn = document.getElementById("js-process-pages-btn");
  const statusEl = document.getElementById("js-process-status");
  const reviewCard = document.getElementById("step-review-card");

  const previewWrap = document.getElementById("js-step2-pages-preview");
  const previewContainer = document.getElementById("js-preview-slide-container");
  const previewCurEl = document.getElementById("js-preview-cur");
  const previewTotEl = document.getElementById("js-preview-tot");
  const prevPreviewBtn = document.getElementById("js-prev-preview-btn");
  const nextPreviewBtn = document.getElementById("js-next-preview-btn");

  const chapterSelect = document.getElementById("nb-chapter-select");
  const chapterNewWrap = document.getElementById("nb-chapter-new-wrap");
  const chapterNewInput = document.getElementById("nb-chapter-new");
  const chapterPromptEl = document.getElementById("js-chapter-prompt");

  function syncChapterInput() {
    if (!chapterSelect || !chapterNewWrap) return;
    const isNew = chapterSelect.value === "__new__";
    chapterNewWrap.classList.toggle("hidden", !isNew);
  }

  if (chapterSelect) {
    chapterSelect.addEventListener("change", () => {
      syncChapterInput();
      if (chapterPromptEl && chapterSelect.value !== "") {
        chapterPromptEl.classList.add("hidden");
      }
    });
    syncChapterInput();
  }

  function applyDetectedChapter(detectedChapter) {
    if (!chapterSelect || !chapterNewWrap || !chapterNewInput) return;
    const preselected = (chapterSelect.dataset.preselected || "").trim();
    if (preselected) {
      if (chapterPromptEl) chapterPromptEl.classList.add("hidden");
      return;
    }
    const clean = (detectedChapter || "").trim();
    if (!clean) {
      if (chapterPromptEl) {
        chapterPromptEl.textContent =
          "Could not detect the topic automatically. Please select an existing topic above or choose '+ Add a new topic...' to enter one.";
        chapterPromptEl.classList.remove("hidden");
      }
      return;
    }

    const options = Array.from(chapterSelect.options);
    const match = options.find(
      (opt) => opt.value && opt.value !== "__new__" && opt.value.toLowerCase() === clean.toLowerCase()
    );
    if (match) {
      chapterSelect.value = match.value;
      chapterNewInput.value = "";
      syncChapterInput();
    } else {
      chapterSelect.value = "__new__";
      chapterNewInput.value = clean;
      syncChapterInput();
    }
    if (chapterPromptEl) chapterPromptEl.classList.add("hidden");
  }

  function renderQueue() {
    if (!queueEl || !queueWrap || !countEl) return;
    countEl.textContent = String(queuedFiles.length);
    queueWrap.classList.toggle("hidden", queuedFiles.length === 0);
    queueEl.innerHTML = "";

    queuedFiles.forEach((file, idx) => {
      const row = document.createElement("div");
      row.className = "check-row";
      row.style.alignItems = "center";

      if (isImageFile(file)) {
        const thumb = document.createElement("img");
        thumb.className = "page-thumb";
        thumb.width = 64;
        thumb.height = 64;
        thumb.style.cssText =
          "width:64px;height:64px;max-width:64px;max-height:64px;object-fit:cover;border-radius:8px;flex-shrink:0;";
        const thumbUrl = URL.createObjectURL(file);
        thumb.src = thumbUrl;
        thumb.onload = () => URL.revokeObjectURL(thumbUrl);
        row.appendChild(thumb);
      }

      const body = document.createElement("div");
      body.className = "check-body";
      body.innerHTML = `<div class="check-title">Page ${idx + 1}: ${file.name}</div><div class="text-muted">${Math.max(1, Math.round(file.size / 1024))} KB</div>`;

      const actions = document.createElement("div");
      actions.className = "flex-wrap mt-8";

      if (isImageFile(file)) {
        const rotL = document.createElement("button");
        rotL.type = "button";
        rotL.className = "btn btn-sm";
        rotL.title = "Rotate 90° Left";
        rotL.innerHTML = "&#8634;";
        rotL.addEventListener("click", async () => {
          const img = await loadImageFromBlobOrUrl(queuedFiles[idx]);
          queuedFiles[idx] = await exportRotatedCroppedFile(img, queuedFiles[idx].name, 270, { x: 0, y: 0, w: 1, h: 1 });
          renderQueue();
        });

        const rotR = document.createElement("button");
        rotR.type = "button";
        rotR.className = "btn btn-sm";
        rotR.title = "Rotate 90° Right";
        rotR.innerHTML = "&#8635;";
        rotR.addEventListener("click", async () => {
          const img = await loadImageFromBlobOrUrl(queuedFiles[idx]);
          queuedFiles[idx] = await exportRotatedCroppedFile(img, queuedFiles[idx].name, 90, { x: 0, y: 0, w: 1, h: 1 });
          renderQueue();
        });

        const cropBtn = document.createElement("button");
        cropBtn.type = "button";
        cropBtn.className = "btn btn-sm";
        cropBtn.innerHTML = "&#9986; Crop";
        cropBtn.addEventListener("click", () => {
          if (!CropModal) return;
          CropModal.open(queuedFiles[idx], queuedFiles[idx].name, async (croppedFile) => {
            queuedFiles[idx] = croppedFile;
            renderQueue();
            showToast(`Cropped Page ${idx + 1}!`);
          });
        });

        actions.appendChild(rotL);
        actions.appendChild(rotR);
        actions.appendChild(cropBtn);
      }

      const removeBtn = document.createElement("button");
      removeBtn.type = "button";
      removeBtn.className = "btn btn-sm btn-danger";
      removeBtn.textContent = "Remove";
      removeBtn.addEventListener("click", () => {
        queuedFiles.splice(idx, 1);
        renderQueue();
      });
      actions.appendChild(removeBtn);

      body.appendChild(actions);
      row.appendChild(body);
      queueEl.appendChild(row);
    });

    if (cameraBtn) {
      cameraBtn.innerHTML =
        queuedFiles.length > 0
          ? `&#128247; + Add Photo (Page ${queuedFiles.length + 1})`
          : "&#128247; Take Photo";
    }
  }

  function renderStep2Preview() {
    if (!previewWrap || !previewContainer || processedPages.length === 0) return;
    previewWrap.classList.remove("hidden");
    const pg = processedPages[previewIdx];
    if (previewCurEl) previewCurEl.textContent = String(previewIdx + 1);
    if (previewTotEl) previewTotEl.textContent = String(processedPages.length);

    let html = `<div class="text-muted" style="margin-bottom:6px;">Page ${pg.page_number}: <strong>${pg.original_filename}</strong></div>`;

    if (pg.native_kind === "image" && pg.original_preview_url) {
      html += `<img src="${pg.original_preview_url}" alt="Page ${pg.page_number}" class="preview-img" />`;
    } else if (pg.native_kind === "pdf" && pg.original_preview_url) {
      html += `<iframe class="html-page-frame" src="${pg.original_preview_url}" title="Preview Page ${pg.page_number} PDF"></iframe>`;
    } else if (pg.html_preview_url) {
      html += `<iframe class="html-page-frame" src="${pg.html_preview_url}" sandbox="allow-same-origin" title="Preview Page ${pg.page_number}"></iframe>`;
    } else {
      html += `<div class="alert alert-info">File queued: ${pg.original_filename}</div>`;
    }
    previewContainer.innerHTML = html;
  }

  if (prevPreviewBtn) {
    prevPreviewBtn.addEventListener("click", () => {
      if (processedPages.length <= 1) return;
      previewIdx = (previewIdx - 1 + processedPages.length) % processedPages.length;
      renderStep2Preview();
    });
  }
  if (nextPreviewBtn) {
    nextPreviewBtn.addEventListener("click", () => {
      if (processedPages.length <= 1) return;
      previewIdx = (previewIdx + 1) % processedPages.length;
      renderStep2Preview();
    });
  }

  if (cameraBtn && cameraInput) {
    cameraBtn.addEventListener("click", () => cameraInput.click());
    cameraInput.addEventListener("change", () => {
      if (cameraInput.files && cameraInput.files.length > 0) {
        Array.from(cameraInput.files).forEach((f) => queuedFiles.push(f));
        cameraInput.value = "";
        renderQueue();
        showToast(`Added Page ${queuedFiles.length}. Rotate/crop or add more pages.`);
      }
    });
  }

  if (edocBtn && edocInput) {
    edocBtn.addEventListener("click", () => edocInput.click());
    edocInput.addEventListener("change", () => {
      if (edocInput.files && edocInput.files.length > 0) {
        Array.from(edocInput.files).forEach((f) => queuedFiles.push(f));
        edocInput.value = "";
        renderQueue();
        showToast(`Queued ${queuedFiles.length} page(s).`);
      }
    });
  }

  function renderCheckBanner(checks) {
    const box = document.getElementById("js-nb-check-result");
    if (!box || !checks) return;
    const parts = [];
    if (checks.duplicates && checks.duplicates.length > 0) {
      const list = checks.duplicates
        .map((d) => `"${d.title}" (${d.similarity_pct}% match, ${d.note_date})`)
        .join("; ");
      parts.push(`Possible duplicate found: ${list}`);
    }
    if (checks.relevance && !checks.relevance.is_relevant && checks.relevance.message) {
      parts.push(checks.relevance.message);
    }

    box.classList.remove("hidden");
    if (parts.length > 0) {
      box.className = "alert alert-warning";
      box.textContent = parts.join(" | ");
    } else {
      box.className = "alert alert-success";
      box.textContent = "Checks passed: No duplicates found and content matches the subject.";
    }
  }

  if (processBtn) {
    processBtn.addEventListener("click", async () => {
      if (queuedFiles.length === 0) {
        if (statusEl) {
          statusEl.className = "alert alert-warning";
          statusEl.textContent = "Take at least one photo or choose a file first.";
        }
        return;
      }

      const formData = new FormData();
      formData.append("subject", processBtn.dataset.subject || "Mathematics");
      queuedFiles.forEach((f) => formData.append("files", f));

      processBtn.disabled = true;
      const orig = processBtn.textContent;
      processBtn.textContent = "Uploading & Checking...";
      if (statusEl) {
        statusEl.className = "alert alert-info";
        statusEl.textContent = `Uploading ${queuedFiles.length} page(s) and running duplicate & topic checks...`;
      }

      try {
        const resp = await fetch("/api/notebooks/process", { method: "POST", body: formData });
        const data = await resp.json();

        processedPages = data.pages || [];
        previewIdx = 0;

        const savedPagesEl = document.getElementById("nb-saved-pages-json");
        const sourceEl = document.getElementById("nb-source-filename");
        if (savedPagesEl) savedPagesEl.value = JSON.stringify(processedPages);
        if (sourceEl) sourceEl.value = processedPages.map((p) => p.original_filename).join(", ");

        if (processedPages.length > 0) {
          renderStep2Preview();
        }

        if (!data.ok) {
          if (statusEl) {
            statusEl.className = "alert alert-warning";
            statusEl.textContent =
              (data.message || "OCR unavailable.") +
              " Your original scan/file is saved — select or enter the topic below to save.";
          }
          applyDetectedChapter("");
          if (reviewCard) reviewCard.classList.remove("hidden");
          return;
        }

        if (statusEl) {
          statusEl.className = "alert alert-success";
          statusEl.textContent = data.message + (data.ai_used ? " Metadata detected by AI." : "");
        }

        const meta = data.metadata || {};
        if (meta.subject && document.getElementById("nb-subject")) {
          document.getElementById("nb-subject").value = meta.subject;
        }
        applyDetectedChapter(meta.chapter || "");
        if (meta.note_date && document.getElementById("nb-date")) {
          document.getElementById("nb-date").value = meta.note_date;
        }

        if (reviewCard) {
          reviewCard.classList.remove("hidden");
          reviewCard.scrollIntoView({ behavior: "smooth" });
        }
        if (data.checks) renderCheckBanner(data.checks);
        showToast("Ready! Confirm topic and tap Save.");
      } catch (err) {
        if (statusEl) {
          statusEl.className = "alert alert-error";
          statusEl.textContent = "Network or server error during upload. Check terminal logs.";
        }
        if (reviewCard) reviewCard.classList.remove("hidden");
      } finally {
        processBtn.disabled = false;
        processBtn.textContent = orig;
      }
    });
  }
})();
