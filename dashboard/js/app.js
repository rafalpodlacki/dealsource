/* app.js — DealSource dashboard logic */

let allDeals = [];
let pipeline = JSON.parse(localStorage.getItem("ds_pipeline") || "{}");

// ── Formatters ────────────────────────────────────────────────────────────────
const fmt  = n => "£" + Number(n).toLocaleString("en-GB");
const pct  = n => n.toFixed(1) + "%";
const age  = iso => {
  if (!iso) return "—";
  const d = Math.floor((Date.now() - new Date(iso)) / 86400000);
  return d === 0 ? "Today" : d === 1 ? "Yesterday" : d + "d ago";
};

// ── Load deals from Firestore ─────────────────────────────────────────────────
async function loadDeals() {
  const grid = document.getElementById("deals-grid");
  grid.innerHTML = '<div class="loading-state"><div class="spinner"></div><p>Loading…</p></div>';

  try {
    const { collection, getDocs, doc, getDoc } = window._fsImports;
    const db = window._db;

    // Load scan meta
    const metaSnap = await getDoc(doc(db, "meta", "last_scan"));
    if (metaSnap.exists()) {
      const m = metaSnap.data();
      document.getElementById("last-scan-time").textContent =
        "Last scan: " + age(m.scanned_at) + " · " + (m.listings_checked || 0) + " checked";
      document.getElementById("m-scanned").textContent =
        (m.listings_checked || 0).toLocaleString();
    }

    // Load deals
    const snap = await getDocs(collection(db, "deals"));
    allDeals = [];
    snap.forEach(d => allDeals.push({ id: d.id, ...d.data() }));

    applyFilters();
    updateMetrics();
    loadPipeline();
  } catch (err) {
    grid.innerHTML = `<div class="error-state">
      <p>⚠️ Could not load deals.</p>
      <p class="error-detail">${err.message}</p>
      <p>Check your Firebase config in index.html and Firestore rules.</p>
    </div>`;
    console.error(err);
  }
}

// ── Metrics bar ───────────────────────────────────────────────────────────────
function updateMetrics() {
  if (!allDeals.length) return;
  const discs = allDeals.map(d => d.discount_pct).filter(Boolean);
  const best  = Math.max(...discs);
  document.getElementById("m-total").textContent   = allDeals.length;
  document.getElementById("m-avg-disc").textContent = pct(discs.reduce((a,b)=>a+b,0)/discs.length);
  document.getElementById("m-best").textContent    = pct(best) + " BMV";
}

// ── Filters + sort ────────────────────────────────────────────────────────────
function applyFilters() {
  const pc   = document.getElementById("f-postcode").value;
  const type = document.getElementById("f-type").value;
  const disc = parseFloat(document.getElementById("f-disc").value) || 0;
  const sort = document.getElementById("f-sort").value;

  let filtered = allDeals.filter(d => {
    if (pc   && !d.postcode?.startsWith(pc))   return false;
    if (type && d.prop_type !== type)           return false;
    if ((d.discount_pct || 0) < disc)           return false;
    if (pipeline[d.id])                         return false; // in pipeline already
    return true;
  });

  if (sort === "disc")  filtered.sort((a,b) => (b.discount_pct||0) - (a.discount_pct||0));
  if (sort === "price") filtered.sort((a,b) => a.price - b.price);
  if (sort === "date")  filtered.sort((a,b) => (b.scanned_at||"") > (a.scanned_at||"") ? 1 : -1);

  document.getElementById("result-count").textContent =
    filtered.length + " deal" + (filtered.length !== 1 ? "s" : "");
  renderDeals(filtered);
}

// ── Render deal cards ─────────────────────────────────────────────────────────
function renderDeals(deals) {
  const grid = document.getElementById("deals-grid");
  if (!deals.length) {
    grid.innerHTML = '<div class="empty-state"><p>No deals match your filters.</p></div>';
    return;
  }
  grid.innerHTML = deals.map(d => dealCard(d)).join("");
}

function discClass(pct) {
  if (pct >= 25) return "disc-hot";
  if (pct >= 15) return "disc-good";
  return "disc-ok";
}

function dealCard(d) {
  const disc = d.discount_pct || 0;
  return `
  <div class="deal-card" draggable="true"
       ondragstart="dragStart(event,'${d.id}')"
       onclick="openModal('${d.id}')">
    <div class="deal-top">
      <span class="disc-badge ${discClass(disc)}">${pct(disc)} BMV</span>
      <span class="deal-source">${d.source || "—"}</span>
    </div>
    <div class="deal-address">${d.address || "Unknown address"}</div>
    <div class="deal-postcode">${d.postcode || ""} · ${d.prop_type || ""}</div>
    <div class="deal-prices">
      <div>
        <div class="price-label">Asking</div>
        <div class="price-val">${fmt(d.price)}</div>
      </div>
      <div class="price-arrow">→</div>
      <div>
        <div class="price-label">Est. market</div>
        <div class="price-val muted">${fmt(d.market_value)}</div>
      </div>
    </div>
    <div class="deal-footer">
      <span class="equity-pill">+${fmt(d.day1_equity)} equity</span>
      <span class="yield-pill">${d.gross_yield || "—"}% yield</span>
    </div>
    <div class="deal-actions">
      <button class="btn-sm" onclick="event.stopPropagation(); moveToPipeline('${d.id}','analysing')">+ Add to pipeline</button>
      <a class="btn-sm btn-link" href="${d.url}" target="_blank" onclick="event.stopPropagation()">View ↗</a>
    </div>
  </div>`;
}

// ── Deal detail modal ─────────────────────────────────────────────────────────
function openModal(id) {
  const d = allDeals.find(x => x.id === id);
  if (!d) return;
  const disc    = d.discount_pct || 0;
  const rent    = Math.round(d.price * 0.0085);  // rough estimate
  const annual  = rent * 12;
  const netProfit = Math.round(annual * 0.76);    // after 24% costs
  const offerRec  = Math.round(d.price * 0.92);
  const offerOpen = Math.round(d.price * 0.85);

  document.getElementById("modal-content").innerHTML = `
    <div class="modal-header">
      <h2>${d.address}</h2>
      <p>${d.postcode} · ${d.prop_type} · via ${d.source}</p>
    </div>
    <div class="modal-metrics">
      <div class="mm"><div class="mm-l">Asking price</div><div class="mm-v">${fmt(d.price)}</div></div>
      <div class="mm"><div class="mm-l">Market value</div><div class="mm-v">${fmt(d.market_value)}</div></div>
      <div class="mm"><div class="mm-l">Discount</div><div class="mm-v green">${pct(disc)} BMV</div></div>
      <div class="mm"><div class="mm-l">Day-1 equity</div><div class="mm-v green">${fmt(d.day1_equity)}</div></div>
      <div class="mm"><div class="mm-l">Est. rent/mo</div><div class="mm-v">${fmt(rent)}</div></div>
      <div class="mm"><div class="mm-l">Net annual profit</div><div class="mm-v green">${fmt(netProfit)}</div></div>
    </div>
    <div class="modal-offer">
      <h3>Offer strategy</h3>
      <div class="offer-row">
        <div class="offer-item">
          <div class="oi-price">${fmt(offerOpen)}</div>
          <div class="oi-label">Opening offer</div>
        </div>
        <div class="offer-item recommended">
          <div class="oi-price">${fmt(offerRec)}</div>
          <div class="oi-label">Recommended</div>
        </div>
        <div class="offer-item">
          <div class="oi-price">${fmt(d.price)}</div>
          <div class="oi-label">Asking (ceiling)</div>
        </div>
      </div>
    </div>
    <div class="modal-actions">
      <button class="btn-primary" onclick="moveToPipeline('${d.id}','analysing'); closeModal()">+ Add to pipeline</button>
      <a class="btn-outline" href="${d.url}" target="_blank">View on ${d.source} ↗</a>
    </div>`;
  document.getElementById("modal-overlay").classList.remove("hidden");
}

function closeModal(e) {
  if (!e || e.target.id === "modal-overlay") {
    document.getElementById("modal-overlay").classList.add("hidden");
  }
}

// ── Pipeline (drag & drop + localStorage) ─────────────────────────────────────
function loadPipeline() {
  ["analysing","viewing","offer","dead"].forEach(stage => {
    const body = document.querySelector(`#col-${stage} .col-body`);
    body.innerHTML = "";
    const items = Object.entries(pipeline).filter(([,s]) => s === stage);
    items.forEach(([id]) => {
      const d = allDeals.find(x => x.id === id);
      if (d) body.insertAdjacentHTML("beforeend", pipelineCard(d, stage));
    });
    document.querySelector(`#col-${stage} .col-count`).textContent = items.length;
  });
}

function pipelineCard(d, stage) {
  return `<div class="p-card" draggable="true" ondragstart="dragStart(event,'${d.id}')">
    <div class="p-addr">${d.address}</div>
    <div class="p-detail">${d.postcode} · ${d.prop_type}</div>
    <div class="p-prices">${fmt(d.price)} ask · <span class="green">${pct(d.discount_pct)} BMV</span></div>
    <button class="btn-xs btn-danger" onclick="removeFromPipeline('${d.id}')">Remove</button>
  </div>`;
}

function moveToPipeline(id, stage) {
  pipeline[id] = stage;
  localStorage.setItem("ds_pipeline", JSON.stringify(pipeline));
  loadPipeline();
  applyFilters();
}

function removeFromPipeline(id) {
  delete pipeline[id];
  localStorage.setItem("ds_pipeline", JSON.stringify(pipeline));
  loadPipeline();
  applyFilters();
}

let draggingId = null;
function dragStart(event, id) { draggingId = id; }
function drop(event, stage) {
  event.preventDefault();
  if (draggingId) moveToPipeline(draggingId, stage);
  draggingId = null;
}

window.loadDeals    = loadDeals;
window.applyFilters = applyFilters;
window.openModal    = openModal;
window.closeModal   = closeModal;
window.dragStart    = dragStart;
window.drop         = drop;
window.moveToPipeline    = moveToPipeline;
window.removeFromPipeline = removeFromPipeline;
