/*
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
*/
document.addEventListener("click", (event) => {
  const button = event.target.closest("button");
  if (!button) return;
  if (button.dataset.open) document.getElementById(button.dataset.open).showModal();
  if (button.hasAttribute("data-close")) button.closest("dialog").close();
  if (button.hasAttribute("data-zoom")) {
    const zoomed = document.querySelector(".canvas").classList.toggle("zoom");
    button.textContent = zoomed ? "Zoom out" : "Zoom in";
  }
});
