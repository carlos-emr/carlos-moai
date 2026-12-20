/*
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
*/
(() => {
  const get = (id) => document.getElementById(id);
  const image = get("pdf-page");
  if (!image) return;

  const canvas = get("pdf-view");
  const selector = get("page-number");
  const previous = get("previous-page");
  const next = get("next-page");
  const form = get("feedback");
  const controls = form?.querySelector("fieldset");
  let saving = false;

  function imageReady() {
    const loaded = image.complete && image.naturalWidth > 0;
    image.hidden = !loaded;
    get("page-error").hidden = !image.complete || loaded;
    canvas.setAttribute("aria-busy", String(!image.complete));
    if (controls) controls.disabled = !loaded || saving;
  }

  function loadPage(index) {
    if (!selector.options[index]) return;
    selector.selectedIndex = index;
    previous.disabled = index === 0;
    next.disabled = index === selector.options.length - 1;
    canvas.scrollTo(0, 0);
    image.alt = "Original PDF, page " + (index + 1);
    image.src = selector.value;
    imageReady();
  }

  image.addEventListener("load", imageReady);
  image.addEventListener("error", imageReady);
  imageReady();
  previous.addEventListener("click", () => loadPage(selector.selectedIndex - 1));
  next.addEventListener("click", () => loadPage(selector.selectedIndex + 1));
  selector.addEventListener("change", () => loadPage(selector.selectedIndex));
  get("retry-page").addEventListener("click", () => loadPage(selector.selectedIndex));
  document.querySelectorAll("a.evidence[data-page]").forEach((link) => {
    link.addEventListener("click", (event) => {
      event.preventDefault();
      loadPage(Number(link.dataset.page) - 1);
      canvas.focus();
      canvas.scrollIntoView({ block: "nearest" });
    });
  });

  if (!form) return; // Archived batches are read-only.
  const agree = form.querySelector('[value="agree"]');
  const flag = get("flag");
  const fields = get("flag-fields");
  const reason = get("flag-reason");
  const error = get("feedback-error");
  const hasDraft = () => reason.value || get("correction").value;
  flag.addEventListener("click", () => {
    const opening = fields.hidden;
    if (!opening && hasDraft() && !confirm("Discard this unsaved flag?")) return;
    if (!opening) form.reset();
    fields.hidden = !opening;
    reason.required = opening;
    agree.hidden = opening;
    agree.disabled = opening;
    flag.setAttribute("aria-expanded", String(opening));
    flag.textContent = opening ? "Cancel flag" : "Flag issue";
    if (opening) reason.focus();
  });
  window.addEventListener("beforeunload", (event) => {
    if (saving || hasDraft()) {
      event.preventDefault();
      event.returnValue = true;
    }
  });

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const verdict = event.submitter?.value;
    if (saving || controls.disabled || verdict !== (fields.hidden ? "agree" : "flag")) return;
    const data = new FormData(form);
    data.set("verdict", verdict);
    saving = true;
    controls.disabled = true;
    error.hidden = true;
    get("saving").hidden = false;
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 30000);
    try {
      const response = await fetch(form.action, {
        method: "POST", body: data, credentials: "same-origin", redirect: "error",
        signal: controller.signal,
      });
      const receipt = await response.json();
      if (response.ok && receipt.ok === true && receipt.item === form.dataset.item &&
          receipt.request_id === data.get("request_id") && receipt.review === verdict &&
          receipt.version === Number(data.get("version")) &&
          receipt.review_version === Number(data.get("review_version")) + 1) {
        saving = false;
        form.reset();
        location.assign(form.dataset.next);
        return;
      }
      if (response.ok || typeof receipt.error !== "string") throw new Error();
      error.querySelector("span").textContent = receipt.error;
    } catch {
      error.querySelector("span").textContent =
        "Save not confirmed. Check the current review or retry with the same feedback.";
    } finally {
      clearTimeout(timeout);
    }
    saving = false;
    imageReady();
    get("saving").hidden = true;
    error.hidden = false;
    error.scrollIntoView({ block: "nearest" });
  });
})();
