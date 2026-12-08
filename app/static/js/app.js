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
        if (field) {
          field.value = String(val);
        }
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
