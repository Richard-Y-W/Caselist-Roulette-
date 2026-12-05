"use strict";
const $ = (id) => document.getElementById(id);
const esc = (v) =>
  String(v ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[
        c
      ],
  );
const token = document.querySelector('meta[name="roulette-token"]').content;
const fresh = () => ({
  id: "",
  title: "Untitled research packet",
  target: "",
  items: [],
});
const s = {
  page: "search",
  docs: [],
  cards: new Map(),
  packet: fresh(),
  dirty: false,
  offset: 0,
  total: 0,
  status: null,
};
function toast(message, error = false) {
  const n = document.createElement("div");
  n.className = "toast" + (error ? " error" : "");
  n.textContent = message;
  while ($("toasts").children.length >= 2)
    $("toasts").firstElementChild.remove();
  $("toasts").append(n);
  setTimeout(() => n.remove(), error ? 10000 : 4500);
}
async function api(path, options = {}) {
  const headers = { "X-Roulette-Token": token, ...options.headers };
  if (options.body && !(options.body instanceof FormData))
    headers["Content-Type"] = "application/json";
  const r = await fetch("/api/" + path, { ...options, headers });
  if (!r.ok) {
    let msg = `Request failed (${r.status}).`;
    try {
      const d = await r.json();
      msg =
        typeof d.detail === "string"
          ? d.detail
          : "Check the input and try again.";
    } catch {}
    throw Error(msg);
  }
  return options.blob ? r.blob() : r.json();
}
const post = (path, body = {}) =>
  api(path, { method: "POST", body: JSON.stringify(body) });
const params = (o) => new URLSearchParams(o);
const empty = (title, text) =>
  `<div class="empty"><h3>${esc(title)}</h3><span>${esc(text)}</span></div>`;
function bind(id, event, fn) {
  $(id).addEventListener(event, async (e) => {
    if (event === "submit") e.preventDefault();
    const b =
      event === "submit"
        ? e.submitter
        : e.currentTarget.tagName === "BUTTON"
          ? e.currentTarget
          : null;
    if (b) b.disabled = true;
    try {
      await fn(e);
    } catch (err) {
      toast(err.message, true);
    } finally {
      if (b) b.disabled = false;
    }
  });
}
function cache(cards) {
  cards.forEach((c) => s.cards.set(c.id, c));
}
async function getCard(id) {
  if (!s.cards.has(id)) s.cards.set(id, await api("cards/" + id));
  return s.cards.get(id);
}
function inputs() {
  s.packet.title = $("block-title").value.trim() || "Untitled research packet";
  s.packet.target = $("block-target").value;
}
function remember() {
  inputs();
  s.dirty = true;
  try {
    localStorage.setItem("roulette-draft", JSON.stringify(s.packet));
  } catch {}
  $("nav-count").textContent = s.packet.items.filter(
    (i) => i.kind === "card",
  ).length;
  $("save-status").textContent = "Unsaved changes · draft kept on this device";
  $("publish-result").replaceChildren();
}
function showPacket() {
  $("block-title").value = s.packet.title;
  $("block-target").value = s.packet.target;
  $("nav-count").textContent = s.packet.items.filter(
    (i) => i.kind === "card",
  ).length;
}
async function status() {
  const d = (s.status = await api("status"));
  for (const key of ["documents", "cards", "blocks"])
    $("stat-" + key).textContent = d.stats[key];
  $("connection-status").textContent = d.connected
    ? "● OpenCaselist connected"
    : "○ Connect OpenCaselist";
  $("connection-status").classList.toggle("connected", d.connected);
  $("login-status").textContent = d.connected
    ? "Connected. Session held in memory until this app closes."
    : "Not connected. Sign in with your own OpenCaselist / Tabroom account.";
  $("folder-summary").textContent =
    d.folder ||
    "Choose a Drive-synced folder in Connections to index team files.";
  if (document.activeElement !== $("settings-folder"))
    $("settings-folder").value = d.folder;
  $("data-location").textContent =
    "Private data on this device: " +
    d.data_dir +
    ". Private files and credentials stay outside GitHub.";
  const g = d.google;
  $("google-status").textContent = g.connected
    ? "Connected. " +
      (g.persistent
        ? "Tokens saved in your OS credential store."
        : "Session-only login; no secure credential store is available.")
    : g.configured
      ? "Client configured. Click Connect Google Drive to sign in."
      : "Upload a Desktop OAuth client JSON, then connect.";
  $("google-folder").innerHTML = g.folder_id
    ? `<a href="https://drive.google.com/drive/folders/${esc(g.folder_id)}" target="_blank" rel="noopener noreferrer">Open research folder ↗</a>`
    : "";
}
async function navigate() {
  const page = location.hash.slice(1) || "search";
  s.page = ["search", "packet", "library", "import", "settings"].includes(page)
    ? page
    : "search";
  document
    .querySelectorAll(".page")
    .forEach((p) => (p.hidden = p.id !== "page-" + s.page));
  document
    .querySelectorAll("nav a")
    .forEach((a) => a.classList.toggle("active", a.dataset.page === s.page));
  if (s.page === "library") {
    await documents();
    await library();
  }
  if (s.page === "import") await documents();
  if (s.page === "packet") {
    await renderPacket();
    await saved();
  }
  if (s.page === "settings") await status();
}
function cardHtml(c, q = "") {
  return `<article class="result-card"><div class="meta"><span class="badge">Source section</span><span>${esc(c.document_name)}</span><span class="badge ${c.reviewed ? "" : "orange"}">${c.reviewed ? "Reviewed" : "Needs review"}</span></div><h3>${esc(c.title)}</h3><p class="quiet">${esc(c.citation || "Citation not identified — check original")}</p><p class="snippet">${esc(c.text.slice(0, 650))}${c.text.length > 650 ? "…" : ""}</p><div class="card-actions"><span class="quiet">${esc(c.tags || "No tags")}</span><button data-action="preview" data-id="${c.id}" data-q="${esc(q)}">Review passages</button><button class="primary" data-action="collect" data-id="${c.id}" data-q="${esc(q)}">+ Collect ${q ? "matches" : "section"}</button></div></article>`;
}
function relevant(ps, q) {
  const terms = (q.toLowerCase().match(/[\p{L}\p{N}_-]+/gu) || []).filter(
    (t) =>
      !new Set(
        "the a an of to and or in is are for from as at by with that this it they we our you can could would should will not on aff neg".split(
          " ",
        ),
      ).has(t),
  );
  if (!terms.length) return ps.map((_, i) => i);
  const ranked = ps
    .map((p, i) => ({
      i,
      score: terms.reduce(
        (n, t) => n + (p.text.toLowerCase().includes(t) ? 1 : 0),
        0,
      ),
    }))
    .sort((a, b) => b.score - a.score);
  const set = new Set();
  ranked
    .slice(0, 3)
    .filter((p) => p.score > 0)
    .forEach((p) => {
      for (
        let i = Math.max(0, p.i - 1);
        i <= Math.min(ps.length - 1, p.i + 1);
        i++
      )
        set.add(i);
    });
  return [...set].sort((a, b) => a - b);
}
async function collect(id, q = "", indices = null) {
  const c = await getCard(id),
    selected = indices || relevant(c.paragraphs, q);
  if (!selected.length)
    throw Error(
      "No matching paragraphs. Review the section and select passages manually.",
    );
  if (
    s.packet.items.some(
      (i) =>
        i.kind === "card" &&
        i.card_id === id &&
        JSON.stringify(i.paragraph_indices) === JSON.stringify(selected),
    )
  ) {
    toast("This selection is already in your packet.");
    return;
  }
  s.packet.items.push({
    kind: "card",
    card_id: id,
    paragraph_indices: selected,
  });
  remember();
  toast("Passages collected. Open Research packet to review and export.");
}
async function download(path, name) {
  const blob = await api(path, { blob: true }),
    a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 3000);
}
async function preview(id, q = "") {
  const c = await getCard(id),
    selected = relevant(c.paragraphs, q);
  $("card-detail").innerHTML =
    `<h2>${esc(c.title)}</h2><div class="meta">${esc(c.document_name)}</div><p class="notice">${esc(c.warning)} Select paragraphs to collect. Source text is unchanged; formatting is plain.</p><div class="button-row"><button id="select-all">Select all</button><button id="select-none">Clear selection</button><button id="original-file">Download original ↓</button></div><div class="evidence-text">${c.paragraphs.map((p, i) => `<label class="passage-row"><input type="checkbox" name="passage" value="${i}" ${selected.includes(i) ? "checked" : ""}><span>${esc(p.text)}</span></label>`).join("")}</div><form id="card-edit"><label>Section title<input id="edit-title" value="${esc(c.title)}" maxlength="500" required></label><label>Citation (check the source)<textarea id="edit-citation" maxlength="4000" rows="2">${esc(c.citation)}</textarea></label><label>Tags, separated by commas<input id="edit-tags" value="${esc(c.tags)}" maxlength="1000"></label><label>Research notes<textarea id="edit-notes" maxlength="10000" rows="2">${esc(c.notes)}</textarea></label><label class="check-row"><input id="edit-reviewed" type="checkbox" ${c.reviewed ? "checked" : ""}>I checked this extraction against the original</label><div class="button-row"><button>Save metadata</button><button id="collect-preview" type="button" class="primary">Collect selected paragraphs</button></div></form>`;
  if (!$("card-dialog").open) $("card-dialog").showModal();
  $("select-all").onclick = () =>
    $("card-dialog")
      .querySelectorAll('[name="passage"]')
      .forEach((i) => (i.checked = true));
  $("select-none").onclick = () =>
    $("card-dialog")
      .querySelectorAll('[name="passage"]')
      .forEach((i) => (i.checked = false));
  bind("original-file", "click", () =>
    download("documents/" + c.document_id + "/original", c.document_name),
  );
  bind("collect-preview", "click", async () => {
    const indices = [
      ...$("card-dialog").querySelectorAll('[name="passage"]:checked'),
    ].map((i) => Number(i.value));
    if (!indices.length) throw Error("Select at least one paragraph.");
    await collect(id, "", indices);
    $("card-dialog").close();
  });
  bind("card-edit", "submit", async () => {
    const updated = await api("cards/" + id, {
      method: "PUT",
      body: JSON.stringify({
        title: $("edit-title").value,
        citation: $("edit-citation").value,
        tags: $("edit-tags").value,
        notes: $("edit-notes").value,
        reviewed: $("edit-reviewed").checked,
      }),
    });
    s.cards.set(id, updated);
    toast("Metadata saved.");
    if (s.page === "library") await library();
  });
}
let searchVersion = 0;
async function search() {
  const version = ++searchVersion,
    q = $("search-query").value.trim();
  if (!q) return;
  $("search-welcome").hidden = true;
  $("search-results").innerHTML =
    '<div class="loading">Searching evidence…</div>';
  try {
    if ($("search-source").value === "local") {
      const d = await api("cards?" + params({ q, limit: 60 }));
      if (version !== searchVersion) return;
      cache(d.cards);
      $("search-results").innerHTML =
        `<div class="result-heading">${d.total} matching sections · showing up to 60</div>` +
        (d.cards.map((c) => cardHtml(c, q)).join("") ||
          empty(
            "No matches yet",
            "Try broader terms or import evidence into your library.",
          ));
    } else {
      const d = await api(
        "remote-search?" + params({ q, shard: $("search-shard").value.trim() }),
      );
      if (version !== searchVersion) return;
      $("search-results").innerHTML =
        `<div class="result-heading">${d.results.length} document / disclosure matches ${d.cached ? "· cached" : ""}<span class="quiet">Upstream limit: 4 searches per minute</span></div>` +
        (d.results
          .map(
            (r, i) =>
              `<article class="result-card"><div class="meta"><span class="badge">${esc(r.type)}</span><span>${esc([r.school, r.team, r.year].filter(Boolean).join(" · "))}</span></div><h3>${esc(r.title)}</h3><p class="snippet">${esc(r.snippet || "No preview returned. Open the disclosure or import its source file.")}</p><div class="card-actions"><a href="${esc(r.url)}" target="_blank" rel="noopener noreferrer">Open disclosure ↗</a>${r.download_path ? `<button data-remote="${i}" class="primary">Import & find passages ↗</button>` : '<span class="quiet">No downloadable source file in this result</span>'}</div><div id="remote-detail-${i}"></div></article>`,
          )
          .join("") ||
          empty(
            "No results returned",
            "Try another phrase or collection. There may be no indexed matches.",
          ));
      $("search-results")
        .querySelectorAll("[data-remote]")
        .forEach((b) =>
          b.addEventListener("click", async () => {
            b.disabled = true;
            const r = d.results[Number(b.dataset.remote)];
            try {
              b.textContent = "Downloading & extracting…";
              const imported = await post("remote-import", {
                path: r.download_path,
                source_url: r.url,
              });
              const found = await api(
                "passages?" + params({ q, document_id: imported.id }),
              );
              cache(found.cards);
              $("remote-detail-" + b.dataset.remote).innerHTML =
                `<div class="notice success">${imported.duplicate ? "Already indexed." : "Document imported."} ${found.total} matching sections. Review before collecting.</div>` +
                (found.cards
                  .slice(0, 12)
                  .map((c) => cardHtml(c, q))
                  .join("") ||
                  empty(
                    "No extracted section matched",
                    "The snippet may differ from the downloaded document. Browse it in the library.",
                  ));
              b.textContent = "Imported ✓";
              await status();
            } catch (err) {
              toast(err.message, true);
              b.textContent = "Retry import";
            } finally {
              b.disabled = false;
            }
          }),
        );
    }
  } catch (err) {
    $("search-results").innerHTML = empty(
      "Search couldn’t complete",
      err.message,
    );
    throw err;
  }
}
async function documents() {
  s.docs = await api("documents");
  for (const id of ["library-document", "case-document"]) {
    const previous = $(id).value;
    $(id).innerHTML =
      `<option value="">${id === "library-document" ? "All documents" : "Choose an imported document"}</option>` +
      s.docs
        .map((d) => `<option value="${d.id}">${esc(d.name)}</option>`)
        .join("");
    if (s.docs.some((d) => d.id === previous)) $(id).value = previous;
  }
  $("document-count").textContent = s.docs.length + " documents";
  $("document-list").innerHTML =
    s.docs
      .map(
        (d) =>
          `<div class="document-row"><span class="document-icon">▤</span><div class="document-info"><strong>${esc(d.name)}</strong><div class="meta">${d.cards} sections · ${esc(d.source)} · ${new Date(d.created).toLocaleDateString()}</div></div><button data-action="browse" data-id="${d.id}">Browse</button><button data-action="original" data-id="${d.id}">Original ↓</button><button data-action="share" data-id="${d.id}">Copy to team folder</button></div>`,
      )
      .join("") ||
    empty(
      "Your library starts here",
      "Upload documents, import OpenCaselist results, or index a team folder.",
    );
}
async function library() {
  const q = $("library-query").value.trim(),
    d = await api(
      "cards?" +
        params({
          q,
          tag: $("library-tag").value.trim(),
          document_id: $("library-document").value,
          offset: s.offset,
        }),
    );
  cache(d.cards);
  s.total = d.total;
  $("library-count").textContent = d.total + " source sections";
  $("library-results").innerHTML =
    d.cards.map((c) => cardHtml(c, q)).join("") ||
    empty("No sections found", "Import evidence or broaden your search.");
  $("library-prev").disabled = s.offset === 0;
  $("library-next").disabled = s.offset + 40 >= d.total;
  $("library-pagination").textContent = d.total
    ? `${s.offset + 1}–${Math.min(s.offset + 40, d.total)} of ${d.total}`
    : "0 results";
}
async function importFiles(files) {
  if (files.length > 30)
    throw Error(
      "Import up to 30 files at once; use a folder scan for larger libraries.",
    );
  let last = "";
  for (const file of files) {
    const line = document.createElement("div");
    line.className = "notice";
    line.textContent = "Importing " + file.name + "…";
    $("import-progress").append(line);
    try {
      if (file.size > 25 * 1024 * 1024) throw Error("File exceeds 25 MB.");
      const f = new FormData();
      f.append("file", file);
      const r = await api("import", { method: "POST", body: f });
      line.classList.add("success");
      line.textContent =
        file.name +
        ": " +
        (r.duplicate ? "already indexed" : r.cards + " sections imported") +
        ".";
      last = r.id;
    } catch (err) {
      line.classList.add("error");
      line.textContent = file.name + ": " + err.message;
    }
  }
  await documents();
  await status();
  if (last) $("case-document").value = last;
  $("file-input").value = "";
}
async function renderPacket() {
  await Promise.all(
    [
      ...new Set(
        s.packet.items.filter((i) => i.kind === "card").map((i) => i.card_id),
      ),
    ].map((id) => getCard(id).catch(() => {})),
  );
  $("nav-count").textContent = s.packet.items.filter(
    (i) => i.kind === "card",
  ).length;
  $("block-items").innerHTML =
    s.packet.items
      .map((item, n) => {
        const controls = `<div class="item-controls"><button data-action="up" data-index="${n}" aria-label="Move item up" ${n === 0 ? "disabled" : ""}>↑</button><button data-action="down" data-index="${n}" aria-label="Move item down" ${n === s.packet.items.length - 1 ? "disabled" : ""}>↓</button><button data-action="remove" data-index="${n}" aria-label="Remove item">✕</button></div>`;
        let content = "";
        if (item.kind === "card") {
          const c = s.cards.get(item.card_id);
          if (c) {
            const indices = item.paragraph_indices?.length
                ? item.paragraph_indices
                : c.paragraphs.map((_, i) => i),
              text = indices
                .map((i) => c.paragraphs[i]?.text || "")
                .join("\n\n");
            content = `<h3>${esc(c.title)}</h3><p class="quiet">${esc(c.document_name)} · ${indices.length} paragraphs</p><p>${esc(text.slice(0, 1200))}${text.length > 1200 ? "…" : ""}</p><div class="card-actions"><button data-action="preview" data-id="${c.id}">Review source</button></div>`;
          } else
            content =
              '<p class="error">Source unavailable on this device. Remove this item and import the original document.</p>';
        } else
          content = `<textarea data-edit="${n}" rows="${item.kind === "heading" ? 1 : 3}" maxlength="30000" aria-label="${item.kind === "heading" ? "Section heading" : "Team note"}">${esc(item.text)}</textarea>`;
        return `<div class="block-item"><div class="block-item-top"><span class="badge">${item.kind === "card" ? "Source excerpt" : item.kind === "heading" ? "Section heading" : "Team note"}</span>${controls}</div>${content}</div>`;
      })
      .join("") ||
    empty(
      "Collect your first passages",
      "Search OpenCaselist or import a case, then add source sections to this packet.",
    );
}
async function saved() {
  const blocks = await api("blocks");
  $("saved-blocks").innerHTML =
    blocks
      .map(
        (b) =>
          `<button data-action="open" data-id="${b.id}">${esc(b.title)}<div class="quiet">${new Date(b.updated).toLocaleDateString()}</div></button>`,
      )
      .join("") || '<p class="quiet">Saved packets will appear here.</p>';
}
async function save() {
  inputs();
  if (!s.packet.items.length)
    throw Error("Collect evidence or add a team note before saving.");
  s.packet = await post("blocks", s.packet);
  s.dirty = false;
  try {
    localStorage.setItem("roulette-draft", JSON.stringify(s.packet));
  } catch {}
  $("save-status").textContent = "Saved on this device";
  await saved();
  await status();
  return s.packet;
}
async function scan() {
  const r = await post("scan");
  $("scan-progress").innerHTML =
    '<div class="loading">Scanning folder…</div><button id="cancel-scan">Cancel scan</button>';
  bind("cancel-scan", "click", async () => {
    await post("jobs/" + r.id + "/cancel");
    toast("Cancelling after the current file.");
  });
  async function poll() {
    try {
      const j = await api("jobs/" + r.id),
        text = `${j.scanned} scanned · ${j.imported} imported · ${j.duplicates} duplicates`;
      const progress = $("scan-progress").querySelector(".loading");
      if (progress)
        progress.textContent = text + (j.current ? " — " + j.current : "");
      if (j.status === "running") {
        setTimeout(poll, 1000);
        return;
      }
      $("scan-progress").innerHTML =
        `<div class="notice ${j.status === "done" ? "success" : ""}">${esc(j.status)}: ${esc(text)}</div>` +
        (j.errors.length
          ? `<details><summary>${j.errors.length} import warnings</summary><p class="quiet">${j.errors.map(esc).join("<br>")}</p></details>`
          : "");
      await documents();
      await status();
    } catch (err) {
      toast(err.message, true);
    }
  }
  setTimeout(poll, 400);
}
document.addEventListener("click", async (e) => {
  const b = e.target.closest("button");
  if (!b) return;
  try {
    if (b.dataset.go) location.hash = b.dataset.go;
    const a = b.dataset.action,
      id = b.dataset.id,
      n = Number(b.dataset.index);
    if (!a) return;
    b.disabled = true;
    if (a === "preview") await preview(id, b.dataset.q || "");
    if (a === "collect") await collect(id, b.dataset.q || "");
    if (a === "browse") {
      $("library-document").value = id;
      s.offset = 0;
      location.hash = "library";
      if (s.page === "library") await library();
    }
    if (a === "original") {
      const d = s.docs.find((d) => d.id === id);
      await download("documents/" + id + "/original", d.name);
    }
    if (a === "share") {
      const r = await post("documents/" + id + "/publish");
      toast("Copied original to " + r.path);
    }
    if (a === "remove") {
      s.packet.items.splice(n, 1);
      remember();
      await renderPacket();
    }
    if (a === "up" || a === "down") {
      const j = n + (a === "up" ? -1 : 1);
      if (j >= 0 && j < s.packet.items.length) {
        [s.packet.items[n], s.packet.items[j]] = [
          s.packet.items[j],
          s.packet.items[n],
        ];
        remember();
        await renderPacket();
      }
    }
    if (a === "open") {
      if (
        s.dirty &&
        !confirm("Open another packet? Your unsaved changes will be replaced.")
      )
        return;
      s.packet = await api("blocks/" + id);
      s.dirty = false;
      showPacket();
      try {
        localStorage.setItem("roulette-draft", JSON.stringify(s.packet));
      } catch {}
      $("save-status").textContent = "Saved packet";
      $("publish-result").replaceChildren();
      await renderPacket();
    }
  } catch (err) {
    toast(err.message, true);
  } finally {
    if (b.isConnected && !["up", "down"].includes(b.dataset.action))
      b.disabled = false;
  }
});
document.addEventListener("input", (e) => {
  if (e.target.dataset.edit !== undefined) {
    s.packet.items[Number(e.target.dataset.edit)].text = e.target.value;
    remember();
  }
});
bind("block-title", "input", remember);
bind("block-target", "input", remember);
bind("search-form", "submit", search);
bind("search-source", "change", () => {
  $("shard-label").hidden = $("search-source").value === "local";
});
bind("connection-status", "click", () => {
  location.hash = "settings";
});
bind("library-form", "submit", async () => {
  s.offset = 0;
  await library();
});
bind("library-reset", "click", async () => {
  $("library-query").value = "";
  $("library-tag").value = "";
  $("library-document").value = "";
  s.offset = 0;
  await library();
});
bind("library-prev", "click", async () => {
  s.offset = Math.max(0, s.offset - 40);
  await library();
});
bind("library-next", "click", async () => {
  s.offset += 40;
  await library();
});
bind("file-input", "change", (e) => importFiles([...e.target.files]));
for (const event of ["dragenter", "dragover"])
  $("dropzone").addEventListener(event, (e) => {
    e.preventDefault();
    $("dropzone").classList.add("dragging");
  });
for (const event of ["dragleave", "drop"])
  $("dropzone").addEventListener(event, (e) => {
    e.preventDefault();
    $("dropzone").classList.remove("dragging");
  });
bind("dropzone", "drop", (e) => importFiles([...e.dataTransfer.files]));
bind("scan-folder", "click", scan);
bind("case-queries", "click", async () => {
  const id = $("case-document").value;
  if (!id) throw Error("Choose an imported case first.");
  const d = await post("case-queries", { document_id: id });
  $("case-results").innerHTML =
    `<p class="quiet">${esc(d.summary)}</p>` +
    d.queries
      .map((q) => `<button class="query-chip">${esc(q)}</button>`)
      .join("");
  $("case-results")
    .querySelectorAll("button")
    .forEach(
      (b) =>
        (b.onclick = () => {
          $("search-query").value = b.textContent;
          location.hash = "search";
          $("search-query").focus();
          toast("Query selected. Edit it if needed, then click Find evidence.");
        }),
    );
});
bind("include-case", "click", async () => {
  const id = $("case-document").value;
  if (!id) throw Error("Choose a document first.");
  const d = await api("cards?" + params({ document_id: id, limit: 100 }));
  if (d.total > 100)
    throw Error(
      "Choose relevant sections from the library for documents larger than 100 sections.",
    );
  cache(d.cards);
  s.packet.items.push({
    kind: "heading",
    text: "Opponent material — description of their case, not evidence offered as an answer",
  });
  for (const c of d.cards)
    s.packet.items.push({ kind: "card", card_id: c.id, paragraph_indices: [] });
  remember();
  location.hash = "packet";
  toast("Opponent material added. Describe the blocks you need in the brief.");
});
bind("new-block", "click", async () => {
  if (
    s.dirty &&
    !confirm(
      "Start a new packet? Save your current draft first if you want to keep it.",
    )
  )
    return;
  s.packet = fresh();
  showPacket();
  remember();
  await renderPacket();
});
bind("add-heading", "click", async () => {
  s.packet.items.push({ kind: "heading", text: "Response research" });
  remember();
  await renderPacket();
});
bind("add-analysis", "click", async () => {
  s.packet.items.push({ kind: "analysis", text: "" });
  remember();
  await renderPacket();
});
bind("save-block", "click", async () => {
  await save();
  toast("Packet saved.");
});
bind("export-block", "click", async () => {
  const b = await save();
  await download(
    "blocks/" + b.id + "/bundle",
    b.title.replace(/[^\w -]/g, "_") + ".zip",
  );
  toast("Downloaded the research packet and GPT handoff.");
});
bind("publish-block", "click", async () => {
  const b = await save(),
    r = await post("blocks/" + b.id + "/publish");
  $("publish-result").innerHTML =
    `<div class="notice success">${esc(r.message)}<br>${esc(r.path)}<br>${esc(r.handoff_path)}</div>`;
});
bind("google-publish", "click", async () => {
  const b = await save();
  $("publish-result").innerHTML =
    '<div class="loading">Creating the research and handoff Google Docs…</div>';
  try {
    const r = await post("blocks/" + b.id + "/google");
    $("publish-result").innerHTML =
      `<div class="notice success"><strong>Google Docs created.</strong><div class="button-row"><a href="${esc(r.research.url)}" target="_blank" rel="noopener noreferrer">Research Packet ↗</a><a href="${esc(r.handoff.url)}" target="_blank" rel="noopener noreferrer">Prompt Backend ↗</a><a href="${esc(r.folder_url)}" target="_blank" rel="noopener noreferrer">Research folder ↗</a></div></div><label>Paste this in ChatGPT after connecting Drive, or attach downloaded files<textarea id="gpt-message" rows="5" readonly>${esc(r.chatgpt_prompt)}</textarea></label><button id="copy-gpt">Copy message for ChatGPT</button>`;
    bind("copy-gpt", "click", async () => {
      try {
        await navigator.clipboard.writeText(r.chatgpt_prompt);
        toast("Message copied.");
      } catch {
        $("gpt-message").select();
        toast("Select and copy the message above.");
      }
    });
    await status();
  } catch (err) {
    $("publish-result").innerHTML =
      `<div class="notice error">${esc(err.message)} Your saved packet is safe. Download the files or reconnect Google and retry.</div>`;
    throw err;
  }
});
bind("login-form", "submit", async () => {
  try {
    await post("login", {
      username: $("login-username").value,
      password: $("login-password").value,
    });
    toast("OpenCaselist connected.");
    await status();
    try {
      const lists = await api("caselists");
      $("shard-options").innerHTML =
        lists
          .map((c) => `<option value="${esc(c.slug)}">${esc(c.name)}</option>`)
          .join("") +
        '<option value="openev-2026"><option value="openev-2025">';
    } catch {}
  } finally {
    $("login-password").value = "";
  }
});
bind("logout", "click", async () => {
  await post("logout");
  await status();
  toast("OpenCaselist disconnected.");
});
bind("settings-form", "submit", async () => {
  await api("settings", {
    method: "PUT",
    body: JSON.stringify({ folder: $("settings-folder").value }),
  });
  await status();
  toast("Team folder saved.");
});
bind("pick-folder", "click", async () => {
  const r = await post("folder-picker");
  if (r.folder) $("settings-folder").value = r.folder;
});
bind("google-config", "change", async (e) => {
  const file = e.target.files[0];
  if (!file) return;
  const f = new FormData();
  f.append("file", file);
  try {
    await api("google/configure", { method: "POST", body: f });
    await status();
    toast("Google client configured. Connect Google Drive next.");
  } finally {
    e.target.value = "";
  }
});
bind("google-connect", "click", async () => {
  const popup = window.open(
    "about:blank",
    "roulette-google",
    "width=650,height=780",
  );
  try {
    const r = await post("google/connect");
    if (!popup) {
      toast("Allow sign-in popups, then click Connect again.", true);
      return;
    }
    popup.location = r.url;
    let count = 0;
    const timer = setInterval(async () => {
      try {
        await status();
        if (s.status.google.connected || ++count > 120 || popup.closed)
          clearInterval(timer);
      } catch {
        clearInterval(timer);
      }
    }, 3000);
  } catch (err) {
    popup?.close();
    throw err;
  }
});
bind("google-disconnect", "click", async () => {
  await post("google/disconnect");
  await status();
  toast(
    "Disconnected on this device. Revoke the app in your Google account to revoke access everywhere.",
  );
});
bind("close-dialog", "click", () => $("card-dialog").close());
window.addEventListener("hashchange", () =>
  navigate().catch((e) => toast(e.message, true)),
);
window.addEventListener("focus", () => {
  if (s.page === "settings") status().catch(() => {});
});
document.addEventListener("keydown", (e) => {
  if (
    e.key === "/" &&
    !["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)
  ) {
    e.preventDefault();
    location.hash = "search";
    $("search-query").focus();
  }
});
try {
  const d = JSON.parse(localStorage.getItem("roulette-draft"));
  if (d && typeof d.title === "string" && Array.isArray(d.items)) s.packet = d;
} catch {}
showPacket();
Promise.all([status(), navigate()]).catch((e) => toast(e.message, true));
