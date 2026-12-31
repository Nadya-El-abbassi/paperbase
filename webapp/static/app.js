import {openViewer} from "/static/viewer.js";

const LABEL = {title:"Title", journal:"Journal", publisher:"Publisher", authors:"Authors", affiliations:"Affiliations",
  corresponding_author:"Corresponding author", corresponding_email:"Corresponding email", abstract:"Abstract",
  year:"Year", doi:"DOI", keywords:"Keywords"};
const GROUP = {authors:"who", affiliations:"who", corresponding_author:"who", corresponding_email:"who", abstract:"text", keywords:"text"};
const groupOf = f => GROUP[f] || "id";
const S = {records:[], reviews:{}, fields:[], q:"", hits:null, pub:"", year:"", check:"", sort:"new", table:"rate"};
const view = document.getElementById("view"), searchBox = document.getElementById("search");
let leave = () => {};                          // cleanup of the current page (viewer, shortcuts)

/* Every value from a PDF goes through text nodes, never innerHTML. */
function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat().filter(x => x != null && x !== false && x !== ""));
  return el;
}
async function api(path, options = {}) {
  options.headers = {"X-Paperbase":"1", ...options.headers};
  const res = await fetch(path, options);
  const body = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(body.error || `The server answered ${res.status}.`);
  return body;
}
let toastTimer;
function toast(content, keep) {
  const box = document.getElementById("toast");
  box.replaceChildren(h("div", {}, content));
  clearTimeout(toastTimer);
  if (!keep) toastTimer = setTimeout(() => box.replaceChildren(), 6000);
}
const review = (r, f) => (S.reviews[r.id] || {})[f];
const val = (r, f) => review(r, f)?.verdict === "wrong" ? review(r, f).value : String(r.fields[f].value ?? "");
const nameOf = r => val(r, "title") || r.source_file.split("/").pop();
const checked = r => Object.keys(S.reviews[r.id] || {}).length;
const gaps = r => S.fields.filter(f => r.fields[f].status !== "found").length;
const plural = (n, word) => `${n} ${word}${n === 1 ? "" : "s"}`;
const strip = r => h("span", {class:"strip", "aria-hidden":"true"}, S.fields.map(f =>
  h("i", {"data-g":groupOf(f), class:review(r, f) ? "done" : r.fields[f].status !== "found" ? "gap" : null})));

/* ---------- library ---------- */
const CHECKS = {todo:["Not started", r => !checked(r)], doing:["In progress", r => checked(r) && checked(r) < S.fields.length],
  done:["Fully checked", r => checked(r) === S.fields.length], gaps:["With missing fields", r => gaps(r) > 0]};
function visible() {
  const keep = r => (!S.pub || r.group === S.pub) && (!S.year || val(r, "year") === S.year) && (!S.check || CHECKS[S.check][1](r));
  if (S.hits) return S.hits.map(id => S.records.find(r => r.id === id)).filter(r => r && keep(r));
  const by = {new:(a, b) => val(b, "year") - val(a, "year"), title:(a, b) => nameOf(a).localeCompare(nameOf(b)),
    gaps:(a, b) => gaps(b) - gaps(a)};
  return S.records.filter(keep).sort(by[S.sort]);
}
const words = () => S.hits ? S.q.toLowerCase().match(/[\p{L}\p{N}-]{3,}/gu) || [] : [];
function highlight(text) {
  const list = words();
  if (!list.length) return [text];
  return text.split(new RegExp(`(${list.join("|")})`, "giu")).map((t, i) => i % 2 ? h("mark", {"data-g":"id"}, t) : t);
}
/* The abstract sentence that holds the most search words. */
function excerpt(r) {
  const list = words(), count = s => list.filter(w => s.toLowerCase().includes(w)).length;
  if (!list.length) return "";
  const best = val(r, "abstract").split(/(?<=[.!?])\s+/).sort((a, b) => count(b) - count(a))[0] || "";
  if (count(best)) return h("p", {class:"hit"}, highlight(best));
  return count(nameOf(r) + val(r, "authors") + val(r, "journal")) ? "" : h("p", {class:"soft who"}, "Found in the keywords or the first pages.");
}
function library() {
  const facets = h("details", {class:"facets", open:innerWidth > 900}), body = h("div");
  function facet(title, key, values) {
    return h("div", {}, h("h2", {}, title), values.map(([v, name, n]) => h("button", {class:"facet", type:"button",
      "aria-pressed":String(S[key] === v), onclick:() => { S[key] = S[key] === v ? "" : v; draw(); }}, h("span", {}, name), h("span", {}, String(n)))));
  }
  const tally = pick => Object.entries(S.records.reduce((all, r) => { const k = pick(r); if (k) all[k] = (all[k] || 0) + 1; return all; }, {}));
  function draw() {
    const list = visible(), ids = list.map(r => r.id).join(","), filtered = S.pub || S.year || S.check || S.hits;
    facets.replaceChildren(h("summary", {}, "Filters"),
      facet("Publisher", "pub", tally(r => r.group).sort().map(([k, n]) => [k, k, n])),
      facet("Year", "year", tally(r => val(r, "year")).sort().reverse().map(([k, n]) => [k, k, n])),
      facet("Your check", "check", Object.entries(CHECKS).map(([k, [name, test]]) => [k, name, S.records.filter(test).length])));
    body.replaceChildren(
      h("div", {class:"top"}, h("h1", {}, S.hits ? `${plural(list.length, "result")} for “${S.q.trim()}”` : filtered ? `${plural(list.length, "paper")} of ${S.records.length}` : plural(list.length, "paper")),
        filtered && h("button", {class:"btn", type:"button", onclick:() => { S.pub = S.year = S.check = S.q = ""; S.hits = null; searchBox.value = ""; draw(); }}, "Clear filters"),
        !S.hits && h("select", {"aria-label":"Sort papers", onchange:e => { S.sort = e.target.value; draw(); }},
          [["new", "Newest first"], ["title", "Title A to Z"], ["gaps", "Most missing fields"]].map(([v, t]) => h("option", {value:v, selected:v === S.sort}, t))),
        list.length > 0 && h("details", {class:"menu"}, h("summary", {class:"btn"}, "Export"), h("ul", {}, [
          ["/api/export.csv?audited=1&ids=", "CSV with your corrections", "Values you fixed replace the extracted ones"],
          ["/api/export.csv?ids=", "CSV as extracted", "Raw output of the rules"],
          ["/api/export.bib?ids=", "BibTeX", "For LaTeX, Zotero or Mendeley"]].map(([url, name, text]) =>
            h("li", {}, h("a", {href:url + ids}, name, h("small", {}, text))))))),
      list.length > 0 && h("div", {class:"legend"},
        h("span", {}, h("b", {class:"strip"}, ["id", "who", "text"].map(g => h("i", {"data-g":g}))), "found by the rules"),
        h("span", {}, h("b", {class:"strip"}, h("i", {class:"gap"})), "missing"),
        h("span", {}, h("b", {class:"strip"}, h("i", {class:"done"})), "checked by you")),
      list.length ? h("ul", {class:"papers"}, list.map(item)) : h("div", {class:"empty"},
        S.records.length ? "No paper matches. Use fewer words, or clear the filters." : ["The library is empty. Add research papers as PDF files and their details appear here in a few seconds.",
          h("br"), h("button", {class:"btn pen", type:"button", onclick:() => file.click()}, "Add PDFs")]));
  }
  function item(r) {
    const authors = val(r, "authors").split("; ").filter(Boolean), n = checked(r), missing = gaps(r);
    return h("li", {}, h("div", {}, h("a", {class:"t", href:"#/paper/" + r.id}, highlight(nameOf(r))),
        h("p", {class:"who"}, authors.length > 4 ? `${authors.slice(0, 3).join(", ")} and ${authors.length - 3} others` : highlight(authors.join(", "))),
        h("p", {class:"soft"}, [val(r, "journal"), val(r, "year")].filter(Boolean).join(", ")), excerpt(r),
        !S.hits && h("div", {class:"keys"}, val(r, "keywords").split("; ").filter(Boolean).slice(0, 5).map(k =>
          h("button", {class:"key", type:"button", title:`Search “${k}”`, onclick:() => { searchBox.value = k; runSearch(k, 0); scrollTo(0, 0); }}, k)))),
      h("div", {class:"prog"}, strip(r), h("p", {}, n ? `${n} of ${S.fields.length} checked` : "Not checked yet"),
        missing > 0 && h("p", {}, `${plural(missing, "field")} missing`)));
  }
  redraw = draw;
  view.replaceChildren(h("div", {class:"lib"}, facets, body));
  draw();
}
let redraw = () => {}, searchTimer;
function runSearch(q, wait = 160) {
  S.q = q;
  clearTimeout(searchTimer);
  searchTimer = setTimeout(async () => {
    try {
      const hits = q.trim() ? await api("/api/search?q=" + encodeURIComponent(q)) : null;
      if (q !== S.q) return;
      S.hits = hits;
      if (current() === "library") redraw(); else location.hash = "#/";
    } catch (e) { toast(e.message); }
  }, wait);
}

/* ---------- one paper ---------- */
function paper(id, wantedField) {
  const r = S.records.find(x => x.id === id);
  if (!r) return view.replaceChildren(h("div", {class:"lib"}, h("p", {class:"empty"}, "This paper is no longer in the library.")));
  const order = visible().some(x => x.id === id) ? visible() : S.records, here = order.findIndex(x => x.id === id);
  const pages = h("div", {class:"pages", tabindex:"0", role:"region", "aria-label":"Original PDF"}), rows = {};
  const head = h("div", {class:"phead"}), scroll = h("div", {class:"scroll"});
  let active = null, editing = false, viewer = null, gone = false;
  const pdfUrl = `/api/papers/${id}/pdf`;

  function drawHead() {
    head.replaceChildren(h("div", {class:"line soft"}, h("a", {href:"#/"}, S.hits ? "Back to results" : "Back to library"),
        h("span", {}, `${plural(r.pages, "page")}, ${r.group}`)),
      h("h1", {title:nameOf(r)}, nameOf(r)),
      h("div", {class:"line"}, strip(r), h("span", {class:"soft"}, `${checked(r)} of ${S.fields.length} checked`)));
  }
  async function send(name, verdict, value) {
    try {
      S.reviews[id] = await api(`/api/papers/${id}/review`, {method:"PUT", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({field:name, verdict, value})});
    } catch (e) { return toast(e.message); }
    editing = false;
    drawHead();
    const start = S.fields.indexOf(name), next = [...S.fields.slice(start + 1), ...S.fields.slice(0, start)].find(f => !review(r, f));
    if (verdict && next) pick(next);
    else {
      drawRow(name);
      if (verdict) toast(["Every field of this paper is checked. ", order[here + 1] && h("a", {href:"#/paper/" + order[here + 1].id}, "Open the next paper")]);
    }
  }
  function shown(name) {
    const f = r.fields[name], raw = String(f.value ?? ""), v = review(r, name);
    let nice = name === "affiliations" ? raw.replaceAll("; [", "\n[") : raw;
    if (name === "authors" && r.links.some(l => l[1].length && l[1][0] !== "all")) nice = r.links.map(([n, m]) => n + (m.length ? ` [${m.join(", ")}]` : "")).join("; ");
    const machine = raw ? nice : h("span", {class:"miss"}, f.status === "absent" ? "Not in the paper" : "Not detected");
    return v?.verdict === "wrong" ? [raw ? h("s", {}, nice) : "", " ", h("ins", {}, v.value || "(no value)")] : [machine];
  }
  function drawRow(name) {
    const f = r.fields[name], on = name === active, v = review(r, name), row = rows[name];
    row.className = "f" + (on ? " on" : "");
    const input = h("textarea", {id:"fix", rows:String(f.value ?? "").length > 90 ? 5 : 1});
    input.value = v?.verdict === "wrong" ? v.value : String(f.value ?? "");
    const form = h("form", {class:"fix", onsubmit:e => { e.preventDefault(); send(name, "wrong", input.value); }},
      h("label", {for:"fix"}, "Correct value (leave empty if the paper has none)"), input,
      h("div", {class:"acts"}, h("button", {class:"btn pen"}, "Save correction"),
        h("button", {class:"btn", type:"button", onclick:() => { editing = false; drawRow(name); }}, "Cancel")));
    const place = !f.value ? "" : viewer && !viewer.has(name) ? "Not visible in the page text." : "";
    const hadFocus = row.contains(document.activeElement);
    const bare = t => String(t ?? "").replace(/\[\w+\]|[^\p{L}\p{N}]/gu, "");
    const same = f.evidence && bare(f.value).startsWith(bare(f.evidence).slice(0, 180));
    row.replaceChildren(...[
      h("button", {class:"fh", type:"button", "aria-expanded":String(on), onclick:() => pick(on ? null : name)},
        h("span", {class:"l"}, LABEL[name]), h("span", {class:"v"}, shown(name)),
        h("span", {class:"verdict", title:v ? (v.verdict === "ok" ? "Marked correct" : "Corrected by you") : null}, v ? (v.verdict === "ok" ? "✓" : "✎") : "")),
      on && h("div", {class:"fb"}, editing ? form : h("div", {class:"acts"},
          h("button", {class:"btn", type:"button", "aria-pressed":String(v?.verdict === "ok"), onclick:() => send(name, v?.verdict === "ok" ? null : "ok")}, "Correct"),
          h("button", {class:"btn", type:"button", "aria-pressed":String(v?.verdict === "wrong"), onclick:() => edit(name)}, v?.verdict === "wrong" ? "Edit correction" : "Wrong"),
          v?.verdict === "wrong" && h("button", {class:"btn", type:"button", onclick:() => send(name, null)}, "Undo")),
        h("p", {class:"how"}, `Rule used: ${f.method}. ${place}`),
        f.value && f.evidence && !same && name !== "abstract" && h("p", {class:"src"}, h("mark", {}, f.evidence)))].filter(Boolean));
    if (on && editing) input.focus();
    else if (hadFocus) row.querySelector(".fh").focus({preventScroll:true});
  }
  function edit(name) { editing = true; drawRow(name); }
  function pick(name, move = true) {
    const before = active;
    active = name;
    editing = false;
    if (before && before !== name) drawRow(before);
    if (!name) { viewer?.focus(null); return; }
    drawRow(name);
    if (move) rows[name].scrollIntoView({block:"nearest"});
    viewer?.focus(name);
  }
  function showFields() {
    scroll.replaceChildren(...S.fields.map(f => rows[f]), h("p", {class:"keysline"},
      "Shortcuts: ", h("kbd", {}, "↓"), " ", h("kbd", {}, "↑"), " change field, ", h("kbd", {}, "C"), " correct, ", h("kbd", {}, "W"), " wrong"));
  }
  async function showMore() {
    const d = await api("/api/papers/" + id), copy = h("button", {class:"btn", type:"button", onclick:async () => {
      try { await navigator.clipboard.writeText(d.bibtex); toast("BibTeX copied."); }
      catch { toast("The browser blocked copying. Select the text instead."); }
    }}, "Copy BibTeX");
    scroll.replaceChildren(h("div", {class:"more"},
      h("h2", {}, "Similar papers"), h("ul", {}, d.similar.map(([other]) => S.records.find(x => x.id === other)).filter(Boolean)
        .map(o => h("li", {}, h("a", {href:"#/paper/" + o.id}, nameOf(o))))),
      h("h2", {}, "Citation"), h("pre", {tabindex:"0"}, d.bibtex), copy,
      h("h2", {}, "Warnings from the extraction"), r.notes.length ? h("ul", {}, r.notes.map(n => h("li", {}, n))) : h("p", {class:"soft"}, "None."),
      h("h2", {}, "File"), h("p", {class:"soft src"}, r.source_file),
      h("h2", {}, "Raw text of the first pages"), h("pre", {tabindex:"0"}, d.raw_text || "No text layer."),
      r.folder === "uploads" && h("button", {class:"btn", type:"button", onclick:async () => {
        if (!confirm("Delete this PDF, its record and your checks? This cannot be undone.")) return;
        try { await api("/api/papers/" + id, {method:"DELETE"}); await load(); location.hash = "#/"; } catch (e) { toast(e.message); }
      }}, "Delete this paper")));
  }
  const tabs = [["Fields", showFields], ["Citation and details", showMore]].map(([name, open], i) => {
    const b = h("button", {type:"button", "aria-pressed":String(!i), onclick:() => {
      tabs.forEach(t => t.setAttribute("aria-pressed", String(t === b)));
      scroll.scrollTop = 0;
      Promise.resolve(open()).catch(e => toast(e.message));
    }}, name);
    return b;
  });
  const step = (o, text) => h("a", {class:"btn", href:o ? "#/paper/" + o.id : null, "aria-disabled":o ? null : "true"}, text);
  S.fields.forEach(f => { rows[f] = h("section", {"data-g":groupOf(f)}); drawRow(f); });
  drawHead();
  showFields();
  view.replaceChildren(h("div", {class:"desk"}, pages, h("div", {class:"panel"}, head,
    h("div", {class:"pfoot"}, h("div", {class:"seg"}, tabs)), scroll,
    h("div", {class:"pfoot"}, step(order[here - 1], "Previous paper"), step(order[here + 1], "Next paper")))));

  const loading = h("p", {class:"soft"}, "Opening the PDF…");
  pages.append(loading);
  openViewer(pages, pdfUrl, r.fields, groupOf, f => LABEL[f], name => { tabs[0].click(); pick(name); }).then(v => {
    if (gone) return v.close();
    viewer = v;
    loading.remove();
    pages.prepend(h("div", {class:"zoom"}, h("button", {type:"button", "aria-label":"Zoom out", onclick:() => v.zoom(-.2)}, "−"),
      h("button", {type:"button", "aria-label":"Zoom in", onclick:() => v.zoom(.2)}, "+"), h("a", {href:pdfUrl, target:"_blank", rel:"noopener"}, "Open PDF")));
    if (active) { drawRow(active); v.focus(active); }
  }).catch(() => { if (!gone) loading.replaceChildren("The page preview failed. ", h("a", {href:pdfUrl, target:"_blank", rel:"noopener"}, "Open the PDF in a new tab")); });

  function keys(e) {
    if (e.ctrlKey || e.metaKey || e.altKey || e.target.closest?.("input,textarea,select") || pages.contains(e.target) || !rows[S.fields[0]].isConnected) return;
    const i = S.fields.indexOf(active), k = e.key.toLowerCase();
    if (k === "arrowdown") pick(S.fields[Math.min(i + 1, S.fields.length - 1)]);
    else if (k === "arrowup") pick(S.fields[Math.max(i - 1, 0)]);
    else if (k === "c" && active) send(active, "ok");
    else if (k === "w" && active) edit(active);
    else return;
    e.preventDefault();
  }
  addEventListener("keydown", keys);
  leave = () => { gone = true; removeEventListener("keydown", keys); viewer?.close(); };
  pick(S.fields.includes(wantedField) ? wantedField : S.fields.find(f => !review(r, f)) || S.fields[0], S.fields.includes(wantedField));
}

/* ---------- quality ---------- */
async function quality() {
  const q = await api("/api/quality"), groups = Object.keys(q.papers), holder = h("div"), detail = h("div");
  if (!groups.length) return view.replaceChildren(h("div", {class:"q"}, h("h1", {}, "Quality by publisher"), h("p", {class:"empty"}, "Add papers first. This page then compares the publishers.")));
  const tabs = [["rate", "Found", "Papers where a value was found, whether right or wrong."],
    ["reference", "Reference", "Extracted values that match data/reference.json."],
    ["audit", "Your checks", "Values you marked as correct, out of those you checked."]];
  const buttons = tabs.map(([key, name]) => h("button", {type:"button", onclick:() => { S.table = key; draw(); }}, name));
  function open(cell, f, g) {
    holder.querySelectorAll(".cell").forEach(c => c.setAttribute("aria-pressed", String(c === cell)));
    detail.replaceChildren(h("h2", {}, `${LABEL[f]}, ${g}`), h("ul", {class:"vals"}, S.records.filter(r => r.group === g).map(r => {
      const text = String(r.fields[f].value ?? ""), short = t => t.length > 260 ? t.slice(0, 260) + "…" : t, fixed = review(r, f)?.verdict === "wrong";
      const wrong = S.table === "reference" && q.wrong.some(([id, name]) => id === r.id && name === f);
      return h("li", {}, h("a", {href:`#/paper/${r.id}/${f}`}, nameOf(r)),
        h("div", {}, wrong && h("strong", {}, "Does not match: "), text ? short(text) : "Missing"),
        fixed && h("div", {class:"v"}, h("ins", {}, "Your correction: " + short(review(r, f).value || "(no value)"))));
    })));
    detail.scrollIntoView({block:"nearest"});
  }
  function draw() {
    const t = q[S.table] || {}, text = tabs.find(x => x[0] === S.table)[2];
    buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(tabs[i][0] === S.table)));
    let ok = 0, all = 0;
    const rows = S.fields.map(f => h("tr", {}, h("th", {scope:"row"}, LABEL[f]), groups.map(g => {
      const c = (t[g] || {})[f];
      if (!c || !c[1]) return h("td", {class:"soft"}, "–");
      ok += c[0]; all += c[1];
      const cell = h("button", {type:"button", class:"cell" + (c[0] === c[1] ? "" : c[0] ? " part" : " zero"),
        "aria-label":`${LABEL[f]}, ${g}: ${c[0]} of ${c[1]}. Show values`, onclick:() => open(cell, f, g)}, `${c[0]}/${c[1]}`);
      return h("td", {}, cell);
    })));
    detail.replaceChildren();
    holder.replaceChildren(h("p", {}, all ? h("strong", {}, `${ok} of ${all}. `) : "", text, all ? " Select a cell to see its values." : ""),
      all ? h("div", {class:"wide"}, h("table", {}, h("thead", {}, h("tr", {}, h("td"), groups.map(g =>
        h("th", {scope:"col"}, g, h("small", {}, plural(q.papers[g], "paper")))))), h("tbody", {}, rows)))
      : h("p", {class:"empty"}, "Nothing here yet. Open a paper from the library and mark its fields as correct or wrong."));
  }
  const noted = S.records.filter(r => r.notes.length);
  view.replaceChildren(h("div", {class:"q"}, h("h1", {}, "Quality by publisher"),
    h("p", {class:"soft"}, "A rule that works for one publisher can fail for another, so each field is measured for each publisher."),
    h("div", {class:"seg"}, buttons), holder, detail,
    h("p", {class:"caution"}, "The rules were written while looking at the 12 papers of the course, so these scores are optimistic. Add papers the rules have never seen, then check them, to measure real quality."),
    h("h2", {}, "Warnings from the extraction"),
    noted.length ? h("ul", {class:"vals"}, noted.map(r => h("li", {}, h("a", {href:"#/paper/" + r.id}, nameOf(r)), h("ul", {}, r.notes.map(n => h("li", {}, n))))))
      : h("p", {class:"soft"}, "None.")));
  draw();
}

/* ---------- upload, routing ---------- */
async function upload(files) {
  const added = [], refused = [];
  for (const [i, one] of files.entries()) {
    toast(`Reading ${one.name} (${i + 1} of ${files.length})…`, true);
    const form = new FormData();
    form.append("files", one);
    try { const d = await api("/api/papers", {method:"POST", body:form}); added.push(...d.added); refused.push(...d.refused); }
    catch (e) { refused.push({file:one.name, why:e.message}); }
  }
  if (!files.length) return;
  await load();
  toast([added.length ? `${plural(added.length, "paper")} added.` : "", ...refused.map(x => `${x.file}: ${x.why}`)].filter(Boolean).join("\n"));
  if (added.length === 1) location.hash = "#/paper/" + added[0]; else route();
}
const ORDER = ["title", "journal", "publisher", "year", "doi", "authors", "affiliations", "corresponding_author", "corresponding_email", "abstract", "keywords"];
async function load() {
  Object.assign(S, await api("/api/state"));
  S.fields.sort((a, b) => ORDER.indexOf(a) - ORDER.indexOf(b));
  if (S.q.trim()) S.hits = await api("/api/search?q=" + encodeURIComponent(S.q));
}
const current = () => ({paper:"paper", quality:"quality"})[location.hash.split("/")[1]] || "library";
function route() {
  const [, , id, field] = location.hash.split("/"), page = current();
  leave();
  leave = () => {};
  document.querySelectorAll("[data-nav]").forEach(a => a.dataset.nav === page ? a.setAttribute("aria-current", "page") : a.removeAttribute("aria-current"));
  scrollTo(0, 0);
  const box = document.getElementById("toast");
  if (box.querySelector("a")) box.replaceChildren();          // its link belongs to the previous page
  Promise.resolve({paper:() => paper(id, field), quality, library}[page]()).catch(e => toast(e.message));
}
const file = document.getElementById("file"), drop = document.getElementById("drop");
document.getElementById("add").addEventListener("click", () => file.click());
file.addEventListener("change", () => { const list = [...file.files]; file.value = ""; upload(list); });
searchBox.addEventListener("input", () => runSearch(searchBox.value));
document.querySelector(".skip").addEventListener("click", e => { e.preventDefault(); view.focus(); });
addEventListener("keydown", e => { if (e.key === "/" && !e.target.closest?.("input,textarea,select")) { e.preventDefault(); searchBox.focus(); } });
addEventListener("click", e => document.querySelectorAll(".menu[open]").forEach(m => { if (!m.contains(e.target)) m.open = false; }));
addEventListener("dragover", e => { if ([...e.dataTransfer.types].includes("Files")) { e.preventDefault(); drop.hidden = false; } });
drop.addEventListener("dragleave", () => drop.hidden = true);
addEventListener("drop", e => { e.preventDefault(); drop.hidden = true; upload([...e.dataTransfer.files]); });
addEventListener("hashchange", route);
load().then(route).catch(() => view.replaceChildren(h("div", {class:"lib"}, h("p", {class:"empty"}, "The server is not answering. Start it again with: python -m webapp.app"))));
