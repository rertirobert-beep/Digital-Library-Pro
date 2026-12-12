(function () {
  const root = document.getElementById("librora-reader-root");
  if (!root || !window.pdfjsLib) return;

  pdfjsLib.GlobalWorkerOptions.workerSrc =
    "https://cdnjs.cloudflare.com/ajax/libs/pdf.js/3.11.174/pdf.worker.min.js";

  const cfg = {
    pdfUrl: root.dataset.pdfUrl,
    progressUrl: root.dataset.progressUrl,
    bookmarkToggleUrl: root.dataset.bookmarkToggleUrl,
    noteCreateUrl: root.dataset.noteCreateUrl,
    noteDeleteTemplate: root.dataset.noteDeleteTemplate,
    highlightCreateUrl: root.dataset.highlightCreateUrl,
    highlightDeleteTemplate: root.dataset.highlightDeleteTemplate,
    bookSlug: root.dataset.bookSlug,
    initialPage: parseInt(root.dataset.initialPage || "1", 10) || 1,
  };

  function getCookie(name) {
    const cookies = document.cookie ? document.cookie.split(";") : [];
    for (let i = 0; i < cookies.length; i++) {
      const c = cookies[i].trim();
      if (c.startsWith(name + "=")) {
        return decodeURIComponent(c.substring(name.length + 1));
      }
    }
    return "";
  }

  async function postJson(url, payload) {
    const resp = await fetch(url, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": getCookie("csrftoken"),
        "X-Requested-With": "XMLHttpRequest",
      },
      body: JSON.stringify(payload || {}),
    });
    const data = await resp.json().catch(() => ({}));
    if (!resp.ok) {
      throw new Error(data.error || "Request failed");
    }
    return data;
  }

  const canvas = document.getElementById("pdf-canvas");
  const ctx = canvas.getContext("2d");
  const textLayerDiv = document.getElementById("pdf-text-layer");
  const pageContainer = document.getElementById("pdf-page-container");
  const viewportEl = document.getElementById("reader-viewport");
  const loadingEl = document.getElementById("reader-loading");
  const pageInput = document.getElementById("input-page-num");
  const totalPagesLabel = document.getElementById("label-total-pages");
  const zoomLabel = document.getElementById("label-zoom");
  const progressFill = document.getElementById("reader-progress-fill");
  const progressText = document.getElementById("reader-progress-text");
  const saveStatus = document.getElementById("reader-save-status");
  const pagePillsEl = document.getElementById("reader-page-pills");

  let pdfDoc = null;
  let currentPage = cfg.initialPage;
  let totalPages = parseInt(root.dataset.totalPages || "1", 10) || 1;
  let scale = 1.25;
  let rendering = false;
  let pendingPage = null;
  let saveTimer = null;
  let sessionStartTs = Date.now();
  let currentPageText = "";

  const audioStatusEl = document.getElementById("audio-status-pill");
  const audioRateEl = document.getElementById("select-audio-rate");
  const bookLangMap = { KZ: "kk-KZ", RU: "ru-RU", EN: "en-US" };

  function stopAudio() {
    if ("speechSynthesis" in window) {
      window.speechSynthesis.cancel();
    }
    if (audioStatusEl) audioStatusEl.textContent = "";
  }

  const labelsEl = document.getElementById("reader-i18n-labels");
  const L = labelsEl ? JSON.parse(labelsEl.textContent) : {};

  function updateProgressUI(pageNum) {
    const pct = Math.round((pageNum / Math.max(1, totalPages)) * 100);
    pageInput.value = pageNum;
    totalPagesLabel.textContent = totalPages;
    progressFill.style.width = pct + "%";
    progressText.textContent = `${L.reader_page || "Page"} ${pageNum} ${L.home_of || "/"} ${totalPages} (${pct}%)`;
    zoomLabel.textContent = Math.round(scale * 100) + "%";

    pagePillsEl.querySelectorAll(".rail-page-btn").forEach((btn) => {
      btn.classList.toggle("active", parseInt(btn.dataset.page, 10) === pageNum);
    });
  }

  function scheduleSaveProgress(pageNum) {
    saveStatus.textContent = L.reader_saving || "Saving...";
    if (saveTimer) clearTimeout(saveTimer);
    saveTimer = setTimeout(async () => {
      const elapsedSec = Math.floor((Date.now() - sessionStartTs) / 1000);
      try {
        await postJson(cfg.progressUrl, {
          current_page: pageNum,
          total_pages: totalPages,
          duration_seconds: elapsedSec >= 15 ? elapsedSec : 0,
        });
        if (elapsedSec >= 15) {
          sessionStartTs = Date.now();
        }
        saveStatus.textContent = L.reader_saved || "Saved";
      } catch (err) {
        saveStatus.textContent = L.reader_save_failed || "Save failed";
      }
    }, 450);
  }

  async function renderPage(num) {
    if (!pdfDoc) return;
    rendering = true;
    try {
      const page = await pdfDoc.getPage(num);
      const viewport = page.getViewport({ scale });
      const outputScale = window.devicePixelRatio || 1;

      canvas.width = Math.floor(viewport.width * outputScale);
      canvas.height = Math.floor(viewport.height * outputScale);
      canvas.style.width = Math.floor(viewport.width) + "px";
      canvas.style.height = Math.floor(viewport.height) + "px";

      pageContainer.style.width = Math.floor(viewport.width) + "px";
      pageContainer.style.height = Math.floor(viewport.height) + "px";

      const renderContext = {
        canvasContext: ctx,
        viewport: viewport,
        transform: outputScale !== 1 ? [outputScale, 0, 0, outputScale, 0, 0] : null,
      };
      await page.render(renderContext).promise;

      // Render selectable text layer & cache real text for Audio Reading Mode
      textLayerDiv.replaceChildren();
      textLayerDiv.style.setProperty("--scale-factor", scale);
      const textContent = await page.getTextContent();
      currentPageText = (textContent.items || [])
        .map((item) => item.str || "")
        .join(" ")
        .replace(/\s+/g, " ")
        .trim();
      pdfjsLib.renderTextLayer({
        textContentSource: textContent,
        container: textLayerDiv,
        viewport: viewport,
        textDivs: [],
      });

      loadingEl.style.display = "none";
      updateProgressUI(num);
      scheduleSaveProgress(num);
    } finally {
      rendering = false;
      if (pendingPage !== null) {
        const next = pendingPage;
        pendingPage = null;
        renderPage(next);
      }
    }
  }

  function queueRenderPage(num) {
    stopAudio();
    const clamped = Math.max(1, Math.min(num, totalPages));
    currentPage = clamped;
    if (rendering) {
      pendingPage = clamped;
    } else {
      renderPage(clamped);
    }
  }

  function buildPageRail() {
    pagePillsEl.replaceChildren();
    for (let p = 1; p <= totalPages; p++) {
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "rail-page-btn" + (p === currentPage ? " active" : "");
      btn.dataset.page = String(p);
      btn.textContent = "P. " + p;
      btn.addEventListener("click", () => queueRenderPage(p));
      pagePillsEl.appendChild(btn);
    }
  }

  // Load PDF document
  pdfjsLib
    .getDocument({ url: cfg.pdfUrl, withCredentials: true })
    .promise.then((doc) => {
      pdfDoc = doc;
      totalPages = doc.numPages;
      pageInput.max = String(totalPages);
      currentPage = Math.max(1, Math.min(cfg.initialPage, totalPages));
      buildPageRail();
      renderPage(currentPage);
    })
    .catch((err) => {
      loadingEl.textContent = "Failed to load PDF document: " + err.message;
    });

  // Audio Reading Mode controls (Web Speech Synthesis)
  const btnAudioPlay = document.getElementById("btn-audio-play");
  const btnAudioPause = document.getElementById("btn-audio-pause");
  const btnAudioStop = document.getElementById("btn-audio-stop");

  if (btnAudioPlay) {
    btnAudioPlay.addEventListener("click", () => {
      if (!("speechSynthesis" in window)) {
        alert(root.dataset.audioUnsupported || "Audio reading mode is not supported in this browser.");
        return;
      }
      if (window.speechSynthesis.paused) {
        window.speechSynthesis.resume();
        if (audioStatusEl) audioStatusEl.textContent = L.reader_audio_playing || "Playing...";
        return;
      }
      if (!currentPageText) {
        if (audioStatusEl) audioStatusEl.textContent = L.reader_audio_no_text || "No readable text on this page.";
        return;
      }
      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(currentPageText);
      utterance.lang = bookLangMap[root.dataset.bookLang] || "en-US";
      utterance.rate = parseFloat((audioRateEl && audioRateEl.value) || "1") || 1;
      utterance.onstart = () => {
        if (audioStatusEl) audioStatusEl.textContent = `${L.reader_audio_playing || "Playing..."} (${L.reader_page || "Page"} ${currentPage})`;
      };
      utterance.onend = () => {
        if (audioStatusEl) audioStatusEl.textContent = "";
      };
      utterance.onerror = () => {
        if (audioStatusEl) audioStatusEl.textContent = "";
      };
      window.speechSynthesis.speak(utterance);
    });
  }

  if (btnAudioPause) {
    btnAudioPause.addEventListener("click", () => {
      if ("speechSynthesis" in window && window.speechSynthesis.speaking) {
        window.speechSynthesis.pause();
        if (audioStatusEl) audioStatusEl.textContent = L.reader_audio_paused || "Paused";
      }
    });
  }

  if (btnAudioStop) {
    btnAudioStop.addEventListener("click", stopAudio);
  }

  window.addEventListener("beforeunload", stopAudio);
  window.addEventListener("pagehide", stopAudio);

  // Navigation controls
  document.getElementById("btn-prev-page").addEventListener("click", () => {
    if (currentPage > 1) queueRenderPage(currentPage - 1);
  });
  document.getElementById("btn-next-page").addEventListener("click", () => {
    if (currentPage < totalPages) queueRenderPage(currentPage + 1);
  });
  pageInput.addEventListener("change", () => {
    const val = parseInt(pageInput.value, 10);
    if (!isNaN(val)) queueRenderPage(val);
  });

  // Keyboard navigation (ignore when typing in inputs)
  document.addEventListener("keydown", (e) => {
    const tag = (e.target && e.target.tagName) || "";
    if (tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT") return;
    if (e.key === "ArrowLeft" && currentPage > 1) {
      queueRenderPage(currentPage - 1);
    } else if (e.key === "ArrowRight" && currentPage < totalPages) {
      queueRenderPage(currentPage + 1);
    }
  });

  // Zoom controls
  document.getElementById("btn-zoom-in").addEventListener("click", () => {
    scale = Math.min(2.25, +(scale + 0.25).toFixed(2));
    queueRenderPage(currentPage);
  });
  document.getElementById("btn-zoom-out").addEventListener("click", () => {
    scale = Math.max(0.75, +(scale - 0.25).toFixed(2));
    queueRenderPage(currentPage);
  });
  document.getElementById("btn-fit-width").addEventListener("click", async () => {
    if (!pdfDoc) return;
    const page = await pdfDoc.getPage(currentPage);
    const unscaled = page.getViewport({ scale: 1 });
    const avail = Math.max(320, viewportEl.clientWidth - 48);
    scale = Math.max(0.75, Math.min(2.25, +(avail / unscaled.width).toFixed(2)));
    queueRenderPage(currentPage);
  });

  // Reader surface theme & fullscreen
  document.getElementById("btn-reader-surface").addEventListener("click", () => {
    const next = root.dataset.readerSurface === "dark" ? "light" : "dark";
    root.dataset.readerSurface = next;
  });
  document.getElementById("btn-fullscreen").addEventListener("click", () => {
    if (!document.fullscreenElement) {
      root.requestFullscreen && root.requestFullscreen();
    } else {
      document.exitFullscreen && document.exitFullscreen();
    }
  });

  // Sidebar tabs
  root.querySelectorAll(".reader-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;
      root.querySelectorAll(".reader-tab").forEach((t) => t.classList.toggle("active", t === tab));
      root
        .querySelectorAll(".reader-tab-pane")
        .forEach((p) => p.classList.toggle("active", p.dataset.pane === target));
    });
  });

  // Delegate jump-to-page and delete actions inside sidebar
  root.addEventListener("click", async (e) => {
    const jumpBtn = e.target.closest("[data-jump-page]");
    if (jumpBtn) {
      const p = parseInt(jumpBtn.dataset.jumpPage, 10);
      if (!isNaN(p)) queueRenderPage(p);
      return;
    }

    const delNoteBtn = e.target.closest("[data-delete-note]");
    if (delNoteBtn) {
      const pk = delNoteBtn.dataset.deleteNote;
      const url = cfg.noteDeleteTemplate.replace("/0/", `/${pk}/`);
      try {
        await postJson(url, {});
        const card = root.querySelector(`[data-note-id="${pk}"]`);
        if (card) card.remove();
      } catch (err) {
        alert(err.message);
      }
      return;
    }

    const delHlBtn = e.target.closest("[data-delete-highlight]");
    if (delHlBtn) {
      const pk = delHlBtn.dataset.deleteHighlight;
      const url = cfg.highlightDeleteTemplate.replace("/0/", `/${pk}/`);
      try {
        await postJson(url, {});
        const card = root.querySelector(`[data-highlight-id="${pk}"]`);
        if (card) card.remove();
      } catch (err) {
        alert(err.message);
      }
    }
  });

  // Bookmarks toggle
  document.getElementById("form-bookmark-toggle").addEventListener("submit", async (e) => {
    e.preventDefault();
    const labelInput = document.getElementById("input-bookmark-label");
    try {
      const data = await postJson(cfg.bookmarkToggleUrl, {
        book_slug: cfg.bookSlug,
        page_number: currentPage,
        label: labelInput.value.trim(),
      });
      const list = document.getElementById("bookmarks-list");
      const empty = list.querySelector("[data-empty-bookmarks]");
      if (empty) empty.remove();

      if (data.bookmarked && data.bookmark) {
        const div = document.createElement("div");
        div.className = "side-item";
        div.dataset.bookmarkPage = String(data.bookmark.page_number);
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "side-item-jump";
        btn.dataset.jumpPage = String(data.bookmark.page_number);
        const strong = document.createElement("strong");
        strong.textContent = `${L.reader_page || "Page"} ${data.bookmark.page_number}`;
        const span = document.createElement("span");
        span.textContent = data.bookmark.label;
        btn.append(strong, span);
        div.appendChild(btn);
        list.prepend(div);
        labelInput.value = "";
      } else {
        const existing = list.querySelector(`[data-bookmark-page="${data.page_number}"]`);
        if (existing) existing.remove();
      }
    } catch (err) {
      alert(err.message);
    }
  });

  // Create Note
  document.getElementById("form-note-create").addEventListener("submit", async (e) => {
    e.preventDefault();
    const titleEl = document.getElementById("input-note-title");
    const contentEl = document.getElementById("input-note-content");
    try {
      const data = await postJson(cfg.noteCreateUrl, {
        book_slug: cfg.bookSlug,
        page_number: currentPage,
        title: titleEl.value.trim(),
        content: contentEl.value.trim(),
      });
      const list = document.getElementById("notes-list");
      const empty = list.querySelector("[data-empty-notes]");
      if (empty) empty.remove();

      const n = data.note;
      const div = document.createElement("div");
      div.className = "side-item";
      div.dataset.noteId = String(n.id);
      const top = document.createElement("div");
      top.className = "side-item-top";
      const strong = document.createElement("strong");
      strong.textContent = n.title;
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "side-delete-btn";
      delBtn.dataset.deleteNote = String(n.id);
      delBtn.title = L.col_delete || "Delete";
      delBtn.textContent = "\u00d7";
      top.append(strong, delBtn);
      const bodyP = document.createElement("p");
      bodyP.className = "side-item-text";
      bodyP.textContent = n.content;
      const jumpBtn = document.createElement("button");
      jumpBtn.type = "button";
      jumpBtn.className = "side-page-link";
      jumpBtn.dataset.jumpPage = String(n.page_number);
      jumpBtn.textContent = `${L.reader_page || "Page"} ${n.page_number}`;
      div.append(top, bodyP, jumpBtn);
      list.prepend(div);
      titleEl.value = "";
      contentEl.value = "";
    } catch (err) {
      alert(err.message);
    }
  });

  // Capture text selection for Highlight
  document.getElementById("btn-capture-selection").addEventListener("click", () => {
    const sel = window.getSelection ? window.getSelection().toString().trim() : "";
    if (!sel) {
      alert(L.reader_select_first || "Select a passage directly on the PDF page first.");
      return;
    }
    document.getElementById("input-highlight-text").value = sel;
  });

  // Create Highlight
  document.getElementById("form-highlight-create").addEventListener("submit", async (e) => {
    e.preventDefault();
    const textEl = document.getElementById("input-highlight-text");
    const colorEl = document.getElementById("input-highlight-color");
    const noteEl = document.getElementById("input-highlight-note");
    try {
      const data = await postJson(cfg.highlightCreateUrl, {
        book_slug: cfg.bookSlug,
        page_number: currentPage,
        selected_text: textEl.value.trim(),
        color: colorEl.value,
        note_text: noteEl.value.trim(),
      });
      const list = document.getElementById("highlights-list");
      const empty = list.querySelector("[data-empty-highlights]");
      if (empty) empty.remove();

      const hl = data.highlight;
      const div = document.createElement("div");
      div.className = `side-item hl-${hl.color}`;
      div.dataset.highlightId = String(hl.id);
      const top = document.createElement("div");
      top.className = "side-item-top";
      const pageBtn = document.createElement("button");
      pageBtn.type = "button";
      pageBtn.className = "side-page-link";
      pageBtn.dataset.jumpPage = String(hl.page_number);
      pageBtn.textContent = `${L.reader_page || "Page"} ${hl.page_number}`;
      const delBtn = document.createElement("button");
      delBtn.type = "button";
      delBtn.className = "side-delete-btn";
      delBtn.dataset.deleteHighlight = String(hl.id);
      delBtn.title = L.col_delete || "Delete";
      delBtn.textContent = "\u00d7";
      top.append(pageBtn, delBtn);
      const quoteP = document.createElement("p");
      quoteP.className = "side-item-quote";
      quoteP.textContent = `"${hl.selected_text}"`;
      div.append(top, quoteP);
      if (hl.note_text) {
        const p = document.createElement("p");
        p.className = "side-item-text";
        p.textContent = hl.note_text;
        div.appendChild(p);
      }
      list.prepend(div);
      textEl.value = "";
      noteEl.value = "";
    } catch (err) {
      alert(err.message);
    }
  });
})();
