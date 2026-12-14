"use strict";
// ---------------------------------------------------------------- Zustand
const S = {
  view: "heute", date: null, outlets: {}, outletList: [], leanings: {}, topics: [], excluded: [],
  hidden: new Set(JSON.parse(localStorage.getItem("hidden") || "null") || []),
  leanOn: new Set(JSON.parse(localStorage.getItem("leanOn") || "null") || ["links", "mitte-links", "mitte", "mitte-rechts", "rechts"]),
  topic: null, smallOnly: false, showAll: false, q: "",
  sort: localStorage.getItem("sort") === "neu" ? "neu" : "wichtig",
  day: null, month: null, artIndex: {}, clusterOf: {},
};
const LEAN_COLOR = { "links": "var(--l-links)", "mitte-links": "var(--l-mitte-links)", "mitte": "var(--l-mitte)", "mitte-rechts": "var(--l-mitte-rechts)", "rechts": "var(--l-rechts)" };
const $ = (s, el = document) => el.querySelector(s);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const STATIC = !!window.STATIC_MODE;  // Online-Version (Cloudflare Pages): Daten liegen als fertige Dateien vor
let searchIndex = null, briefingDays = [];
const getJSON = (p, fallback) => fetch(p, { cache: "no-cache" }).then(r => r.ok ? r.json() : fallback).catch(() => fallback);
async function api(p) {
  if (!STATIC) return fetch(p).then(r => r.json());
  const u = new URL(p, location.origin), q = k => u.searchParams.get(k) || "";
  switch (u.pathname) {
    case "/api/day": return getJSON(`/api/day/${q("date")}.json`, { date: q("date"), articles: [], clusters: [] });
    case "/api/month": return getJSON(`/api/month/${q("month")}.json`, { month: q("month"), total: 0, days: {}, topics: [], people: [], leanings: {}, events: [] });
    case "/api/briefing": return q("cached") ? (briefingDays.includes(q("date")) ? getJSON(`/api/briefing/${q("date")}.json`, {}) : {}) : { error: "In der Online-Version nicht verfügbar." };
    case "/api/search": {
      searchIndex = searchIndex || await getJSON("/api/search.json", []);
      const t = q("q").toLowerCase();
      return searchIndex.filter(a => (a.title + " " + a.summary + " " + a.people.join(" ")).toLowerCase().includes(t)).slice(0, 300);
    }
    case "/api/refresh": searchIndex = null; return { ok: true };
    case "/api/outlets": { const r = await getJSON("/api/outlets.json", {}); briefingDays = r.briefing_days || []; return r; }
    default: return getJSON(u.pathname + ".json", {});
  }
}
const TZ = { timeZone: "Europe/Berlin" };
const fmtDT = iso => {
  const d = new Date(iso);
  return d.toLocaleDateString("de-DE", { ...TZ, weekday: "short", day: "2-digit", month: "2-digit", year: "numeric" }) +
    " · " + d.toLocaleTimeString("de-DE", { ...TZ, hour: "2-digit", minute: "2-digit" }) + " Uhr";
};
const fmtTime = iso => new Date(iso).toLocaleTimeString("de-DE", { ...TZ, hour: "2-digit", minute: "2-digit" }) + " Uhr";
const fmtDay = d => new Date(d + "T12:00:00").toLocaleDateString("de-DE", { weekday: "long", day: "numeric", month: "long", year: "numeric" });
const todayBerlin = () => new Date().toLocaleDateString("sv-SE", TZ);
const shiftDay = (d, n) => { const x = new Date(d + "T12:00:00"); x.setDate(x.getDate() + n); return x.toLocaleDateString("sv-SE"); };
const hashColor = s => { let h = 0; for (const c of s) h = (h * 31 + c.charCodeAt(0)) % 360; return `hsl(${h} 55% 45%)`; };

// ---------------------------------------------------------------- Bausteine
// Bild mit Ersatzkandidaten: lädt ein Bild nicht, wird das nächste versucht
function pic(urls, cls) {
  urls = (urls || []).filter(Boolean);
  if (!urls.length) return "";
  return `<img class="${cls}" src="${esc(urls[0])}" data-alts="${esc(urls.slice(1).join("|"))}" loading="lazy" alt="" onerror="nextPic(this)">`;
}
window.nextPic = el => {
  const alts = (el.dataset.alts || "").split("|").filter(Boolean);
  if (!alts.length) return el.remove();
  el.src = alts.shift(); el.dataset.alts = alts.join("|");
};
function icon(oid, cls = "") {
  const o = S.outlets[oid] || { name: oid };
  const ini = esc(o.name.replace(/^(der|die|das)\s+/i, "").slice(0, 2).toUpperCase());
  return `<img class="oi ${cls}" src="/icon/${esc(oid)}.png" alt="${esc(o.name)}" title="${esc(o.name)}"
    onerror="this.outerHTML='<span class=&quot;oi ${cls}&quot; style=&quot;background:${hashColor(oid)}&quot; title=&quot;${esc(o.name)}&quot;>${ini}</span>'">`;
}
const leanBadge = l => `<span class="lean"><span class="dot" style="background:${LEAN_COLOR[l]}"></span>${esc(S.leanings[l]?.label || l)}</span>`;
function spectrum(counts) {
  const total = Object.values(counts).reduce((a, b) => a + b, 0) || 1;
  return `<div class="spectrum" title="${Object.entries(counts).filter(([, v]) => v).map(([k, v]) => `${S.leanings[k].label}: ${v}`).join(" · ")}">` +
    Object.keys(S.leanings).map(k => counts[k] ? `<span style="width:${counts[k] / total * 100}%;background:${LEAN_COLOR[k]}"></span>` : "").join("") + `</div>`;
}
const legend = () => `<div class="spec-legend">${Object.entries(S.leanings).map(([k, v]) => `<span><i class="dot" style="background:${LEAN_COLOR[k]}"></i>${v.label}</span>`).join("")}</div>`;
// Jedes Thema bekommt einen eigenen Farbton (HSL-Hue)
const TOPIC_HUE = {
  "Migration & Asyl": 28, "Klima & Umwelt": 145, "Energie": 45, "Wirtschaft & Finanzen": 210, "Arbeit & Soziales": 350,
  "Wohnen & Mieten": 15, "Gesundheit & Pflege": 170, "Bildung & Forschung": 260, "Sicherheit & Verteidigung": 200,
  "Ukraine & Russland": 52, "Nahost": 35, "USA & Weltpolitik": 225, "EU & Europa": 235, "Demokratie & Extremismus": 330,
  "Parteien & Wahlen": 275, "Justiz & Recht": 190, "Digitales & Medien": 180, "Verkehr & Mobilität": 100,
  "Gleichstellung & Gesellschaft": 300, "Kriminalität & Innere Sicherheit": 5,
};
const th = t => `--th:${TOPIC_HUE[t] ?? 255}`;
const topicTags = ts => ts.map(t => `<span class="tag" style="${th(t)}" data-topic="${esc(t)}">${esc(t)}</span>`).join("");
const peopleTags = ps => ps.map(p => `<span class="person" data-person="${esc(p)}">${esc(p)}</span>`).join("");

function passes(a) {
  const o = S.outlets[a.outlet];
  if (!o || S.hidden.has(a.outlet) || !S.leanOn.has(o.leaning)) return false;
  if (S.smallOnly && o.size !== "klein") return false;
  if (!S.showAll && !a.topics.length) return false;
  if (S.topic && !a.topics.includes(S.topic)) return false;
  if (S.q) {
    const hay = (a.title + " " + a.summary + " " + a.people.join(" ") + " " + o.name).toLowerCase();
    if (!S.q.toLowerCase().split(/\s+/).every(w => hay.includes(w))) return false;
  }
  return true;
}

function articleRow(a, compact = false) {
  const o = S.outlets[a.outlet];
  const cl = S.clusterOf[a.id];
  const others = cl ? cl.outlet_count - 1 : 0;
  // Liste „Alle Beiträge“: Vorschau nur mit Bild, Überschrift und Quelle – der Text öffnet sich beim Antippen
  if (!compact) return `<article class="article preview" data-read="${esc(a.id)}" tabindex="0" role="button">
    ${icon(a.outlet, "lg")}
    <div>
      <div class="head"><b>${esc(o.name)}</b><span class="time">${fmtDT(a.published)}</span></div>
      <h4>${esc(a.title)}</h4>
    </div>
    ${a.image ? pic([a.image], "thumb") : ""}
  </article>`;
  return `<article class="article ${compact ? "compact" : ""}">
    ${icon(a.outlet, compact ? "" : "lg")}
    <div>
      <div class="head"><b>${esc(o.name)}</b>${leanBadge(o.leaning)}${o.size === "klein" ? `<span class="badge">kleines Medium</span>` : ""}
        <span class="time" title="Veröffentlichung">🕑 ${fmtDT(a.published)}${a.time_estimated ? " (Abrufzeit)" : ""}</span></div>
      <h4><a href="${esc(a.link)}" target="_blank" rel="noopener">${esc(a.title)}</a></h4>
      ${compact ? "" : `<p>${esc(a.summary)}</p>`}
      <div class="meta-row">${topicTags(a.topics)}${peopleTags(a.people)}
        ${!compact && others > 0 ? `<span class="badge verified">✓ ${others} weitere Medien berichten</span>` : ""}
        ${!compact && cl && others === 0 ? `<span class="badge single">nur eine Quelle</span>` : ""}</div>
      <div class="actions">
        <button class="read-btn" data-read="${esc(a.id)}">📖 ${compact ? "Lesen" : "Ganzer Beitrag"}</button>
        <a href="${esc(a.link)}" target="_blank" rel="noopener">↗ ${compact ? "Original" : "Originalquelle"}</a>
        <button data-verify="${esc(a.id)}">🛡 ${compact ? "Prüfen" : "Quelle prüfen"}</button>
        ${a.author ? `<span class="muted small">von ${esc(a.author)}</span>` : ""}
      </div>
    </div>
        ${!compact && a.image ? pic([a.image], "thumb") : ""}
  </article>`;
}

function storyCard(c, lead = false, arts, time = null) {
  const isEvent = c.outlet_count >= 8;
  const shown = c.outlets.filter(o => !S.hidden.has(o));
  const kicker = [isEvent ? (c.outlet_count >= 12 ? "Besonderes Ereignis" : "Top-Thema") : "", c.topics[0] || ""].filter(Boolean).join(" · ");
  // Vorschau: nur Bild und Überschrift – Text, Quellen und Vergleich erst nach dem Antippen
  return `<article class="story preview ${lead ? "lead" : ""}" data-story="${esc(c.id)}" tabindex="0" role="button"
      aria-label="${esc(c.title)} – antippen zum Lesen">
    ${pic(c.images, "img")}
    <div class="body">
      ${kicker || time ? `<div class="kicker ${isEvent ? "hot" : ""}">${time ? `<span class="k-time">${esc(time)}</span>${kicker ? " · " : ""}` : ""}${esc(kicker)}</div>` : ""}
      <h3>${esc(c.title)}</h3>
    </div></article>`;
}
// Artikel einer Geschichte: nur nach Medium/Richtung filtern, nicht nach Thema – sonst fehlen Berichte
const passesOutlet = a => { const o = S.outlets[a.outlet]; return o && !S.hidden.has(a.outlet) && S.leanOn.has(o.leaning) && (!S.smallOnly || o.size === "klein"); };
const storyArticles = c => c.articles.map(id => S.artIndex[id]).filter(a => a && passesOutlet(a));

function openStory(cid) {
  const c = S.day?.clusters.find(x => x.id === cid); if (!c) return;
  const arts = storyArticles(c);
  const cols = Object.keys(S.leanings).map(l => [l, arts.filter(a => S.outlets[a.outlet].leaning === l)]).filter(([, list]) => list.length);
  $("#modalBody").innerHTML = `
        ${pic(c.images, "story-hero")}
    <div class="meta-row" style="margin-top:14px">
      <span class="badge verified">✓ ${c.outlet_count} Medien · ${c.independent_owners} unabhängige Häuser</span>
      <span class="time">Erstmeldung ${fmtDT(c.first_published)} · ${esc(S.outlets[c.first_outlet]?.name || "")}</span></div>
    <h2 style="margin:10px 0 6px;font-size:22px;line-height:1.3">${esc(c.title)}</h2>
    <p class="muted" style="margin-top:0">${esc(c.summary)}</p>
    ${spectrum(c.leanings)}
    <div class="meta-row" style="margin:12px 0 4px">${topicTags(c.topics)}${peopleTags(c.people)}</div>
    <div id="reader" class="reader"><div class="reader-loading">Beitrag wird geladen …</div></div>
    <h3 style="font-size:15px;margin:20px 0 10px">So berichten die Medien – nach politischer Richtung <span class="muted small" style="font-weight:400">· „Lesen“ zeigt den Text oben</span></h3>
    <div class="compare">${cols.map(([l, list]) => `<div class="compare-col" style="border-top:3px solid ${LEAN_COLOR[l]}">
      <div class="compare-h">${leanBadge(l)} <span class="muted small">${list.length}</span></div>
      <div class="alist">${list.map(a => articleRow(a, true)).join("")}</div></div>`).join("")}</div>`;
  $("#modal").classList.add("wide");
  showModal();
  // Ersten Beitrag mit frei lesbarem Volltext zeigen (Erstmeldung zuerst)
  const order = [...arts].sort((x, y) => (y.id === c.id) - (x.id === c.id) || x.published.localeCompare(y.published));
  showReader(order.map(a => a.id).slice(0, 5));
}

// ---------------------------------------------------------------- Volltext-Leser
const ftCache = {};
const loadFull = aid => STATIC ? Promise.resolve({ full: false, static: true })
  : (ftCache[aid] ||= api(`/api/fulltext?id=${encodeURIComponent(aid)}`).catch(() => ({ full: false })));
let readerToken = 0;
async function showReader(ids, scroll = false) {
  const box = $("#reader"); if (!box || !ids.length) return;
  const token = ++readerToken;
  box.innerHTML = `<div class="reader-loading">Beitrag wird geladen …</div>`;
  if (scroll) box.scrollIntoView({ behavior: "smooth", block: "start" });
  let pick = ids[0], ft = null;
  for (const id of ids) {
    const r = await loadFull(id);
    if (token !== readerToken) return;
    if (!ft) ft = r;
    if (r.full) { pick = id; ft = r; break; }
  }
  box.innerHTML = readerHTML(S.artIndex[pick], ft || {});
}
function readerHTML(a, ft) {
  if (!a) return "";
  const o = S.outlets[a.outlet];
  const body = ft.full
    ? ft.paras.map(p => p.startsWith("## ") ? `<h4>${esc(p.slice(3))}</h4>` : `<p>${esc(p)}</p>`).join("")
    : `<p>${esc(a.summary)}</p><div class="reader-note">${ft.static
        ? "Den vollständigen Text zeigt nur die App auf deinem Rechner – die Online-Version darf fremde Artikel nicht komplett wiedergeben."
        : "Mehr Text gibt es hier nicht: Das Medium gibt den Beitrag nicht frei heraus (Bezahlschranke, Abrufsperre, Video oder Kurzmeldung). Den ganzen Text gibt es nur beim Original."}</div>`;
  return `<div class="reader-head">${icon(a.outlet, "lg")}<div><b>${esc(o.name)}</b> ${leanBadge(o.leaning)}
      <div class="time">🕑 ${fmtDT(a.published)}${a.author ? ` · von ${esc(a.author)}` : ""}</div></div></div>
    <h2 class="reader-title">${esc(a.title)}</h2>
    <div class="reader-body">${body}</div>
    <div class="actions reader-foot"><a href="${esc(a.link)}" target="_blank" rel="noopener">↗ Original bei ${esc(o.name)}</a>
      <button data-verify="${esc(a.id)}">🛡 Quelle prüfen</button>
      ${ft.full ? `<span class="muted small">Text automatisch von der Originalseite übernommen · ${Math.max(1, Math.round(ft.chars / 1100))} Min. Lesezeit</span>` : ""}</div>`;
}
async function openArticle(aid) {
  if (!S.artIndex[aid] && !STATIC) (await api(`/api/articles?ids=${encodeURIComponent(aid)}`)).forEach(a => S.artIndex[a.id] = a);
  if (!S.artIndex[aid]) return;
  // Was früher in der Liste stand (Themen, Personen, andere Medien), steht jetzt beim geöffneten Beitrag
  const a = S.artIndex[aid], cl = S.clusterOf[aid], others = cl ? cl.outlet_count - 1 : 0;
  const inDay = cl && S.day?.clusters.some(x => x.id === cl.id);
  $("#modalBody").innerHTML = `<div id="reader" class="reader solo"></div>
    <div class="meta-row" style="margin-top:14px">${topicTags(a.topics)}${peopleTags(a.people)}
      ${others > 0 ? `<span class="badge verified">✓ ${others} weitere Medien berichten</span>` : cl ? `<span class="badge single">nur eine Quelle</span>` : ""}</div>
    ${others > 0 && inDay ? `<button class="coverage-btn" style="margin-top:12px" data-story="${esc(cl.id)}">So berichten die Medien · ${cl.outlet_count} Medien →</button>` : ""}`;
  $("#modal").classList.remove("wide");
  showModal();
  showReader([aid]);
}

// ---------------------------------------------------------------- Filterleiste
function renderFilters(counts = {}) {
  $("#topicChips").innerHTML = `<span class="chip ${!S.topic ? "on" : ""}" data-topicchip="">Alle Themen</span>` +
    S.topics.map(t => `<span class="chip ${S.topic === t ? "on" : ""}" style="${th(t)}" data-topicchip="${esc(t)}">${esc(t)}${counts[t] ? `<span class="n">${counts[t]}</span>` : ""}</span>`).join("");
  $("#leanFilter").innerHTML = Object.entries(S.leanings).map(([k, v]) =>
    `<button class="${S.leanOn.has(k) ? "on" : ""}" data-lean="${k}"><span class="dot" style="background:${LEAN_COLOR[k]}"></span>${v.label}</button>`).join("");
  updateFilterBadge();
}
// Filter-Menü am Filtersymbol der Suchleiste
const ALL_LEANS = ["links", "mitte-links", "mitte", "mitte-rechts", "rechts"];
function updateFilterBadge() {
  const n = (S.topic ? 1 : 0) + (ALL_LEANS.some(l => !S.leanOn.has(l)) ? 1 : 0) + (S.smallOnly ? 1 : 0) + (S.showAll ? 1 : 0);
  $("#filterCount").textContent = n || "";
  $("#filterBtn").classList.toggle("active", n > 0);
  $("#filterBtn").title = n ? `Filteroptionen · ${n} aktiv` : "Filteroptionen";
}
function setFilterOpen(open) {
  $("#filters").classList.toggle("open", open);
  $("#filterBtn").classList.toggle("open", open);
  $("#filterBtn").setAttribute("aria-expanded", open ? "true" : "false");
}

// ---------------------------------------------------------------- Ansichten
async function loadDay() {
  if (!S.day || S.day.date !== S.date) {
    $("#content").innerHTML = `<div class="loader">Lade Beiträge …</div>`;
    S.day = await api(`/api/day?date=${S.date}`);
    S.artIndex = {}; S.clusterOf = {};
    S.day.articles.forEach(a => S.artIndex[a.id] = a);
    S.day.clusters.forEach(c => c.articles.forEach(id => S.clusterOf[id] = c));
  }
  return S.day;
}

async function viewHeute() {
  const d = await loadDay();
  const arts = d.articles.filter(passes);
  const topicCounts = {}; arts.forEach(a => a.topics.forEach(t => topicCounts[t] = (topicCounts[t] || 0) + 1));
  renderFilters(topicCounts);
  const visible = d.clusters.filter(c => c.articles.some(id => passes(S.artIndex[id])))
    .map(c => ({ c, arts: storyArticles(c) }))
    .filter(x => x.arts.length && (x.c.outlet_count >= 2 || S.q || S.smallOnly || S.topic));
  // „Neueste zuerst“: nach dem jüngsten Beitrag einer Nachricht sortieren
  visible.forEach(x => x.latest = x.arts.reduce((m, a) => a.published > m ? a.published : m, ""));
  if (S.sort === "neu") visible.sort((a, b) => b.latest.localeCompare(a.latest));
  const outletsActive = new Set(arts.map(a => a.outlet));
  const lean = {}; arts.forEach(a => { const l = S.outlets[a.outlet].leaning; lean[l] = (lean[l] || 0) + 1; });
  const people = {}; arts.forEach(a => a.people.forEach(p => people[p] = (people[p] || 0) + 1));
  const topPeople = Object.entries(people).sort((a, b) => b[1] - a[1]).slice(0, 12);
  const topTopic = Object.entries(topicCounts).sort((a, b) => b[1] - a[1])[0];
  $("#peopleNote").innerHTML = topPeople.length ? peopleNoteHTML(topPeople) : "";
  $("#viewSub").textContent = fmtDay(S.date);

  $("#content").innerHTML = `
    <div class="stats">
      <div class="stat"><b>${arts.length}</b><span>Beiträge</span></div>
      <div class="stat"><b>${outletsActive.size}</b><span>Medienhäuser</span></div>
      <div class="stat"><b>${visible.filter(x => x.c.outlet_count >= 2).length}</b><span>Nachrichten (≥ 2 Medien)</span></div>
      <div class="stat stat-topic"><b>${topTopic ? esc(topTopic[0]) : "–"}</b><span>Meistbesprochenes Thema</span></div>
      <div class="stat stat-spec">${spectrum(lean)}<span>Verteilung nach Richtung</span></div>
    </div>
    <div class="briefing" id="briefing">
      <div style="display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap">
        <div><h3>✨ Tagesbriefing</h3><span class="muted small">KI-Zusammenfassung der wichtigsten Nachrichten (optional, benötigt Claude-Zugang)</span></div>
        <button class="btn" id="briefBtn">Briefing erstellen</button>
      </div><div class="md" id="briefText"></div>
    </div>
    ${topPeople.length ? `<div class="note-inline">${peopleNoteHTML(topPeople)}</div>` : ""}
    <div class="section-h"><h2>${S.sort === "neu" ? "Die neuesten Nachrichten" : "Die wichtigsten Nachrichten"}</h2>${legend()}</div>
    <div class="sortbar" role="group" aria-label="Sortierung">
      <button type="button" data-sort="wichtig" class="${S.sort === "wichtig" ? "on" : ""}" aria-pressed="${S.sort === "wichtig"}">Wichtigste</button>
      <button type="button" data-sort="neu" class="${S.sort === "neu" ? "on" : ""}" aria-pressed="${S.sort === "neu"}">Neueste</button>
    </div>
    ${visible.length ? `<div class="stories">${visible.slice(0, 40).map((x, i) => storyCard(x.c, i === 0, x.arts, S.sort === "neu" ? fmtTime(x.latest) : null)).join("")}</div>`
      : `<div class="empty-state">Keine Nachrichten für diese Filter.</div>`}
  `;
  $("#briefBtn").onclick = () => loadBriefing(false);
  alignNote();
  if (STATIC) $(".briefing").style.display = "none";
  const day = S.date;
  api(`/api/briefing?date=${day}&cached=1`).then(r => {
    if (r.text && day === S.date && $("#briefText")) {
      if (STATIC) { $(".briefing").style.display = ""; $("#briefBtn").remove(); }
      $("#briefText").innerHTML = md(r.text) + `<p class="muted small">Erstellt mit ${esc(r.model)} · ${fmtDT(r.created)} – KI-Zusammenfassung, bitte Originalquellen prüfen.</p>`;
      $("#briefBtn").textContent = "Neu erstellen"; $("#briefBtn").onclick = () => loadBriefing(true);
    }
  }).catch(() => { });
}

async function loadBriefing(force) {
  const btn = $("#briefBtn"); btn.disabled = true; btn.textContent = "Wird erstellt …";
  const r = await api(`/api/briefing?date=${S.date}${force ? "&force=1" : ""}`);
  btn.disabled = false; btn.textContent = "Neu erstellen";
  btn.onclick = () => loadBriefing(true);
  $("#briefText").innerHTML = r.error ? `<p class="muted">${esc(r.error)}</p>` :
    md(r.text) + `<p class="muted small">Erstellt mit ${esc(r.model)} · ${fmtDT(r.created)} – KI-Zusammenfassung, bitte Originalquellen prüfen.</p>`;
}
function md(t) {
  return esc(t).split(/\n{2,}/).map(b => {
    b = b.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>").replace(/^#{1,4}\s*(.+)$/gm, "<b>$1</b>");
    if (/^\s*[-*] /m.test(b)) return "<ul>" + b.split(/\n/).map(l => `<li>${l.replace(/^\s*[-*] /, "")}</li>`).join("") + "</ul>";
    return `<p>${b.replace(/\n/g, "<br>")}</p>`;
  }).join("");
}

async function viewFeed() {
  let arts;
  if (S.q && S.q.length > 2) {
    $("#viewSub").textContent = `Suche in allen gespeicherten Beiträgen: „${S.q}“`;
    const res = await api(`/api/search?q=${encodeURIComponent(S.q)}`);
    res.forEach(a => S.artIndex[a.id] = S.artIndex[a.id] || a);
    const saveQ = S.q; S.q = ""; arts = res.filter(passes); S.q = saveQ;
  } else {
    const d = await loadDay();
    $("#viewSub").textContent = fmtDay(S.date) + " · chronologisch";
    arts = d.articles.filter(passes);
  }
  const topicCounts = {}; arts.forEach(a => a.topics.forEach(t => topicCounts[t] = (topicCounts[t] || 0) + 1));
  renderFilters(topicCounts);
  $("#content").innerHTML = `<div class="muted small" style="margin-bottom:10px">${arts.length} Beiträge</div>` +
    (arts.length ? `<div class="alist">${arts.slice(0, 300).map(a => articleRow(a)).join("")}</div>` : `<div class="empty-state">Keine Beiträge für diese Filter.</div>`);
}

async function viewMonat() {
  const ym = S.date.slice(0, 7);
  $("#content").innerHTML = `<div class="loader">Lade Monatsdaten …</div>`;
  const m = await api(`/api/month?month=${ym}`);
  const [y, mo] = ym.split("-").map(Number);
  $("#viewSub").innerHTML = `${new Date(y, mo - 1, 15).toLocaleDateString("de-DE", { month: "long", year: "numeric" })}
    · <a class="tag" id="prevM">‹ Vormonat</a> <a class="tag" id="nextM">Folgemonat ›</a>`;
  const first = new Date(y, mo - 1, 1), daysIn = new Date(y, mo, 0).getDate();
  const maxC = Math.max(1, ...Object.values(m.days).map(d => d.count));
  const evDays = {}; m.events.forEach(e => { if (e.kind !== "themen-spitze") evDays[e.day] = (evDays[e.day] || 0) + 1; });
  let cal = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"].map(w => `<div class="wd">${w}</div>`).join("");
  for (let i = 0; i < (first.getDay() + 6) % 7; i++) cal += `<div class="d empty"></div>`;
  for (let d = 1; d <= daysIn; d++) {
    const key = `${ym}-${String(d).padStart(2, "0")}`, info = m.days[key];
    const a = info ? 0.12 + 0.7 * info.count / maxC : 0;
    cal += `<div class="d" data-day="${key}" style="${info ? `background:color-mix(in srgb, var(--accent) ${a * 100}%, var(--panel2))` : ""}"
      title="${info ? `${info.count} Beiträge · ${info.topics.map(t => t[0]).join(", ")}` : "keine Daten"}">
      <b>${d}</b>${evDays[key] ? `<span class="ev">⚡</span>` : ""}<span class="c">${info ? info.count : ""}</span></div>`;
  }
  const maxT = Math.max(1, ...m.topics.map(t => t[1]));
  const majors = m.events.filter(e => e.kind !== "themen-spitze");
  $("#content").innerHTML = `
    <div class="stats">
      <div class="stat"><b>${m.total}</b><span>Beiträge im Monat</span></div>
      <div class="stat"><b>${Object.keys(m.days).length}</b><span>Tage mit Daten</span></div>
      <div class="stat"><b>${majors.length}</b><span>Ereignisse (≥ 8 Medien)</span></div>
      <div class="stat">${spectrum(m.leanings)}<span style="display:block;margin-top:10px">Verteilung nach Richtung</span></div>
    </div>
    <div class="grid2">
      <div class="card"><h3>Kalender – Berichterstattung pro Tag</h3><div class="cal">${cal}</div>
        <p class="muted small">Tag anklicken für den Tagesüberblick. ⚡ = besonderes Ereignis. Die Historie wächst, solange die App läuft.</p></div>
      <div class="card"><h3>Themen des Monats</h3><div class="bars">${m.topics.slice(0, 14).map(([t, n]) =>
        `<div class="bar" style="${th(t)}" data-topic="${esc(t)}"><span>${esc(t)}</span><div class="track"><div class="fill" style="width:${n / maxT * 100}%"></div></div><span class="v">${n}</span></div>`).join("")}</div></div>
    </div>
    <div class="section-h"><h2>Personen des Monats</h2></div>
    <div class="meta-row">${m.people.map(([p, n]) => `<span class="person" data-person="${esc(p)}">${esc(p)} <span class="muted">${n}</span></span>`).join("")}</div>
    <div class="section-h"><h2>Die großen Ereignisse des Monats</h2></div>
    ${majors.length ? majors.sort((a, b) => b.outlets - a.outlets).slice(0, 20).map(eventCard).join("") : `<div class="empty-state">Noch keine Ereignisse erkannt.</div>`}`;
  $("#prevM").onclick = () => { S.date = shiftDay(ym + "-01", -1); render(); };
  $("#nextM").onclick = () => { S.date = shiftDay(ym + "-" + daysIn, 1); render(); };
}

function eventCard(e) {
  const d = e.data;
  const kinds = { besonders: "⚡ Besonderes Ereignis", top: "Top-Thema", "themen-spitze": "📈 Themen-Ausschlag" };
  return `<div class="event-card" data-goday="${e.day}">
    <div class="meta-row"><span class="badge event">${kinds[e.kind] || e.kind}</span>
      ${e.kind !== "themen-spitze" ? `<span class="badge verified">✓ ${e.outlets} Medien · ${d.independent_owners || "?"} unabhängige Häuser</span>` : ""}
      ${d.first_published ? `<span class="time">${fmtDT(d.first_published)}</span>` : `<span class="time">${fmtDay(e.day)}</span>`}</div>
    <h4>${esc(e.title)}</h4><p class="muted" style="margin:0">${esc(e.summary || "")}</p>
    ${d.leanings && Object.keys(d.leanings).length ? spectrum(d.leanings) : ""}
    ${d.outlets?.length ? `<div class="icons">${d.outlets.slice(0, 14).map(o => icon(o)).join("")}</div>` : ""}
    <div class="meta-row">${topicTags(d.topics || [])}${peopleTags(d.people || [])}</div></div>`;
}

async function viewEreignisse() {
  $("#viewSub").textContent = "Nachrichten, über die außergewöhnlich viele Medien berichten, und auffällige Themen-Ausschläge";
  const evs = await api("/api/events");
  const byDay = {}; evs.forEach(e => (byDay[e.day] = byDay[e.day] || []).push(e));
  $("#content").innerHTML = evs.length ? `<div class="timeline">${Object.entries(byDay).map(([d, list]) =>
    `<div class="tl-day">${fmtDay(d)}</div>${list.map(eventCard).join("")}`).join("")}</div>`
    : `<div class="empty-state">Noch keine Ereignisse erkannt – die App sammelt beim Laufen weiter Daten.</div>`;
}

async function viewMedien() {
  const r = await api("/api/outlets");
  r.outlets.forEach(o => S.outlets[o.id] = o);
  $("#viewSub").textContent = `${r.outlets.length} Medienhäuser – Profile, Einordnung und Feed-Status`;
  const groups = Object.keys(S.leanings).map(l => [l, r.outlets.filter(o => o.leaning === l)]);
  $("#content").innerHTML = `
    <div class="card" style="margin-bottom:18px"><h3>Wie wird eingeordnet?</h3>
      <p class="muted" style="margin:0 0 8px">Die politische Richtung beschreibt die verbreitete Einschätzung der Blattlinie (Medienforschung, Selbstverständnis) – sie bewertet nicht einzelne Artikel. Medien, die der Verfassungsschutz als extremistisch einstuft, sind standardmäßig ausgeblendet und lassen sich unten einschalten.</p>
      ${legend()}
      ${r.excluded.length ? `<div class="note" style="margin-top:12px">${r.excluded.map(([n, why]) => `<b>Nicht enthalten:</b> ${esc(n)} – ${esc(why)}`).join("<br>")}</div>` : ""}</div>
    ${groups.map(([l, list]) => `<div class="section-h"><h2>${leanBadge(l)} <span class="muted small">${list.length} Medien</span></h2></div>
      <div class="outlets">${list.map(outletCard).join("")}</div>`).join("")}`;
  document.querySelectorAll("[data-toggle]").forEach(el => el.onchange = () => {
    el.checked ? S.hidden.delete(el.dataset.toggle) : S.hidden.add(el.dataset.toggle);
    localStorage.setItem("hidden", JSON.stringify([...S.hidden]));
    el.closest(".outlet").classList.toggle("off", !el.checked);
  });
}

function outletCard(o) {
  const st = o.status || {};
  return `<div class="outlet ${S.hidden.has(o.id) ? "off" : ""}">
    <div class="top">${icon(o.id, "lg")}<div><b>${esc(o.name)}</b><div class="muted small">${esc(o.type)} · ${esc(o.size)}</div></div>
      <label class="switch" title="Ein-/Ausblenden"><input type="checkbox" data-toggle="${o.id}" ${S.hidden.has(o.id) ? "" : "checked"}><span></span></label></div>
    <dl><dt>Richtung</dt><dd>${leanBadge(o.leaning)}</dd>
      <dt>Eigentümer</dt><dd>${esc(o.owner)}</dd><dt>Gegründet</dt><dd>${o.founded}</dd>
      <dt>Finanzierung</dt><dd>${esc(o.financing)}</dd><dt>Aufsicht</dt><dd>${esc(o.oversight)}</dd>
      <dt>Feed</dt><dd>${st.last_ok ? `<span class="status-ok">● ok</span> · ${fmtTime(st.last_ok)} · ${o.total_articles} gespeichert` : st.last_error ? `<span class="status-err">● Fehler</span>` : "noch nicht abgerufen"}</dd></dl>
    ${o.note ? `<div class="note">ℹ ${esc(o.note)}</div>` : ""}
    <div class="links" style="margin-top:0"><a href="https://${esc(o.domain)}" target="_blank" rel="noopener">↗ Website</a>
      <a href="${esc(o.impressum)}" target="_blank" rel="noopener">Impressum</a></div></div>`;
}

// ---------------------------------------------------------------- Quellenprüfung
function verify(aid) {
  const a = S.artIndex[aid]; if (!a) return;
  const o = S.outlets[a.outlet], cl = S.clusterOf[aid];
  const others = cl ? cl.articles.filter(id => id !== aid).map(id => S.artIndex[id]).filter(Boolean) : [];
  const otherOutlets = [...new Set(others.map(x => x.outlet))].filter(x => x !== a.outlet);
  const leanSpread = new Set(otherOutlets.concat(a.outlet).map(x => S.outlets[x]?.leaning)).size;
  const first = cl && cl.first_outlet === a.outlet;
  const kw = encodeURIComponent(a.title.split(/[:–-]/).pop().trim().split(/\s+/).slice(0, 6).join(" "));
  const chk = (ok, text) => `<div class="check"><span class="ic ${ok === true ? "ok" : ok === "mid" ? "mid" : "info"}">${ok === true ? "✓" : ok === "mid" ? "!" : "i"}</span><div>${text}</div></div>`;
  $("#modalBody").innerHTML = `
    <div style="display:flex;gap:14px;align-items:center;margin-bottom:6px">${icon(a.outlet, "lg")}<div><b>${esc(o.name)}</b> ${leanBadge(o.leaning)}<div class="time">${fmtDT(a.published)}</div></div></div>
    <h2 style="margin:10px 0 6px;font-size:20px">${esc(a.title)}</h2>
    <p class="muted" style="margin-top:0">${esc(a.summary)}</p>
    <h3 style="font-size:15px;margin:18px 0 4px">🛡 Quellenprüfung</h3>
    ${chk(true, `<b>Impressumspflichtiges Medium</b> – ${esc(o.type)}, gegründet ${o.founded}. Eigentümer: ${esc(o.owner)}.`)}
    ${chk(o.oversight !== "—" ? true : "info", `<b>Selbstkontrolle / Aufsicht:</b> ${esc(o.oversight === "—" ? "keine bekannte Mitgliedschaft – Beschwerde ggf. beim Deutschen Presserat möglich" : o.oversight)}`)}
    ${chk(true, `<b>Finanzierung:</b> ${esc(o.financing)}`)}
    ${otherOutlets.length >= 2 ? chk(true, `<b>Unabhängig bestätigt:</b> ${otherOutlets.length} weitere Medien berichten über dieselbe Geschichte, aus ${leanSpread} politischen Richtungen.`)
      : otherOutlets.length === 1 ? chk("mid", `<b>Teilweise bestätigt:</b> nur 1 weiteres Medium berichtet bisher darüber.`)
        : chk("mid", `<b>Bisher nur eine Quelle:</b> Kein anderes erfasstes Medium berichtet (noch) darüber. Das ist bei Exklusiv-Recherchen, Kommentaren oder Regionalem normal – kritisch prüfen.`)}
    ${cl && cl.outlet_count > 1 ? chk("info", first ? `<b>Erstmeldung:</b> ${esc(o.name)} hat als erstes erfasstes Medium berichtet.` : `<b>Erstmeldung:</b> ${esc(S.outlets[cl.first_outlet]?.name)} um ${fmtTime(cl.first_published)}.`) : ""}
    ${o.note ? chk("mid", esc(o.note)) : ""}
    ${otherOutlets.length ? `<h3 style="font-size:15px;margin:18px 0 8px">Andere Berichte zur selben Geschichte</h3>
      <div class="alist">${others.filter(x => x.outlet !== a.outlet).slice(0, 12).map(x => articleRow(x, true)).join("")}</div>` : ""}
    <h3 style="font-size:15px;margin:18px 0 0">Selbst nachprüfen</h3>
    <div class="links">
      <a href="${esc(a.link)}" target="_blank" rel="noopener">↗ Originalquelle öffnen</a>
      <a href="${esc(o.impressum)}" target="_blank" rel="noopener">Impressum</a>
      <a href="https://correctiv.org/?s=${kw}" target="_blank" rel="noopener">CORRECTIV Faktencheck</a>
      <a href="https://www.tagesschau.de/suche?searchText=${kw}" target="_blank" rel="noopener">ARD-faktenfinder / tagesschau</a>
      <a href="https://dpa-factchecking.com/germany/" target="_blank" rel="noopener">dpa-Faktencheck</a>
      <a href="https://toolbox.google.com/factcheck/explorer/search/${kw};hl=de" target="_blank" rel="noopener">Google Fact Check Explorer</a>
      <a href="https://www.presserat.de/ruegen-presse-uebersicht.html" target="_blank" rel="noopener">Rügen des Presserats</a>
    </div>`;
  $("#modal").classList.remove("wide");
  showModal();
}

// ---------------------------------------------------------------- Routing & Events
const VIEWS = {
  heute: ["Tagesüberblick", viewHeute, true, true], feed: ["Alle Beiträge", viewFeed, true, true],
  monat: ["Monatsrückblick", viewMonat, false, true], ereignisse: ["Besondere Ereignisse", viewEreignisse, false, false],
  medien: ["Medien & Quellen", viewMedien, false, false],
};
// Kompassnadel im Logo zeigt die Mitte der gewählten politischen Richtungen an
const LEAN_POS = { "links": -2, "mitte-links": -1, "mitte": 0, "mitte-rechts": 1, "rechts": 2 };
function updateNeedle() {
  const sel = [...S.leanOn].filter(l => l in LEAN_POS);
  const avg = sel.length ? sel.reduce((s, l) => s + LEAN_POS[l], 0) / sel.length : 0;
  document.querySelectorAll(".mast-title .lg-needle").forEach(n => n.style.transform = `rotate(${(avg * 40).toFixed(1)}deg)`);
  const word = avg <= -1.5 ? "links" : avg <= -0.5 ? "mitte-links" : avg < 0.5 ? "zur Mitte" : avg < 1.5 ? "mitte-rechts" : "rechts";
  const logo = document.querySelector(".mast-title .logo");
  if (logo) logo.title = `Der Kompass zeigt ${word}: ${sel.map(l => S.leanings[l]?.label || l).join(", ")}`;
}
// „Personen des Tages“ als Randnotiz (Kommentar-Box) rechts neben der Seite
function peopleNoteHTML(top) {
  const max = top[0][1];
  return `<div class="note-card">
    <div class="note-head">Personen des Tages</div>
    <ol class="note-list">${top.slice(0, 10).map(([p, n]) => `
      <li data-person="${esc(p)}" title="Beiträge mit ${esc(p)} anzeigen">
        <span class="note-name">${esc(p)}</span><span class="note-n">${n}</span>
        <span class="note-bar" style="width:${Math.max(6, Math.round(n / max * 100))}%"></span></li>`).join("")}</ol>
    <div class="note-foot">Nennungen in heutigen Beiträgen</div></div>`;
}
// Randnotiz beginnt auf Höhe der ersten Nachricht, nicht neben Suche und Filtern
function alignNote() {
  const card = document.querySelector("#peopleNote .note-card"), first = document.querySelector("main .stories");
  if (!card || !first) return;
  const top = first.getBoundingClientRect().top - document.querySelector(".app").getBoundingClientRect().top;
  card.style.marginTop = Math.max(0, Math.round(top)) + "px";
}
if (window.ResizeObserver) new ResizeObserver(alignNote).observe(document.querySelector("main"));
addEventListener("resize", alignNote);
async function render() {
  updateNeedle();
  if (S.view !== "heute") $("#peopleNote").innerHTML = "";
  const [title, fn, filters, dateNav] = VIEWS[S.view];
  $("#viewTitle").textContent = title;
  $("#filters").style.display = filters ? "" : "none";
  $("#filterBtn").style.display = filters ? "" : "none";
  if (!filters) setFilterOpen(false);
  $("#dateNav").style.display = dateNav ? "" : "none";
  $("#datePick").value = S.date;
  document.querySelectorAll("#nav a").forEach(a => a.classList.toggle("active", a.dataset.view === S.view));
  try { await fn(); } catch (e) { $("#content").innerHTML = `<div class="empty-state">Fehler: ${esc(e.message)}<br>Läuft der Server?</div>`; }
}
// ---------------------------------------------------------------- Umblättern
// Die alte Seite wird an der unteren Ecke gegriffen und umgeschlagen. Für flüssige 60 fps wird pro Bild
// nichts neu gezeichnet: Die Falzlinie entsteht durch gedrehte Ausschnitt-Ebenen (nur CSS-Transforms).
function makeFlip(main, fwd) {
  const r = main.getBoundingClientRect(), top = Math.max(r.top, 0), bottom = Math.min(r.bottom, innerHeight);
  const W = r.width, H = bottom - top, D = Math.ceil(Math.hypot(W, H) * 2);
  if (H < 60) return null;
  const el = (cls, parent, css) => { const d = document.createElement("div"); d.className = cls; if (css) Object.assign(d.style, css); parent && parent.append(d); return d; };
  const box = { position: "absolute", left: 0, top: 0, width: W + "px", height: H + "px" };
  const sheet = el("flip-sheet", null, { left: r.left + "px", top: top + "px", width: W + "px", height: H + "px" });
  // Halbebene: linke Kante = Falzlinie, Inhalt darin wird gegengedreht und bleibt an seinem Platz
  const half = (parent, withInner) => {
    const hp = el("flip-hp", parent, { width: D + "px", height: 2 * D + "px" });
    const inner = withInner ? el("flip-inner", hp, box) : null;
    const strip = el("flip-strip", hp, { height: 2 * D + "px" });
    return { hp, inner, strip };
  };
  const underClip = el("flip-clip", sheet, box), under = half(underClip, false);
  const frontClip = el("flip-clip", sheet, box), front = half(frontClip, true);
  const copy = main.cloneNode(true);
  copy.querySelectorAll("[id]").forEach(e => e.removeAttribute("id"));
  copy.querySelectorAll("img[loading]").forEach(e => e.removeAttribute("loading"));
  Object.assign(copy.style, { position: "absolute", left: 0, top: r.top - top + "px", width: W + "px", margin: 0 });
  front.inner.append(copy);
  front.inner.classList.add("flip-page");
  const mirror = el("flip-mirror", sheet, box), back = half(mirror, true);
  back.inner.classList.add("flip-paper");
  // Rückseite wie eine Zeitungsseite: Spaltenlinien, durchscheinende Zeilen, Wasserzeichen-Logo
  el("flip-print", back.inner);
  const logo = document.querySelector(".mast-title .logo svg");
  if (logo) { const wm = el("flip-mark", back.inner); wm.append(logo.cloneNode(true)); wm.querySelectorAll("[id]").forEach(e => e.removeAttribute("id")); }
  el("flip-edge", back.hp, { height: 2 * D + "px" });
  under.strip.classList.add("under-strip"); front.strip.remove(); back.strip.classList.add("back-strip");
  document.body.append(sheet);
  const C = fwd ? [W, H] : [0, H];
  const place = (h, M, a) => {
    h.hp.style.transform = `translate(${M[0]}px,${M[1]}px) rotate(${a}rad) translate(0,${-D}px)`;
    if (h.inner) h.inner.style.transform = `translate(0,${D}px) rotate(${-a}rad) translate(${-M[0]}px,${-M[1]}px)`;
  };
  sheet.frame = p => {                               // p: 0 … 1
    const lift = Math.sin(Math.PI * Math.min(1, p * 1.1)) * Math.min(H * 0.42, W * 0.38);
    const P = [fwd ? W - 2.02 * W * p : 2.02 * W * p, H - lift - 1];
    const M = [(C[0] + P[0]) / 2, (C[1] + P[1]) / 2], a = Math.atan2(C[1] - P[1], C[0] - P[0]);
    place(under, M, a);                              // Schatten auf der neuen Seite (Richtung Ecke)
    place(front, M, a + Math.PI);                    // Rest der alten Seite (Richtung Bund)
    place(back, M, a);                               // umgeschlagener Teil, danach an der Falzlinie gespiegelt
    const c2 = Math.cos(2 * a + Math.PI), s2 = Math.sin(2 * a + Math.PI);
    mirror.style.transform = `matrix(${c2},${s2},${s2},${-c2},${M[0] - (c2 * M[0] + s2 * M[1])},${M[1] - (s2 * M[0] - c2 * M[1])})`;
    sheet.style.setProperty("--fold", Math.pow(Math.sin(Math.PI * p), 1.5).toFixed(3));
    sheet.style.setProperty("--sheen", (0.25 + 0.75 * Math.sin(Math.PI * Math.min(1, p * 1.4))).toFixed(3));
  };
  sheet.frame(0);
  return sheet;
}
const flipEase = t => t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2;
function runFlip(sheet, ms = 1000) {
  let t0 = null;
  const step = now => {
    t0 ??= now;
    const p = Math.min(1, (now - t0) / ms);
    sheet.frame(flipEase(p));
    if (p < 1) requestAnimationFrame(step); else sheet.remove();
  };
  requestAnimationFrame(() => requestAnimationFrame(step));   // erst starten, wenn die neue Seite gezeichnet ist
  setTimeout(() => sheet.remove(), ms + 1500);                 // Sicherheitsnetz, falls der Tab im Hintergrund ist
}async function go(view) {
  const from = S.view, main = document.querySelector("main");
  const order = Object.keys(VIEWS), fwd = order.indexOf(view) >= order.indexOf(from);
  let sheet = null;
  if (view !== from && main && !matchMedia("(prefers-reduced-motion: reduce)").matches) {
    document.querySelectorAll(".flip-sheet").forEach(s => s.remove());
    sheet = makeFlip(main, fwd);
  }
  S.view = view;
  window.scrollTo(0, 0);
  await render();
  if (sheet) runFlip(sheet);
}
window.__flip = { makeFlip };
document.addEventListener("click", e => {
  const so = e.target.closest("[data-sort]");
  if (so) { S.sort = so.dataset.sort; localStorage.setItem("sort", S.sort); return render(); }
  const t = e.target.closest("[data-story],[data-view],[data-topic],[data-topicchip],[data-person],[data-lean],[data-verify],[data-day],[data-goday],[data-read]");
  if (!t) return;
  if (t.dataset.read) {
    const inModal = !$("#modal").classList.contains("hidden") && $("#reader");
    return inModal ? showReader([t.dataset.read], true) : openArticle(t.dataset.read);
  }
  if (t.dataset.story) return openStory(t.dataset.story);
  if (t.dataset.view) return go(t.dataset.view);
  if (t.dataset.verify) return verify(t.dataset.verify);
  if (t.dataset.day) { S.date = t.dataset.day; return go("heute"); }
  if (t.dataset.goday) { S.date = t.dataset.goday; return go("heute"); }
  if (t.dataset.topicchip !== undefined) { S.topic = t.dataset.topicchip || null; return render(); }
  if (t.dataset.topic) { S.topic = S.topic === t.dataset.topic ? null : t.dataset.topic; hideModal(); if (!VIEWS[S.view][2]) S.view = "feed"; return render(); }
  if (t.dataset.person) { S.q = t.dataset.person; $("#search").value = S.q; hideModal(); return go("feed"); }
  if (t.dataset.lean) {
    const l = t.dataset.lean; S.leanOn.has(l) ? S.leanOn.delete(l) : S.leanOn.add(l);
    if (!S.leanOn.size) S.leanOn.add(l);
    localStorage.setItem("leanOn", JSON.stringify([...S.leanOn])); return render();
  }
});
// Vorschau-Karten auch per Tastatur öffnen (Enter / Leertaste)
document.addEventListener("keydown", e => {
  if ((e.key === "Enter" || e.key === " ") && e.target.matches?.(".preview[role=button]")) { e.preventDefault(); e.target.click(); }
});
// Fenster öffnen/schließen: Seite dahinter festhalten und danach an dieselbe Stelle zurück
let modalY = null;
function showModal() {
  const m = $("#modal");
  if (modalY === null) {
    modalY = window.scrollY;
    document.body.style.top = `-${modalY}px`;
    document.body.classList.add("modal-open");
  }
  m.classList.remove("hidden");
  m.scrollTop = 0;
}
function hideModal() {
  $("#modal").classList.add("hidden");
  if (modalY === null) return;
  document.body.classList.remove("modal-open");
  document.body.style.top = "";
  const html = document.documentElement, b = html.style.scrollBehavior;
  html.style.scrollBehavior = "auto";
  window.scrollTo(0, modalY);
  html.style.scrollBehavior = b;
  modalY = null;
}
$("#modalClose").onclick = hideModal;
$("#modal").onclick = e => { if (e.target.id === "modal") hideModal(); };
document.addEventListener("keydown", e => { if (e.key === "Escape") hideModal(); });
let st; $("#search").oninput = e => { clearTimeout(st); st = setTimeout(() => { S.q = e.target.value.trim(); if (S.view !== "heute" && S.view !== "feed") S.view = "feed"; render(); }, 300); };
$("#smallOnly").onchange = e => { S.smallOnly = e.target.checked; render(); };
$("#showAll").onchange = e => { S.showAll = e.target.checked; render(); };
$("#filterBtn").onclick = () => setFilterOpen(!$("#filters").classList.contains("open"));
$("#filterReset").onclick = () => {
  S.topic = null; S.leanOn = new Set(ALL_LEANS); S.smallOnly = S.showAll = false;
  $("#smallOnly").checked = $("#showAll").checked = false;
  localStorage.setItem("leanOn", JSON.stringify(ALL_LEANS)); render();
};
// außerhalb klicken oder Esc schließt das Menü (composedPath, weil Knöpfe beim Neuzeichnen ersetzt werden)
document.addEventListener("click", e => {
  if (!$("#filters").classList.contains("open")) return;
  if (!e.composedPath().some(el => el.id === "filters" || el.id === "filterBtn")) setFilterOpen(false);
});
document.addEventListener("keydown", e => { if (e.key === "Escape") setFilterOpen(false); });
$("#datePick").onchange = e => { if (e.target.value) { S.date = e.target.value; render(); } };
$("#prevDay").onclick = () => { S.date = shiftDay(S.date, VIEWS[S.view][0] === "Monatsrückblick" ? -30 : -1); render(); };
$("#nextDay").onclick = () => { S.date = shiftDay(S.date, VIEWS[S.view][0] === "Monatsrückblick" ? 30 : 1); render(); };
$("#refreshBtn").onclick = async () => {
  $("#refreshBtn").textContent = STATIC ? "↻ Lädt …" : "↻ Wird abgerufen …"; await api("/api/refresh");
  setTimeout(async () => { S.day = null; await updateInfo(); render(); $("#refreshBtn").textContent = "↻ Jetzt aktualisieren"; }, STATIC ? 300 : 9000);
};
$("#themeBtn").onclick = () => { const t = document.documentElement.dataset.theme === "dark" ? "light" : "dark"; document.documentElement.dataset.theme = t; localStorage.setItem("theme", t); };

async function updateInfo() {
  const r = await api("/api/outlets");
  S.outletList = r.outlets; S.leanings = r.leanings; S.topics = r.topics; S.excluded = r.excluded;
  r.outlets.forEach(o => S.outlets[o.id] = o);
  // Neu hinzugekommene Medien: standardmäßig ausgeblendete auch bei gespeicherten Einstellungen ausblenden
  const known = JSON.parse(localStorage.getItem("knownOutlets") || "null");
  if (!localStorage.getItem("hidden")) r.outlets.filter(o => o.hidden_default).forEach(o => S.hidden.add(o.id));
  else if (known) r.outlets.filter(o => o.hidden_default && !known.includes(o.id)).forEach(o => S.hidden.add(o.id));
  if (!known || r.outlets.some(o => !known.includes(o.id))) {
    if (!localStorage.getItem("leanRechts")) { S.leanOn.add("rechts"); localStorage.setItem("leanRechts", "1"); }
    localStorage.setItem("knownOutlets", JSON.stringify(r.outlets.map(o => o.id)));
    localStorage.setItem("hidden", JSON.stringify([...S.hidden]));
  }
  $("#mastCount").textContent = r.outlets.length;
  $("#fetchInfo").textContent = !r.fetch.last ? "Erster Abruf läuft …" : STATIC ? `Stand: ${fmtDT(r.fetch.last)}` : `Zuletzt aktualisiert: ${fmtTime(r.fetch.last)} · automatisch alle 10 Min.`;
}

(async function init() {
  document.documentElement.dataset.theme = localStorage.getItem("theme") || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  S.date = todayBerlin();
  $("#mastDate").textContent = fmtDay(S.date);
  await updateInfo();
  render();
  setInterval(async () => { if (S.view === "heute" && S.date === todayBerlin()) { S.day = null; await updateInfo(); render(); } }, 10 * 60 * 1000);
})();
