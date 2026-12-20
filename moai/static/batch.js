/*
SPDX-FileCopyrightText: Copyright (c) 2026 CARLOS Contributors
SPDX-License-Identifier: AGPL-3.0-only
*/
(() => {
  "use strict";
  const byId = id => document.getElementById(id);
  const board = byId("batch-board");
  const picker = byId("batch-picker");
  const csrf = document.querySelector(".batch-page [name=csrfmiddlewaretoken]").value;
  const pageSize = 25;
  const maxBytes = 25 * 1024 * 1024;
  const maxTransfers = 3;
  const secure = !!window.crypto?.subtle && !!crypto.randomUUID;
  const states = {awaiting:"Awaiting upload", uploading:"Uploading", queued:"Queued",
    processing:"Processing", ready:"Ready", failed:"Failed", cancelled:"Cancelled"};
  const actions = {assign:"Assign unread", review:"Provider + staff review", staff:"Patient · staff only", mail:"Mail triage", unchecked:"No decision"};
  const files = new Map();
  const sending = new Set();
  const filters = [...byId("batch-filters").querySelectorAll("select")];
  const initial = new URLSearchParams(location.search);
  let page = Math.max(1, Number.parseInt(initial.get("p"), 10) || 1);
  let batch, rows = [], polling, timer, blocked = false, pendingAction = null;
  let anchor = location.hash.slice(1);
  let preparing = false, reselecting = false, tableState;

  function text(tag, value, cls = "") {
    const node = document.createElement(tag);
    node.textContent = value;
    node.className = cls;
    return node;
  }

  function button(label, onClick, extra = "") {
    const el = text("button", label, "secondary small-btn " + extra);
    el.type = "button";
    el.onclick = onClick;
    return el;
  }

  function message(id, description, retry) {
    const node = byId(id);
    node.textContent = description;
    if (retry) node.append(button("Try again", retry));
    node.hidden = !description;
  }

  function warn(reason, retry) {
    message("batch-error", reason, retry);
  }

  function notice(reason) {
    message("batch-notice", reason);
  }

  async function request(path, body) {
    const headers = {"Accept":"application/json"};
    if (body) {
      headers["X-CSRFToken"] = csrf;
      if (!(body instanceof FormData)) {
        headers["Content-Type"] = "application/json";
        body = JSON.stringify(body);
      }
    }
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 90000);
    try {
      const response = await fetch(path, {
        method: body ? "POST" : "GET", body, headers,
        redirect: "manual", cache: "no-store", signal: controller.signal
      });
      if (response.type === "opaqueredirect" || [401,403].includes(response.status)) {
        throw Error("Access could not be confirmed. Check your sign-in and reopen My batches.");
      }
      if (!response.headers.get("content-type")?.includes("application/json")) {
        throw Error("No valid response. Check the connection and refresh the batch.");
      }
      const data = await response.json();
      if (!response.ok || data.ok !== true) {
        const error = Error(data.error || "The server could not confirm this request.");
        error.rejected = response.status >= 400 && response.status < 500;
        throw error;
      }
      return data;
    } finally {
      clearTimeout(timeout);
    }
  }

  async function digest(file) {
    const bytes = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    return Array.from(new Uint8Array(bytes), n => n.toString(16).padStart(2,"0")).join("");
  }

  function size(bytes) {
    if (bytes < 1024) return bytes + " B";
    return bytes < 1048576 ? Math.ceil(bytes / 1024) + " KiB" : (bytes / 1048576).toFixed(1) + " MiB";
  }

  function path() {
    return "/batches/" + board.dataset.id + "/";
  }

  function paginate(el, n, pageNo, move) {
    const focus = el.contains(document.activeElement) ? document.activeElement.textContent : "";
    el.replaceChildren();
    if (n <= pageSize) return;
    const total = Math.ceil(n / pageSize);
    const previous = button("Previous", () => move(pageNo-1));
    const next = button("Next", () => move(pageNo+1));
    previous.disabled = pageNo === 1;
    next.disabled = pageNo === total;
    el.append(previous, "Page " + pageNo + " of " + total, next);
    if (focus) {
      const target = focus === "Previous" ? previous : next;
      const fallback = pageNo === 1 ? next : previous;
      (target.disabled ? fallback : target).focus({preventScroll:true});
    }
  }

  function displayName(file) {
    const name = file.name.replace(/[\u0000-\u001f/\\]/g, "_").trim();
    if (!name) return "Unnamed file";
    const chars = [...name];
    return chars.length > 255 ? chars.slice(0, 250).join("") + "…" + chars.slice(-4).join("") : name;
  }

  function setupPicker() {
    const fileInput = byId("pdf-files"), zone = byId("drop-zone");
    const start = byId("start-preview"), cancel = byId("cancel-selection");
    const choice = byId("clinic-choice"), mock = byId("mock-clinic");
    const total = byId("selection-total"), note = byId("selection-note");
    const selection = [];
    let selectionPage = 1, registration = null, token = 0;
    function settings() {
      byId("clinic-settings").hidden = !mock.checked;
      if (!mock.checked) return;
      const meta = choice.selectedOptions[0].dataset;
      byId("clinic-meta").textContent = (Number(meta.size) ? meta.size : "15–100") +
        " providers · Data version " + meta.version;
    }
    byId("check-options").onchange = settings;
    settings();
    function problem(file) {
      if (!file.size) return "Empty file";
      if (file.size > maxBytes) return "Over 25 MiB";
      if (!file.name.toLowerCase().endsWith(".pdf")) return "Choose a PDF";
      return "";
    }
    function render() {
      const n = selection.length;
      byId("selection").hidden = !n;
      selectionPage = Math.max(1, Math.min(selectionPage, Math.ceil(n / pageSize)));
      const begin = (selectionPage - 1) * pageSize;
      const list = byId("selected-files");
      list.replaceChildren();
      selection.slice(begin, begin + pageSize).forEach((file, i) => {
        const li = document.createElement("li");
        li.append(text("span", displayName(file), "name"), text("small", size(file.size)));
        if (problem(file)) li.append(text("small", problem(file), "danger"));
        const remove = button("Remove", () => {
          if (!preparing) {
            selection.splice(begin + i, 1);
            render();
          }
        });
        remove.disabled = preparing;
        remove.setAttribute("aria-label", "Remove " + displayName(file));
        li.append(remove);
        list.append(li);
      });
      paginate(byId("selection-nav"), n, selectionPage, p => {
        selectionPage = p;
        render();
        list.scrollTop = 0;
      });
      const bad = selection.filter(problem).length;
      total.textContent = n ? n + " selected · " + size(selection.reduce((sum, file) => sum + file.size, 0)) : "No files selected";
      note.textContent = bad ? bad + (bad === 1 ? " invalid file" : " invalid files") +
        " will be marked failed. Remove or continue." :
        "Files stay on this device until you start the preview.";
      start.disabled = !n || preparing || start.hasAttribute("data-paused");
      cancel.disabled = !n;
      byId("choose-files").disabled = byId("check-options").disabled = !secure || preparing;
      byId("preparing").hidden = !preparing;
    }

    function add(items) {
      if (!secure || preparing) return;
      for (const file of items) selection.push(file);
      render();
    }
    byId("choose-files").onclick = () => fileInput.click();
    fileInput.onchange = () => { add(fileInput.files); fileInput.value = ""; };
    zone.ondragover = event => { event.preventDefault(); zone.classList.add("dragging"); };
    zone.ondragleave = () => zone.classList.remove("dragging");
    zone.ondrop = event => {
      event.preventDefault();
      zone.classList.remove("dragging");
      add(event.dataTransfer.files);
    };
    cancel.onclick = () => {
      if (registration) return;
      ++token;
      selection.length = 0;
      preparing = false;
      warn("");
      render();
    };
    async function register() {
      cancel.disabled = true;
      start.disabled = true;
      total.textContent = "Registering files…";
      warn("");
      try {
        const {batch: result} = await request("/batches/create/", registration);
        if (result?.id !== registration.id || result.total !== selection.length) {
          throw Error("Batch registration was not confirmed.");
        }
        registration.items.forEach((item, i) => {
          if (item.sha256) files.set(item.id, selection[i]);
        });
        selection.length = 0;
        preparing = false;
        registration = null;
        board.dataset.id = result.id;
        history.replaceState(null, "", path());
        document.title = "Batch preview · CARLOS MOAI";
        picker.hidden = true;
        board.hidden = false;
        byId("batch-title").focus();
        refresh();
      } catch (error) {
        if (error.rejected) {
          registration = null;
          preparing = false;
          render();
          warn(error.message);
        } else {
          total.textContent = "Registration unconfirmed";
          note.textContent = "Retry the same registration or reopen My batches to check before starting again.";
          warn(error.message, register);
        }
      }
    }
    start.onclick = async () => {
      if (preparing || !selection.length) return;
      const generation = ++token;
      preparing = true;
      render();
      warn("");
      const progress = byId("prepare-progress");
      progress.max = selection.length;
      progress.value = 0;
      note.textContent = "Keep this tab open. If interrupted before registration, choose the files again.";
      const items = [];
      for (const file of selection) {
        if (generation !== token) return;
        total.textContent = "Preparing " + (items.length + 1) + " of " + selection.length;
        let sha256 = "";
        if (!problem(file)) {
          try { sha256 = await digest(file); }
          catch { /* The server records a blank digest as a failed selection. */ }
        }
        if (generation !== token) return;
        items.push({id:crypto.randomUUID(), name:displayName(file), size:file.size, sha256});
        progress.value = items.length;
      }
      registration = {id:crypto.randomUUID(), clinic:mock.checked ? choice.value : "documents", items};
      await register();
    };
    function historyVisibility() {
      const archived = byId("show-archived").checked;
      document.querySelectorAll("#batch-history [data-archived]").forEach(tr => tr.hidden = !archived);
      byId("no-batches").hidden = !!document.querySelector("#batch-history tbody tr:not([hidden])");
    }
    byId("show-archived").onchange = historyVisibility;
    historyVisibility();
    render();
  }

  // In-memory File handles survive only while this tab is open.
  async function send(row) {
    const body = new FormData();
    body.set("original", files.get(row.id), "original.pdf");
    body.set("version", row.version);
    sending.add(row.id);
    try {
      const receipt = await request(path() + "upload/" + row.id + "/", body);
      if (receipt.id !== row.id || !Number.isInteger(receipt.version) || receipt.version <= row.version ||
          !["queued", "processing", "failed", "ready", "cancelled"].includes(receipt.status)) {
        throw Error("Unexpected file receipt.");
      }
      files.delete(row.id);
    } catch (error) {
      if (!batch.cancelled && rows.find(r => r.id === row.id)?.status !== "cancelled") {
        blocked = true;
        warn("Transfer interrupted. " + error.message + " Refresh to confirm the saved files before resuming.");
      }
    } finally {
      sending.delete(row.id);
      pump();
    }
  }

  function pump() {
    if (blocked || pendingAction || reselecting || batch.cancelled || batch.archived) return;
    for (const row of rows) {
      if (sending.size >= maxTransfers) return;
      if (row.status === "awaiting" && files.has(row.id) && !sending.has(row.id)) send(row);
    }
    if (sending.size === 0 && !polling) schedule();
  }

  async function reselect(selected) {
    if (reselecting || pendingAction || !selected.length) return;
    reselecting = true;
    byId("resume-button").disabled = true;
    let misses = 0, index = 0;
    const missing = rows.filter(row => row.status === "awaiting" && !files.has(row.id));
    for (const file of selected) {
      if (batch.cancelled || batch.archived) break;
      byId("resume-note").textContent = "Checking original files · " + (++index) + " of " + selected.length;
      try {
        if (file.size > maxBytes || !file.size) { misses++; continue; }
        const hash = await digest(file);
        const i = missing.findIndex(row => row.sha256 === hash && row.size === file.size);
        if (i < 0) { misses++; continue; }
        const [row] = missing.splice(i, 1);
        files.set(row.id, file);
      } catch { misses++; }
    }
    reselecting = false;
    byId("resume-button").disabled = !!pendingAction;
    byId("resume-note").textContent = "Select the original PDFs to finish uploading this batch.";
    if (!pendingAction && !batch.cancelled && !batch.archived) {
      notice(misses ? misses + (misses === 1 ? " file was" : " files were") +
        " skipped because the content was unexpected or already uploaded." : "Original files matched.");
    }
    await refresh(true);
  }

  function schedule() {
    clearTimeout(timer);
    if (!batch || board.dataset.remaining === "0" || blocked) return;
    timer = setTimeout(refresh, 3000);
  }

  async function refresh(resume = false, force = false) {
    if (polling && !resume && !force) return;
    while (polling) await polling;
    clearTimeout(timer);
    if (resume) { warn(""); blocked = false; }
    polling = (async () => {
      try {
        const data = await request(path() + "status/");
        if (data.batch?.id !== board.dataset.id || !Number.isInteger(data.batch.version) ||
            data.items?.length !== data.batch.total || data.items.some(row =>
              !Object.hasOwn(states, row.status) || !Number.isInteger(row.version))) {
          throw Error("Incomplete batch status.");
        }
        batch = data.batch;
        rows = data.items;
        for (const row of rows) {
          if (!["awaiting","uploading"].includes(row.status)) files.delete(row.id);
        }
        renderBoard();
        pump();
      } catch (error) {
        blocked = true;
        warn("Status unavailable. " + error.message + " Counts reflect the last confirmed update.", () => refresh(true));
      }
    })();
    await polling;
    polling = null;
    schedule();
  }

  function retryable(row) {
    return row.retryable;
  }

  function toggleCommands() {
    board.querySelectorAll("#retry-failed, #cancel-remaining, #archive-batch, [data-action]").forEach(button => {
      button.disabled = !!pendingAction;
    });
    byId("resume-button").disabled = !!pendingAction || reselecting;
  }

  async function command(action, row) {
    if (!batch || pendingAction) return;
    const count = batch.counts;
    const prompt = {
      archive: "Archive this batch? " + count.failed + " failed. " +
        rows.filter(r => r.status === "ready" && !r.review).length + " ready previews remain unreviewed. " +
        "The batch becomes read-only under Show archived. " + (batch.retention || ""),
      cancel: "Cancel " + (row ? "this file" : board.dataset.remaining + " unfinished files") +
        "? Completed previews and saved reviews will remain available.",
      retry: "Retry " + (row ? "this file" : rows.filter(retryable).length + " eligible failed files") +
        "? You may need to reselect the originals."
    };
    if (!window.confirm(prompt[action])) return;
    pendingAction = {request_id:crypto.randomUUID(), action, item:row?.id || null,
      version:row ? row.version : batch.version};
    toggleCommands();
    await execute();
  }

  async function execute() {
    const action = pendingAction;
    notice({cancel:"Cancellation pending…", archive:"Archiving…", retry:"Requesting retry…"}[action.action]);
    try {
      const result = await request(path() + "action/", action);
      const expected = {cancel:["cancelled"], archive:["archived"],
        retry:action.item ? ["awaiting", "queued"] : ["retry"]};
      if (result.id !== (action.item || batch.id) || !Number.isInteger(result.version) ||
          result.version <= action.version || !expected[action.action].includes(result.status)) {
        throw Error("The server did not confirm this change.");
      }
      notice({cancel:"Cancellation confirmed. Completed results have been preserved.",
        retry:"Retry requested. Check for files awaiting upload.", archive:"Batch archived locally."}[action.action]);
    } catch (error) {
      if (!error.rejected) {
        message("batch-notice", "Change unconfirmed. " + error.message, execute);
        return;
      }
      notice(error.message);
    }
    await refresh(false, true);
    pendingAction = null;
    toggleCommands();
    pump();
  }

  function matches(row) {
    return filters.every(field => {
      const value = field.value;
      if (!value) return true;
      if (field.name === "outcome") return row.intakeGroup === value || row.outcome === value;
      if (field.name === "issue" && value === "exception") return ["staff", "review"].includes(row.intakeGroup);
      if (field.name === "issue" && value === "attention") return Boolean(row.attention);
      if (field.name === "issue") return value === "missing" ? row.issue : row.mail === "Junk";
      if (field.name === "review" && value === "unreviewed") return row.status === "ready" && !row.review;
      return row[field.name] === value;
    });
  }

  function link(row, p) {
    const params = new URLSearchParams();
    for (const field of filters) if (field.value) params.set(field.name, field.value);
    if (p > 1) params.set("p", p);
    const suffix = params.size ? "?" + params : "";
    return path() + (row ? "review/" + row.id + "/" : "") + suffix;
  }

  function itemRow(row) {
    const tr = document.createElement("tr");
    tr.id = "item-" + row.id;
    const cell = value => {
      const td = text("td", value || "");
      tr.append(td);
      return td;
    };
    const pdf = cell();
    if (row.status === "ready") {
      const a = text("a", row.name);
      a.href = link(row, page);
      a.target = "_blank";
      a.rel = "noopener";
      pdf.append(a);
    } else pdf.append(text("span", row.name));
    const details = [size(row.size)];
    if (row.pages) details.push(row.pages + (row.pages === 1 ? " page" : " pages"));
    if (row.clinic && batch.mode === "mixed") details.push(row.clinic);
    pdf.append(text("small", details.join(" · ")));
    if (row.duplicate) pdf.append(text("small", "Identical file in this batch", "review-note"));
    if (row.error) pdf.append(text("small", row.error, "danger"));
    const state = cell();
    const tone = {ready:"previewed", failed:"quarantined", queued:"queued", processing:"analyzing"};
    state.append(text("span", states[row.status], "pill " + (tone[row.status] || "")));
    const kind = cell(row.classLabel || row.type || (row.mail === "Junk" ? "Possible junk" : row.mail === "Patient" ? "Unclassified" : row.mail) || "—");
    if (row.classLabel) kind.append(text("small", "CARLOS · " + (row.type || "Unmapped")));
    cell(row.lookup || "—");
    const proposed = cell(actions[row.intakeGroup] || "—");
    if (row.attention) proposed.append(text("small", row.attention.toUpperCase() +
      (row.markAbnormal ? " · Flag abnormal" : " · No flag sent"), "danger"));
    if (row.recipient) proposed.append(text("small", row.recipient));
    if (row.copy) proposed.append(text("small", "Copy · " + row.copy));
    const review = cell();
    if (row.status === "ready") {
      review.append(text("span", {agree:"Agree", flag:"Flagged"}[row.review] || "Unreviewed",
        row.review === "flag" ? "review-note" : "quiet"));
    } else if (row.status === "failed" && !retryable(row)) {
      review.textContent = "Start a new preview";
    } else if (!batch.archived && !batch.cancelled && row.status !== "cancelled") {
      const retry = row.status === "failed";
      const action = retry ? "retry" : "cancel";
      const control = button(retry ? "Retry" : "Cancel", () => command(action, row), retry ? "" : "danger");
      control.dataset.action = action;
      control.disabled = !!pendingAction;
      review.append(control);
    } else review.textContent = "—";
    return tr;
  }

  function renderTable() {
    const filtered = rows.filter(matches);
    const next = filtered.findIndex(r => r.status === "ready" && !r.review);
    byId("next-unreviewed").hidden = next < 0 || batch.archived;
    if (next >= 0) byId("next-unreviewed").href = link(filtered[next], Math.floor(next / pageSize) + 1);
    byId("match-count").textContent = filtered.length + " of " + rows.length;
    const position = filtered.findIndex(row => "item-" + row.id === anchor);
    if (position !== -1) page = 1 + Math.floor(position / pageSize);
    page = Math.min(page, Math.max(Math.ceil(filtered.length / pageSize), 1));
    // Leave the visible table untouched when only another page has changed.
    const url = link(null, page);
    const visible = filtered.slice((page-1)*pageSize, page*pageSize);
    const state = JSON.stringify([url, filtered.length, batch.archived, batch.cancelled, visible]);
    if (state === tableState) return;
    tableState = state;
    if (location.pathname + location.search + location.hash !== url) history.replaceState(null, "", url);
    const body = byId("batch-rows");
    const focused = body.contains(document.activeElement) ? document.activeElement.closest("tr").id : "";
    body.replaceChildren(...visible.map(itemRow));
    if (!filtered.length) {
      const td = text("td", "No matching documents. Try another filter.");
      td.colSpan = 6;
      body.insertRow().append(td);
    }
    paginate(byId("batch-pagination"), filtered.length, page, p => {
      page = p;
      renderTable();
      byId("batch-filters").scrollIntoView({block:"start"});
    });
    if (focused) byId(focused)?.querySelector("a,button")?.focus({preventScroll:true});
    if (position !== -1) {
      byId(anchor).scrollIntoView({block:"center"});
      byId(anchor).querySelector("a")?.focus({preventScroll:true});
    }
    anchor = "";
  }

  function renderBoard() {
    const c = batch.counts;
    const remaining = c.awaiting + c.uploading + c.queued + c.processing;
    const waiting = c.awaiting + c.uploading;
    board.dataset.total = batch.total;
    board.dataset.remaining = remaining;
    byId("batch-title").textContent = "Batch " + batch.id.slice(0,8).toUpperCase();
    const mock = batch.mode !== "documents";
    const mode = mock ? "Simulated · " + batch.clinic + " · MRP copies " + (batch.copy_mrp ? "on" : "off") : "Documents only";
    byId("batch-meta").textContent = mode + " · " + batch.created +
      (batch.archived && batch.retention ? " · " + batch.retention : "");
    byId("proposal-label").textContent = mock ? "Simulated proposal" : "Proposal";
    byId("batch-state").textContent = batch.archived ? "Archived" : batch.cancelled ? "Cancelled" :
      waiting ? (files.size || sending.size ? "Uploading PDFs" : "Awaiting upload") :
      remaining ? "Processing PDFs" : "Processing finished";
    byId("last-update").textContent = "Updated " + new Date().toLocaleTimeString();
    byId("cancel-remaining").hidden = !remaining || batch.cancelled || batch.archived;
    byId("archive-batch").hidden = !!remaining || batch.archived;
    byId("retry-failed").hidden = !rows.some(retryable) || batch.cancelled || batch.archived;
    byId("worker-warning").hidden = !batch.stalled;
    byId("resume-box").hidden = !rows.some(r => r.status === "awaiting" && !files.has(r.id));
    for (const [prefix, pending] of [["transfer",waiting], ["process",remaining]]) {
      const progress = byId(prefix + "-progress");
      progress.max = batch.total;
      progress.value = batch.total - pending;
      byId(prefix + "-label").textContent = (prefix === "transfer" ? "Transfer progress" : "Processing progress") +
        " · " + progress.value + " of " + batch.total;
    }
    byId("transfer-note").textContent = c.awaiting + " awaiting upload · " + c.uploading +
      " uploading" + (waiting && files.size ? " · Keep this tab open" : "");
    byId("process-note").textContent = c.queued + " queued · " + c.processing + " processing · " +
      c.ready + " ready · " + c.failed + " failed · " + c.cancelled + " cancelled";
    const outcomes = byId("outcomes");
    outcomes.replaceChildren();
    for (const [value, label] of Object.entries(actions)) {
      const count = rows.filter(r => r.status === "ready" && r.intakeGroup === value).length;
      const metric = text("div", label);
      metric.dataset.group = value;
      metric.append(text("strong", count));
      outcomes.append(metric);
    }
    const agree = rows.filter(r => r.review === "agree").length;
    const flag = rows.filter(r => r.review === "flag").length;
    const reviewed = agree + flag;
    byId("review-total").textContent = reviewed + " of " + c.ready + " ready results reviewed";
    byId("review-breakdown").textContent = agree + " agreed · " + flag + " flagged · " +
      (c.ready-reviewed) + " unreviewed" + (reviewed ? " · " + Math.round(100 * agree / reviewed) + "% agreement among reviewed" : "");
    for (const field of filters.filter(f => ["documentClass", "type"].includes(f.name))) {
      const known = new Set(Array.from(field.options, o => o.value));
      for (const row of rows) {
        const value = row[field.name];
        if (!value || known.has(value)) continue;
        const label = field.name === "documentClass" ? row.classLabel : value;
        field.add(new Option(label || value, value));
        known.add(value);
      }
    }
    if (initial.size) {
      for (const field of filters) {
        const value = initial.get(field.name);
        if (value && Array.from(field.options).some(o => o.value === value)) field.value = value;
      }
      for (const key of [...initial.keys()]) initial.delete(key);
    }
    renderTable();
  }

  if (picker) setupPicker();
  if (!secure) {
    warn("Secure browser features are required. Open MOAI over HTTPS or on localhost.");
    return;
  }
  byId("cancel-remaining").onclick = () => command("cancel");
  byId("archive-batch").onclick = () => command("archive");
  byId("retry-failed").onclick = () => command("retry");
  byId("refresh-batch").onclick = () => refresh(true);
  byId("resume-button").onclick = () => byId("resume-files").click();
  byId("resume-files").onchange = event => {
    reselect([...event.target.files]);
    event.target.value = "";
  };
  for (const field of filters) field.onchange = () => { page = 1; renderTable(); };
  byId("reset-filters").onclick = () => {
    for (const field of filters) field.value = "";
    page = 1;
    renderTable();
  };
  window.addEventListener("beforeunload", event => {
    if (!preparing && !reselecting && !files.size && !sending.size) return;
    event.preventDefault();
    event.returnValue = true;
  });
  window.addEventListener("focus", () => { if (batch && !blocked) refresh(); });
  if (board.dataset.id) refresh();
})();
