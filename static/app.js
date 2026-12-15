// MinBook: giao diện đọc sách theo trang, dịch bằng cách sao chép sang Claude Duet và dán lại,
// hoặc dịch tự động qua API khi máy chủ có khóa API.
"use strict";

const $ = (sel) => document.querySelector(sel);

const state = {
  book: null,      // sách đang mở
  page: 1,
  data: null,      // dữ liệu trang hiện tại
  selected: new Set(),
  lastClicked: null,
  lastPrompt: null, // {page, indices} của lời nhắn vừa sao chép
};

// ------------------------------------------------------------------ tiện ích

async function api(path, options = {}) {
  const res = await fetch(path, options);
  if (!res.ok) {
    let msg = `${res.status} ${res.statusText}`;
    try { const body = await res.json(); if (body.detail) msg = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail); } catch (_) {}
    throw new Error(msg);
  }
  return res.json();
}

function jsonBody(method, body) {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
}

// Chú thích hình/bảng: "Hình 1.", "Bảng 2:", "Figure 3 –"... hoặc dòng ngắn ngay sát một hình
const CAPTION_RE = /^\s*(Hình|Hinh|Biểu đồ|Bảng|Sơ đồ|Figure|Fig\.|Table|Chart|Plate|Abb\.|Tabelle|Рис\.?|图|表)\s*[\dIVX]+(?:[.\-–]\d+)*\s*(?:[.:\-–—|]|$)/i;
const CAPTION_START = /^\s*(Hình|Hinh|Biểu đồ|Bảng|Sơ đồ|Figure|Fig\.|Table|Chart|Plate|Abb\.|Tabelle|Рис\.?|图|表)\s*[\dIVX]/i;
function isCaption(paras, i) {
  const p = paras[i];
  if (p.kind !== "p") return false;
  if (p.cap) return true;
  if (p.text.length > 320) return false;
  if (CAPTION_RE.test(p.text)) return true;
  const nearFig = (paras[i - 1] && paras[i - 1].kind === "img") || (paras[i + 1] && paras[i + 1].kind === "img");
  return nearFig && CAPTION_START.test(p.text);
}

function el(tag, attrs = {}, ...children) {
  const node = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs)) {
    if (k === "class") node.className = v;
    else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
    else node.setAttribute(k, v);
  }
  for (const c of children) node.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return node;
}

let noticeTimer = null;
document.addEventListener("click", (ev) => { if (ev.target.closest("#notice")) $("#notice").classList.add("hidden"); });
function notice(msg, isError = false, ms = 5000) {
  const box = $("#notice");
  box.textContent = msg;
  box.classList.toggle("error", isError);
  box.classList.remove("hidden", "show");
  void box.offsetWidth;
  box.classList.add("show");
  clearTimeout(noticeTimer);
  if (ms) noticeTimer = setTimeout(() => box.classList.add("hidden"), ms);
}

async function copyText(text) {
  try {
    await navigator.clipboard.writeText(text);
    return true;
  } catch (_) {
    // Trình duyệt chặn clipboard (vd. mở qua http bằng địa chỉ IP): thử cách cũ
    const ta = el("textarea", { style: "position:fixed;left:-9999px" });
    ta.value = text;
    document.body.append(ta);
    ta.select();
    let ok = false;
    try { ok = document.execCommand("copy"); } catch (_) {}
    ta.remove();
    return ok;
  }
}

// Hộp thoại dùng chung. Trả về nội dung ô chữ nếu bấm nút chính, null nếu đóng.
function openDialog({ title, help = "", text = "", ok = "OK", readonly = false, onOk = null }) {
  const dlg = $("#dialog");
  $("#dialog-title").textContent = title;
  $("#dialog-help").textContent = help;
  $("#dialog-status").textContent = "";
  const ta = $("#dialog-text");
  ta.value = text;
  ta.readOnly = readonly;
  $("#dialog-ok").textContent = ok;
  return new Promise((resolve) => {
    const okBtn = $("#dialog-ok");
    const handler = async (ev) => {
      ev.preventDefault();
      if (!onOk) { dlg.close(); resolve(ta.value); return; }
      okBtn.disabled = true;
      try {
        const done = await onOk(ta.value);
        if (done !== false) { dlg.close(); resolve(ta.value); }
      } catch (err) {
        $("#dialog-status").textContent = err.message;
      } finally {
        okBtn.disabled = false;
      }
    };
    okBtn.onclick = handler;
    dlg.onclose = () => { okBtn.onclick = null; resolve(null); };
    dlg.showModal();
    if (!readonly) ta.focus(); else ta.select();
  });
}

// ------------------------------------------------------------------ định tuyến

function route() {
  const m = location.hash.match(/^#\/book\/([\w-]+)(?:\/(\d+))?/);
  if (m) openBook(m[1], m[2] ? Number(m[2]) : null);
  else showLibrary();
}
window.addEventListener("hashchange", route);

// ------------------------------------------------------------------ thư viện

// Bìa sách: mỗi cuốn một màu ấm, cố định theo id
const COVERS = [
  ["#d4876a", "#b8664a"], ["#8aa58b", "#6b876d"], ["#7c9cc0", "#5d7ea3"], ["#d1ad5c", "#b08d3f"],
  ["#a88aae", "#8a6c91"], ["#c07a5c", "#9c5c41"], ["#6fa3a0", "#538784"], ["#b99a7e", "#977a5f"],
];
function coverFor(id) {
  let h = 0;
  for (const ch of id) h = (h * 31 + ch.charCodeAt(0)) >>> 0;
  return COVERS[h % COVERS.length];
}

async function showLibrary() {
  if (document.body.classList.contains("fullscreen")) toggleFullscreen();
  if (!$("#toc-drawer").hidden) setDrawer(false);
  state.book = null;
  state.page = 0;
  $("#book-title").textContent = "";
  $("#read-progress").classList.add("hidden");
  $("#reader-view").classList.add("hidden");
  $("#settings-panel").classList.add("hidden");
  $("#library-view").classList.remove("hidden");
  const list = $("#book-list");
  list.replaceChildren();
  try {
    const books = await api("/api/books");
    $("#book-count").textContent = `${books.length} cuốn`;
    $("#book-count").classList.toggle("hidden", !books.length);
    if (!books.length) {
      list.append(el("li", { class: "empty" },
        el("div", { class: "empty-books", "aria-hidden": "true" }, el("span"), el("span"), el("span")),
        el("p", {}, "Kệ sách còn trống"),
        el("span", { class: "muted small" }, "Tải một file lên ở trên để bắt đầu đọc.")));
    }
    books.forEach((b, k) => {
      const [c1, c2] = coverFor(b.id);
      const done = b.translated_count || 0;
      const pct = Math.round((done / Math.max(1, b.page_count)) * 100);
      const cover = el("div", { class: "cover", style: `--c1:${c1};--c2:${c2}` },
        el("span", { class: "cover-format" }, b.format.toUpperCase()),
        el("span", { class: "cover-title" }, b.title),
        el("span", { class: "cover-foot" }, `${b.page_count} trang`));
      list.append(el("li", { class: "book-card", style: `--i:${k}` },
        cover,
        el("div", { class: "book-info" },
          el("a", { href: `#/book/${b.id}/${b.last_page}`, class: "book-link" }, b.title),
          el("span", { class: "muted small" }, [b.settings.domain, `${b.settings.source_lang || "Tự nhận diện"} → ${b.settings.target_lang || "Tiếng Việt"}`].filter(Boolean).join(" · ")),
          el("div", { class: "progress", title: `Đã dịch ${done}/${b.page_count} trang` }, el("span", { style: `width:${pct}%` })),
          el("div", { class: "book-foot" },
            el("span", { class: "muted small" }, done ? `Đã dịch ${done}/${b.page_count} trang` : "Chưa dịch trang nào"),
            el("span", { class: "resume" }, `Đọc tiếp trang ${b.last_page} →`)),
        ),
      ));
    });
  } catch (err) {
    list.append(el("li", { class: "muted" }, `Lỗi: ${err.message}`));
  }
}

// Ô kéo thả file
const fileInput = $('#upload-form input[name="file"]');
const dropzone = $("#dropzone");
fileInput.addEventListener("change", () => {
  const f = fileInput.files[0];
  $("#file-name").textContent = f ? f.name : "Kéo thả file vào đây hoặc bấm để chọn";
  dropzone.classList.toggle("has-file", !!f);
});
for (const t of ["dragenter", "dragover"]) dropzone.addEventListener(t, (ev) => { ev.preventDefault(); dropzone.classList.add("drag"); });
for (const t of ["dragleave", "drop"]) dropzone.addEventListener(t, () => dropzone.classList.remove("drag"));
dropzone.addEventListener("drop", (ev) => {
  ev.preventDefault();
  if (ev.dataTransfer.files.length) { fileInput.files = ev.dataTransfer.files; fileInput.dispatchEvent(new Event("change")); }
});

$("#upload-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.target;
  const status = $("#upload-status");
  status.textContent = "Đang đọc sách…";
  form.querySelector("button").disabled = true;
  try {
    const book = await api("/api/books", { method: "POST", body: new FormData(form) });
    form.reset();
    form.target_lang.value = "Tiếng Việt";
    fileInput.dispatchEvent(new Event("change"));
    status.textContent = "";
    location.hash = `#/book/${book.id}/1`;
  } catch (err) {
    status.textContent = `Lỗi: ${err.message}`;
  } finally {
    form.querySelector("button").disabled = false;
  }
});

// ------------------------------------------------------------------ trình đọc

async function openBook(id, page) {
  $("#library-view").classList.add("hidden");
  $("#reader-view").classList.remove("hidden");
  if (!state.book || state.book.id !== id) {
    try {
      state.book = await api(`/api/books/${id}`);
    } catch (err) {
      notice(err.message, true, 0);
      return;
    }
    $("#book-title").textContent = state.book.title;
    $("#page-count").textContent = state.book.page_count;
    $("#page-input").max = state.book.page_count;
    const isPdf = state.book.format === "pdf";
    $("#show-image").parentElement.classList.toggle("hidden", !isPdf);
    $("#show-image").checked = isPdf && localStorage.getItem("minbook.showImage") === "1";
    $("#search-results").classList.add("hidden");
    $("#search-input").value = "";
    state.translated = new Set(state.book.translated_pages || []);
    state.toc = [];
    setupScrubber();
    loadToc();
  }
  if (!page) page = state.book.last_page || 1;
  await loadPage(page);
}

async function loadPage(number, focusIndex = null) {
  const book = state.book;
  number = Math.max(1, Math.min(number, book.page_count));
  try {
    state.data = await api(`/api/books/${book.id}/pages/${number}`);
  } catch (err) {
    notice(err.message, true);
    return;
  }
  const turn = state.page && state.page !== number ? (number > state.page ? "turn-next" : "turn-prev") : "";
  if (state.page !== number) state.selected.clear();
  state.page = number;
  $("#page-input").value = number;
  $("#prev").disabled = $("#prev-bottom").disabled = number <= 1;
  $("#next").disabled = $("#next-bottom").disabled = number >= book.page_count;
  $("#page-nav-label").textContent = `Trang ${number} / ${book.page_count}`;
  $("#read-progress").classList.remove("hidden");
  $("#read-progress span").style.width = `${(number / book.page_count) * 100}%`;
  const wanted = `#/book/${book.id}/${number}`;
  if (location.hash !== wanted) history.replaceState(null, "", wanted);
  renderPage();
  const box = $("#paragraphs");
  box.classList.remove("turn-next", "turn-prev");
  if (turn) { void box.offsetWidth; box.classList.add(turn); }
  updateBookmarkButton();
  // Nhớ trang nào đã có bản dịch để tô trên thanh kéo và mục lục
  if (state.translated) {
    const has = state.data.paragraphs.some((p) => p.translation);
    if (has !== state.translated.has(number)) {
      if (has) state.translated.add(number); else state.translated.delete(number);
      drawScrubMap();
      renderToc();
    }
  }
  updateScrubber();
  markTocCurrent();
  if (focusIndex !== null) {
    const node = document.querySelector(`.para[data-index="${focusIndex}"]`);
    if (node) { node.scrollIntoView({ block: "center" }); node.classList.add("flash"); }
  } else {
    window.scrollTo({ top: 0 });
  }
  // Lưu vị trí đang đọc (không cần chờ)
  api(`/api/books/${book.id}`, jsonBody("PATCH", { last_page: number })).catch(() => {});
  book.last_page = number;
}

function renderPage() {
  const area = $("#page-area");
  const showImage = $("#show-image").checked && state.book.format === "pdf";
  area.classList.toggle("image-mode", showImage);
  area.classList.toggle("translation-only", $("#hide-original").checked);
  $("#image-pane").classList.toggle("hidden", !showImage);
  if (showImage) $("#page-image").src = `/api/books/${state.book.id}/pages/${state.page}/image`;

  const box = $("#paragraphs");
  box.replaceChildren();
  const paras = state.data.paragraphs;
  if (!paras.length) {
    box.append(el("div", { class: "para" }, el("div", { class: "muted" },
      state.book.format === "pdf" ? "Trang này không có chữ đọc được (có thể là ảnh scan). Bật \"Ảnh trang gốc\" để xem." : "Trang trống.")));
  }
  paras.forEach((p, i) => {
    if (p.kind === "img") {
      // Hình (ảnh, biểu đồ) đúng vị trí trong trang; không chọn để dịch
      const src = `/api/books/${state.book.id}/pages/${state.page}/figures/${i}`;
      const img = el("img", { src, alt: p.text || "Hình trong sách", loading: "lazy" });
      if (p.box) img.style.aspectRatio = `${p.box[2] - p.box[0]} / ${p.box[3] - p.box[1]}`;
      img.addEventListener("error", () => fig.classList.add("broken"));
      const fig = el("figure", { class: "para fig", "data-figure": i, title: "Bấm để phóng to" }, img);
      if (p.text) fig.append(el("figcaption", {}, p.text));
      fig.addEventListener("click", () => fig.classList.toggle("zoomed"));
      box.append(fig);
      return;
    }
    let trans;
    if (p.translation) {
      trans = el("div", { class: "trans" + (p.stale ? " stale" : ""), title: p.stale ? "Cài đặt sách đã đổi sau khi dịch đoạn này" : "Bấm đúp để sửa" }, p.translation);
      trans.addEventListener("dblclick", (ev) => { ev.stopPropagation(); editTranslation(i); });
    } else {
      trans = el("div", { class: "trans empty" }, "Chưa dịch");
    }
    const row = el("div", { class: `para ${p.kind === "h" ? "h" : ""} ${isCaption(paras, i) ? "cap" : ""} ${p.tbl ? "tbl" : ""} ${state.selected.has(i) ? "selected" : ""}`, "data-index": i },
      el("div", { class: "orig" }, el("span", { class: "num" }, `[${i}]`), p.text),
      trans,
    );
    row.addEventListener("click", (ev) => toggleSelect(i, ev.shiftKey));
    box.append(row);
  });
  updateSelectionInfo();
}

function toggleSelect(i, range) {
  if (window.getSelection().toString()) return; // đang bôi đen chữ thì không đổi lựa chọn
  if (range && state.lastClicked !== null) {
    const [a, b] = [Math.min(state.lastClicked, i), Math.max(state.lastClicked, i)];
    for (let k = a; k <= b; k++) state.selected.add(k);
  } else if (state.selected.has(i)) {
    state.selected.delete(i);
  } else {
    state.selected.add(i);
  }
  state.lastClicked = i;
  document.querySelectorAll(".para[data-index]").forEach((n) =>
    n.classList.toggle("selected", state.selected.has(Number(n.dataset.index))));
  updateSelectionInfo();
}

function updateSelectionInfo() {
  const n = state.selected.size;
  const untranslated = state.data ? state.data.paragraphs.filter((p) => p.kind !== "img" && !p.translation).length : 0;
  $("#selection-info").textContent = n
    ? `Đã chọn ${n} đoạn`
    : (untranslated ? `${untranslated} đoạn chưa dịch` : "Trang đã dịch xong");
}

// ------------------------------------------------------------------ dịch qua Claude Duet

async function copyPrompt(indices, btn) {
  let result;
  try {
    result = await api(`/api/books/${state.book.id}/prompt`, jsonBody("POST", { page: state.page, indices }));
  } catch (err) {
    notice(err.message, true);
    return;
  }
  state.lastPrompt = { page: result.page, indices: result.indices };
  const copied = await copyText(result.prompt);
  const which = result.indices.length > 6
    ? `${result.indices.length} đoạn ([${result.indices[0]}] đến [${result.indices[result.indices.length - 1]}])`
    : `đoạn ${result.indices.map((i) => `[${i}]`).join(", ")}`;
  if (copied) {
    btn.classList.add("done");
    setTimeout(() => btn.classList.remove("done"), 1600);
    notice(`Đã sao chép lời nhắn dịch ${which}. Dán vào Claude Duet, rồi sao chép câu trả lời và bấm "Dán bản dịch".`, false, 9000);
  } else {
    await openDialog({
      title: "Lời nhắn để dịch",
      help: `Trình duyệt không cho sao chép tự động. Hãy chọn hết (Ctrl+A), sao chép (Ctrl+C) rồi dán vào Claude Duet. Cần dịch ${which}.`,
      text: result.prompt, ok: "Xong", readonly: true,
    });
  }
}

$("#copy-prompt").addEventListener("click", () => {
  const indices = state.selected.size ? [...state.selected].sort((a, b) => a - b) : null;
  copyPrompt(indices, $("#copy-prompt"));
});

// Dịch tự động qua API (chỉ hiện khi máy chủ có khóa API)
api("/api/features").then((f) => {
  const btn = $("#auto-translate");
  if (f.auto_translate) { btn.hidden = false; btn.title += ` (mô hình ${f.model})`; }
}).catch(() => {});

$("#auto-translate").addEventListener("click", async () => {
  const btn = $("#auto-translate");
  if (btn.disabled) return;
  const page = state.page;
  const indices = state.selected.size ? [...state.selected].sort((a, b) => a - b) : null;
  const label = btn.querySelector("span");
  btn.disabled = true;
  label.textContent = "Đang dịch…";
  try {
    const res = await api(`/api/books/${state.book.id}/auto-translate`, jsonBody("POST", { page, indices }));
    let msg = `Đã dịch tự động ${res.saved.length} đoạn trên trang ${page}.`;
    if (res.missing.length) msg += ` Chưa có bản dịch cho đoạn ${res.missing.map((i) => `[${i}]`).join(", ")}.`;
    if (res.new_terms.length) msg += ` Thêm ${res.new_terms.length} thuật ngữ: ${res.new_terms.map((t) => `${t.source} → ${t.target}`).join("; ")}.`;
    notice(msg, false, 9000);
    if (state.page === page) {
      state.selected.clear();
      await loadPage(page);
    }
  } catch (err) {
    notice(err.message, true, 12000);
  } finally {
    btn.disabled = false;
    label.textContent = "Dịch tự động";
  }
});

// Chữ gốc của mọi đoạn trên trang, bỏ ảnh, biểu đồ và chữ trong bảng; không kèm lời nhắn dịch
$("#copy-page").addEventListener("click", async () => {
  const texts = state.data.paragraphs.filter((p) => p.kind !== "img" && !p.tbl).map((p) => p.text.trim()).filter(Boolean);
  if (!texts.length) { notice("Trang này không có đoạn chữ nào ngoài ảnh và bảng.", true); return; }
  const text = texts.join("\n\n");
  const btn = $("#copy-page");
  if (await copyText(text)) {
    btn.classList.add("done");
    setTimeout(() => btn.classList.remove("done"), 1600);
    notice(`Đã sao chép chữ của ${texts.length} đoạn trên trang ${state.page}.`);
  } else {
    await openDialog({
      title: `Chữ trên trang ${state.page}`,
      help: "Trình duyệt không cho sao chép tự động. Hãy chọn hết (Ctrl+A) rồi sao chép (Ctrl+C).",
      text, ok: "Xong", readonly: true,
    });
  }
});

$("#paste-reply").addEventListener("click", async () => {
  const last = state.lastPrompt && state.lastPrompt.page === state.page ? state.lastPrompt : null;
  const indices = last ? last.indices
    : (state.selected.size ? [...state.selected]
      : state.data.paragraphs.map((p, i) => (p.kind === "img" ? -1 : i)).filter((i) => i >= 0));
  let initial = "";
  try { initial = (await navigator.clipboard.readText()) || ""; } catch (_) {}
  await openDialog({
    title: "Dán câu trả lời từ Claude Duet",
    help: "Dán nguyên câu trả lời. MinBook tách theo số [n] ở đầu mỗi đoạn và tự thêm thuật ngữ mới vào bảng thuật ngữ.",
    text: initial, ok: "Lưu bản dịch",
    onOk: async (text) => {
      if (!text.trim()) throw new Error("Chưa có nội dung để lưu");
      const res = await api(`/api/books/${state.book.id}/paste`, jsonBody("POST", { page: state.page, indices, text }));
      let msg = `Đã lưu bản dịch ${res.saved.length} đoạn.`;
      if (res.missing.length) msg += ` Chưa có bản dịch cho đoạn ${res.missing.map((i) => `[${i}]`).join(", ")}.`;
      if (res.new_terms.length) msg += ` Thêm ${res.new_terms.length} thuật ngữ: ${res.new_terms.map((t) => `${t.source} → ${t.target}`).join("; ")}.`;
      notice(msg, false, 9000);
      state.selected.clear();
      state.lastPrompt = null;
      await loadPage(state.page);
      return true;
    },
  });
});

async function editTranslation(i) {
  const p = state.data.paragraphs[i];
  await openDialog({
    title: `Sửa bản dịch đoạn [${i}]`,
    help: "Để trống rồi lưu để xóa bản dịch của đoạn này.",
    text: p.translation || "", ok: "Lưu",
    onOk: async (text) => {
      await api(`/api/books/${state.book.id}/pages/${state.page}/translations/${i}`, jsonBody("PUT", { translation: text }));
      await loadPage(state.page);
      return true;
    },
  });
}

// ------------------------------------------------------------------ điều hướng, hiển thị

$("#prev").addEventListener("click", () => loadPage(state.page - 1));
$("#next").addEventListener("click", () => loadPage(state.page + 1));
$("#prev-bottom").addEventListener("click", () => loadPage(state.page - 1));
$("#next-bottom").addEventListener("click", () => loadPage(state.page + 1));
$("#page-input").addEventListener("change", (ev) => loadPage(Number(ev.target.value) || 1));
$("#show-image").addEventListener("change", (ev) => { localStorage.setItem("minbook.showImage", ev.target.checked ? "1" : "0"); renderPage(); });
$("#hide-original").addEventListener("change", renderPage);

// ------------------------------------------------------------------ tùy chỉnh trang đọc

// Lưu trong localStorage "minbook.reader": chủ đề, kiểu chữ, giãn dòng, khổ trang.
// Cỡ chữ vẫn ở "minbook.font" như bản cũ để không mất lựa chọn đã lưu.
const READER_DEFAULTS = { theme: "auto", font: "serif", leading: "normal", width: "medium" };
const READER_FONTS = { serif: "var(--serif)", sans: "var(--sans)" };
const READER_LEADING = { tight: "1.55", normal: "1.72", loose: "1.95" };
const READER_WIDTHS = {
  narrow: ["880px", "620px"],
  medium: ["1100px", "740px"],
  wide: ["none", "940px"],
};
const THEMES = ["light", "sepia", "dark"];
const darkQuery = window.matchMedia ? window.matchMedia("(prefers-color-scheme: dark)") : null;

function loadPrefs() {
  let saved = {};
  try { saved = JSON.parse(localStorage.getItem("minbook.reader") || "{}") || {}; } catch (_) {}
  const prefs = { ...READER_DEFAULTS };
  for (const key of Object.keys(READER_DEFAULTS)) if (typeof saved[key] === "string") prefs[key] = saved[key];
  return prefs;
}
const prefs = loadPrefs();

function resolvedTheme() {
  if (THEMES.includes(prefs.theme)) return prefs.theme;
  return darkQuery && darkQuery.matches ? "dark" : "light";
}

function applyPrefs() {
  const root = document.documentElement;
  root.dataset.theme = resolvedTheme();
  root.style.setProperty("--reader-font", READER_FONTS[prefs.font] || READER_FONTS.serif);
  root.style.setProperty("--reader-leading", READER_LEADING[prefs.leading] || READER_LEADING.normal);
  const [both, single] = READER_WIDTHS[prefs.width] || READER_WIDTHS.medium;
  root.style.setProperty("--reader-width", both);
  root.style.setProperty("--reader-width-single", single);
  document.querySelectorAll("[data-theme-pick]").forEach((b) => b.setAttribute("aria-checked", b.dataset.themePick === prefs.theme ? "true" : "false"));
  document.querySelectorAll(".segmented[data-pref]").forEach((group) => {
    group.querySelectorAll("button[data-value]").forEach((b) => b.setAttribute("aria-pressed", b.dataset.value === prefs[group.dataset.pref] ? "true" : "false"));
  });
  const meta = document.querySelector('meta[name="theme-color"]');
  if (meta) meta.content = getComputedStyle(root).getPropertyValue("--canvas").trim() || meta.content;
}

function setPref(key, value) {
  prefs[key] = value;
  localStorage.setItem("minbook.reader", JSON.stringify(prefs));
  applyPrefs();
}

if (darkQuery) {
  const follow = () => { if (prefs.theme === "auto") applyPrefs(); };
  if (darkQuery.addEventListener) darkQuery.addEventListener("change", follow);
  else if (darkQuery.addListener) darkQuery.addListener(follow);
}

document.querySelectorAll("[data-theme-pick]").forEach((b) => b.addEventListener("click", () => setPref("theme", b.dataset.themePick)));
document.querySelectorAll(".segmented[data-pref]").forEach((group) => {
  group.addEventListener("click", (ev) => {
    const b = ev.target.closest("button[data-value]");
    if (b) setPref(group.dataset.pref, b.dataset.value);
  });
});

// Phím T: đổi vòng sáng → giấy → tối (bỏ qua "tự động" cho nhanh)
function cycleTheme() {
  const current = resolvedTheme();
  setPref("theme", THEMES[(THEMES.indexOf(current) + 1) % THEMES.length]);
  toast(`Chủ đề: ${{ light: "Sáng", sepia: "Giấy", dark: "Tối" }[prefs.theme]}`);
}

const BASE_FONT = 1.02;
function setFont(delta) {
  const size = Math.max(0.8, Math.min(1.8, (Number(localStorage.getItem("minbook.font")) || BASE_FONT) + delta));
  localStorage.setItem("minbook.font", size.toFixed(2));
  document.documentElement.style.setProperty("--reader-size", `${size}rem`);
  const label = $("#font-size-label");
  if (label) label.textContent = `${Math.round((size / BASE_FONT) * 100)}%`;
  $("#font-down").disabled = size <= 0.8;
  $("#font-up").disabled = size >= 1.8;
}
$("#font-up").addEventListener("click", () => setFont(0.08));
$("#font-down").addEventListener("click", () => setFont(-0.08));
setFont(0);
applyPrefs();

// Mở, đóng bảng tùy chỉnh
const panel = $("#reader-panel");
const panelBtn = $("#reader-settings-btn");
function setPanel(open) {
  panel.hidden = !open;
  panelBtn.setAttribute("aria-expanded", open ? "true" : "false");
}
panelBtn.addEventListener("click", (ev) => { ev.stopPropagation(); setPanel(panel.hidden); });
document.addEventListener("click", (ev) => {
  if (!panel.hidden && !panel.contains(ev.target) && ev.target !== panelBtn) setPanel(false);
});

// Thông báo ngắn ở cuối màn hình (vd. khi đổi chủ đề bằng phím)
let toastTimer = null;
function toast(text) {
  let el = $("#toast");
  if (!el) {
    el = document.createElement("div");
    el.id = "toast";
    el.className = "toast";
    el.setAttribute("role", "status");
    document.body.appendChild(el);
  }
  el.textContent = text;
  el.classList.add("show");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove("show"), 1400);
}

// ------------------------------------------------------------------ toàn màn hình

// Dùng Fullscreen API khi trình duyệt cho phép; nếu không (vd. Safari trên iPhone) vẫn bật bố cục
// toàn màn hình: ẩn thanh trên cùng, trang đọc chiếm hết bề ngang.
function setFullscreenLayout(on) {
  document.body.classList.toggle("fullscreen", on);
  const btn = $("#fullscreen");
  btn.setAttribute("aria-pressed", on ? "true" : "false");
  btn.title = on ? "Thoát toàn màn hình (F hoặc Esc)" : "Toàn màn hình (F)";
}

async function toggleFullscreen() {
  const on = !document.body.classList.contains("fullscreen");
  const root = document.documentElement;
  if (on) {
    setFullscreenLayout(true);
    if (root.requestFullscreen && !document.fullscreenElement) {
      try { await root.requestFullscreen({ navigationUI: "hide" }); } catch (_) {}
    }
  } else {
    setFullscreenLayout(false);
    if (document.fullscreenElement && document.exitFullscreen) {
      try { await document.exitFullscreen(); } catch (_) {}
    }
  }
}

$("#fullscreen").addEventListener("click", toggleFullscreen);
// Thoát bằng Esc hay nút của trình duyệt thì bỏ bố cục toàn màn hình theo
document.addEventListener("fullscreenchange", () => {
  if (!document.fullscreenElement) setFullscreenLayout(false);
});

// Thanh công cụ tự thu lên khi cuộn xuống đọc ở chế độ toàn màn hình, hiện lại khi cuộn lên
// hoặc khi đưa chuột lên sát mép trên.
let lastScroll = window.scrollY;
window.addEventListener("scroll", () => {
  const bar = $("#reader-view .toolbar");
  if (!bar) return;
  const y = window.scrollY;
  const fullscreen = document.body.classList.contains("fullscreen");
  if (!fullscreen || y < 80 || !panel.hidden) bar.classList.remove("tucked");
  else if (y > lastScroll + 6) bar.classList.add("tucked");
  else if (y < lastScroll - 6) bar.classList.remove("tucked");
  lastScroll = y;
}, { passive: true });
document.addEventListener("mousemove", (ev) => {
  if (ev.clientY < 70) { const bar = $("#reader-view .toolbar"); if (bar) bar.classList.remove("tucked"); }
}, { passive: true });

function openShortcuts() {
  const dlg = $("#shortcuts");
  if (!dlg.open) dlg.showModal();
}

document.addEventListener("keydown", (ev) => {
  if ($("#dialog").open || $("#shortcuts").open || $("#palette").open) return;
  if (["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement.tagName)) return;
  if (ev.ctrlKey || ev.metaKey || ev.altKey) return;
  if (ev.key === "Escape" && !panel.hidden) { setPanel(false); panelBtn.focus(); return; }
  if (ev.key === "Escape" && !$("#toc-drawer").hidden) { setDrawer(false); $("#toc-btn").focus(); return; }
  if (ev.key === "?") { ev.preventDefault(); openShortcuts(); return; }
  if (!state.book) return;
  if (ev.key === "ArrowLeft" && state.page > 1) loadPage(state.page - 1);
  if (ev.key === "ArrowRight" && state.page < state.book.page_count) loadPage(state.page + 1);
  if (ev.key === "Escape") { state.selected.clear(); renderPage(); }
  if (ev.key === "f" || ev.key === "F") { ev.preventDefault(); toggleFullscreen(); }
  if (ev.key === "t" || ev.key === "T") { ev.preventDefault(); cycleTheme(); }
  if (ev.key === "m" || ev.key === "M") { ev.preventDefault(); setDrawer($("#toc-drawer").hidden); }
  if (ev.key === "+" || ev.key === "=") { ev.preventDefault(); setFont(0.08); }
  if (ev.key === "-" || ev.key === "_") { ev.preventDefault(); setFont(-0.08); }
  if (ev.key === "Escape" && document.body.classList.contains("fullscreen") && !document.fullscreenElement) setFullscreenLayout(false);
});

// ------------------------------------------------------------------ mục lục

// Bỏ dấu tiếng Việt để lọc không phân biệt dấu ("chuong" khớp "Chương")
function plain(text) {
  return text.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/đ/g, "d").replace(/Đ/g, "D").toLowerCase();
}

async function loadToc() {
  const book = state.book;
  try {
    const toc = await api(`/api/books/${book.id}/toc`);
    if (state.book !== book) return;
    state.toc = toc;
  } catch (_) {
    state.toc = [];
  }
  renderToc();
  drawScrubMap();
}

// Trang cuối của một mục: trước mục kế tiếp cùng cấp hoặc cấp cao hơn
function tocEnd(i) {
  const toc = state.toc;
  for (let j = i + 1; j < toc.length; j++) {
    if (toc[j].level <= toc[i].level) return Math.max(toc[i].page, toc[j].page - 1);
  }
  return state.book.page_count;
}

function currentTocIndex(page = state.page) {
  let found = -1;
  (state.toc || []).forEach((e, i) => { if (e.page <= page) found = i; });
  return found;
}

function renderToc() {
  const list = $("#toc-list");
  if (!list || !state.book) return;
  list.textContent = "";
  const toc = state.toc || [];
  const q = plain($("#toc-filter").value.trim());
  const total = state.book.page_count;
  const done = state.translated ? state.translated.size : 0;
  $("#toc-meter").style.width = `${(done / Math.max(1, total)) * 100}%`;
  $("#toc-meter-label").textContent = `Đã dịch ${done}/${total} trang`;
  if (!toc.length) {
    list.append(el("li", { class: "toc-empty muted small" }, "Sách này chưa có mục lục. Dùng thanh kéo trang hoặc Ctrl K để tìm chương."));
    return;
  }
  let shown = 0;
  toc.forEach((entry, i) => {
    if (q && !plain(entry.title).includes(q)) return;
    const end = tocEnd(i);
    let count = 0;
    for (let n = entry.page; n <= end; n++) if (state.translated && state.translated.has(n)) count++;
    const span = end - entry.page + 1;
    const pct = Math.round((count / span) * 100);
    const badge = count === 0 ? null
      : el("span", { class: `toc-badge${count === span ? " full" : ""}`, title: `Đã dịch ${count}/${span} trang` }, count === span ? "✓" : `${pct}%`);
    const link = el("button", { type: "button", class: "toc-link", "data-index": String(i), onclick: () => { loadPage(entry.page); if (window.innerWidth < 1200) setDrawer(false); } },
      el("span", { class: "toc-title" }, entry.title),
      el("span", { class: "toc-page" }, String(entry.page)));
    if (badge) link.append(badge);
    list.append(el("li", { class: `toc-item lv${Math.min(entry.level, 3)}` }, link));
    shown++;
  });
  if (!shown) list.append(el("li", { class: "toc-empty muted small" }, "Không có mục nào khớp."));
  markTocCurrent();
}

function markTocCurrent() {
  const idx = currentTocIndex();
  document.querySelectorAll("#toc-list .toc-link").forEach((b) => {
    const on = Number(b.dataset.index) === idx;
    b.classList.toggle("current", on);
    if (on) b.setAttribute("aria-current", "true"); else b.removeAttribute("aria-current");
  });
  const entry = idx >= 0 ? state.toc[idx] : null;
  $("#book-title").title = entry ? entry.title : "";
}

function setDrawer(open) {
  const drawer = $("#toc-drawer");
  drawer.hidden = !open;
  $("#drawer-scrim").hidden = !open;
  document.body.classList.toggle("drawer-open", open);
  $("#toc-btn").setAttribute("aria-expanded", open ? "true" : "false");
  if (open) {
    renderToc();
    const cur = $("#toc-list .toc-link.current");
    if (cur) cur.scrollIntoView({ block: "center" });
  }
}
$("#toc-btn").addEventListener("click", () => setDrawer($("#toc-drawer").hidden));
$("#toc-close").addEventListener("click", () => setDrawer(false));
$("#drawer-scrim").addEventListener("click", () => setDrawer(false));
$("#toc-filter").addEventListener("input", renderToc);

// ------------------------------------------------------------------ thanh kéo trang

function setupScrubber() {
  const range = $("#scrub");
  range.max = String(state.book.page_count);
  $("#scrubber").classList.toggle("hidden", state.book.page_count < 2);
  drawScrubMap();
}

function updateScrubber() {
  const range = $("#scrub");
  range.value = String(state.page);
  const pct = state.book.page_count > 1 ? ((state.page - 1) / (state.book.page_count - 1)) * 100 : 0;
  $("#scrub-fill").style.width = `${pct}%`;
  const done = state.translated ? state.translated.size : 0;
  $("#scrub-stats").textContent = `Đã dịch ${done}/${state.book.page_count} trang`;
}

// Vẽ bản đồ cả cuốn: vạch chương, trang đã dịch, dấu trang
function drawScrubMap() {
  const canvas = $("#scrub-map");
  if (!canvas || !state.book) return;
  const rect = canvas.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const w = Math.max(1, Math.round(rect.width * dpr));
  const h = Math.max(1, Math.round(rect.height * dpr));
  canvas.width = w; canvas.height = h;
  const ctx = canvas.getContext("2d");
  if (!ctx) return;
  ctx.clearRect(0, 0, w, h);
  const css = getComputedStyle(document.documentElement);
  const total = state.book.page_count;
  const x = (n) => ((n - 1) / Math.max(1, total - 1)) * (w - 1);
  const cell = Math.max(dpr, w / total);
  ctx.fillStyle = css.getPropertyValue("--sage").trim() || "#7a9a7e";
  for (const n of state.translated || []) ctx.fillRect(x(n) - cell / 2, 0, cell, h);
  ctx.fillStyle = css.getPropertyValue("--muted-2").trim() || "#999";
  for (const e of state.toc || []) if (e.level === 0) ctx.fillRect(Math.round(x(e.page)), h * 0.15, dpr, h * 0.7);
  ctx.fillStyle = css.getPropertyValue("--accent").trim() || "#c96442";
  for (const b of state.book.bookmarks || []) {
    ctx.beginPath(); ctx.arc(x(b.page), h / 2, 2.4 * dpr, 0, Math.PI * 2); ctx.fill();
  }
}
window.addEventListener("resize", () => { if (state.book) drawScrubMap(); });

function showScrubTip(page, clientX) {
  const tip = $("#scrub-tip");
  const box = $("#scrubber").getBoundingClientRect();
  const idx = currentTocIndex(page);
  $("#scrub-tip-page").textContent = `Trang ${page}`;
  $("#scrub-tip-title").textContent = idx >= 0 ? state.toc[idx].title : "";
  tip.hidden = false;
  const left = Math.max(80, Math.min(box.width - 80, clientX - box.left));
  tip.style.left = `${left}px`;
}
function hideScrubTip() { $("#scrub-tip").hidden = true; }

function pageAt(clientX) {
  const r = $("#scrub").getBoundingClientRect();
  const t = Math.max(0, Math.min(1, (clientX - r.left) / Math.max(1, r.width)));
  return Math.round(1 + t * (state.book.page_count - 1));
}
$("#scrub").addEventListener("pointermove", (ev) => { if (state.book) showScrubTip(pageAt(ev.clientX), ev.clientX); });
$("#scrub").addEventListener("pointerleave", hideScrubTip);
$("#scrub").addEventListener("input", (ev) => {
  const n = Number(ev.target.value);
  const r = ev.target.getBoundingClientRect();
  showScrubTip(n, r.left + ((n - 1) / Math.max(1, state.book.page_count - 1)) * r.width);
});
$("#scrub").addEventListener("change", (ev) => { hideScrubTip(); loadPage(Number(ev.target.value)); });

// ------------------------------------------------------------------ bảng lệnh nhanh (Ctrl K)

const palette = { items: [], active: 0 };

function paletteActions() {
  const acts = [
    { label: "Chủ đề sáng", hint: "Giao diện", icon: "sun", run: () => setPref("theme", "light") },
    { label: "Chủ đề giấy ngà", hint: "Giao diện", icon: "book-open", run: () => setPref("theme", "sepia") },
    { label: "Chủ đề tối", hint: "Giao diện", icon: "moon", run: () => setPref("theme", "dark") },
    { label: "Theo chủ đề của máy", hint: "Giao diện", icon: "sun", run: () => setPref("theme", "auto") },
    { label: "Phím tắt", hint: "Trợ giúp", icon: "keyboard", run: () => openShortcuts() },
  ];
  if (state.book && !$("#reader-view").classList.contains("hidden")) {
    acts.unshift(
      { label: "Mở mục lục", hint: "Sách", icon: "table-of-contents", run: () => setDrawer(true) },
      { label: "Đọc toàn màn hình", hint: "Sách", icon: "maximize", run: () => toggleFullscreen() },
      { label: "Bật, tắt chỉ bản dịch", hint: "Sách", icon: "languages", run: () => { const c = $("#hide-original"); c.checked = !c.checked; renderPage(); } },
      { label: "Dấu trang này", hint: "Sách", icon: "bookmark", run: () => $("#bookmark").click() },
      { label: "Sao chép để dịch", hint: "Dịch", icon: "copy", run: () => $("#copy-prompt").click() },
      { label: "Dán bản dịch", hint: "Dịch", icon: "clipboard-paste", run: () => $("#paste-reply").click() },
      { label: "Về thư viện", hint: "Sách", icon: "arrow-left", run: () => { location.hash = "#/"; } },
    );
  }
  return acts;
}

function paletteItems(query) {
  const q = plain(query.trim());
  const items = [];
  const inReader = state.book && !$("#reader-view").classList.contains("hidden");
  if (inReader) {
    const num = Number(query.trim().replace(/^(trang|p\.?)\s*/i, ""));
    if (query.trim() && Number.isInteger(num) && num >= 1 && num <= state.book.page_count) {
      const idx = currentTocIndex(num);
      items.push({ label: `Tới trang ${num}`, hint: idx >= 0 ? state.toc[idx].title : "", icon: "corner-down-left", run: () => loadPage(num) });
    }
    const chapters = (state.toc || []).filter((e) => !q || plain(e.title).includes(q));
    for (const e of chapters.slice(0, q ? 40 : 12)) {
      items.push({ label: e.title, hint: `Trang ${e.page}`, icon: "book-open", level: e.level, run: () => loadPage(e.page) });
    }
  }
  for (const a of paletteActions()) if (!q || plain(a.label).includes(q) || plain(a.hint).includes(q)) items.push(a);
  return items;
}

function iconNode(name) {
  const ns = "http://www.w3.org/2000/svg";
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("class", "ic");
  svg.setAttribute("aria-hidden", "true");
  const use = document.createElementNS(ns, "use");
  use.setAttribute("href", `#i-${name}`);
  svg.append(use);
  return svg;
}

function renderPalette() {
  const list = $("#palette-list");
  list.textContent = "";
  palette.items = paletteItems($("#palette-input").value);
  palette.active = Math.min(palette.active, Math.max(0, palette.items.length - 1));
  if (!palette.items.length) {
    list.append(el("li", { class: "palette-empty muted small" }, "Không tìm thấy. Thử gõ số trang hoặc một từ trong tên chương."));
    return;
  }
  palette.items.forEach((item, i) => {
    const li = el("li", { role: "option", class: `palette-item${i === palette.active ? " active" : ""}${item.level ? " sub" : ""}`,
      "aria-selected": i === palette.active ? "true" : "false",
      onclick: () => runPalette(i), onmousemove: () => { if (palette.active !== i) { palette.active = i; highlightPalette(); } } },
      iconNode(item.icon || "command"),
      el("span", { class: "pi-label" }, item.label),
      el("span", { class: "pi-hint" }, item.hint || ""));
    list.append(li);
  });
}

function highlightPalette() {
  document.querySelectorAll("#palette-list .palette-item").forEach((li, i) => {
    li.classList.toggle("active", i === palette.active);
    li.setAttribute("aria-selected", i === palette.active ? "true" : "false");
    if (i === palette.active) li.scrollIntoView({ block: "nearest" });
  });
}

function runPalette(i) {
  const item = palette.items[i];
  $("#palette").close();
  if (item) item.run();
}

function openPalette() {
  const dlg = $("#palette");
  if (dlg.open) return;
  $("#palette-input").value = "";
  palette.active = 0;
  renderPalette();
  dlg.showModal();
  $("#palette-input").focus();
}
$("#palette-input").addEventListener("input", () => { palette.active = 0; renderPalette(); });
$("#palette-input").addEventListener("keydown", (ev) => {
  if (ev.key === "ArrowDown") { ev.preventDefault(); palette.active = Math.min(palette.items.length - 1, palette.active + 1); highlightPalette(); }
  else if (ev.key === "ArrowUp") { ev.preventDefault(); palette.active = Math.max(0, palette.active - 1); highlightPalette(); }
  else if (ev.key === "Enter") { ev.preventDefault(); runPalette(palette.active); }
});
$("#palette").addEventListener("click", (ev) => { if (ev.target === $("#palette")) $("#palette").close(); });
$(".search-kbd").addEventListener("click", (ev) => { ev.preventDefault(); openPalette(); });
document.addEventListener("keydown", (ev) => {
  if ((ev.ctrlKey || ev.metaKey) && (ev.key === "k" || ev.key === "K")) { ev.preventDefault(); openPalette(); }
});

// ------------------------------------------------------------------ tìm kiếm

let searchTimer = null;
$("#search-input").addEventListener("input", (ev) => {
  clearTimeout(searchTimer);
  searchTimer = setTimeout(() => runSearch(ev.target.value), 300);
});

async function runSearch(q) {
  const box = $("#search-results");
  if (q.trim().length < 2) { box.classList.add("hidden"); return; }
  try {
    const hits = await api(`/api/books/${state.book.id}/search?q=${encodeURIComponent(q)}`);
    box.replaceChildren(el("div", { class: "muted small" }, hits.length ? `${hits.length} kết quả${hits.length >= 50 ? " (hiện 50 kết quả đầu)" : ""}` : "Không tìm thấy"));
    for (const h of hits) {
      box.append(el("a", { href: "#", onclick: (ev) => { ev.preventDefault(); loadPage(h.page, h.index); } },
        el("b", {}, `Trang ${h.page}: `), h.snippet));
    }
    box.classList.remove("hidden");
  } catch (err) {
    notice(err.message, true);
  }
}

// ------------------------------------------------------------------ dấu trang

function updateBookmarkButton() {
  const marked = (state.book.bookmarks || []).some((b) => b.page === state.page);
  $("#bookmark").classList.toggle("on", marked);
  $("#bookmark").title = marked ? "Bỏ dấu trang này" : "Đánh dấu trang này";
}

$("#bookmark").addEventListener("click", async () => {
  const marked = (state.book.bookmarks || []).some((b) => b.page === state.page);
  const url = `/api/books/${state.book.id}/bookmarks/${state.page}`;
  state.book.bookmarks = marked ? await api(url, { method: "DELETE" }) : await api(url, jsonBody("PUT", { note: "" }));
  updateBookmarkButton();
  drawScrubMap();
  if (!marked) { const b = $("#bookmark"); b.classList.remove("pop"); void b.offsetWidth; b.classList.add("pop"); }
});

// ------------------------------------------------------------------ cài đặt & thuật ngữ

$("#open-settings").addEventListener("click", async () => {
  const book = state.book;
  const form = $("#settings-form");
  form.title.value = book.title;
  for (const k of ["domain", "source_lang", "target_lang", "style"]) form[k].value = book.settings[k] || "";
  const list = $("#bookmark-list");
  list.replaceChildren();
  if (!book.bookmarks.length) list.append(el("li", { class: "muted small" }, "Chưa có dấu trang. Bấm biểu tượng dấu trang trên thanh công cụ để thêm."));
  for (const b of book.bookmarks) {
    list.append(el("li", {}, el("a", { href: "#", onclick: (ev) => { ev.preventDefault(); $("#settings-panel").classList.add("hidden"); loadPage(b.page); } }, `Trang ${b.page}`)));
  }
  renderGlossary(await api(`/api/books/${book.id}/glossary`));
  $("#settings-panel").classList.remove("hidden");
});
$("#close-settings").addEventListener("click", () => $("#settings-panel").classList.add("hidden"));

$("#settings-form").addEventListener("submit", async (ev) => {
  ev.preventDefault();
  const form = ev.target;
  const settings = {};
  for (const k of ["domain", "source_lang", "target_lang", "style"]) settings[k] = form[k].value;
  const updated = await api(`/api/books/${state.book.id}`, jsonBody("PATCH", { title: form.title.value, settings }));
  Object.assign(state.book, { title: updated.title, settings: updated.settings });
  $("#book-title").textContent = updated.title;
  notice("Đã lưu cài đặt sách.");
  await loadPage(state.page);
});

function glossaryRow(entry = { source: "", target: "", note: "", auto: false }) {
  const tr = el("tr", { "data-auto": entry.auto ? "1" : "0" },
    el("td", {}, el("input", { value: entry.source, placeholder: "thuật ngữ gốc" })),
    el("td", {}, el("input", { value: entry.target, placeholder: "cách dịch" })),
    el("td", {}, el("input", { value: entry.note || "", placeholder: "" })),
    el("td", {}, entry.auto ? el("span", { class: "auto-mark", title: "Lấy từ câu trả lời đã dán" }, "✦ ") : "",
      el("button", { type: "button", title: "Xóa dòng", onclick: () => tr.remove() }, "×")),
  );
  return tr;
}

function renderGlossary(entries) {
  const body = $("#glossary-body");
  body.replaceChildren(...entries.map(glossaryRow));
  if (!entries.length) body.append(glossaryRow());
}

$("#add-term").addEventListener("click", () => {
  const row = glossaryRow();
  $("#glossary-body").append(row);
  row.querySelector("input").focus();
});

$("#save-glossary").addEventListener("click", async () => {
  const entries = [...$("#glossary-body").querySelectorAll("tr")].map((tr) => {
    const [s, t, n] = tr.querySelectorAll("input");
    return { source: s.value, target: t.value, note: n.value, auto: tr.dataset.auto === "1" && !n.value };
  }).filter((e) => e.source.trim() && e.target.trim());
  const saved = await api(`/api/books/${state.book.id}/glossary`, jsonBody("PUT", entries));
  renderGlossary(saved);
  notice(`Đã lưu ${saved.length} thuật ngữ.`);
});

$("#delete-book").addEventListener("click", async () => {
  if (!confirm(`Xóa "${state.book.title}" cùng bản dịch và thuật ngữ của sách này?`)) return;
  await api(`/api/books/${state.book.id}`, { method: "DELETE" });
  $("#settings-panel").classList.add("hidden");
  location.hash = "#/";
});

route();
