"use strict";
let current = null,
  pending = 0,
  epoch = 0,
  sampleImages = [],
  health = null;
const $ = (id) => document.getElementById(id),
  project = document.body.dataset.project;
const factNames = {
  sku: "SKU",
  name: "English product name",
  name_fr: "French product name",
  color: "Colour",
  material: "Material",
  material_fr: "French material",
  dimensions: "Dimensions",
};
for (const [key, label] of Object.entries(factNames)) {
  const field = document.createElement("div");
  const l = document.createElement("label");
  l.htmlFor = "f-" + key;
  l.textContent = label;
  const input = document.createElement("input");
  input.id = "f-" + key;
  if (key === "sku") input.readOnly = true;
  field.append(l, input);
  $("fact-fields").append(field);
}
if (project !== "both") {
  $("app-name").textContent =
    project === "support" ? "SupportFlow" : "ShelfSync";
  document.title = $("app-name").textContent;
  $("app-intro").textContent =
    project === "support"
      ? "Bilingual support, grounded in your customer’s documents."
      : "Turn product evidence into reviewed bilingual listings.";
  $("records-title").textContent =
    project === "support" ? "Local service desk" : "Local product catalogue";
}
const notify = (text) => ($("message").textContent = text);
function item(tag, text, cls) {
  const n = document.createElement(tag);
  n.textContent = text;
  if (cls) n.className = cls;
  return n;
}
async function api(path, body) {
  const r = await fetch("/api/" + path, {
    method: body === undefined ? "GET" : "POST",
    headers: {
      "Content-Type": "application/json",
      Authorization: "Bearer " + $("key").value,
    },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  const data = await r.json();
  if (!r.ok)
    throw Error(
      typeof data.detail === "string"
        ? data.detail
        : JSON.stringify(data.detail),
    );
  return data;
}
function controls() {
  const writable = current && current.state === "pending" && !pending;
  $("approve").disabled =
    !writable ||
    current.payload.blockers.length > 0 ||
    (current.kind === "shelf" && !current.payload.copy);
  $("send").disabled =
    !!pending || !current || !current.approved || current.state !== "pending";
  for (const id of ["review", "support-review", "save-copy"])
    $(id).disabled = !writable;
  for (const id of ["support", "shelf", "sample-photo"])
    $(id).disabled = !!pending;
}
function show(x) {
  current = x;
  const p = x.payload;
  $("raw").textContent = JSON.stringify(
    {
      ...x,
      payload: {
        ...p,
        images: (p.images || []).map(() => "(photo data omitted from preview)"),
      },
    },
    null,
    2,
  );
  $("proposal-state").textContent = x.state + (x.approved ? " / approved" : "");
  $("support-editor").hidden = x.kind !== "support";
  $("editor").hidden = x.kind !== "shelf";
  $("copy-editor").hidden = x.kind !== "shelf" || !p.copy;
  $("reconcile-panel").hidden = !["uncertain", "sending"].includes(x.state);
  const box = $("result");
  box.replaceChildren();
  box.append(
    item(
      "h3",
      x.kind === "support" ? "Proposed customer response" : "Product evidence",
    ),
  );
  if (x.remote_id) box.append(item("p", "Receipt: " + x.remote_id, "meta"));
  if (p.blockers.length) {
    const list = item("ul", "", "blockers");
    for (const b of p.blockers) list.append(item("li", b));
    box.append(list);
  }
  if (x.kind === "support") {
    box.append(item("p", p.reply, "answer"));
    box.append(
      item(
        "p",
        "Service: " +
          p.topic +
          " · Status: " +
          p.status +
          " · Route: " +
          p.route,
        "meta",
      ),
    );
    box.append(item("h4", "Source documents"));
    for (const d of p.sources)
      box.append(item("p", d.title + " (" + d.date + ") — " + d.text));
    if (!p.sources.length)
      box.append(
        item("p", "No matching documents: technician review required."),
      );
    $("reply").value = p.reply;
  } else {
    box.append(
      item(
        "p",
        p.observation ? p.observation.evidence : "No image evidence available.",
        "meta",
      ),
    );
    if (p.images?.length) {
      const thumbs = item("div", "", "thumbs");
      for (const data of p.images) {
        const im = document.createElement("img");
        im.src = data;
        im.alt = "Uploaded product evidence";
        thumbs.append(im);
      }
      box.append(thumbs);
    }
    for (const k of Object.keys(factNames))
      $("f-" + k).value = p.facts[k] || "";
    if (p.copy) {
      for (const lang of ["en", "fr"]) {
        box.append(
          item("h4", lang === "en" ? "English listing" : "Fiche française"),
        );
        box.append(item("p", p.copy["title_" + lang], "strong"));
        box.append(item("p", p.copy["description_" + lang]));
      }
      for (const key of [
        "title_en",
        "title_fr",
        "description_en",
        "description_fr",
      ])
        $("copy-" + key).value = p.copy[key];
    }
  }
  notify(
    p.blockers.length
      ? "Resolve the highlighted differences, then save your review."
      : x.state === "sent"
        ? "Record created. See the service desk or catalogue below."
        : ["uncertain", "sending"].includes(x.state)
          ? "Delivery needs verification. Check the remote system before reconciling."
          : "Review the proposal and approve it when ready.",
  );
  controls();
}
async function run(fn) {
  const generation = epoch;
  pending++;
  controls();
  try {
    await fn(generation);
  } catch (e) {
    if (generation === epoch) notify(e.message);
  } finally {
    pending--;
    controls();
  }
}
async function refresh() {
  const generation = epoch;
  const [rows, audit] = await Promise.all([api("proposals"), api("audit")]);
  if (generation !== epoch) return;
  $("history").replaceChildren(
    new Option("Choose a saved proposal", ""),
    ...rows
      .filter((x) => project === "both" || x.kind === project)
      .map(
        (x) =>
          new Option(x.kind + " / " + x.state + " / " + x.id.slice(0, 8), x.id),
      ),
  );
  $("audit").textContent = JSON.stringify(audit, null, 2);
}
async function records() {
  const generation = epoch;
  const kinds = project === "both" ? ["support", "shelf"] : [project];
  const rows = (
    await Promise.all(kinds.map((k) => api("records/" + k)))
  ).flat();
  if (generation !== epoch) return;
  $("records").replaceChildren();
  if (!rows.length)
    $("records").append(
      item(
        "p",
        "No records yet. Review, approve and deliver a proposal.",
        "hint",
      ),
    );
  for (const r of rows) {
    const card = item("article", "", "record");
    card.append(item("h3", r.summary || r.payload.copy.title_en));
    card.append(
      item(
        "p",
        r.id + (r.sku ? " · SKU " + r.sku + " · revision " + r.revision : ""),
        "meta",
      ),
    );
    if (r.summary) card.append(item("p", r.payload.reply));
    else {
      card.append(item("p", r.payload.copy.description_en));
      card.append(item("p", r.payload.copy.title_fr, "strong"));
      card.append(item("p", r.payload.copy.description_fr));
    }
    $("records").append(card);
  }
}
async function knowledge() {
  if (project === "shelf") return;
  const generation = epoch;
  const [books, statuses] = await Promise.all([api("runbooks"), api("status")]);
  if (generation !== epoch) return;
  $("knowledge").replaceChildren(
    item("h4", "Current service status"),
    item(
      "p",
      Object.entries(statuses)
        .map(([s, v]) => s + ": " + v)
        .join(" · "),
    ),
  );
  for (const b of books)
    $("knowledge").append(
      item("p", b.title + " / " + b.topic + " / " + b.date, "hint"),
    );
}
$("support").onclick = () =>
  run(async (e) => {
    const x = await api("support", {
      text: $("ticket").value,
      language: $("language").value,
      live: $("supportlive").value === "live",
    });
    if (e === epoch) {
      show(x);
      await refresh();
    }
  });
const dataURI = (file) =>
  new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(r.result);
    r.onerror = () => reject(Error("Could not read photo"));
    r.readAsDataURL(file);
  });
$("photos").onchange = () => {
  sampleImages = [];
  $("photo-label").textContent =
    $("photos").files.length + " photo(s) selected";
};
$("sample-photo").onclick = () =>
  run(async () => {
    const r = await fetch("/examples/blue-product.png");
    if (!r.ok) throw Error("Sample image unavailable");
    sampleImages = [await dataURI(await r.blob())];
    $("photos").value = "";
    $("photo-label").textContent =
      "Synthetic blue product sample selected (included with source).";
  });
$("shelf").onclick = () =>
  run(async (e) => {
    const files = [...$("photos").files];
    if (files.length > 6 || files.some((x) => x.size > 5000000))
      throw Error("Use up to 6 photos, 5 MB each.");
    const images = files.length
      ? await Promise.all(files.map(dataURI))
      : sampleImages;
    const x = await api("shelf", {
      notes: $("notes").value,
      images,
      demo_color: $("fixture").value,
      live_vision: $("vision-engine").value === "live",
    });
    if (e === epoch) {
      show(x);
      await refresh();
    }
  });
$("review").onclick = () =>
  run(async (e) => {
    if (!current) throw Error("Select a proposal.");
    const facts = {};
    for (const k of Object.keys(factNames)) {
      const v = $("f-" + k).value.trim();
      if (v) facts[k] = v;
    }
    const x = await api("proposals/" + current.id + "/review", {
      facts,
      reason: $("reason").value,
      live: $("copylive").value === "live",
    });
    if (e === epoch) show(x);
  });
$("support-review").onclick = () =>
  run(async (e) => {
    if (!current) throw Error("Select a proposal.");
    const x = await api("proposals/" + current.id + "/support-review", {
      reply: $("reply").value,
      reason: $("support-reason").value,
    });
    if (e === epoch) show(x);
  });
$("save-copy").onclick = () =>
  run(async (e) => {
    if (!current) throw Error("Select a proposal.");
    const body = { reason: $("copy-reason").value };
    for (const k of [
      "title_en",
      "title_fr",
      "description_en",
      "description_fr",
    ])
      body[k] = $("copy-" + k).value;
    const x = await api("proposals/" + current.id + "/copy", body);
    if (e === epoch) show(x);
  });
for (const action of ["approve", "send"])
  $(action).onclick = () =>
    run(async (e) => {
      if (!current) throw Error("Select a proposal.");
      const id = current.id;
      try {
        const x = await api("proposals/" + id + "/" + action, {});
        if (e === epoch) {
          show(x);
          await Promise.all([refresh(), records()]);
        }
      } catch (error) {
        if (e === epoch) show(await api("proposals/" + id));
        throw error;
      }
    });
$("reconcile").onclick = () =>
  run(async (e) => {
    if (!current) throw Error("Select a proposal.");
    const x = await api("proposals/" + current.id + "/reconcile", {
      remote_id: $("remote-id").value,
    });
    if (e === epoch) {
      show(x);
      await refresh();
    }
  });
$("save-book").onclick = () =>
  run(async () => {
    await api("runbooks", {
      id: $("book-id").value,
      topic: $("book-topic").value,
      date: $("book-date").value,
      title: $("book-title").value,
      text: $("book-text").value,
    });
    await knowledge();
    notify(
      "Runbook saved for this customer. Prepare a new reply to use the new evidence.",
    );
  });
$("book-file").onchange = () =>
  run(async () => {
    const file = $("book-file").files[0];
    if (!file) return;
    if (file.size > 20000) throw Error("Use a text document under 20 KB.");
    $("book-text").value = await file.text();
  });
$("save-status").onclick = () =>
  run(async () => {
    await api("status", {
      service: $("service").value,
      status: $("service-state").value,
    });
    await knowledge();
    notify("Service status saved. Prepare a new reply to use it.");
  });
$("load-knowledge").onclick = () => run(knowledge);
$("load-records").onclick = () => run(records);
$("refresh").onclick = () =>
  run(async () => {
    await Promise.all([refresh(), records(), knowledge()]);
    notify("Workspace reloaded.");
  });
$("history").onchange = () =>
  run(async (e) => {
    if ($("history").value) {
      const x = await api("proposals/" + $("history").value);
      if (e === epoch) show(x);
    }
  });
$("key").onchange = () => {
  epoch++;
  current = null;
  $("result").replaceChildren();
  $("raw").textContent = "";
  $("editor").hidden =
    $("support-editor").hidden =
    $("copy-editor").hidden =
    $("reconcile-panel").hidden =
      true;
  $("proposal-state").textContent = "No selection";
  notify("Customer changed. Choose or create a proposal.");
  run(async () => {
    await Promise.all([refresh(), records(), knowledge()]);
  });
};
$("export-records").onclick = () =>
  run(async () => {
    const kinds = project === "both" ? ["support", "shelf"] : [project];
    const rows = (
      await Promise.all(kinds.map((k) => api("records/" + k)))
    ).flat();
    const url = URL.createObjectURL(
      new Blob([JSON.stringify(rows, null, 2)], { type: "application/json" }),
    );
    const a = document.createElement("a");
    a.href = url;
    a.download =
      (project === "support"
        ? "supportflow"
        : project === "shelf"
          ? "shelfsync"
          : "integration") + "-records.json";
    a.click();
    URL.revokeObjectURL(url);
  });
fetch("/health")
  .then((r) => r.json())
  .then((x) => {
    health = x;
    $("mode").textContent =
      x.integrations === "demo" ? "LOCAL MODE" : "LIVE INTEGRATIONS";
    $("readiness").textContent = x.providers.llm.configured
      ? "Live AI configured."
      : "Local engines ready; live AI requires .env credentials.";
    for (const id of ["supportlive", "vision-engine", "copylive"])
      $(id).querySelector('option[value="live"]').disabled =
        !x.providers.llm.configured;
  })
  .catch(() => notify("Server unavailable. Start the app, then reload."));
run(async () => {
  await Promise.all([refresh(), records(), knowledge()]);
});
