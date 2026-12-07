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

// Toggle personal checklist item (homework or reminder)
document.addEventListener("change", async (event) => {
  const box = event.target;
  if (!box.classList || !box.classList.contains("js-check-toggle")) return;

  const itemType = box.dataset.itemType;
  const itemId = box.dataset.itemId;
  const row = box.closest(".check-row");

  const formData = new FormData();
  formData.append("item_type", itemType);
  formData.append("item_id", itemId);

  try {
    const resp = await fetch("/checklist/toggle", {
      method: "POST",
      body: formData,
    });
    const data = await resp.json();
    if (data.ok && row) {
      row.classList.toggle("is-done", Boolean(data.is_done));
      box.checked = Boolean(data.is_done);
    }
  } catch (err) {
    showToast("Could not update checklist.");
  }
});

// Copy WhatsApp Digest
document.addEventListener("click", async (event) => {
  const btn = event.target.closest(".js-copy-digest");
  if (!btn) return;
  const targetId = btn.dataset.target;
  const source = document.getElementById(targetId);
  if (!source) return;

  try {
    await navigator.clipboard.writeText(source.value || source.textContent || "");
    showToast("Digest copied for WhatsApp!");
  } catch (err) {
    source.select();
    document.execCommand("copy");
    showToast("Digest copied!");
  }
});

// Toggle collapsible panels
document.addEventListener("click", (event) => {
  const trigger = event.target.closest(".js-toggle-target");
  if (!trigger) return;
  const target = document.getElementById(trigger.dataset.target);
  if (target) {
    target.classList.toggle("hidden");
  }
});

// Optional AI Smart Fill on /add page
document.addEventListener("click", async (event) => {
  const btn = event.target.closest("#js-ai-parse-btn");
  if (!btn) return;

  const input = document.getElementById("js-ai-raw-text");
  const statusEl = document.getElementById("js-ai-status");
  const entryType = btn.dataset.entryType || "homework";
  const rawText = (input ? input.value : "").trim();

  if (!rawText) {
    if (statusEl) statusEl.textContent = "Paste a message above first.";
    return;
  }

  btn.disabled = true;
  const originalLabel = btn.textContent;
  btn.textContent = "Parsing...";
  if (statusEl) statusEl.textContent = "Contacting configured AI endpoint...";

  try {
    const resp = await fetch("/api/ai/parse", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ raw_text: rawText, entry_type: entryType }),
    });
    const data = await resp.json();
    if (statusEl) statusEl.textContent = data.message || "";

    const fields = data.fields || {};
    const form = document.getElementById(`form-${entryType}`);
    if (form && Object.keys(fields).length > 0) {
      Object.entries(fields).forEach(([key, val]) => {
        if (val === null || val === undefined || val === "") return;
        const field = form.querySelector(`[name="${key}"]`);
        if (field) {
          field.value = String(val);
        }
      });
      showToast("Form auto-filled! Review and save.");
    }
  } catch (err) {
    if (statusEl) statusEl.textContent = "AI request failed. Please fill the form manually.";
  } finally {
    btn.disabled = false;
    btn.textContent = originalLabel;
  }
});
