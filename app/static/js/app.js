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

// --- Saved Note Per-Page Paginator (in /notebooks/{subject}) ---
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

// --- Helper: Transform an Image File (Rotate + Crop) via HTML5 Canvas ---
function loadImageFromFile(file) {
  return new Promise((resolve, reject) => {
    const url = URL.createObjectURL(file);
    const img = new Image();
    img.onload = () => {
      URL.revokeObjectURL(url);
      resolve(img);
    };
    img.onerror = (err) => {
      URL.revokeObjectURL(url);
      reject(err);
    };
    img.src = url;
  });
}

async function transformImageFile(file, rotationDeg, cropPct) {
  const img = await loadImageFromFile(file);
  const rad = ((rotationDeg % 360) * Math.PI) / 180;
  const swap = Math.abs(rotationDeg % 180) === 90;

  // Step A: draw rotated image onto full canvas
  const rotW = swap ? img.naturalHeight : img.naturalWidth;
  const rotH = swap ? img.naturalWidth : img.naturalHeight;
  const rotCanvas = document.createElement("canvas");
  rotCanvas.width = rotW;
  rotCanvas.height = rotH;
  const rctx = rotCanvas.getContext("2d");
  rctx.translate(rotW / 2, rotH / 2);
  rctx.rotate(rad);
  rctx.drawImage(img, -img.naturalWidth / 2, -img.naturalHeight / 2);

  // Step B: apply percentage crop trim
  const topPx = Math.round((rotH * (cropPct.top || 0)) / 100);
  const botPx = Math.round((rotH * (cropPct.bottom || 0)) / 100);
  const leftPx = Math.round((rotW * (cropPct.left || 0)) / 100);
  const rightPx = Math.round((rotW * (cropPct.right || 0)) / 100);

  const outW = Math.max(20, rotW - leftPx - rightPx);
  const outH = Math.max(20, rotH - topPx - botPx);

  const outCanvas = document.createElement("canvas");
  outCanvas.width = outW;
  outCanvas.height = outH;
  const octx = outCanvas.getContext("2d");
  octx.drawImage(rotCanvas, leftPx, topPx, outW, outH, 0, 0, outW, outH);

  return new Promise((resolve, reject) => {
    outCanvas.toBlob(
      (blob) => {
        if (!blob) return reject(new Error("Canvas export failed"));
        const outName = file.name.replace(/\.[^.]+$/, "") + ".jpg";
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

// --- Multi-Page Camera + File Upload + Rotate/Crop + Smart Chapter Picker ---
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

  // Crop & Rotate modal elements
  const cropModal = document.getElementById("js-crop-modal");
  const cropCanvas = document.getElementById("js-crop-canvas");
  const cropRotLeft = document.getElementById("js-crop-rot-left");
  const cropRotRight = document.getElementById("js-crop-rot-right");
  const cropReset = document.getElementById("js-crop-reset");
  const cropCancel = document.getElementById("js-crop-cancel-btn");
  const cropApply = document.getElementById("js-crop-apply-btn");
  const rngTop = document.getElementById("rng-crop-top");
  const rngBottom = document.getElementById("rng-crop-bottom");
  const rngLeft = document.getElementById("rng-crop-left");
  const rngRight = document.getElementById("rng-crop-right");
  const valTop = document.getElementById("val-crop-top");
  const valBottom = document.getElementById("val-crop-bottom");
  const valLeft = document.getElementById("val-crop-left");
  const valRight = document.getElementById("val-crop-right");

  let cropState = { idx: -1, img: null, rotation: 0, top: 0, bottom: 0, left: 0, right: 0 };

  function drawCropPreview() {
    if (!cropCanvas || !cropState.img) return;
    const img = cropState.img;
    const swap = Math.abs(cropState.rotation % 180) === 90;
    const rotW = swap ? img.naturalHeight : img.naturalWidth;
    const rotH = swap ? img.naturalWidth : img.naturalHeight;

    // Fit preview nicely within 640px max dimension
    const scale = Math.min(1, 640 / Math.max(rotW, rotH));
    const cw = Math.max(1, Math.round(rotW * scale));
    const ch = Math.max(1, Math.round(rotH * scale));
    cropCanvas.width = cw;
    cropCanvas.height = ch;

    const ctx = cropCanvas.getContext("2d");
    ctx.save();
    ctx.translate(cw / 2, ch / 2);
    ctx.rotate(((cropState.rotation % 360) * Math.PI) / 180);
    ctx.drawImage(
      img,
      (-img.naturalWidth * scale) / 2,
      (-img.naturalHeight * scale) / 2,
      img.naturalWidth * scale,
      img.naturalHeight * scale
    );
    ctx.restore();

    // Draw dark mask outside crop region + bright crop border
    const t = Math.round((ch * cropState.top) / 100);
    const b = Math.round((ch * cropState.bottom) / 100);
    const l = Math.round((cw * cropState.left) / 100);
    const r = Math.round((cw * cropState.right) / 100);

    ctx.fillStyle = "rgba(15, 23, 42, 0.58)";
    ctx.fillRect(0, 0, cw, t);
    ctx.fillRect(0, ch - b, cw, b);
    ctx.fillRect(0, t, l, ch - t - b);
    ctx.fillRect(cw - r, t, r, ch - t - b);

    ctx.strokeStyle = "#38bdf8";
    ctx.lineWidth = 2.5;
    ctx.strokeRect(l + 1, t + 1, Math.max(10, cw - l - r - 2), Math.max(10, ch - t - b - 2));
  }

  function syncCropSliders() {
    if (rngTop) rngTop.value = String(cropState.top);
    if (rngBottom) rngBottom.value = String(cropState.bottom);
    if (rngLeft) rngLeft.value = String(cropState.left);
    if (rngRight) rngRight.value = String(cropState.right);
    if (valTop) valTop.textContent = String(cropState.top);
    if (valBottom) valBottom.textContent = String(cropState.bottom);
    if (valLeft) valLeft.textContent = String(cropState.left);
    if (valRight) valRight.textContent = String(cropState.right);
  }

  async function openCropModal(idx) {
    const file = queuedFiles[idx];
    if (!file || !isImageFile(file) || !cropModal) return;
    try {
      const img = await loadImageFromFile(file);
      cropState = { idx, img, rotation: 0, top: 0, bottom: 0, left: 0, right: 0 };
      syncCropSliders();
      cropModal.classList.remove("hidden");
      drawCropPreview();
    } catch (err) {
      showToast("Could not open image for cropping.");
    }
  }

  function closeCropModal() {
    if (cropModal) cropModal.classList.add("hidden");
    cropState.img = null;
  }

  [
    [rngTop, "top", valTop],
    [rngBottom, "bottom", valBottom],
    [rngLeft, "left", valLeft],
    [rngRight, "right", valRight],
  ].forEach(([el, key, label]) => {
    if (!el) return;
    el.addEventListener("input", () => {
      cropState[key] = parseInt(el.value, 10) || 0;
      if (label) label.textContent = String(cropState[key]);
      drawCropPreview();
    });
  });

  if (cropRotLeft) {
    cropRotLeft.addEventListener("click", () => {
      cropState.rotation = (cropState.rotation - 90 + 360) % 360;
      drawCropPreview();
    });
  }
  if (cropRotRight) {
    cropRotRight.addEventListener("click", () => {
      cropState.rotation = (cropState.rotation + 90) % 360;
      drawCropPreview();
    });
  }
  if (cropReset) {
    cropReset.addEventListener("click", () => {
      cropState.top = 0;
      cropState.bottom = 0;
      cropState.left = 0;
      cropState.right = 0;
      syncCropSliders();
      drawCropPreview();
    });
  }
  if (cropCancel) cropCancel.addEventListener("click", closeCropModal);
  if (cropApply) {
    cropApply.addEventListener("click", async () => {
      const idx = cropState.idx;
      if (idx < 0 || !queuedFiles[idx]) return;
      cropApply.disabled = true;
      cropApply.textContent = "Applying...";
      try {
        const updated = await transformImageFile(queuedFiles[idx], cropState.rotation, cropState);
        queuedFiles[idx] = updated;
        closeCropModal();
        renderQueue();
        showToast(`Updated Page ${idx + 1}!`);
      } catch (err) {
        showToast("Could not apply crop.");
      } finally {
        cropApply.disabled = false;
        cropApply.textContent = "Apply Orientation & Crop";
      }
    });
  }

  // Smart Chapter Picker toggle (select existing vs add new)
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
    const clean = (detectedChapter || "").trim();
    if (!clean) {
      if (chapterPromptEl) {
        chapterPromptEl.textContent =
          "Could not detect the chapter automatically. Please select a previous chapter above or choose '+ Add a new chapter...' to enter one.";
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
        thumb.style.cssText = "width:64px;height:64px;max-width:64px;max-height:64px;object-fit:cover;border-radius:8px;flex-shrink:0;";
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
          queuedFiles[idx] = await transformImageFile(queuedFiles[idx], 270, { top: 0, bottom: 0, left: 0, right: 0 });
          renderQueue();
        });

        const rotR = document.createElement("button");
        rotR.type = "button";
        rotR.className = "btn btn-sm";
        rotR.title = "Rotate 90° Right";
        rotR.innerHTML = "&#8635;";
        rotR.addEventListener("click", async () => {
          queuedFiles[idx] = await transformImageFile(queuedFiles[idx], 90, { top: 0, bottom: 0, left: 0, right: 0 });
          renderQueue();
        });

        const cropBtn = document.createElement("button");
        cropBtn.type = "button";
        cropBtn.className = "btn btn-sm";
        cropBtn.innerHTML = "&#9986; Crop";
        cropBtn.addEventListener("click", () => openCropModal(idx));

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
        statusEl.textContent = `Uploading ${queuedFiles.length} page(s) and running duplicate & chapter checks...`;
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
              " Your original scan/file is saved — select or enter the chapter below to save.";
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
        if (meta.artifact_type && document.getElementById("nb-artifact")) {
          document.getElementById("nb-artifact").value = meta.artifact_type;
        }
        if (meta.note_date && document.getElementById("nb-date")) {
          document.getElementById("nb-date").value = meta.note_date;
        }

        if (reviewCard) {
          reviewCard.classList.remove("hidden");
          reviewCard.scrollIntoView({ behavior: "smooth" });
        }
        if (data.checks) renderCheckBanner(data.checks);
        showToast("Ready! Confirm details and tap Save.");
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
