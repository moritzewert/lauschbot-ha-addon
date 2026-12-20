const TYPE_LABELS = {
  audiobook: "Hörbuch",
  album: "Album",
  playlist: "Playlist",
  track: "Titel",
};

const els = {
  listView: document.getElementById("list-view"),
  formView: document.getElementById("form-view"),
  cardList: document.getElementById("card-list"),
  empty: document.getElementById("empty"),
  search: document.getElementById("search"),
  status: document.getElementById("status"),
  form: document.getElementById("card-form"),
  formTitle: document.getElementById("form-title"),
  uidHint: document.getElementById("uid-hint"),
  toast: document.getElementById("toast"),
  maLink: document.getElementById("field-ma-link"),
  coverPreview: document.getElementById("cover-preview"),
  coverHint: document.getElementById("cover-hint"),
};

let editingUid = null;
let editingCoverEndpoint = null;
let toastTimer = null;

async function api(path, options = {}) {
  const response = await fetch(`./api/${path.replace(/^\//, "")}`, {
    headers: { "Content-Type": "application/json", ...(options.headers || {}) },
    ...options,
  });
  let data = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = { detail: text };
    }
  }
  if (!response.ok) {
    const detail = data?.detail;
    const message =
      typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d.msg || JSON.stringify(d)).join("; ")
          : `Fehler ${response.status}`;
    throw new Error(message);
  }
  return data;
}

function showToast(message, isError = false) {
  els.toast.hidden = false;
  els.toast.textContent = message;
  els.toast.classList.toggle("error", isError);
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => {
    els.toast.hidden = true;
  }, 4200);
}

function cardCoverSrc(card) {
  if (card?.cover_endpoint) return card.cover_endpoint;
  if (card?.has_cover && card?.uid) {
    return `./api/cards/${encodeURIComponent(card.uid)}/cover`;
  }
  return "";
}

function setCoverPreview(src) {
  els.coverPreview.innerHTML = "";
  if (!src) {
    els.coverPreview.hidden = true;
    return;
  }
  const img = document.createElement("img");
  img.alt = "";
  img.src = src;
  img.className = "cover";
  img.onerror = () => {
    els.coverPreview.hidden = true;
  };
  els.coverPreview.appendChild(img);
  els.coverPreview.hidden = false;
}

function setStatus(text) {
  els.status.textContent = text || "";
}

function showList() {
  editingUid = null;
  editingCoverEndpoint = null;
  els.formView.hidden = true;
  els.listView.hidden = false;
  els.form.reset();
  els.uidHint.textContent = "";
  els.maLink.value = "";
  els.form.preview_id.value = "";
  setCoverPreview("");
}

function showForm(card = null) {
  els.listView.hidden = true;
  els.formView.hidden = false;
  editingUid = card?.uid || null;
  editingCoverEndpoint = cardCoverSrc(card);
  els.formTitle.textContent = card ? "Karte bearbeiten" : "Neue Karte";
  els.form.uid.value = card?.uid || "";
  els.form.title.value = card?.title || "";
  els.form.media_type.value = card?.media_type || "audiobook";
  els.form.media_id.value = card?.media_id || "";
  els.form.preview_id.value = "";
  els.form.card_number.value = card?.card_number || "";
  els.form.abs_item_id.value = card?.abs_item_id || "";
  els.form.note.value = card?.note || "";
  els.form.source_link.value = card?.source_link || "";
  els.maLink.value = card?.source_link || "";
  els.uidHint.textContent = "";
  setCoverPreview(editingCoverEndpoint || "");
}

function renderCards(cards) {
  els.cardList.innerHTML = "";
  els.empty.hidden = cards.length > 0;
  setStatus(cards.length ? `${cards.length} Karte${cards.length === 1 ? "" : "n"}` : "");

  for (const card of cards) {
    const row = document.createElement("article");
    row.className = "card-row";

    const coverSrc = cardCoverSrc(card);
    if (coverSrc) {
      const img = document.createElement("img");
      img.className = "cover";
      img.alt = "";
      img.loading = "lazy";
      img.src = coverSrc;
      img.onerror = () => {
        img.replaceWith(placeholderCover(card.title));
      };
      row.appendChild(img);
    } else {
      row.appendChild(placeholderCover(card.title));
    }

    const meta = document.createElement("div");
    meta.className = "meta";
    meta.innerHTML = `
      <h3></h3>
      <p><span class="badge"></span><span class="uid"></span></p>
      <p class="extra"></p>
    `;
    meta.querySelector("h3").textContent = card.title || "Ohne Titel";
    meta.querySelector(".badge").textContent = TYPE_LABELS[card.media_type] || card.media_type;
    meta.querySelector(".uid").textContent = card.uid;
    const extras = [];
    if (card.card_number) extras.push(`Nr. ${card.card_number}`);
    if (card.note) extras.push(card.note);
    meta.querySelector(".extra").textContent = extras.join(" · ");
    row.appendChild(meta);

    const actions = document.createElement("div");
    actions.className = "row-actions";
    actions.append(
      actionButton("Testen", "secondary", () => testPlay(card)),
      actionButton("Bearbeiten", "ghost", () => showForm(card)),
      actionButton("Löschen", "danger", () => deleteCard(card)),
    );
    row.appendChild(actions);
    els.cardList.appendChild(row);
  }
}

function placeholderCover(title) {
  const el = document.createElement("div");
  el.className = "cover placeholder";
  el.textContent = (title || "?").trim().charAt(0).toUpperCase() || "?";
  return el;
}

function actionButton(label, variant, onClick) {
  const btn = document.createElement("button");
  btn.type = "button";
  btn.className = `btn small ${variant}`;
  btn.textContent = label;
  btn.addEventListener("click", onClick);
  return btn;
}

async function loadCards() {
  const q = els.search.value.trim();
  const path = q ? `cards?q=${encodeURIComponent(q)}` : "cards";
  try {
    const cards = await api(path);
    renderCards(cards);
  } catch (err) {
    showToast(err.message || "Karten konnten nicht geladen werden.", true);
  }
}

async function readUid() {
  try {
    const data = await api("reader-uid");
    els.uidHint.textContent = data.message;
    els.uidHint.classList.toggle("error", !data.present);
    if (data.present && data.uid) {
      els.form.uid.value = data.uid;
    }
  } catch (err) {
    els.uidHint.textContent = err.message;
    els.uidHint.classList.add("error");
  }
}

async function resolveMa() {
  const input = els.maLink.value.trim();
  if (!input) {
    showToast("Bitte einen Music-Assistant-Link oder eine URI einfügen.", true);
    return;
  }
  try {
    const data = await api("resolve", {
      method: "POST",
      body: JSON.stringify({ input }),
    });
    els.form.title.value = data.title || "";
    els.form.media_id.value = data.media_id || "";
    els.form.media_type.value = data.media_type || "track";
    els.form.abs_item_id.value = data.abs_item_id || "";
    els.form.source_link.value = data.source_link || input;
    els.form.preview_id.value = data.preview_id || "";
    if (data.preview_id) {
      setCoverPreview(`./api/cover-preview/${encodeURIComponent(data.preview_id)}`);
    } else {
      setCoverPreview(editingCoverEndpoint || "");
    }
    showToast("Medieninformationen übernommen — bitte prüfen und speichern.");
  } catch (err) {
    showToast(err.message || "Auflösen fehlgeschlagen.", true);
  }
}

async function saveCard(event) {
  event.preventDefault();
  const payload = {
    uid: els.form.uid.value.trim(),
    title: els.form.title.value.trim(),
    media_type: els.form.media_type.value,
    media_id: els.form.media_id.value.trim(),
    card_number: els.form.card_number.value.trim(),
    abs_item_id: els.form.abs_item_id.value.trim(),
    note: els.form.note.value.trim(),
    source_link: els.form.source_link.value.trim(),
  };
  const previewId = els.form.preview_id.value.trim();
  if (previewId) {
    payload.preview_id = previewId;
  }

  try {
    if (editingUid) {
      await api(`cards/${encodeURIComponent(editingUid)}`, {
        method: "PUT",
        body: JSON.stringify(payload),
      });
      showToast("Karte aktualisiert und Script synchronisiert.");
    } else {
      await api("cards", { method: "POST", body: JSON.stringify(payload) });
      showToast("Karte angelegt und Script synchronisiert.");
    }
    showList();
    await loadCards();
  } catch (err) {
    showToast(err.message || "Speichern fehlgeschlagen.", true);
  }
}

async function deleteCard(card) {
  if (!window.confirm(`Karte „${card.title}“ (${card.uid}) wirklich löschen?`)) {
    return;
  }
  try {
    await api(`cards/${encodeURIComponent(card.uid)}`, { method: "DELETE" });
    showToast("Karte gelöscht.");
    await loadCards();
  } catch (err) {
    showToast(err.message || "Löschen fehlgeschlagen.", true);
  }
}

async function testPlay(card) {
  try {
    const result = await api("test-play", {
      method: "POST",
      body: JSON.stringify({
        uid: card.uid,
        media_id: card.media_id,
        media_type: card.media_type,
      }),
    });
    showToast(
      result.via === "script"
        ? "Wiedergabe über Script gestartet."
        : "Wiedergabe über Music Assistant gestartet.",
    );
  } catch (err) {
    showToast(err.message || "Testen fehlgeschlagen.", true);
  }
}

async function importFromHa() {
  try {
    const result = await api("import-ha", { method: "POST", body: "{}" });
    showToast(`${result.imported} Karten aus Home Assistant importiert.`);
    showList();
    await loadCards();
  } catch (err) {
    showToast(err.message || "Import fehlgeschlagen.", true);
  }
}

async function refreshCovers() {
  try {
    setStatus("Cover werden nachgeladen…");
    const result = await api("refresh-covers", { method: "POST", body: "{}" });
    const updated = result.updated ?? 0;
    showToast(
      updated
        ? `${updated} Cover nachgeladen.`
        : "Keine fehlenden Cover gefunden (oder bereits vorhanden).",
    );
    await loadCards();
  } catch (err) {
    showToast(err.message || "Cover nachladen fehlgeschlagen.", true);
  }
}

document.getElementById("btn-new").addEventListener("click", () => showForm());
document.getElementById("btn-cancel").addEventListener("click", () => {
  showList();
  loadCards();
});
document.getElementById("btn-import").addEventListener("click", importFromHa);
document.getElementById("btn-refresh-covers").addEventListener("click", refreshCovers);
document.getElementById("btn-read-uid").addEventListener("click", readUid);
document.getElementById("btn-resolve").addEventListener("click", resolveMa);
els.form.addEventListener("submit", saveCard);
els.search.addEventListener("input", () => {
  clearTimeout(els.search._timer);
  els.search._timer = setTimeout(loadCards, 180);
});

loadCards();
