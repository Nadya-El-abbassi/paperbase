/* Renders the PDF with pdf.js and paints the extracted values on the page. */
import * as pdfjs from "/static/vendor/pdf.min.js";
pdfjs.GlobalWorkerOptions.workerSrc = "/static/vendor/pdf.worker.min.js";

const fold = s => s.normalize("NFKD").toLowerCase().replace(/[^\p{L}\p{N}]/gu, "");

/* Page text as one folded string; every character remembers its text item and position in it. */
function indexPage(items) {
  let text = "";
  const at = [];
  items.forEach((item, i) => {
    const n = item.str.length || 1;
    [...item.str].forEach((c, k) => { for (const x of fold(c)) { text += x; at.push([i, k / n, (k + 1) / n]); } });
  });
  return {text, at};
}
function occurrences(text, needle) {
  const found = [];
  if (needle.length < 3) return found;
  for (let i = text.indexOf(needle); i >= 0; i = text.indexOf(needle, i + 1)) found.push([i, i + needle.length]);
  return found;
}

/* Which character ranges of the page show this field? */
function locate(name, field, index, size) {
  const {text} = index, value = String(field.value ?? "");
  const biggest = list => list.sort((a, b) => size(b[0]) - size(a[0]))[0];
  const parts = (list, pick) => list.map(v => pick(occurrences(text, fold(v)))).filter(Boolean);
  const first = list => list[0], last = list => list.at(-1);
  if (!value) return [];
  if (name === "abstract") {
    const key = fold(value), start = text.indexOf(key.slice(0, 30));
    const end = start < 0 ? -1 : text.indexOf(key.slice(-30), start);
    return end > 0 && end - start < key.length * 1.25 ? [[start, end + 30]] : [];
  }
  if (name === "journal") {                     // 'Safety' is also an ordinary word: trust the evidence line first
    const proof = fold(field.evidence), from = text.indexOf(proof), inside = proof.indexOf(fold(value));
    if (from >= 0 && inside >= 0 && proof.length > fold(value).length) return [[from + inside, from + inside + fold(value).length]];
  }
  if (name === "year") {
    const proof = fold(field.evidence), from = text.indexOf(proof), inside = proof.lastIndexOf(value);
    return from >= 0 && inside >= 0 ? [[from + inside, from + inside + 4]] : occurrences(text, value).slice(0, 1);
  }
  if (name === "publisher") return parts([value], last).length ? parts([value], last) : parts([field.evidence], first);
  if (name === "affiliations") return value.split("; ").flatMap(v => {
    const clean = fold(v.replace(/^\[\w+\]\s*/, ""));
    const whole = occurrences(text, clean)[0], start = occurrences(text, clean.slice(0, 24))[0];
    return whole ? [whole] : start ? [start] : [];
  });
  if (name === "corresponding_author") return parts(value.split("; "), last);
  if (name === "authors" || name === "keywords") {
    // Names and keywords also occur in the prose: keep the occurrence next to the others.
    const all = value.split("; ").map(v => occurrences(text, fold(v)));
    const proof = fold(field.evidence).slice(0, 14), home = proof ? text.indexOf(proof) : -1;
    const heading = name === "keywords" ? text.search(/keywords?|indexterms/) : -1;
    if (heading >= 0) return all.map(o => o.find(x => x[0] > heading)).filter(Boolean);
    const anchor = home >= 0 ? home : all.find(o => o.length === 1)?.[0][0] ?? 0;
    return all.map(o => o.sort((a, b) => Math.abs(a[0] - anchor) - Math.abs(b[0] - anchor))[0]).filter(Boolean);
  }
  return parts(value.split("; "), name === "title" || name === "journal" ? biggest : first);
}

export async function openViewer(box, url, fields, groupOf, labelOf, onPick) {
  const task = pdfjs.getDocument({url, isEvalSupported:false, wasmUrl:"/static/vendor/wasm/"});
  const doc = await task.promise;
  const sheets = [], wanted = [...new Set(Object.values(fields).map(f => f.page).filter(Boolean))];
  let zoom = 1, active = null, closed = false;
  const tag = document.createElement("div");
  tag.className = "tag";

  const base = (await doc.getPage(1)).getViewport({scale:1});
  const fit = () => Math.max(240, Math.min(box.clientWidth - 2 * parseFloat(getComputedStyle(box).paddingLeft), 980));
  function size(sheet) {
    const width = fit() * zoom;
    sheet.el.style.width = width + "px";
    sheet.el.style.height = width * sheet.ratio + "px";
  }
  async function render(sheet) {
    const width = Math.round(sheet.el.clientWidth * Math.min(devicePixelRatio || 1, 2));
    if (closed || sheet.width === width) return;
    sheet.width = width;
    sheet.job?.cancel();
    const page = await doc.getPage(sheet.n), one = page.getViewport({scale:1});
    sheet.ratio = one.height / one.width;
    size(sheet);
    const canvas = document.createElement("canvas"), viewport = page.getViewport({scale:width / one.width});
    canvas.width = viewport.width;
    canvas.height = viewport.height;
    sheet.job = page.render({canvas, canvasContext:canvas.getContext("2d"), viewport});
    try { await sheet.job.promise; } catch { return; }
    sheet.canvas?.remove();
    sheet.canvas = canvas;
    sheet.el.prepend(canvas);
  }
  const seen = new IntersectionObserver(entries => entries.forEach(e => {
    const sheet = sheets[e.target.dataset.n - 1];
    if (e.isIntersecting) render(sheet);
    else if (sheet.canvas) { sheet.canvas.remove(); sheet.canvas = null; sheet.width = 0; }   // free memory
  }), {root:box, rootMargin:"900px 0px"});

  for (let n = 1; n <= doc.numPages; n++) {
    const el = document.createElement("div");
    el.className = "sheet";
    el.dataset.n = n;
    const sheet = {n, el, ratio:base.height / base.width, width:0};
    sheets.push(sheet);
    size(sheet);
    box.append(el);
    seen.observe(el);
  }

  const marks = {};
  for (const n of wanted) {
    const page = await doc.getPage(n), view = page.getViewport({scale:1}), {items} = await page.getTextContent();
    const index = indexPage(items), height = i => Math.hypot(items[index.at[i][0]].transform[2], items[index.at[i][0]].transform[3]);
    for (const [name, field] of Object.entries(fields)) {
      if (field.page !== n) continue;
      const boxes = [];
      for (const [from, to] of locate(name, field, index, height)) {
        for (let i = from; i < to; i++) {
          const [k, a, b] = index.at[i], item = items[k], h = height(i);
          const [x, y] = view.convertToViewportPoint(item.transform[4], item.transform[5]);
          const left = x + item.width * a, right = x + item.width * b, top = y - h * .86, prev = boxes.at(-1);
          if (prev && Math.abs(prev.y - y) < 2 && left - prev.right < h * 1.2 && left >= prev.left - 1) prev.right = Math.max(prev.right, right);
          else boxes.push({left, right, top, y, h:h * 1.14});
        }
      }
      marks[name] = boxes.map((b, i) => {
        const el = document.createElement("button");
        el.type = "button";
        el.className = "hl";
        el.dataset.g = groupOf(name);
        el.tabIndex = -1;                     // the field list is the keyboard path to the same action
        el.setAttribute("aria-hidden", "true");
        el.title = labelOf(name);
        Object.assign(el.style, {left:b.left / view.width * 100 + "%", top:b.top / view.height * 100 + "%",
          width:(b.right - b.left) / view.width * 100 + "%", height:b.h / view.height * 100 + "%"});
        el.addEventListener("click", () => onPick(name));
        sheets[n - 1].el.append(el);
        return el;
      });
    }
  }

  function focus(name, scroll = true) {
    marks[active]?.forEach(m => m.classList.remove("on"));
    tag.remove();
    active = name;
    const list = marks[name] || [];
    list.forEach(m => m.classList.add("on"));
    if (list.length) {
      const sheet = list[0].parentElement;
      tag.textContent = labelOf(name);
      tag.style.left = list[0].style.left;
      tag.style.top = list[0].style.top;
      sheet.append(tag);
      const y = sheet.offsetTop + list[0].offsetTop;
      const hidden = y < box.scrollTop + 60 || y > box.scrollTop + box.clientHeight - 90;
      if (scroll && hidden) box.scrollTo({top:y - box.clientHeight * .3});
      if (scroll && zoom > 1) box.scrollLeft = Math.max(0, sheet.offsetLeft + list[0].offsetLeft - 60);
    }
    return list.length > 0;
  }
  function resize() { sheets.forEach(s => { size(s); if (s.canvas) render(s); }); }
  let timer;
  const watcher = new ResizeObserver(() => { clearTimeout(timer); timer = setTimeout(resize, 120); });
  watcher.observe(box);
  return {focus, has:name => (marks[name] || []).length > 0,
    zoom(step) { zoom = Math.min(3, Math.max(.6, zoom + step)); resize(); if (active) focus(active); },
    close() { closed = true; watcher.disconnect(); seen.disconnect(); task.destroy(); }};
}
