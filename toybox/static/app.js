"use strict";

const $ = (s, el = document) => el.querySelector(s);
const KIND_LABEL = { image: "صورة", video: "فيديو", audio: "صوت" };
const KIND_ICON = { image: "🖼", video: "🎬", audio: "🎵" };
const MENTION_RE = /@(صورة|صور|فيديو|مقطع|صوت|圖片|图片|Image|影片|视频|Video|音訊|音频|Audio)\s?(\d+)/gi;
const MENTION_KIND = {
  "صورة": "image", "صور": "image", image: "image",
  "فيديو": "video", "مقطع": "video", video: "video",
  "صوت": "audio", audio: "audio",
  "\u5716\u7247": "image", "\u56fe\u7247": "image",
  "\u5f71\u7247": "video", "\u89c6\u9891": "video",
  "\u97f3\u8a0a": "audio", "\u97f3\u9891": "audio",
};

const PLACEHOLDER = {
  ref: "صف الفيديو المطلوب واكتب @ لاختيار العناصر المرجعية.\nمثال: الفتاة في @صورة1 تقف عند النافذة وتتحدث بهدوء.\nلتمديد فيديو: أضفه إلى المراجع وفعّل «تمديد هذا الفيديو».",
  frames: "صف الحركة والأحداث بين إطار البداية وإطار النهاية.\nمثال: تضع الكتاب جانبًا وتنهض نحو النافذة وتفتح الستائر.",
  text: "صف المشهد بالكامل: الصورة والحركة والحوار والأصوات المحيطة.",
  agent: "اكتب فكرة الفيلم القصير في جملة أو جملتين، وستُوزَّع الصور المرجعية على المقاطع تلقائيًا.\nيمكنك تعديل أي مقطع بعد التوليد بطلب قصير.",
  ph3: "صف الصورة المطلوبة؛ وعند استخدام مراجع أشِر إليها بـ @صورة1 و@صورة2.\nمثال: ترتدي الفتاة في @صورة1 المعطف من @صورة2 ليلًا في شارع مضاء.",
};

const TASK_NAME = {
  Ref2VA: "مرجع", T2VA: "نص فقط", I2VA: "إطار بداية", FL2VA: "إطاران", L2VA: "إطار نهاية",
  T2I: "توليد صورة", Edit: "تعديل صورة",
  "FLUX-New": "صورة جديدة", "FLUX-Edit": "تغيير الملابس", "FLUX-Nude": "بدون ملابس", "FLUX-Free": "وصف حر",
  Enhance: "تحسين صورة", Upscale: "رفع دقة",
};

const REF_HINT = {
  ref: "أضف العناصر من المكتبة واستخدم <b>@</b> للإشارة إليها؛ ويمكنك تفعيل «تمديد» لأحد مقاطع الفيديو",
  flux: "يُستخدم أول عنصر صورة مرجعية من القائمة (اختياري في «صورة جديدة» و«وصف حر»)",
  ph3: "حتى 8 صور مرجعية؛ استخدم <b>@</b> للإشارة إليها أو اتركها تُرتَّب تلقائيًا",
  enhance: "اختر صورة واحدة من المكتبة لتحسينها ورفع دقتها",
  agent: "أضف صور الشخصيات والمشاهد بالترتيب ليوزّعها المخطط تلقائيًا",
};

const PICTURE_TRAY = new Set(["image", "enhance", "agent"]);

const state = {
  library: [], folders: [], folder: null, tray: [], libKind: "all",
  top: "image", videoMode: "ref", mode: "image",
  imgEngine: "flux", fluxSub: "new", fluxSize: "نفس أبعاد الصورة", fluxQuality: "سريع",
  fluxSubSettings: {},
  enhanceMode: "2× (تحسين ذكي)",
  first: null, last: null,
  aspect: "auto", resolution: "720P", intensity: "off", imageSize: "1.3K",
  config: null, rewriteSig: null, busy: false, jobs: [], seenStatus: {},
  videoTab: {}, batchSel: {}, lastSeed: -1,
};

// ------------------------------------------------------------ Arabic plural helper (CLDR 6 categories)
function fmtArabicPlural(n, { zero, one, two, few, many, other, oblique = false }) {
  const num = Number(n);
  if (num === 0) return zero;
  if (num === 1) return one;
  if (num === 2) return oblique ? (two.oblique || two) : (two.nominative || two);
  const mod100 = num % 100;
  if (mod100 >= 3 && mod100 <= 10) return `${num} ${few}`;
  if (mod100 >= 11 && mod100 <= 99) return `${num} ${many}`;
  return `${num} ${other}`;
}

const fmtSeconds = (s) => fmtArabicPlural(s, {
  zero: "0 ثانية", one: "ثانية واحدة",
  two: { nominative: "ثانيتان", oblique: "ثانيتين" },
  few: "ثوانٍ", many: "ثانيةً", other: "ثانية", oblique: true,
});

const fmtMinutes = (m) => fmtArabicPlural(m, {
  zero: "0 دقيقة", one: "دقيقة واحدة",
  two: { nominative: "دقيقتان", oblique: "دقيقتين" },
  few: "دقائق", many: "دقيقةً", other: "دقيقة", oblique: true,
});

const fmtSteps = (n) => fmtArabicPlural(n, {
  zero: "دون خطوات", one: "خطوة واحدة",
  two: { nominative: "خطوتان", oblique: "خطوتين" },
  few: "خطوات", many: "خطوةً", other: "خطوة",
});

const fmtImages = (n) => fmtArabicPlural(n, {
  zero: "لا توجد صور", one: "صورة واحدة",
  two: { nominative: "صورتان", oblique: "صورتين" },
  few: "صور", many: "صورةً", other: "صورة",
});

const fmtModels = (n) => fmtArabicPlural(n, {
  zero: "لا توجد نماذج", one: "نموذج واحد",
  two: { nominative: "نموذجان", oblique: "نموذجين" },
  few: "نماذج", many: "نموذجًا", other: "نموذج",
});

function fmtEta(sec) {
  if (sec == null) return "";
  if (sec < 6) return "يوشك أن يكتمل";
  const m = Math.floor(sec / 60);
  const s = Math.round(sec % 60);
  if (m && s) return `المتبقي نحو ${fmtMinutes(m)} و${fmtSeconds(s)}`;
  return `المتبقي نحو ${m ? fmtMinutes(m) : fmtSeconds(s)}`;
}

// ------------------------------------------------------------ api & helpers
async function api(path, body, raw) {
  const opt = body === undefined ? {} : raw
    ? { method: "POST", body, headers: raw }
    : { method: "POST", body: JSON.stringify(body), headers: { "Content-Type": "application/json" } };
  const r = await fetch(path, opt);
  const data = await r.json().catch(() => ({}));
  if (r.status === 401) {
    location.reload();
    throw new Error(data.error || "يلزم تسجيل الدخول مجددًا");
  }
  if (!r.ok || data.error) throw new Error(data.error || r.statusText);
  return data;
}

function toast(msg, isError) {
  const t = $("#toast");
  t.textContent = msg;
  t.className = "toast" + (isError ? " error" : "");
  t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { t.hidden = true; }, isError ? 7000 : 3000);
}

const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const assetById = id => state.library.find(a => a.id === id);
const safeLibUrl = name => `library/${encodeURIComponent(name)}`;
const safeOutUrl = name => `outputs/${encodeURIComponent(name)}`;
const thumbHtml = a => a?.thumb
  ? `<img class="thumb-img" src="${safeLibUrl(a.thumb)}" alt="" loading="lazy">`
  : (KIND_ICON[a?.kind] || "📄");

function viewUrl(v) {
  return `api/view?filename=${encodeURIComponent(v.filename)}&subfolder=${encodeURIComponent(v.subfolder || "")}&type=${encodeURIComponent(v.type || "output")}`;
}

function jobOutputUrls(j) {
  if (j.local_images && j.local_images.length) return j.local_images.map(safeOutUrl);
  if (j.local_image) return [safeOutUrl(j.local_image)];
  if (j.images && j.images.length) return j.images.map(viewUrl);
  if (j.image) return [viewUrl(j.image)];
  return [];
}

// ------------------------------------------------------------ library
async function loadLibrary() {
  [state.library, state.folders] = await Promise.all([api("api/library"), api("api/folders")]);
  if (state.folder && !state.folders.some(f => f.id === state.folder)) state.folder = null;
  state.tray = state.tray.filter(t => assetById(t.id));
  if (state.first && !assetById(state.first)) state.first = null;
  if (state.last && !assetById(state.last)) state.last = null;
  renderLibrary();
  renderTray();
  renderSlots();
}

function cardActions(a) {
  const inTray = state.tray.some(t => t.id === a.id);
  const btns = [];
  const wantsTray = state.top === "video" ? state.mode === "ref" : PICTURE_TRAY.has(state.top);
  if (wantsTray && (state.top === "video" || a.kind === "image")) {
    btns.push(`<button type="button" class="pill small yellow" data-act="add">${inTray ? "مُضاف ✓" : "إضافة مرجعًا"}</button>`);
  }
  if (state.top === "video" && state.mode === "frames" && a.kind === "image") {
    btns.push(`<button type="button" class="pill small mint" data-act="first">إطار بداية</button>`);
    btns.push(`<button type="button" class="pill small mint" data-act="last">إطار نهاية</button>`);
  }
  btns.push(`<button type="button" class="pill small" data-act="del">حذف</button>`);
  return btns.join("");
}

const folderOf = a => (a.folder && state.folders.some(f => f.id === a.folder) ? a.folder : null);

function renderCrumbs() {
  const cur = state.folders.find(f => f.id === state.folder);
  $("#crumbs").innerHTML = `<span class="crumb ${cur ? "" : "cur"}" data-crumb="root" title="اسحب العناصر إلى هنا لإخراجها من المجلد">كل الوسائط</span>` +
    (cur ? ` <span>‹</span> <span class="crumb cur">${esc(cur.name)}</span>` : "");
}

function renderLibrary() {
  renderCrumbs();
  const items = state.library.filter(a => folderOf(a) === state.folder && (state.libKind === "all" || a.kind === state.libKind));
  const folders = state.folder ? [] : state.folders.map(f => {
    const inside = state.library.filter(a => folderOf(a) === f.id);
    const thumbs = inside.filter(a => a.thumb).slice(0, 4);
    return `<div class="folder" data-folder="${esc(f.id)}" title="افتح المجلد أو اسحب عناصر إليه">
      <span class="fcount">${inside.length}</span>
      <div class="ficon ${thumbs.length ? "" : "empty"}">${thumbs.length ? thumbs.map(a => `<img src="${safeLibUrl(a.thumb)}" alt="" loading="lazy">`).join("") : "📁"}</div>
      <div class="fname">${esc(f.name)}</div>
      <div class="card-actions">
        <button type="button" class="pill small yellow" data-fact="open">فتح</button>
        <button type="button" class="pill small" data-fact="rename">إعادة تسمية</button>
        <button type="button" class="pill small" data-fact="delete">حذف</button>
      </div></div>`;
  });
  const cards = items.map(a => {
    const wantsTray = state.top === "video" ? state.mode === "ref" : PICTURE_TRAY.has(state.top);
    const inTray = wantsTray && state.tray.some(t => t.id === a.id);
    const slot = (state.top === "video" && state.mode === "frames")
      ? (a.id === state.first ? "بداية" : a.id === state.last ? "نهاية" : "")
      : "";
    const extra = a.kind === "video" ? ` · ${fmtSeconds(a.duration)}${a.has_audio ? " · بصوت" : ""}` : "";
    return `<div class="card ${inTray || slot ? "in-tray" : ""}" data-id="${esc(a.id)}" draggable="true">
      <span class="kind ${a.kind}">${KIND_LABEL[a.kind]}</span>${slot ? `<span class="badge-on">${slot}</span>` : ""}
      <div class="thumb">${thumbHtml(a)}</div>
      <div class="meta" title="${esc(a.name)}">${esc(a.name)}${extra}</div>
      <div class="card-actions">${cardActions(a)}</div></div>`;
  });
  $("#libGrid").innerHTML = folders.concat(cards).join("") ||
    `<div class="hint">${state.folder ? "المجلد فارغ؛ اسحب إليه عناصر أو ارفعها هنا." : "المكتبة فارغة؛ ارفع صورك أو مقاطعك أولًا."}</div>`;
}

async function moveAssets(ids, folder) {
  state.library = await api("api/library/move", { ids, folder });
  renderLibrary();
  const f = state.folders.find(x => x.id === folder);
  toast(f ? `نُقل العنصر إلى «${f.name}»` : "أُعيد العنصر إلى كل الوسائط");
}

async function folderAction(body) {
  state.folders = await api("api/folders", body);
  if (body.action === "delete") state.library = await api("api/library");
  renderLibrary();
}

async function uploadFiles(files) {
  for (const f of files) {
    try {
      toast(`جارٍ رفع ${f.name}`);
      const item = await api("api/upload", f, {
        "X-Filename": encodeURIComponent(f.name),
        "X-Folder": encodeURIComponent(state.folder || ""),
        "Content-Type": "application/octet-stream",
      });
      state.library.unshift(item);
    } catch (e) {
      toast(`تعذّر رفع ${f.name}: ${e.message}`, true);
    }
  }
  renderLibrary();
  toast("اكتمل الرفع");
}

// ------------------------------------------------------------ tray + mentions
function trayLabels() {
  const counters = { image: 0, video: 0, audio: 0 };
  return state.tray.map(t => {
    const a = assetById(t.id);
    if (!a) return null;
    if (t.extend) return { ...t, asset: a, label: null };
    counters[a.kind] += 1;
    return { ...t, asset: a, label: KIND_LABEL[a.kind] + counters[a.kind] };
  }).filter(Boolean);
}

function renderTray() {
  const items = trayLabels();
  const showMentionBtn = state.top === "video" || (state.top === "image" && state.imgEngine === "ph3") || state.top === "agent";
  $("#tray").innerHTML = items.length ? items.map((t, i) => {
    const a = t.asset;
    const opts = [];
    if (state.top === "video" && a.kind === "video") {
      if (!t.extend && a.has_audio) {
        opts.push(`<label><input type="checkbox" data-act="vaudio" ${t.use_audio !== false ? "checked" : ""}> استخدام صوت الفيديو</label>`);
      }
      opts.push(`<label><input type="checkbox" data-act="extend" ${t.extend ? "checked" : ""}> تمديد هذا الفيديو</label>`);
    }
    return `<div class="chip ${a.kind} ${t.extend ? "extend" : ""}" data-i="${i}">
      <div class="cthumb">${thumbHtml(a)}</div>
      <div>
        <div class="clabel">${t.extend ? "فيديو التمديد" : "@" + esc(t.label)}</div>
        <div class="cname" title="${esc(a.name)}">${esc(a.name)}</div>
        ${opts.length ? `<div class="opts">${opts.join("")}</div>` : ""}
      </div>
      ${(!t.extend && showMentionBtn) ? `<button type="button" class="x" data-act="insert" title="إدراج الإشارة">@</button>` : ""}
      <button type="button" class="x" data-act="remove" title="إزالة">✕</button>
    </div>`;
  }).join("") : `<div class="tray-empty">لا توجد مراجع بعد؛ أضفها من المكتبة.</div>`;
  $("#extendNote").hidden = !state.tray.some(t => t.extend);
  renderHighlight();
  markStale();
}

function addToTray(id) {
  if (state.tray.some(t => t.id === id)) return;
  const item = assetById(id);
  if (!item) return;
  if (PICTURE_TRAY.has(state.top) && item.kind !== "image") {
    return toast("يقبل هذا القسم الصور فقط", true);
  }
  const limits = { image: 9, video: 3, audio: 3 };
  const limitLabels = { image: "9 صور", video: "3 مقاطع فيديو", audio: "3 ملفات صوتية" };
  if (state.tray.filter(t => assetById(t.id)?.kind === item.kind && !t.extend).length >= limits[item.kind]) {
    return toast(`الحد الأقصى لهذا النوع ${limitLabels[item.kind]}`, true);
  }
  state.tray.push({ id, use_audio: true, extend: false });
  renderTray();
  renderLibrary();
}

function relabel(mutate, removedName) {
  const before = trayLabels();
  mutate();
  const after = Object.fromEntries(trayLabels().filter(t => t.label).map(t => [t.id, t.label]));
  const map = Object.fromEntries(before.filter(t => t.label).map(t => [t.label, after[t.id] || null]));
  const ta = $("#prompt");
  ta.value = ta.value.replace(MENTION_RE, (m, k, n) => {
    const kind = MENTION_KIND[k.toLowerCase()] || MENTION_KIND[k];
    const key = KIND_LABEL[kind] + n;
    if (!(key in map)) return m;
    return map[key] ? "@" + map[key] : `«${removedName(key)}»`;
  });
  renderTray();
  renderLibrary();
}

function removeFromTray(index) {
  const removed = trayLabels()[index];
  if (!removed) return;
  relabel(() => state.tray.splice(index, 1), () => removed.asset.name);
}

function setExtend(index, on) {
  const target = state.tray[index];
  const name = assetById(target.id)?.name || "";
  relabel(() => {
    for (const t of state.tray) t.extend = false;
    target.extend = on;
  }, () => `${name} (تمديد)`);
}

function renderSlots() {
  for (const slot of ["first", "last"]) {
    const el = $(`.slot[data-slot=${slot}]`);
    const a = state[slot] && assetById(state[slot]);
    el.classList.toggle("filled", !!a);
    $(".slot-body", el).innerHTML = a
      ? `<img src="${safeLibUrl(a.thumb || a.file)}" alt=""><button type="button" class="pill small x" data-clear="${slot}" aria-label="إزالة">✕</button>`
      : `اختر صورة من المكتبة ثم اضغط «${slot === "first" ? "إطار بداية" : "إطار نهاية"}»`;
  }
  renderLibrary();
  markStale();
}

// ------------------------------------------------------------ layout & mode switching
function syncFluxSubMode() {
  for (const b of $("#fluxSubModes").children) b.classList.toggle("active", b.dataset.flux === state.fluxSub);
  const s = state.fluxSub;
  $("#fluxNewBox").hidden = s !== "new";
  $("#fluxEditBox").hidden = s !== "edit";
  $("#fluxNudeBox").hidden = s !== "nude";
  $("#fluxPreserveWrap").hidden = false;
  $("#fluxFaceLockWrap").hidden = false;
  $("#fluxDescLabel").textContent = s === "custom" ? "الوصف الكامل" : "وصف إضافي";
  $("#fluxDesc").placeholder = s === "custom"
    ? "اكتب الوصف المطلوب بالتفصيل…"
    : "أضف تفاصيل الإضاءة أو التعبير أو القماش…";
  $("#fluxDesc").rows = s === "custom" ? 4 : 3;
}

function refreshWorkspace() {
  const top = state.top;
  const isImage = top === "image";
  const isFlux = isImage && state.imgEngine === "flux";
  const isPh3 = isImage && state.imgEngine === "ph3";
  const isVideo = top === "video";
  const isEnhance = top === "enhance";
  const isAgent = top === "agent";

  for (const b of $("#topTabs").children) b.classList.toggle("active", b.dataset.top === top);
  for (const b of $("#imgEngineSeg").children) b.classList.toggle("active", b.dataset.v === state.imgEngine);
  for (const b of $("#modeTabs").children) b.classList.toggle("active", b.dataset.mode === state.videoMode);

  $("#imgEngineRow").hidden = !isImage;
  $("#fluxSubModes").hidden = !isFlux;
  $("#fluxFields").hidden = !isFlux;
  $("#enhanceFields").hidden = !isEnhance;
  $("#modeTabs").hidden = !isVideo;
  $("#framesArea").hidden = !(isVideo && state.videoMode === "frames");
  $("#refArea").hidden = isVideo ? state.videoMode !== "ref" : false;
  $("#editorWrap").hidden = isFlux || isEnhance;
  $("#h3Options").hidden = isFlux || isEnhance;
  $("#agentRow").hidden = !isAgent;
  $("#agentPanel").hidden = !isAgent;
  $("#actionRow").hidden = isAgent;

  const group = isPh3 ? "ph3" : isAgent ? "agent" : isVideo ? "video" : "none";
  for (const el of document.querySelectorAll("#h3Options .opt[data-only]")) {
    el.hidden = !el.dataset.only.split(" ").includes(group);
  }

  const hintKey = isFlux ? "flux" : isPh3 ? "ph3" : isEnhance ? "enhance" : isAgent ? "agent" : "ref";
  $("#refHint").innerHTML = REF_HINT[hintKey];

  const showRewrite = isVideo || isPh3;
  $("#rewriteToggleWrap").hidden = !showRewrite;
  $("#btnRewrite").hidden = !showRewrite;
  $("#rewriteBox").hidden = !showRewrite || !$("#rewriteText").value;

  if (!state.busy) {
    $("#btnGenerate").textContent = isEnhance ? "تحسين الصورة" : isImage ? "توليد الصورة" : "توليد الفيديو";
  }

  const phKey = isPh3 ? "ph3" : isAgent ? "agent" : state.videoMode;
  $("#prompt").placeholder = PLACEHOLDER[phKey] || PLACEHOLDER.ref;

  syncFluxSubMode();
  updateEngineStatusHint();
  renderTray();
  renderLibrary();
  if (state.config && showRewrite) checkRewriter();
  if (isAgent) loadRuns();
}

function setTop(top) {
  state.top = top;
  state.mode = top === "video" ? state.videoMode : top;
  refreshWorkspace();
}

function setMode(videoMode) {
  state.videoMode = videoMode;
  if (state.top === "video") state.mode = videoMode;
  refreshWorkspace();
}

function updateEngineStatusHint() {
  const caps = state.config?.capabilities;
  const el = $("#engineStatusHint");
  if (!caps) { el.textContent = ""; return; }
  if (state.imgEngine === "flux") {
    el.textContent = caps.flux_klein ? "جاهز على البطاقة" : "النماذج غير مثبّتة بعد";
  } else {
    el.textContent = caps.ph3 ? "جاهز على البطاقة" : "اختر تثبيت P-H3 في الدفتر";
  }
}

// ------------------------------------------------------------ editor highlight & @ menu
function renderHighlight() {
  const ta = $("#prompt");
  const valid = new Set(trayLabels().filter(t => t.label).map(t => t.label));
  let html = "";
  let last = 0;
  const active = (state.top === "video" && state.videoMode === "ref") || (state.top === "image" && state.imgEngine === "ph3") || state.top === "agent";
  if (active) {
    for (const m of ta.value.matchAll(MENTION_RE)) {
      const kind = MENTION_KIND[m[1].toLowerCase()] || MENTION_KIND[m[1]];
      const ok = valid.has(KIND_LABEL[kind] + m[2]);
      html += esc(ta.value.slice(last, m.index)) + `<mark class="${ok ? "m-" + kind : "m-bad"}">${esc(m[0])}</mark>`;
      last = m.index + m[0].length;
    }
  }
  $("#editorBackdrop").innerHTML = html + esc(ta.value.slice(last)) + "\n";
  $("#editorBackdrop").scrollTop = ta.scrollTop;
}

const menu = { open: false, items: [], index: 0, start: 0 };

function updateMentionMenu() {
  const active = (state.top === "video" && state.videoMode === "ref") || (state.top === "image" && state.imgEngine === "ph3") || state.top === "agent";
  if (!active) return closeMenu();
  const ta = $("#prompt");
  const upto = ta.value.slice(0, ta.selectionStart);
  const m = upto.match(/@([^\s@]{0,12})$/);
  if (!m) return closeMenu();
  const q = m[1].toLowerCase();
  menu.items = trayLabels().filter(t => t.label && (!q || t.label.toLowerCase().includes(q) || t.asset.name.toLowerCase().includes(q)));
  menu.start = ta.selectionStart - m[0].length;
  menu.index = Math.min(menu.index, Math.max(0, menu.items.length - 1));
  const el = $("#mentionMenu");
  el.innerHTML = menu.items.length ? menu.items.map((t, i) => `
    <div class="mi ${i === menu.index ? "active" : ""}" data-i="${i}">
      <div class="cthumb">${thumbHtml(t.asset)}</div>
      <div><b>@${esc(t.label)}</b><div class="hint">${esc(t.asset.name)}</div></div>
    </div>`).join("")
    : `<div class="empty">${state.tray.length ? "لا توجد نتائج مطابقة" : "أضف عنصرًا مرجعيًا من المكتبة أولًا"}</div>`;
  el.style.top = "100%";
  el.style.insetInlineStart = "8px";
  el.hidden = false;
  menu.open = true;
}

function closeMenu() { $("#mentionMenu").hidden = true; menu.open = false; menu.index = 0; }

function insertMention(label, replaceFrom) {
  const ta = $("#prompt");
  const from = replaceFrom ?? ta.selectionStart;
  const text = `@${label} `;
  ta.value = ta.value.slice(0, from) + text + ta.value.slice(ta.selectionStart);
  ta.selectionStart = ta.selectionEnd = from + text.length;
  ta.focus();
  closeMenu();
  renderHighlight();
  markStale();
}

// ------------------------------------------------------------ requests & generation
function resolvePresetValue(list, inputVal) {
  const raw = String(inputVal || "").trim();
  const found = (list || []).find(item => item.label === raw || item.value === raw);
  return found ? found.value : raw;
}

function requestBody() {
  if (state.top === "enhance") {
    const imgItem = state.tray.map(t => assetById(t.id)).find(a => a?.kind === "image");
    return {
      mode: "enhance",
      ref_id: imgItem?.id || null,
      scale_mode: state.enhanceMode,
      refine: $("#enhanceRefine").checked,
      denoise: +$("#enhanceDenoise").value,
      face_lock: $("#enhanceFaceLock").checked,
    };
  }
  if (state.top === "image" && state.imgEngine === "flux") {
    const flux = state.config?.flux || {};
    const imgItem = state.tray.map(t => assetById(t.id)).find(a => a?.kind === "image");
    const sub = state.fluxSub;
    const rawSeed = $("#fluxSeed").value.trim();
    return {
      mode: "image",
      engine: "flux",
      submode: sub,
      ref_id: imgItem?.id || null,
      pose: resolvePresetValue(flux.poses, $("#fluxPose").value),
      outfit: sub === "edit" ? $("#fluxEditOutfit").value.trim() : sub === "nude" ? "بدون ملابس" : resolvePresetValue(flux.outfits, $("#fluxOutfitPreset").value),
      place: resolvePresetValue(flux.places, $("#fluxPlace").value),
      desc: sub === "custom" ? "" : $("#fluxDesc").value.trim(),
      prompt: sub === "custom" ? $("#fluxDesc").value.trim() : "",
      preserve_pose: $("#fluxPreservePose").checked,
      face_lock: $("#fluxFaceLock").checked,
      flux_size: state.fluxSize,
      quality: state.fluxQuality,
      upscale: $("#fluxUpscale").value,
      seed: rawSeed === "" ? -1 : +rawSeed,
      steps_ov: +$("#fluxSteps").value || 0,
      cfg_ov: +$("#fluxCfg").value || 0,
      guidance: +$("#fluxGuidance").value || 1.0,
      batch_size: +$("#fluxBatch").value || 1,
      sampler: $("#fluxSampler").value,
      scheduler: $("#fluxScheduler").value,
      realistic_lora: +$("#fluxRealLora").value,
      extra_lora: $("#fluxExtraLora").value,
      extra_lora_str: +$("#fluxExtraStr").value,
      nsfw_lora_str: 0.8,
      auto_enhance: $("#fluxAutoEnhance").checked,
      neg_prompt: $("#fluxNeg").value.trim(),
    };
  }
  const mode = state.top === "image" ? "image" : state.videoMode;
  return {
    mode,
    engine: state.top === "image" ? "ph3" : undefined,
    prompt: $("#prompt").value,
    tray: (mode === "ref" || mode === "image") ? state.tray : [],
    image_size: state.imageSize,
    first_id: mode === "frames" ? state.first : null,
    last_id: mode === "frames" ? state.last : null,
    seconds: +$("#seconds").value,
    aspect: state.aspect,
    resolution: state.resolution,
    intensity: state.intensity,
    skill: $("#skill").value,
    seed: $("#seed").value === "" ? null : +$("#seed").value,
    fast: $("#fastMode").checked,
  };
}

const signature = () => {
  const b = requestBody();
  return JSON.stringify([b.mode, b.engine, b.prompt, b.tray, b.first_id, b.last_id, b.mode === "image" ? 0 : b.seconds, b.skill]);
};

function markStale() {
  if ($("#rewriteBox").hidden) return;
  $("#rewriteStale").hidden = state.rewriteSig === signature();
}

function setBusy(busy, label) {
  state.busy = busy;
  $("#btnGenerate").disabled = busy;
  $("#btnRewrite").disabled = busy || $("#useRewrite").disabled;
  if (busy) {
    $("#btnGenerate").textContent = label;
  } else {
    $("#btnGenerate").textContent = state.top === "enhance" ? "تحسين الصورة" : state.top === "image" ? "توليد الصورة" : "توليد الفيديو";
  }
}

function validate() {
  const body = requestBody();
  if (body.mode === "enhance") {
    if (!body.ref_id) throw new Error("أضف صورة من المكتبة لتحسينها");
    return body;
  }
  if (body.mode === "image" && body.engine === "flux") {
    if (body.submode === "edit" && !body.ref_id) throw new Error("أضف صورة مرجعية لتغيير الملابس");
    if (body.submode === "nude" && !body.ref_id) throw new Error("أضف صورة مرجعية لقسم بدون ملابس");
    if (body.submode === "edit" && !body.outfit) throw new Error("أدخل وصف الملابس الجديدة");
    if (body.submode === "custom" && !body.prompt) throw new Error("اكتب الوصف المطلوب أولًا");
    return body;
  }
  if (!body.prompt.trim()) throw new Error("اكتب الوصف المطلوب أولًا");
  if (body.mode === "frames" && !body.first_id && !body.last_id) throw new Error("أضف إطار البداية أو النهاية على الأقل");
  if (body.mode === "ref" || body.mode === "image") {
    const valid = new Set(trayLabels().filter(t => t.label).map(t => t.label));
    for (const m of body.prompt.matchAll(MENTION_RE)) {
      const kind = MENTION_KIND[m[1].toLowerCase()] || MENTION_KIND[m[1]];
      if (!valid.has(KIND_LABEL[kind] + m[2])) throw new Error(`لا يوجد مرجع مطابق للإشارة ${m[0]}`);
    }
  }
  return body;
}

function rewriteTimer(on) {
  const box = $("#rewriteProgress");
  clearInterval(rewriteTimer.t);
  if (!on) { box.hidden = true; return; }
  const expect = Math.max(8, state.config?.rewrite_seconds || 25);
  const t0 = Date.now();
  box.hidden = false;
  const tick = () => {
    const el = (Date.now() - t0) / 1000;
    const pct = Math.min(95, 100 * (1 - Math.exp(-el / expect * 1.6)));
    $(".bar i", box).style.width = pct + "%";
    $("span", box).textContent = `جارٍ تحسين الوصف… ${fmtEta(Math.max(0, expect - el))}`;
  };
  tick();
  rewriteTimer.t = setInterval(tick, 500);
}

async function doRewrite() {
  const body = validate();
  const sig = signature();
  setBusy(true, "جارٍ التحسين…");
  $("#btnRewrite").textContent = "جارٍ التحسين…";
  rewriteTimer(true);
  try {
    const r = await api("api/rewrite", body);
    $("#rewriteText").value = r.prompt;
    $("#rewriteMeta").textContent = `· ${TASK_NAME[r.task] || r.task} · ${fmtSeconds(r.seconds_used)}`;
    $("#rewriteBox").hidden = false;
    state.rewriteSig = sig;
    if (state.config) state.config.rewrite_seconds = r.seconds_used;
    markStale();
    return r.prompt;
  } finally {
    rewriteTimer(false);
    setBusy(false);
    $("#btnRewrite").textContent = "معاينة التحسين";
  }
}

async function doGenerate() {
  try {
    const body = validate();
    const supportsRewrite = state.top === "video" || (state.top === "image" && state.imgEngine === "ph3");
    if (supportsRewrite && $("#useRewrite").checked && !$("#useRewrite").disabled) {
      body.final_prompt = (state.rewriteSig === signature() && $("#rewriteText").value.trim())
        ? $("#rewriteText").value
        : await doRewrite();
    }
    setBusy(true, "جارٍ الإرسال…");
    await api("api/generate", body);
    toast("أُرسل الطلب إلى قائمة التنفيذ");
    await loadJobs();
  } catch (e) {
    toast(e.message, true);
  } finally {
    setBusy(false);
  }
}

// ------------------------------------------------------------ jobs & compare slider
const STATUS = { queued: "بالانتظار", running: "قيد التوليد", joining: "جارٍ الدمج", done: "مكتمل", error: "تعذّر" };
const STAGE = {
  queued: "في انتظار دور المحرك…",
  prepare: "تهيئة المراجع وتحميل النماذج",
  draw: "رسم تفاصيل الصورة",
  low: "توليد الحركة والتكوين بدقة أولية",
  high: "رفع التفاصيل إلى الدقة العالية",
  decode: "فك الترميز والحفظ",
  join: "دمج المقطع الجديد مع الأصل",
};
const INTENSITY = { off: "دراما", low: "حركة منخفضة", mid: "حركة متوسطة", high: "حركة عالية" };

function jobMedia(j) {
  if (j.mode === "image" && j.status === "done") {
    const urls = jobOutputUrls(j);
    if (!urls.length) return "";
    const activeIdx = Math.min(state.batchSel[j.id] || 0, urls.length - 1);
    const outUrl = urls[activeIdx];
    const refAsset = j.ref_asset_id ? assetById(j.ref_asset_id) : null;
    const cheer = state.cheer?.has(j.id) ? `<img class="cheer" src="static/img/cheer.png" alt="">` : "";
    const strip = urls.length > 1
      ? `<div class="batch-strip">${urls.map((u, i) => `<button type="button" data-bidx="${i}" class="${i === activeIdx ? "active" : ""}" aria-label="الصورة ${i + 1}"><img src="${u}" alt=""></button>`).join("")}</div>`
      : "";
    if (refAsset && state.videoTab[j.id] === "compare") {
      return `<div class="media">${cheer}
        <div class="compare-wrap" style="--pos:50%">
          <img src="${outUrl}" alt="النتيجة">
          <img class="compare-before" src="${safeLibUrl(refAsset.file)}" alt="الأصل">
          <div class="compare-divider" aria-hidden="true"></div>
          <span class="compare-label before">قبل</span>
          <span class="compare-label after">بعد</span>
          <input class="compare-range" type="range" min="0" max="100" value="50" aria-label="مقارنة قبل وبعد">
        </div></div>
        <div class="vtabs">
          <button type="button" data-tab="result">النتيجة</button>
          <button type="button" data-tab="compare" class="active">قبل وبعد</button>
        </div>${strip}`;
    }
    const compareTabs = refAsset
      ? `<div class="vtabs">
          <button type="button" data-tab="result" class="active">النتيجة</button>
          <button type="button" data-tab="compare">قبل وبعد</button>
        </div>`
      : "";
    return `<div class="media">${cheer}<a href="${outUrl}" target="_blank" rel="noopener"><img class="result" src="${outUrl}" alt="النتيجة"></a></div>${compareTabs}${strip}`;
  }
  if (j.status === "done" && (j.video || j.full_video)) {
    const tabs = [];
    if (j.full_video) tabs.push(["full", "النسخة الكاملة", safeOutUrl(j.full_video)]);
    if (j.video) tabs.push(["part", j.full_video ? "المقطع الجديد" : "الفيديو", viewUrl(j.video)]);
    const pick = state.videoTab[j.id] || tabs[0][0];
    const cur = tabs.find(t => t[0] === pick) || tabs[0];
    const cheer = state.cheer?.has(j.id) ? `<img class="cheer" src="static/img/cheer.png" alt="">` : "";
    return `<div class="media">${cheer}<video controls preload="metadata" src="${cur[2]}"></video></div>` +
      (tabs.length > 1 ? `<div class="vtabs">${tabs.map(t => `<button type="button" data-tab="${t[0]}" class="${t[0] === cur[0] ? "active" : ""}">${t[1]}</button>`).join("")}</div>` : "");
  }
  if (j.status === "error") {
    return `<div class="stage err"><img src="static/img/oops.png" alt=""><div class="slabel">تعذّر إتمام هذا الطلب</div></div>`;
  }
  const p = j.progress || { stage: "queued", percent: 0 };
  const color = p.stage === "high" ? "blue" : (p.stage === "decode" || p.stage === "join") ? "green" : "";
  return `<div class="stage run"><img src="static/img/mascot.png" alt="">
    <div class="slabel">${STAGE[p.stage] || "قيد التوليد"}</div>
    <div class="bar ${color}"><i style="width:${p.percent}%"></i></div>
    <div class="eta"><bdi>${p.percent}%</bdi> · ${fmtEta(p.eta)}${p.live === false ? " (تقدير زمني)" : ""}</div></div>`;
}

async function loadJobs() {
  let jobs = [];
  try {
    jobs = await api("api/jobs");
  } catch (e) {
    return schedulePoll(true);
  }
  state.cheer = state.cheer || new Set();
  for (const j of jobs) {
    const prev = state.seenStatus[j.id];
    if (prev && prev !== "done" && j.status === "done") {
      state.cheer.add(j.id);
      if (j.seed && j.seed > 0) state.lastSeed = j.seed;
      setTimeout(() => { state.cheer.delete(j.id); renderJobs(); }, 4000);
    }
    if (state.lastSeed < 0 && j.status === "done" && j.seed && j.seed > 0) state.lastSeed = j.seed;
    state.seenStatus[j.id] = j.status;
  }
  state.jobs = jobs;
  renderJobs();
  schedulePoll(jobs.some(j => ["queued", "running", "joining"].includes(j.status)));
}

function renderJobs() {
  const list = $("#jobList");
  const html = state.jobs.map(j => {
    const skill = j.skill ? (state.config?.skills.find(s => s.id === j.skill)?.title || j.skill) : "";
    const metaParts = [
      `<span class="st ${j.status}">${STATUS[j.status] || j.status}</span>`,
      `<span class="task">${TASK_NAME[j.task] || "مرجع"}${j.extend ? " + تمديد" : ""}</span>`,
      j.width ? `<span><bdi>${j.width}×${j.height}</bdi></span>` : `<span><bdi>${esc(j.aspect || "")} ${esc(j.resolution || "")}</bdi></span>`,
    ];
    if (j.model_label) metaParts.push(`<span><bdi>${esc(j.model_label)}</bdi></span>`);
    if (j.mode === "image") {
      if (j.steps) metaParts.push(`<span>${fmtSteps(j.steps)}</span>`);
      if (j.upscale && j.upscale !== "بدون") metaParts.push(`<span>${esc(j.upscale)}</span>`);
      if (j.face_locked === true) metaParts.push(`<span>وُحّد الوجه ✓</span>`);
      else if (j.face_locked === false && j.face_lock) metaParts.push(`<span>لم يُرصد وجه</span>`);
    } else {
      metaParts.push(`<span>${fmtSeconds(j.seconds)}</span>`);
      metaParts.push(`<span>${INTENSITY[j.intensity] || j.intensity}</span>`);
      if (skill) metaParts.push(`<span>${esc(skill)}</span>`);
    }
    if (j.seed && j.seed > 0) metaParts.push(`<span>بذرة <bdi>${j.seed}</bdi></span>`);

    const isDoneImg = j.status === "done" && j.mode === "image";
    return `<div class="job" data-id="${esc(j.id)}">${jobMedia(j)}<div class="jbody">
      <div class="jmeta">${metaParts.join("")}</div>
      <div class="jprompt" title="${esc(j.prompt)}">${esc(j.prompt)}</div>
      ${j.error ? `<div class="error">${esc(j.error)}</div>` : ""}${j.join_error ? `<div class="error">${esc(j.join_error)}</div>` : ""}
      <div class="jactions">
        <button type="button" class="pill small" data-act="reuse">تحميل الإعدادات</button>
        <button type="button" class="pill small" data-act="copy">نسخ الوصف</button>
        ${isDoneImg ? `<button type="button" class="pill small" data-act="useref">اعتماد مرجعًا</button>` : ""}
        ${isDoneImg ? `<button type="button" class="pill small" data-act="upscale">رفع الدقة <bdi>×2</bdi></button>` : ""}
        ${isDoneImg ? `<button type="button" class="pill small blue" data-act="tovideo">تحويل إلى فيديو</button>` : ""}
        ${j.status === "done" ? `<button type="button" class="pill small mint" data-act="tolib">إضافة إلى المكتبة</button>` : ""}
        <button type="button" class="pill small" data-act="del">حذف</button>
      </div></div></div>`;
  });

  const cards = [...list.children].filter(c => c.classList.contains("job"));
  const same = cards.length === html.length && cards.every((c, i) => c.dataset.id === state.jobs[i].id);
  if (!same) {
    list.innerHTML = html.join("") || `<div class="hint">لا توجد نتائج بعد؛ ابدأ توليد صورة أو فيديو لتظهر هنا.</div>`;
    [...list.children].forEach((c, i) => { if (html[i]) c.dataset.html = html[i]; });
    return;
  }
  html.forEach((h, i) => {
    if (cards[i].dataset.html !== h) {
      const hasRange = cards[i].querySelector(".compare-range");
      if (hasRange && document.activeElement === hasRange) return;
      const tmp = document.createElement("div");
      tmp.innerHTML = h;
      tmp.firstElementChild.dataset.html = h;
      cards[i].replaceWith(tmp.firstElementChild);
    }
  });
}

function schedulePoll(active) {
  clearTimeout(schedulePoll.timer);
  schedulePoll.timer = setTimeout(loadJobs, active ? 2000 : 18000);
}

function reuseJob(job) {
  if (job.mode === "image") {
    if (job.engine === "flux") {
      saveFluxSubSettings(state.fluxSub);
      state.imgEngine = "flux";
      state.fluxSub = "custom";
      state.top = "image";
      restoreFluxSubSettings("custom");
      $("#fluxDesc").value = job.prompt || "";
      $("#fluxSeed").value = job.seed > 0 ? job.seed : -1;
      $("#fluxPreservePose").checked = (job.submode === "edit" || job.submode === "nude");
      $("#fluxFaceLock").checked = Boolean(job.face_lock);
      saveFluxSubSettings("custom");
      state.tray = (job.tray || []).filter(t => assetById(t.id));
      refreshWorkspace();
      toast("حُمّلت إعدادات الصورة");
      return;
    }
    if (job.engine === "enhance") {
      state.top = "enhance";
      state.tray = (job.tray || []).filter(t => assetById(t.id));
      refreshWorkspace();
      toast("حُمّلت إعدادات التحسين");
      return;
    }
    state.imgEngine = "ph3";
    state.imageSize = job.image_size || state.imageSize;
    setTop("image");
  } else {
    state.videoMode = job.mode || "ref";
    setTop("video");
  }
  $("#prompt").value = job.prompt || "";
  state.tray = (job.tray || []).filter(t => assetById(t.id));
  state.first = job.first_id && assetById(job.first_id) ? job.first_id : null;
  state.last = job.last_id && assetById(job.last_id) ? job.last_id : null;
  if (job.aspect) state.aspect = job.aspect;
  if (job.resolution) state.resolution = job.resolution;
  if (job.intensity) state.intensity = job.intensity;
  if (job.seconds) { $("#seconds").value = job.seconds; $("#secondsVal").textContent = fmtSeconds(job.seconds); }
  $("#skill").value = job.skill || "";
  $("#seed").value = job.seed > 0 ? job.seed : "";
  syncSegs();
  renderTray();
  renderSlots();
  renderLibrary();
  $("#rewriteText").value = job.final_prompt || "";
  $("#rewriteBox").hidden = !job.final_prompt;
  state.rewriteSig = signature();
  markStale();
  toast("حُمّلت الإعدادات والوصف النهائي");
}

async function imageToVideo(job) {
  toast("جارٍ إضافة الصورة إلى المكتبة لتحويلها إلى فيديو…");
  const item = await api("api/library/from_job", { id: job.id, folder: state.folder });
  if (!assetById(item.id)) state.library.unshift(item);
  state.videoMode = "frames";
  setTop("video");
  state.first = item.id;
  state.last = null;
  state.aspect = "auto";
  syncSegs();
  renderSlots();
  $("#prompt").value = "Animate this picture naturally while preserving the scene and subject: " + (job.prompt || "").replace(MENTION_RE, "").trim();
  renderHighlight();
  await checkRewriter();
  await doGenerate();
}

async function useResultAsRef(job) {
  toast("جارٍ اعتماد النتيجة مرجعًا…");
  const item = await api("api/library/from_job", { id: job.id, folder: state.folder });
  if (!assetById(item.id)) state.library.unshift(item);
  state.tray = [{ id: item.id, use_audio: false, extend: false }];
  renderLibrary();
  renderTray();
  toast("اعتُمدت النتيجة مرجعًا");
}

// ------------------------------------------------------------ short-film agent
const RUN_STATUS = { queued: "بالانتظار", planning: "جارٍ التخطيط", generating: "قيد التوليد", done: "مكتمل", error: "تعذّر" };
const SEG_STATUS = { waiting: "انتظار", rewriting: "تحسين الوصف", generating: "توليد", done: "مكتمل" };

async function startAgent() {
  const prompt = $("#prompt").value.trim();
  if (!prompt) throw new Error("اكتب فكرة الفيلم القصير أولًا");
  const images = state.tray.filter(t => assetById(t.id)?.kind === "image").map(t => t.id);
  await api("api/agent/start", {
    instruction: prompt, images, total: +$("#agentSeconds").value,
    aspect: state.aspect, resolution: state.resolution,
    intensity: state.intensity, planner: $("#agentPlanner").value,
  });
  toast("بدأ تخطيط الفيلم القصير");
  loadRuns();
}

function runCard(r) {
  const plan = r.plan || {};
  const meta = r.plan_meta;
  const segs = (plan.segments || []).map((s, i) => {
    const st = (r.segments || [])[i]?.status || "waiting";
    const lines = (s.dialogue || []).filter(d => d.line).map(d => `<div class="line">${esc(d.who)}: «${esc(d.line)}»</div>`).join("");
    return `<div class="aseg"><div><div class="sno">المقطع ${i + 1}</div><div>${fmtSeconds(s.seconds)}</div><span class="sst ${st}">${SEG_STATUS[st] || st}</span></div>
      <div>${esc(s.action)}${lines}<div class="hint">النهاية: ${esc(s.end_state)}</div></div></div>`;
  }).join("");
  const fin = r.final?.full_video ? safeOutUrl(r.final.full_video) : (r.final?.video ? viewUrl(r.final.video) : "");
  return `<div class="run" data-id="${esc(r.id)}">
    <h3>${esc(plan.title || r.instruction.slice(0, 34))}</h3>
    ${plan.logline ? `<div class="logline">${esc(plan.logline)}</div>` : ""}
    <div class="rmeta">
      <span>${RUN_STATUS[r.status] || r.status}</span>
      <span>${fmtSeconds(r.total)}</span>
      <span><bdi>${esc(r.aspect)} ${esc(r.resolution)}</bdi></span>
      <span>${r.planner === "gemini" ? "Gemini" : "OpenAI"}</span>
      ${meta ? `<span>التخطيط: ${fmtSeconds(meta.seconds)}</span>` : ""}
    </div>
    ${r.error ? `<div class="error">${esc(r.error)}</div>` : ""}
    ${fin ? `<video controls preload="metadata" src="${fin}"></video>` : ""}
    ${segs}
    ${(r.status === "planning" || r.status === "generating")
      ? `<div class="revise"><button type="button" class="pill small" data-ract="stop">إيقاف</button></div>`
      : r.plan
        ? `<div class="revise"><input placeholder="صف التعديل المطلوب (مثال: اجعل المقطع الثاني ممطرًا)" maxlength="200"><button type="button" class="pill small blue" data-ract="revise">تعديل</button></div>`
        : ""}
    <div class="rlog">${(r.log || []).slice(-4).map(l => esc(l[1])).join("<br>")}</div></div>`;
}

async function loadRuns() {
  clearTimeout(loadRuns.t);
  if (state.top !== "agent") return;
  let runs = [];
  try { runs = await api("api/agent/runs"); } catch (e) { return; }
  const panel = $("#agentPanel");
  const html = runs.slice(0, 5).map(runCard).join("") || `<div class="hint">لا توجد أفلام بعد؛ أضف صورًا مرجعية واكتب فكرتك ثم اضغط «بدء الفيلم القصير».</div>`;
  const el = document.activeElement;
  const typing = panel.contains(el) && el.tagName === "INPUT" && el.value;
  const playing = [...panel.querySelectorAll("video")].some(v => !v.paused);
  if (panel.dataset.html !== html && !typing && !playing) {
    panel.innerHTML = html;
    panel.dataset.html = html;
  }
  const active = runs.some(r => ["queued", "planning", "generating"].includes(r.status));
  loadRuns.t = setTimeout(loadRuns, active ? 3000 : 15000);
}

// ------------------------------------------------------------ config & models manager
function populateFluxControls() {
  const f = state.config.flux;
  $("#fluxPoseList").innerHTML = f.poses.map(p => `<option value="${esc(p.label)}">`).join("");
  $("#fluxOutfitList").innerHTML = f.outfits.map(o => `<option value="${esc(o.label)}">`).join("");
  $("#fluxPlaceList").innerHTML = f.places.map(p => `<option value="${esc(p.label)}">`).join("");
  if (!$("#fluxPose").value) $("#fluxPose").value = f.poses[0]?.label || "";
  if (!$("#fluxOutfitPreset").value) $("#fluxOutfitPreset").value = f.outfits[0]?.label || "";
  if (!$("#fluxPlace").value) $("#fluxPlace").value = f.places[0]?.label || "";
  $("#fluxSizeSeg").innerHTML = f.sizes.map(v => `<button type="button" data-v="${esc(v)}">${esc(v)}</button>`).join("");
  $("#fluxQualitySeg").innerHTML = f.modes.map(v => `<button type="button" data-v="${esc(v)}">${esc(v)}</button>`).join("");
  $("#enhanceModeSeg").innerHTML = f.enhance_modes.map(v => `<button type="button" data-v="${esc(v)}">${esc(v)}</button>`).join("");
  $("#fluxUpscale").innerHTML = f.upscales.map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join("");
  $("#fluxNeg").value = f.default_negative || "";
  const extraLoras = ["بدون"].concat(state.config.installed_loras || []);
  $("#fluxExtraLora").innerHTML = extraLoras.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
  $("#dlType").innerHTML = (state.config.model_types || []).map(t => `<option value="${esc(t.id)}">${esc(t.title)}</option>`).join("");
}

// إعدادات Klein 9B الموصى بها: المقطّر 4 خطوات/CFG 1، وBase ‏20 خطوة/CFG 5،
  // والمُعيّن euler مع مجدول Flux2Scheduler الرسمي. «متوازن» = المقطّر الكامل
  // (بدون نموذج KV السريع) بنفس أرقام التقطير.
const FLUX_PRESETS = {
  "سريع": { steps: 4, cfg: 1.0, guidance: 1.0, sampler: "euler", scheduler: "flux2" },
  "متوازن": { steps: 4, cfg: 1.0, guidance: 1.0, sampler: "euler", scheduler: "flux2" },
  "جودة عالية": { steps: 20, cfg: 5.0, guidance: 1.0, sampler: "euler", scheduler: "flux2" },
};

function applyFluxPreset(mode) {
  const p = FLUX_PRESETS[mode] || FLUX_PRESETS["سريع"];
  $("#fluxSteps").value = p.steps;
  $("#fluxCfg").value = p.cfg;
  $("#fluxGuidance").value = p.guidance;
  $("#fluxSampler").value = p.sampler;
  $("#fluxScheduler").value = p.scheduler;
}

function defaultFluxSubSettings(sub) {
  const isEditLike = (sub === "edit" || sub === "nude");
  const p = FLUX_PRESETS["سريع"];
  return {
    desc: "",
    preserve_pose: isEditLike,
    face_lock: isEditLike,
    fluxSize: "نفس أبعاد الصورة",
    fluxQuality: "سريع",
    upscale: "بدون",
    seed: "",
    steps: p.steps,
    cfg: p.cfg,
    guidance: p.guidance,
    batch: 1,
    sampler: p.sampler,
    scheduler: p.scheduler,
    realistic_lora: 0,
    extra_lora: "بدون",
    extra_lora_str: 0,
    auto_enhance: true,
    neg_prompt: state.config?.flux?.default_negative || "",
  };
}

function saveFluxSubSettings(sub) {
  if (!sub) return;
  state.fluxSubSettings[sub] = {
    desc: $("#fluxDesc").value,
    preserve_pose: $("#fluxPreservePose").checked,
    face_lock: $("#fluxFaceLock").checked,
    fluxSize: state.fluxSize,
    fluxQuality: state.fluxQuality,
    upscale: $("#fluxUpscale").value,
    seed: $("#fluxSeed").value,
    steps: +$("#fluxSteps").value || FLUX_PRESETS["سريع"].steps,
    cfg: +$("#fluxCfg").value || FLUX_PRESETS["سريع"].cfg,
    guidance: +$("#fluxGuidance").value || 1.0,
    batch: +$("#fluxBatch").value || 1,
    sampler: $("#fluxSampler").value,
    scheduler: $("#fluxScheduler").value,
    realistic_lora: +$("#fluxRealLora").value,
    extra_lora: $("#fluxExtraLora").value || "بدون",
    extra_lora_str: +$("#fluxExtraStr").value,
    auto_enhance: $("#fluxAutoEnhance").checked,
    neg_prompt: $("#fluxNeg").value,
  };
}

function restoreFluxSubSettings(sub) {
  const s = state.fluxSubSettings[sub] || defaultFluxSubSettings(sub);
  $("#fluxDesc").value = s.desc ?? "";
  $("#fluxPreservePose").checked = Boolean(s.preserve_pose);
  $("#fluxFaceLock").checked = Boolean(s.face_lock);
  state.fluxSize = s.fluxSize || "نفس أبعاد الصورة";
  state.fluxQuality = s.fluxQuality || "سريع";
  $("#fluxUpscale").value = s.upscale || "بدون";
  $("#fluxSeed").value = s.seed ?? "";
  $("#fluxSteps").value = s.steps ?? FLUX_PRESETS["سريع"].steps;
  $("#fluxCfg").value = s.cfg ?? FLUX_PRESETS["سريع"].cfg;
  $("#fluxGuidance").value = s.guidance ?? 1.0;
  $("#fluxBatch").value = s.batch ?? 1;
  $("#fluxSampler").value = s.sampler || "euler";
  $("#fluxScheduler").value = s.scheduler || "flux2";
  const realVal = Number(s.realistic_lora ?? 0);
  $("#fluxRealLora").value = realVal;
  $("#fluxRealVal").textContent = realVal.toFixed(1);
  const extraSelect = $("#fluxExtraLora");
  const hasOption = [...extraSelect.options].some(o => o.value === s.extra_lora);
  extraSelect.value = hasOption ? s.extra_lora : "بدون";
  const extraStr = Number(s.extra_lora_str ?? 0);
  $("#fluxExtraStr").value = extraStr;
  $("#fluxExtraVal").textContent = extraStr.toFixed(1);
  $("#fluxAutoEnhance").checked = s.auto_enhance !== false;
  $("#fluxNeg").value = s.neg_prompt ?? (state.config?.flux?.default_negative || "");
  syncSegs();
}

async function loadConfig() {
  state.config = await api("api/config");
  $("#btnLogout").hidden = !state.config.auth_enabled;
  $("#skill").innerHTML = `<option value="">دون أسلوب</option>` +
    state.config.skills.map(s => `<option value="${esc(s.id)}">${esc(s.title)}</option>`).join("");
  $("#aspectSeg").innerHTML = `<button type="button" data-v="auto">تلقائي</button>` +
    state.config.aspects.map(a => `<button type="button" data-v="${esc(a)}"><bdi>${esc(a)}</bdi></button>`).join("");
  $("#imgSizeSeg").innerHTML = (state.config.image_sizes || []).map(v => `<button type="button" data-v="${esc(v)}"><bdi>${esc(v)}</bdi></button>`).join("");
  populateFluxControls();
  applyFluxPreset(state.fluxQuality);
  saveFluxSubSettings(state.fluxSub);
  const caps = state.config.capabilities || {};
  if (!caps.flux_klein && caps.ph3) state.imgEngine = "ph3";
  syncSegs();
  updateEngineStatusHint();
  checkRewriter();
}

async function checkRewriter() {
  const rw = state.config.config.rewriter;
  const isPh3 = state.top === "image" && state.imgEngine === "ph3";
  const imageLocal = isPh3 && (rw.provider || "local") === "local";
  let ok = !imageLocal && rw.provider && rw.provider !== "local";
  if (!ok && !imageLocal) {
    let models = [];
    try { models = await api("api/models"); } catch (e) { return; }
    ok = models.includes(rw.model);
  }
  const sw = $("#useRewrite");
  if (!ok) sw.checked = false;
  else if (sw.disabled) sw.checked = true;
  sw.disabled = !ok;
  $("#btnRewrite").disabled = !ok;
  sw.closest("label").title = ok ? "" : imageLocal
    ? "يتطلب تحسين وصف الصور Gemini أو OpenAI"
    : "نموذج التحسين المحلي غير مثبّت؛ اختر Gemini أو OpenAI في الإعدادات";
  const name = { local: "محلي", gemini: "Gemini", openai: "OpenAI" }[rw.provider || "local"];
  sw.closest("label").lastChild.textContent = ` تحسين الوصف تلقائيًا (${name})`;
}

function syncSegs() {
  const pairs = [
    ["#aspectSeg", "aspect"],
    ["#resSeg", "resolution"],
    ["#intensitySeg", "intensity"],
    ["#imgSizeSeg", "imageSize"],
    ["#imgEngineSeg", "imgEngine"],
    ["#fluxSizeSeg", "fluxSize"],
    ["#fluxQualitySeg", "fluxQuality"],
    ["#enhanceModeSeg", "enhanceMode"],
  ];
  for (const [id, key] of pairs) {
    const el = $(id);
    if (!el) continue;
    for (const b of el.children) b.classList.toggle("active", b.dataset.v === state[key]);
  }
}

const GEMINI_DEFAULTS = ["gemini-3.8-flash", "gemini-3.5-flash-lite", "gemma-4-26b-a4b-it"];
function setDatalist(id, names) {
  $(id).innerHTML = [...new Set(names)].map(n => `<option value="${esc(n)}">`).join("");
}

function showProvider(p) {
  for (const r of document.querySelectorAll("[name=provider]")) r.checked = r.value === p;
  for (const el of document.querySelectorAll(".prov-panel")) el.classList.toggle("on", el.dataset.panel === p);
}

function keyPlaceholder(el, has) {
  el.value = "";
  el.dataset.clear = "";
  el.placeholder = has ? "محفوظ (اتركه فارغًا للإبقاء عليه)" : "أدخل مفتاح API";
}

async function openSettings() {
  const { config: c, lora_nodes } = state.config;
  const rw = c.rewriter;
  let models = [];
  try { models = await api("api/models"); } catch (e) { /* ComfyUI might be offline */ }
  if (!models.includes(rw.model)) models.unshift(rw.model);
  $("#cfgModel").innerHTML = models.map(m => `<option ${m === rw.model ? "selected" : ""}>${esc(m)}</option>`).join("");
  $("#cfgThinking").checked = rw.thinking;
  $("#cfgMtp").value = rw.mtp;
  $("#cfgMaxLen").value = rw.max_length;
  $("#cfgTemp").value = rw.temperature;
  $("#cfgTopP").value = rw.top_p;
  $("#cfgSide").value = rw.image_side;
  keyPlaceholder($("#cfgGemKey"), rw.gemini.has_key);
  $("#cfgGemModel").value = rw.gemini.model || GEMINI_DEFAULTS[0];
  setDatalist("#gemModels", GEMINI_DEFAULTS);
  $("#cfgOaUrl").value = rw.openai.base_url || "";
  keyPlaceholder($("#cfgOaKey"), rw.openai.has_key);
  $("#cfgOaModel").value = rw.openai.model || "";
  for (const id of ["#gemResult", "#oaResult"]) { $(id).textContent = ""; $(id).className = "vres"; }
  showProvider(rw.provider || "local");
  $("#cfgUrl").value = c.comfy_url;
  $("#cfgLoras").innerHTML = (lora_nodes || []).map(l => `
    <div class="lora-row">
      <span class="lname" title="${esc(l.name)}"><bdi>${esc(l.name)}</bdi> <span class="hint"><bdi>×${(+l.strength).toFixed(2)}</bdi></span></span>
      <select data-lora="${esc(l.id)}"><option value="drama">دراما (ثابت)</option><option value="action" ${c.loras.action.includes(l.id) ? "selected" : ""}>حركة</option></select>
    </div>`).join("");
  $("#settings").showModal();
}

function keyValue(el) { return el.dataset.clear ? "__CLEAR__" : el.value.trim(); }
function providerForm(p) {
  if (p === "gemini") return { api_key: $("#cfgGemKey").value.trim(), model: $("#cfgGemModel").value.trim() };
  return { base_url: $("#cfgOaUrl").value.trim(), api_key: $("#cfgOaKey").value.trim(), model: $("#cfgOaModel").value.trim() };
}

async function verifyProvider(p) {
  const out = $(p === "gemini" ? "#gemResult" : "#oaResult");
  out.className = "vres";
  out.textContent = "جارٍ التحقق…";
  try {
    const r = await api("api/rewriter/test", { provider: p, conf: providerForm(p) });
    out.className = "vres ok";
    out.textContent = `متصل (${fmtSeconds((r.ms / 1000).toFixed(1))})` + (r.models.length ? ` · ${fmtModels(r.models.length)}` : "");
    if (r.models.length) setDatalist(p === "gemini" ? "#gemModels" : "#oaModels", (p === "gemini" ? GEMINI_DEFAULTS : []).concat(r.models));
  } catch (e) {
    out.className = "vres bad";
    out.textContent = e.message;
  }
}

async function saveSettings() {
  const c = structuredClone(state.config.config);
  const provider = document.querySelector("[name=provider]:checked")?.value || "local";
  Object.assign(c.rewriter, {
    provider, model: $("#cfgModel").value, thinking: $("#cfgThinking").checked, mtp: $("#cfgMtp").value,
    max_length: +$("#cfgMaxLen").value, temperature: +$("#cfgTemp").value, top_p: +$("#cfgTopP").value,
    image_side: +$("#cfgSide").value,
    gemini: { api_key: keyValue($("#cfgGemKey")), model: $("#cfgGemModel").value.trim() || GEMINI_DEFAULTS[0] },
    openai: { base_url: $("#cfgOaUrl").value.trim(), api_key: keyValue($("#cfgOaKey")), model: $("#cfgOaModel").value.trim() },
  });
  c.comfy_url = $("#cfgUrl").value.trim();
  const sel = [...document.querySelectorAll("[data-lora]")];
  c.loras = {
    drama: sel.filter(s => s.value === "drama").map(s => s.dataset.lora),
    action: sel.filter(s => s.value === "action").map(s => s.dataset.lora),
  };
  await api("api/config", c);
  await loadConfig();
  toast("حُفظت الإعدادات");
}

function renderInstalledModels(data) {
  const box = $("#installedModels");
  box.innerHTML = (data.groups || []).map(g => {
    const chips = g.files.length
      ? g.files.map(f => `<span class="model-chip"><bdi>${esc(f.name)} (${f.size_mb} MB)</bdi></span>`).join("")
      : `<span class="hint">لا توجد ملفات</span>`;
    return `<div class="model-group"><div class="model-group-title">${esc(g.title)} (${g.files.length})</div><div class="model-chips">${chips}</div></div>`;
  }).join("");
  if (state.config) {
    state.config.installed_loras = data.loras || [];
    state.config.capabilities = data.capabilities || {};
    const cur = $("#fluxExtraLora").value;
    $("#fluxExtraLora").innerHTML = ["بدون"].concat(data.loras || []).map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join("");
    $("#fluxExtraLora").value = (data.loras || []).includes(cur) ? cur : "بدون";
    updateEngineStatusHint();
  }
}

async function refreshModelsDialog() {
  const data = await api("api/models/installed");
  renderInstalledModels(data);
  const st = data.download;
  if (st) {
    const banner = $("#dlStatus");
    banner.textContent = st.message || "جاهز لتنزيل النماذج.";
    banner.className = "status-banner" + (st.status === "done" ? " ok" : st.status === "error" ? " err" : "");
    if (st.running) pollModelDownload();
  }
}

function pollModelDownload() {
  clearTimeout(pollModelDownload.t);
  pollModelDownload.t = setTimeout(async () => {
    try {
      const st = await api("api/models/download/status");
      const banner = $("#dlStatus");
      banner.textContent = st.message;
      banner.className = "status-banner" + (st.status === "done" ? " ok" : st.status === "error" ? " err" : "");
      if (st.running) pollModelDownload();
      else await refreshModelsDialog();
    } catch (e) { /* ignore transient poll errors */ }
  }, 1500);
}

async function openModelsDialog() {
  await refreshModelsDialog().catch(e => toast(e.message, true));
  $("#modelsDialog").showModal();
}

async function checkComfy() {
  const el = $("#comfyStatus");
  try {
    await api("api/models");
    el.textContent = "المحرك متصل";
    el.className = "pill status ok";
  } catch (e) {
    el.textContent = "المحرك غير متصل";
    el.className = "pill status bad";
  }
}

// ------------------------------------------------------------ wiring
function installDialogLightDismissFallback() {
  if ("closedBy" in HTMLDialogElement.prototype) return;
  const outside = (e, dialog) => {
    const r = dialog.getBoundingClientRect();
    return e.clientX < r.left || e.clientX > r.right || e.clientY < r.top || e.clientY > r.bottom;
  };
  for (const dialog of document.querySelectorAll('dialog[closedby="any"]')) {
    let pressedOutside = false;
    dialog.addEventListener("pointerdown", e => { pressedOutside = outside(e, dialog); });
    dialog.addEventListener("pointerup", e => { if (pressedOutside && outside(e, dialog)) dialog.close(); });
  }
}

function bind() {
  installDialogLightDismissFallback();
  for (const d of document.querySelectorAll("dialog")) {
    d.addEventListener("close", () => { d.returnValue = ""; });
  }

  $("#fileInput").addEventListener("change", e => { uploadFiles([...e.target.files]); e.target.value = ""; });
  const dz = $("#dropZone");
  const isFiles = e => [...(e.dataTransfer?.types || [])].includes("Files");
  for (const ev of ["dragenter", "dragover"]) document.addEventListener(ev, e => { e.preventDefault(); if (isFiles(e)) dz.classList.add("over"); });
  for (const ev of ["dragleave", "drop"]) document.addEventListener(ev, e => { e.preventDefault(); dz.classList.remove("over"); });
  document.addEventListener("drop", e => { if (isFiles(e) && e.dataTransfer.files.length) uploadFiles([...e.dataTransfer.files]); });

  const lib = $(".library");
  lib.addEventListener("dragstart", e => {
    const card = e.target.closest?.(".card");
    if (!card) return;
    e.dataTransfer.setData("application/x-h3t-asset", card.dataset.id);
    e.dataTransfer.effectAllowed = "move";
    card.classList.add("dragging");
  });
  lib.addEventListener("dragend", e => e.target.closest?.(".card")?.classList.remove("dragging"));
  const dropTarget = e => e.target.closest?.(".folder, [data-crumb=root]");
  lib.addEventListener("dragover", e => {
    const t = dropTarget(e);
    if (t && [...e.dataTransfer.types].includes("application/x-h3t-asset")) { e.preventDefault(); t.classList.add("drop"); }
  });
  lib.addEventListener("dragleave", e => dropTarget(e)?.classList.remove("drop"));
  lib.addEventListener("drop", e => {
    const t = dropTarget(e);
    const id = e.dataTransfer.getData("application/x-h3t-asset");
    if (!t || !id) return;
    e.preventDefault();
    t.classList.remove("drop");
    moveAssets([id], t.dataset.folder || null).catch(err => toast(err.message, true));
  });
  $("#crumbs").addEventListener("click", e => { if (e.target.dataset.crumb === "root") { state.folder = null; renderLibrary(); } });
  $("#btnNewFolder").addEventListener("click", () => {
    const name = prompt("اسم المجلد الجديد", "مجلد جديد");
    if (name !== null) folderAction({ action: "create", name }).catch(err => toast(err.message, true));
  });

  $("#topTabs").addEventListener("click", e => { const b = e.target.closest("[data-top]"); if (b) setTop(b.dataset.top); });
  $("#modeTabs").addEventListener("click", e => { const b = e.target.closest("[data-mode]"); if (b) setMode(b.dataset.mode); });
  $("#fluxSubModes").addEventListener("click", e => {
    const b = e.target.closest("[data-flux]");
    if (b && b.dataset.flux !== state.fluxSub) {
      saveFluxSubSettings(state.fluxSub);
      state.fluxSub = b.dataset.flux;
      restoreFluxSubSettings(state.fluxSub);
      syncFluxSubMode();
    }
  });
  $("#imgEngineSeg").addEventListener("click", e => {
    const b = e.target.closest("[data-v]");
    if (b) { state.imgEngine = b.dataset.v; syncSegs(); refreshWorkspace(); }
  });
  $("#libTabs").addEventListener("click", e => {
    if (!e.target.dataset.kind) return;
    state.libKind = e.target.dataset.kind;
    for (const b of $("#libTabs").children) b.classList.toggle("active", b === e.target);
    renderLibrary();
  });

  $("#libGrid").addEventListener("click", async e => {
    const folderEl = e.target.closest(".folder");
    if (folderEl) {
      const fid = folderEl.dataset.folder;
      const fact = e.target.dataset.fact || "open";
      const f = state.folders.find(x => x.id === fid);
      if (fact === "open") { state.folder = fid; renderLibrary(); }
      if (fact === "rename") {
        const name = prompt("الاسم الجديد للمجلد", f.name);
        if (name) folderAction({ action: "rename", id: fid, name }).catch(err => toast(err.message, true));
      }
      if (fact === "delete" && confirm(`هل تحذف المجلد «${f.name}»؟ ستعود عناصره إلى كل الوسائط.`)) {
        folderAction({ action: "delete", id: fid }).catch(err => toast(err.message, true));
      }
      return;
    }
    const act = e.target.dataset.act;
    const id = e.target.closest(".card")?.dataset.id;
    if (!act || !id) return;
    if (act === "add") addToTray(id);
    if (act === "first" || act === "last") {
      const other = act === "first" ? "last" : "first";
      if (state[other] === id) state[other] = null;
      state[act] = id;
      renderSlots();
    }
    if (act === "del" && confirm("هل تحذف هذا العنصر من المكتبة؟")) {
      await api("api/library/delete", { id });
      const i = state.tray.findIndex(t => t.id === id);
      if (i >= 0) removeFromTray(i);
      await loadLibrary();
    }
  });

  $("#framesArea").addEventListener("click", e => {
    const slot = e.target.dataset.clear;
    if (slot) { state[slot] = null; renderSlots(); }
  });
  $("#tray").addEventListener("click", e => {
    const chip = e.target.closest(".chip");
    if (!chip || e.target.tagName === "INPUT") return;
    const i = +chip.dataset.i;
    if (e.target.dataset.act === "remove") removeFromTray(i);
    if (e.target.dataset.act === "insert") insertMention(trayLabels()[i].label);
  });
  $("#tray").addEventListener("change", e => {
    const chip = e.target.closest(".chip");
    if (!chip) return;
    const i = +chip.dataset.i;
    if (e.target.dataset.act === "vaudio") state.tray[i].use_audio = e.target.checked;
    if (e.target.dataset.act === "extend") setExtend(i, e.target.checked);
  });

  const ta = $("#prompt");
  ta.addEventListener("input", () => { renderHighlight(); updateMentionMenu(); markStale(); });
  ta.addEventListener("scroll", () => { $("#editorBackdrop").scrollTop = ta.scrollTop; });
  ta.addEventListener("click", updateMentionMenu);
  ta.addEventListener("blur", () => setTimeout(closeMenu, 150));
  ta.addEventListener("keydown", e => {
    if (!menu.open || !menu.items.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      menu.index = (menu.index + (e.key === "ArrowDown" ? 1 : -1) + menu.items.length) % menu.items.length;
      updateMentionMenu();
    } else if (e.key === "Enter" || e.key === "Tab") {
      e.preventDefault();
      insertMention(menu.items[menu.index].label, menu.start);
    } else if (e.key === "Escape") closeMenu();
  });
  new ResizeObserver(() => { $("#editorBackdrop").style.height = ta.offsetHeight + "px"; }).observe(ta);
  $("#mentionMenu").addEventListener("mousedown", e => {
    const mi = e.target.closest(".mi");
    if (mi) { e.preventDefault(); insertMention(menu.items[+mi.dataset.i].label, menu.start); }
  });

  for (const [id, key] of [
    ["#aspectSeg", "aspect"], ["#resSeg", "resolution"], ["#intensitySeg", "intensity"],
    ["#imgSizeSeg", "imageSize"], ["#fluxSizeSeg", "fluxSize"],
    ["#fluxQualitySeg", "fluxQuality"], ["#enhanceModeSeg", "enhanceMode"],
  ]) {
    $(id).addEventListener("click", e => {
      const b = e.target.closest("[data-v]");
      if (b) {
        state[key] = b.dataset.v;
        if (key === "fluxQuality") applyFluxPreset(b.dataset.v);
        syncSegs();
      }
    });
  }

  $("#fluxRealLora").addEventListener("input", e => { $("#fluxRealVal").textContent = e.target.value; });
  $("#fluxExtraStr").addEventListener("input", e => { $("#fluxExtraVal").textContent = e.target.value; });
  $("#enhanceDenoise").addEventListener("input", e => { $("#enhanceDenoiseVal").textContent = e.target.value; });
  $("#btnLockLastSeed").addEventListener("click", () => {
    if (state.lastSeed > 0) {
      $("#fluxSeed").value = state.lastSeed;
      toast(`اعتُمدت البذرة ${state.lastSeed}`);
    } else {
      toast("لا توجد بذرة سابقة بعد", true);
    }
  });

  $("#seconds").addEventListener("input", e => { $("#secondsVal").textContent = fmtSeconds(e.target.value); markStale(); });
  $("#skill").addEventListener("change", markStale);
  $("#fastMode").addEventListener("change", e => { $("#fastHint").textContent = e.target.checked ? "8 خطوات" : "12 خطوةً"; });
  $("#btnRewrite").addEventListener("click", () => doRewrite().catch(e => toast(e.message, true)));
  $("#btnGenerate").addEventListener("click", doGenerate);
  $("#btnAgent").addEventListener("click", () => startAgent().catch(e => toast(e.message, true)));
  $("#agentSeconds").addEventListener("input", e => { $("#agentSecondsVal").textContent = fmtSeconds(e.target.value); });

  $("#agentPanel").addEventListener("click", e => {
    const run = e.target.closest(".run")?.dataset.id;
    const act = e.target.dataset.ract;
    if (!run || !act) return;
    if (act === "revise") {
      const input = e.target.closest(".run").querySelector(".revise input");
      if (!input.value.trim()) return toast("اكتب التعديل المطلوب أولًا", true);
      api("api/agent/revise", { id: run, message: input.value.trim() }).then(() => {
        input.value = "";
        toast("أُرسل التعديل؛ جارٍ إعادة التخطيط…");
        loadRuns();
      }).catch(err => toast(err.message, true));
    }
    if (act === "stop") {
      api("api/agent/stop", { id: run }).then(() => toast("سيتوقف بعد انتهاء المقطع الحالي")).catch(err => toast(err.message, true));
    }
  });

  $("#jobList").addEventListener("input", e => {
    if (e.target.classList.contains("compare-range")) {
      e.target.closest(".compare-wrap")?.style.setProperty("--pos", e.target.value + "%");
    }
  });
  $("#jobList").addEventListener("click", async e => {
    const card = e.target.closest(".job");
    const job = state.jobs.find(j => j.id === card?.dataset.id);
    if (!job) return;
    if (e.target.dataset.tab) { state.videoTab[job.id] = e.target.dataset.tab; renderJobs(); return; }
    const bbtn = e.target.closest("[data-bidx]");
    if (bbtn) { state.batchSel[job.id] = +bbtn.dataset.bidx; renderJobs(); return; }
    const act = e.target.dataset.act;
    try {
      if (act === "reuse") reuseJob(job);
      if (act === "copy") { await navigator.clipboard.writeText(job.final_prompt || job.prompt || ""); toast("نُسخ الوصف"); }
      if (act === "useref") await useResultAsRef(job);
      if (act === "upscale") {
        await api("api/jobs/upscale", { id: job.id });
        toast("أُرسل طلب رفع الدقة ×2");
        await loadJobs();
      }
      if (act === "tolib") {
        toast("جارٍ الإضافة إلى المكتبة…");
        const item = await api("api/library/from_job", { id: job.id, folder: state.folder });
        if (!assetById(item.id)) state.library.unshift(item);
        renderLibrary();
        toast("أُضيف العنصر إلى المكتبة");
      }
      if (act === "tovideo") await imageToVideo(job);
      if (act === "del") { await api("api/jobs/delete", { id: job.id }); loadJobs(); }
    } catch (err) { toast(err.message, true); }
  });

  // Top bar utility buttons
  $("#btnInterrupt").addEventListener("click", async () => {
    try { await api("api/interrupt", {}); toast("أُرسل أمر إيقاف التوليد"); }
    catch (e) { toast(e.message, true); }
  });
  $("#btnFreeVram").addEventListener("click", async () => {
    try { await api("api/free", {}); toast("أُفرغت ذاكرة البطاقة"); }
    catch (e) { toast(e.message, true); }
  });
  $("#btnLogout").addEventListener("click", async () => {
    await api("api/logout", {}).catch(() => {});
    location.reload();
  });

  // Settings dialog
  $("#cfgProvider").addEventListener("change", e => showProvider(e.target.value));
  $("#settings").addEventListener("click", e => {
    if (e.target.dataset.verify) verifyProvider(e.target.dataset.verify);
    const k = e.target.dataset.clearKey;
    if (k) {
      const el = $(k === "gemini" ? "#cfgGemKey" : "#cfgOaKey");
      el.value = "";
      el.dataset.clear = "1";
      el.placeholder = "سيُحذف المفتاح عند الحفظ";
    }
  });
  for (const id of ["#cfgGemKey", "#cfgOaKey"]) {
    $(id).addEventListener("input", e => { e.target.dataset.clear = ""; });
  }
  $("#openSettings").addEventListener("click", openSettings);
  $("#saveSettings").addEventListener("click", e => {
    e.preventDefault();
    saveSettings().then(() => $("#settings").close()).catch(err => toast(err.message, true));
  });

  // Models manager dialog
  $("#openModels").addEventListener("click", openModelsDialog);
  $("#dlRefreshBtn").addEventListener("click", () => refreshModelsDialog().catch(e => toast(e.message, true)));
  $("#dlStartBtn").addEventListener("click", async () => {
    try {
      const st = await api("api/models/download", {
        model_type: $("#dlType").value,
        url: $("#dlUrl").value.trim(),
        name: $("#dlName").value.trim(),
        civitai_key: $("#dlKey").value.trim(),
      });
      $("#dlStatus").textContent = st.message;
      $("#dlStatus").className = "status-banner";
      $("#dlKey").value = "";
      pollModelDownload();
    } catch (e) {
      $("#dlStatus").textContent = e.message;
      $("#dlStatus").className = "status-banner err";
    }
  });
}

(async function init() {
  bind();
  try {
    await loadConfig();
    await loadLibrary();
  } catch (e) {
    toast(e.message, true);
  }
  refreshWorkspace();
  loadJobs();
  checkComfy();
  setInterval(checkComfy, 30000);
})();
