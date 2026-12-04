(() => {
  const apiBase = () => (window.DOCINTEL_API_BASE || "").replace(/\/$/, "");
  const UPLOAD_MS = 2500;
  const SPLASH = { orbitMs: 2800, absorbMs: 1200, morphMs: 2000, holdMs: 1100 };
  const ANALYZE_MIN_MS = 1200;
  const LURE_LINES = [
    "Ponyo here — ask about termination…",
    "What’s the liability cap?",
    "Who can assign this agreement?",
    "Is there a notice period?",
    "Your unpaid lawyer is standing by.",
  ];
  const ANALYZE_PHRASES = [
    "Reading pages…",
    "Mapping document structure…",
    "Extracting clauses…",
    "Classifying obligations…",
    "Verifying facts…",
    "Cross-checking mentions…",
    "Preparing your report…",
  ];
  const TUTORIAL = [
    {
      title: "Open recent documents",
      copy: "The menu slides in your recent contracts and lets you start a fresh analysis anytime.",
    },
    {
      title: "Drop a contract",
      copy: "Upload a PDF, DOCX, TXT, or image. We’ll hold the file while a short polish pass runs.",
    },
    {
      title: "Submit to analyze",
      copy: "When Submit appears, send the document. Watch the lab extract clauses and verify facts.",
    },
    {
      title: "Ask Ponyo",
      copy: "Ponyo — the unpaid lawyer — lives on the right. She answers from your contract in plain English.",
    },
  ];

  const els = {
    splash: document.getElementById("splash"),
    splashSkip: document.getElementById("splashSkip"),
    splashProgressFill: document.getElementById("splashProgressFill"),
    app: document.getElementById("app"),
    menuBtn: document.getElementById("menuBtn"),
    homeMark: document.getElementById("homeMark"),
    drawer: document.getElementById("drawer"),
    drawerBackdrop: document.getElementById("drawerBackdrop"),
    drawerClose: document.getElementById("drawerClose"),
    newAnalysisBtn: document.getElementById("newAnalysisBtn"),
    helpBtn: document.getElementById("helpBtn"),
    stageUpload: document.getElementById("stageUpload"),
    stageResults: document.getElementById("stageResults"),
    dropzone: document.getElementById("dropzone"),
    fileInput: document.getElementById("fileInput"),
    fileName: document.getElementById("fileName"),
    uploadProgress: document.getElementById("uploadProgress"),
    progressLabel: document.getElementById("progressLabel"),
    progressPct: document.getElementById("progressPct"),
    progressBar: document.getElementById("progressBar"),
    progressFill: document.getElementById("progressFill"),
    ingestBtn: document.getElementById("ingestBtn"),
    documentType: document.getElementById("documentType"),
    ocrLanguage: document.getElementById("ocrLanguage"),
    forceOcr: document.getElementById("forceOcr"),
    ingestFeedback: document.getElementById("ingestFeedback"),
    refreshDocsBtn: document.getElementById("refreshDocsBtn"),
    docList: document.getElementById("docList"),
    documentId: document.getElementById("documentId"),
    resultsTitle: document.getElementById("resultsTitle"),
    analyzeAnotherBtn: document.getElementById("analyzeAnotherBtn"),
    downloadReportBtn: document.getElementById("downloadReportBtn"),
    question: document.getElementById("question"),
    askBtn: document.getElementById("askBtn"),
    askFeedback: document.getElementById("askFeedback"),
    overviewEmpty: document.getElementById("overviewEmpty"),
    overviewBody: document.getElementById("overviewBody"),
    overviewLead: document.getElementById("overviewLead"),
    statGrid: document.getElementById("statGrid"),
    pipelineKv: document.getElementById("pipelineKv"),
    pipelineFab: document.getElementById("pipelineFab"),
    pipelineModal: document.getElementById("pipelineModal"),
    pipelineScrim: document.getElementById("pipelineScrim"),
    pipelineClose: document.getElementById("pipelineClose"),
    clauseChips: document.getElementById("clauseChips"),
    clausesEmpty: document.getElementById("clausesEmpty"),
    clausesBody: document.getElementById("clausesBody"),
    answerCard: document.getElementById("answerCard"),
    answerText: document.getElementById("answerText"),
    answerMeta: document.getElementById("answerMeta"),
    agentWrap: document.getElementById("agentWrap"),
    agentSubs: document.getElementById("agentSubs"),
    agentTrace: document.getElementById("agentTrace"),
    factTable: document.getElementById("factTable"),
    sourcesWrap: document.getElementById("sourcesWrap"),
    sourcesList: document.getElementById("sourcesList"),
    assistant: document.getElementById("assistant"),
    assistantToggle: document.getElementById("assistantToggle"),
    assistantFab: document.getElementById("assistantFab"),
    bot: document.getElementById("bot"),
    botLure: document.getElementById("botLure"),
    chatThread: document.getElementById("chatThread"),
    chatEmpty: document.getElementById("chatEmpty"),
    aiHero: document.getElementById("aiHero"),
    mascotRow: document.getElementById("mascotRow"),
    chatProgress: document.getElementById("chatProgress"),
    chatProgressLabel: document.getElementById("chatProgressLabel"),
    askForm: document.getElementById("askForm"),
    assistantBody: document.getElementById("assistantBody"),
    suggestionRow: document.getElementById("suggestionRow"),
    tutorial: document.getElementById("tutorial"),
    tutorialStepLabel: document.getElementById("tutorialStepLabel"),
    tutorialTitle: document.getElementById("tutorialTitle"),
    tutorialCopy: document.getElementById("tutorialCopy"),
    tutorialSkip: document.getElementById("tutorialSkip"),
    tutorialNext: document.getElementById("tutorialNext"),
    analyzeOverlay: document.getElementById("analyzeOverlay"),
    analyzePhrase: document.getElementById("analyzePhrase"),
  };

  let selectedFile = null;
  let latestAnalysis = null;
  let stage = "splash";
  let tutorialIndex = 0;
  let uploadTimer = null;
  let splashTimers = [];
  let lureTimer = null;
  let analyzePhraseTimer = null;
  let reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function setLive(el, message, kind = "") {
    if (!el) return;
    el.textContent = message || "";
    el.classList.remove("is-ok", "is-error");
    if (kind === "ok") el.classList.add("is-ok");
    if (kind === "error") el.classList.add("is-error");
  }

  function setBotsLuring(on) {
    if (els.bot) els.bot.classList.toggle("is-luring", !!on);
  }

  function setChatStarted(on) {
    els.aiHero?.classList.toggle("chat-started", !!on);
    els.mascotRow?.classList.toggle("compact", !!on);
    if (els.chatEmpty) els.chatEmpty.hidden = !!on;
    if (els.chatThread) els.chatThread.hidden = !on;
  }

  function hideChatEmpty() {
    setChatStarted(true);
  }

  function resetChat() {
    if (!els.chatThread) return;
    els.chatThread.innerHTML = "";
    if (els.chatProgress) els.chatProgress.hidden = true;
    setChatStarted(false);
  }

  function scrollChatToEnd() {
    if (!els.chatThread) return;
    requestAnimationFrame(() => {
      els.chatThread.scrollTop = els.chatThread.scrollHeight;
    });
  }

  function autosizeComposer() {
    const ta = els.question;
    if (!ta) return;
    ta.style.height = "auto";
    ta.style.height = `${Math.max(36, Math.min(ta.scrollHeight, 96))}px`;
  }

  function appendUserMessage(text) {
    hideChatEmpty();
    const row = document.createElement("div");
    row.className = "bubble user";
    row.textContent = text;
    els.chatThread.appendChild(row);
    scrollChatToEnd();
  }

  function appendTyping() {
    hideChatEmpty();
    if (els.chatProgress) {
      els.chatProgress.hidden = false;
      if (els.chatProgressLabel) els.chatProgressLabel.textContent = "Ponyo is thinking…";
    }
    const row = document.createElement("div");
    row.className = "typing";
    row.dataset.typing = "1";
    row.setAttribute("aria-label", "Ponyo is thinking");
    row.innerHTML = `<i></i><i></i><i></i>`;
    els.chatThread.appendChild(row);
    scrollChatToEnd();
    return row;
  }

  function appendAssistantMessage(result) {
    if (els.chatProgress) els.chatProgress.hidden = true;
    const trace = result.agent_trace || [];
    const sources = result.sources || [];
    let details = "";
    if (trace.length || sources.length) {
      const traceHtml = trace.length
        ? `<details class="msg-details"><summary>Reasoning</summary><ol>${trace
            .map((t) => {
              const tag = t.decision ? ` [${escapeHtml(t.decision)}]` : "";
              const q = t.query ? ` — “${escapeHtml(t.query)}”` : "";
              const h = t.hits != null ? ` (${t.hits} hits)` : "";
              return `<li><b>${escapeHtml(t.action)}</b>${tag}: ${escapeHtml(t.detail || "")}${q}${h}</li>`;
            })
            .join("")}</ol></details>`
        : "";
      const sourcesHtml = sources.length
        ? `<details class="msg-details"><summary>Sources (${sources.length})</summary>${sources
            .map(
              (s, i) => `<article class="msg-source">
            <h4>[${i + 1}] p.${s.page_start ?? "?"} · ${escapeHtml(s.section_title || s.chunk_title || "section")}</h4>
            <p class="meta">score ${Number(s.score || 0).toFixed(3)}${s.clause_label ? ` · ${escapeHtml(s.clause_label)}` : ""}</p>
            <pre>${escapeHtml(s.chunk_text || "")}</pre>
          </article>`
            )
            .join("")}</details>`
        : "";
      details = traceHtml + sourcesHtml;
    }

    const row = document.createElement("div");
    row.className = "bubble bot";
    row.innerHTML = `<div class="prose">${formatChatMarkdown(result.answer || "")}</div>${details}`;
    els.chatThread.appendChild(row);
    scrollChatToEnd();
  }

  /** Lightweight Markdown → safe HTML for assistant bubbles. */
  function formatChatMarkdown(raw) {
    const text = String(raw ?? "").replace(/\r\n/g, "\n").trim();
    if (!text) return "";

    const lines = text.split("\n");
    const blocks = [];
    let para = [];
    let list = null; // { ordered: bool, items: string[] }

    const flushPara = () => {
      if (!para.length) return;
      const body = para.join(" ").trim();
      if (body) blocks.push({ type: "p", text: body });
      para = [];
    };
    const flushList = () => {
      if (!list) return;
      blocks.push(list);
      list = null;
    };

    for (const line of lines) {
      const trimmed = line.trim();
      if (!trimmed) {
        flushPara();
        flushList();
        continue;
      }
      const bullet = trimmed.match(/^[-*•]\s+(.+)$/);
      const numbered = trimmed.match(/^\d+[.)]\s+(.+)$/);
      if (bullet || numbered) {
        flushPara();
        const ordered = !!numbered;
        const item = (bullet || numbered)[1];
        if (!list || list.ordered !== ordered) {
          flushList();
          list = { type: "list", ordered, items: [] };
        }
        list.items.push(item);
        continue;
      }
      flushList();
      para.push(trimmed);
    }
    flushPara();
    flushList();

    return blocks
      .map((b) => {
        if (b.type === "p") return `<p>${inlineMarkdown(b.text)}</p>`;
        const tag = b.ordered ? "ol" : "ul";
        const items = b.items.map((item) => `<li>${inlineMarkdown(item)}</li>`).join("");
        return `<${tag}>${items}</${tag}>`;
      })
      .join("");
  }

  function inlineMarkdown(text) {
    let html = escapeHtml(text);
    // Bold then italic (avoid eating bold markers)
    html = html.replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
    html = html.replace(/(^|[^*])\*([^*\n]+?)\*(?!\*)/g, "$1<em>$2</em>");
    html = html.replace(/`([^`]+?)`/g, "<code>$1</code>");
    // Citation chips [1], [2]
    html = html.replace(/\[(\d+)\]/g, '<span class="cite">[$1]</span>');
    return html;
  }

  async function api(path, options = {}) {
    const res = await fetch(`${apiBase()}${path}`, options);
    const text = await res.text();
    let data = null;
    try {
      data = text ? JSON.parse(text) : null;
    } catch {
      data = { detail: text };
    }
    if (!res.ok) {
      const detail = data?.detail;
      const msg = typeof detail === "string"
        ? detail
        : Array.isArray(detail)
          ? detail.map((d) => d.msg || JSON.stringify(d)).join("; ")
          : res.statusText;
      throw new Error(msg || `Request failed (${res.status})`);
    }
    return data;
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  function setStage(next) {
    stage = next;
    const upload = next === "idle_upload" || next === "uploading" || next === "ready_submit";
    els.stageUpload.hidden = !upload;
    els.stageResults.hidden = next !== "results";
    if (next === "results") {
      startLure();
      setBotsLuring(true);
    } else {
      stopLure();
      setBotsLuring(false);
    }
  }

  function clearSplashTimers() {
    splashTimers.forEach((id) => clearTimeout(id));
    splashTimers = [];
  }

  function splashAfter(ms, fn) {
    splashTimers.push(setTimeout(fn, ms));
  }

  function setSplashProgress(pct) {
    if (els.splashProgressFill) els.splashProgressFill.style.width = `${pct}%`;
  }

  function setSplashPhase(phase) {
    if (phase === "phase-absorb") {
      els.splash.classList.add("phase-absorb");
      return;
    }
    els.splash.classList.remove("phase-orbit", "phase-absorb", "phase-morph");
    if (phase) els.splash.classList.add(phase);
  }

  function finishSplash() {
    clearSplashTimers();
    setSplashProgress(100);
    els.splash.classList.add("is-done");
    els.app.hidden = false;
    els.assistantBody?.classList.add("shell-ready");
    setTimeout(() => {
      els.splash.hidden = true;
    }, reducedMotion ? 0 : 560);
    setStage("idle_upload");
    if (!sessionStorage.getItem("docintel_tutorial_seen")) openTutorial(0);
  }

  function startSplash() {
    clearSplashTimers();
    if (reducedMotion) {
      setSplashPhase("phase-morph");
      setSplashProgress(100);
      splashAfter(700, finishSplash);
      return;
    }
    const total = SPLASH.orbitMs + SPLASH.absorbMs + SPLASH.morphMs + SPLASH.holdMs;
    setSplashProgress(0);
    setSplashPhase("phase-orbit");
    requestAnimationFrame(() => setSplashProgress(22));
    splashAfter(SPLASH.orbitMs, () => {
      setSplashPhase("phase-absorb");
      setSplashProgress(52);
    });
    splashAfter(SPLASH.orbitMs + SPLASH.absorbMs, () => {
      setSplashPhase("phase-morph");
      setSplashProgress(82);
    });
    splashAfter(SPLASH.orbitMs + SPLASH.absorbMs + SPLASH.morphMs, () => setSplashProgress(100));
    splashAfter(total, finishSplash);
  }

  function openTutorial(index = 0) {
    tutorialIndex = index;
    renderTutorial();
    els.tutorial.hidden = false;
  }

  function closeTutorial(markSeen = true) {
    els.tutorial.hidden = true;
    if (markSeen) sessionStorage.setItem("docintel_tutorial_seen", "1");
  }

  function renderTutorial() {
    const step = TUTORIAL[tutorialIndex];
    els.tutorialStepLabel.textContent = `Step ${tutorialIndex + 1} of ${TUTORIAL.length}`;
    els.tutorialTitle.textContent = step.title;
    els.tutorialCopy.textContent = step.copy;
    els.tutorialNext.textContent = tutorialIndex === TUTORIAL.length - 1 ? "Got it" : "Next";
  }

  function openDrawer() {
    els.drawer.hidden = false;
    els.drawerBackdrop.hidden = false;
    els.drawer.classList.add("is-mounted");
    els.app?.classList.add("drawer-open");
    requestAnimationFrame(() => {
      els.drawer.classList.add("is-open");
      els.drawerBackdrop.classList.add("is-open");
    });
    els.menuBtn.setAttribute("aria-expanded", "true");
  }

  function closeDrawer() {
    els.drawer.classList.remove("is-open");
    els.drawerBackdrop.classList.remove("is-open");
    els.app?.classList.remove("drawer-open");
    els.menuBtn.setAttribute("aria-expanded", "false");
    setTimeout(() => {
      if (!els.drawer.classList.contains("is-open")) {
        els.drawerBackdrop.hidden = true;
        els.drawer.classList.remove("is-mounted");
        els.drawer.hidden = true;
      }
    }, 320);
  }

  function startLure() {
    stopLure();
    if (!els.botLure) return;
    let i = 0;
    const tick = () => {
      els.botLure.classList.add("is-swap");
      setTimeout(() => {
        els.botLure.textContent = LURE_LINES[i % LURE_LINES.length];
        els.botLure.classList.remove("is-swap");
        i += 1;
      }, 280);
    };
    tick();
    lureTimer = setInterval(tick, 3200);
  }

  function stopLure() {
    if (lureTimer) {
      clearInterval(lureTimer);
      lureTimer = null;
    }
  }

  function resetUploadUi() {
    selectedFile = null;
    els.fileInput.value = "";
    els.fileName.textContent = "Click to upload or drag and drop";
    els.uploadProgress.hidden = true;
    els.progressFill.style.width = "0%";
    els.progressPct.textContent = "0%";
    els.progressBar.setAttribute("aria-valuenow", "0");
    els.ingestBtn.hidden = true;
    els.ingestBtn.disabled = true;
    setLive(els.ingestFeedback, "");
    if (uploadTimer) {
      clearInterval(uploadTimer);
      uploadTimer = null;
    }
  }

  function startUploadProgress(file) {
    selectedFile = file;
    els.fileName.textContent = file.name;
    els.uploadProgress.hidden = false;
    els.ingestBtn.hidden = true;
    els.ingestBtn.disabled = true;
    setLive(els.ingestFeedback, "");
    setStage("uploading");
    const start = performance.now();
    els.progressLabel.textContent = `Securing ${file.name}`;
    if (uploadTimer) clearInterval(uploadTimer);
    const tick = () => {
      const t = Math.min(1, (performance.now() - start) / UPLOAD_MS);
      const eased = 1 - Math.pow(1 - t, 3);
      const pct = Math.round(eased * 100);
      els.progressFill.style.width = `${pct}%`;
      els.progressPct.textContent = `${pct}%`;
      els.progressBar.setAttribute("aria-valuenow", String(pct));
      if (t < 0.35) els.progressLabel.textContent = "Reading file signature…";
      else if (t < 0.7) els.progressLabel.textContent = "Staging for analysis…";
      else els.progressLabel.textContent = "Ready to submit";
      if (t >= 1) {
        clearInterval(uploadTimer);
        uploadTimer = null;
        els.ingestBtn.hidden = false;
        els.ingestBtn.disabled = false;
        setStage("ready_submit");
        setLive(els.ingestFeedback, "File ready — hit Submit to analyze.", "ok");
      }
    };
    tick();
    uploadTimer = setInterval(tick, 32);
  }

  function showAnalyzeTheater() {
    els.analyzeOverlay.hidden = false;
    let i = 0;
    els.analyzePhrase.textContent = ANALYZE_PHRASES[0];
    if (analyzePhraseTimer) clearInterval(analyzePhraseTimer);
    analyzePhraseTimer = setInterval(() => {
      i = (i + 1) % ANALYZE_PHRASES.length;
      els.analyzePhrase.textContent = ANALYZE_PHRASES[i];
    }, 900);
  }

  function hideAnalyzeTheater() {
    els.analyzeOverlay.hidden = true;
    if (analyzePhraseTimer) {
      clearInterval(analyzePhraseTimer);
      analyzePhraseTimer = null;
    }
  }

  function switchTab(name) {
    document.querySelectorAll(".tab").forEach((tab) => {
      const active = tab.dataset.tab === name;
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
    });
    document.querySelectorAll(".pane").forEach((pane) => {
      const active = pane.id === `pane${name[0].toUpperCase()}${name.slice(1)}`;
      pane.classList.toggle("is-active", active);
      pane.hidden = !active;
    });
  }

  function goNewAnalysis() {
    resetUploadUi();
    setStage("idle_upload");
    closeDrawer();
    resetChat();
    setLive(els.askFeedback, "Enter to send · Shift+Enter for a new line");
    els.documentId.value = "";
  }

  function bindUpload() {
    els.fileInput.addEventListener("change", () => {
      const file = els.fileInput.files?.[0];
      if (file) startUploadProgress(file);
    });
    ["dragenter", "dragover"].forEach((evt) => {
      els.dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        els.dropzone.classList.add("dragover");
      });
    });
    ["dragleave", "drop"].forEach((evt) => {
      els.dropzone.addEventListener(evt, (e) => {
        e.preventDefault();
        els.dropzone.classList.remove("dragover");
      });
    });
    els.dropzone.addEventListener("drop", (e) => {
      const file = e.dataTransfer?.files?.[0];
      if (file) startUploadProgress(file);
    });
  }

  async function ingest() {
    if (!selectedFile) {
      setLive(els.ingestFeedback, "Choose a file first.", "error");
      return;
    }
    els.ingestBtn.disabled = true;
    setStage("analyzing");
    showAnalyzeTheater();
    const started = performance.now();
    const form = new FormData();
    form.append("file", selectedFile, selectedFile.name);
    form.append("document_type", els.documentType.value);
    form.append("force_ocr", els.forceOcr.checked ? "true" : "false");
    form.append("ocr_language", els.ocrLanguage.value);
    try {
      const result = await api("/documents/ingest", { method: "POST", body: form });
      const wait = Math.max(0, ANALYZE_MIN_MS - (performance.now() - started));
      if (wait) await new Promise((r) => setTimeout(r, wait));
      els.documentId.value = result.document?.id || "";
      renderAnalysisFromIngest(result);
      await loadDocuments(result.document?.id);
      els.resultsTitle.textContent = result.document?.filename || selectedFile.name || "Document ready";
      hideAnalyzeTheater();
      setStage("results");
      switchTab("overview");
      setLive(els.ingestFeedback, "", "ok");
    } catch (err) {
      hideAnalyzeTheater();
      setStage("ready_submit");
      els.ingestBtn.disabled = false;
      setLive(els.ingestFeedback, `${err.message} Check the file and try again.`, "error");
    }
  }

  function renderAnalysisFromIngest(result) {
    latestAnalysis = {
      overview: result.overview || result.message || "",
      pages_processed: result.pages_processed || 0,
      chunks_created: result.chunks_created || 0,
      languages: result.languages || result.document?.languages || [],
      extraction_methods: result.extraction_methods || [],
      clauses_found: result.clauses_found || [],
      clauses: result.clauses || [],
      facts: result.facts || [],
      pipeline: result.pipeline || null,
      document: result.document || null,
    };
    renderOverview(latestAnalysis);
    renderClauses(latestAnalysis.clauses || []);
  }

  function relationLabel(rel) {
    const map = {
      primary: "primary",
      corroboration: "cross-checked",
      different_scenario: "other scenario",
      different_obligation: "other obligation",
      different_party: "other party/role",
      different_tier: "other tier",
      different_period: "other period",
      duplicate: "duplicate",
      true_contradiction: "true contradiction",
      unresolved: "unresolved",
    };
    return map[rel] || rel || "verbatim";
  }

  function factBadge(f) {
    const bits = [];
    if (f.tier) bits.push(`<span class="badge">${escapeHtml(f.tier)}</span>`);
    if (f.role) bits.push(`<span class="badge">${escapeHtml(f.role)}</span>`);
    if (f.scenario) bits.push(`<span class="badge" title="${escapeHtml(f.scenario)}">${escapeHtml(String(f.scenario).slice(0, 28))}</span>`);
    if (f.conflicts?.length) {
      const alts = f.conflicts.map((c) => `${c.value} (p.${c.page}, ${c.relation || "conflict"})`).join("; ");
      bits.push(`<span class="badge warn" title="${escapeHtml(alts)}">true contradiction</span>`);
    } else if (f.related?.length) {
      const alts = f.related.map((c) => `${c.value} · ${relationLabel(c.relation)} · p.${c.page}`).join("; ");
      bits.push(`<span class="badge" title="${escapeHtml(alts)}">${f.related.length} related</span>`);
    }
    if (f.corroborated_by?.length) {
      const refs = f.corroborated_by.map((c) => `p.${c.page} ${c.section || ""}`).join("; ");
      bits.push(`<span class="badge ok" title="${escapeHtml(refs)}">cross-checked</span>`);
    }
    if (f.method === "llm_verified") bits.push(`<span class="badge">LLM · quote verified</span>`);
    if (f.method === "structured") bits.push(`<span class="badge ok">structured</span>`);
    if (!bits.length) bits.push(`<span class="badge">verbatim</span>`);
    return bits.join(" ");
  }

  function renderFactRows(facts) {
    if (!facts?.length) return `<p class="muted">No verified facts.</p>`;
    return `<table class="facts">
      <thead><tr><th>Field</th><th>Value</th><th>Page</th><th>Context</th></tr></thead>
      <tbody>${facts
        .map(
          (f) => `<tr>
            <td>${escapeHtml(f.label)}</td>
            <td><b>${escapeHtml(f.value)}</b><div class="evidence">“${escapeHtml(f.evidence)}”</div></td>
            <td>${escapeHtml(f.page ?? "?")}</td>
            <td>${factBadge(f)}</td>
          </tr>`
        )
        .join("")}</tbody></table>`;
  }

  function renderOverview(data) {
    const has = data && (data.pages_processed || data.clauses?.length || data.overview);
    els.overviewEmpty.hidden = !!has;
    els.overviewBody.hidden = !has;
    if (!has) return;
    els.overviewLead.textContent = data.overview || "Document indexed.";
    const stats = [
      ["Pages", data.pages_processed ?? 0],
      ["Chunks", data.chunks_created ?? 0],
      ["Clause types", (data.clauses_found || data.clauses || []).length],
      ["Languages", (data.languages || []).length || 1],
    ];
    els.statGrid.innerHTML = stats
      .map(([label, value]) => `<div class="stat"><b>${escapeHtml(value)}</b><span>${escapeHtml(label)}</span></div>`)
      .join("");
    const pipe = data.pipeline || {};
    const rows = [
      ["Embedding", `${pipe.embedding_provider || "—"} / ${pipe.embedding_model || "—"}`],
      ["LLM", pipe.llm_configured ? (pipe.llm_model || "configured") : "not configured"],
      ["Chunking", pipe.chunking || "hierarchical"],
      ["Classifier", pipe.classifier || "clause classifier"],
      ["OCR / extract", (data.extraction_methods || []).join(", ") || pipe.ocr_provider || "native"],
      ["Languages", (data.languages || []).join(", ") || "—"],
    ];
    els.pipelineKv.innerHTML = rows
      .map(([k, v]) => `<dt>${escapeHtml(k)}</dt><dd translate="no">${escapeHtml(v)}</dd>`)
      .join("");
    const chips = data.clauses_found?.length
      ? data.clauses_found
      : (data.clauses || []).map((c) => c.clause_type);
    els.clauseChips.innerHTML = chips.length
      ? chips.map((c) => `<span class="chip ready">${escapeHtml(String(c).replaceAll("_", " "))}</span>`).join("")
      : `<span class="chip">none detected</span>`;
    if (els.factTable) els.factTable.innerHTML = renderFactRows(data.facts || []);
  }

  function clauseTone(type) {
    const key = String(type || "other").toLowerCase();
    const map = {
      termination: "tone-red",
      payment: "tone-green",
      liability: "tone-amber",
      indemnification: "tone-amber",
      confidentiality: "tone-blue",
      intellectual_property: "tone-blue",
      governing_law: "tone-slate",
      dispute_resolution: "tone-slate",
      warranty: "tone-teal",
      renewal: "tone-teal",
      obligations: "tone-navy",
      notices: "tone-navy",
    };
    return map[key] || "tone-navy";
  }

  function renderClauses(clauses) {
    const list = clauses || [];
    els.clausesEmpty.hidden = list.length > 0;
    els.clausesBody.innerHTML = "";
    if (list.length) {
      const intro = document.createElement("div");
      intro.className = "clauses-intro";
      intro.innerHTML = `<p class="clauses-count"><b>${list.length}</b> clause${list.length === 1 ? "" : "s"} found</p>
        <p class="clauses-hint">Skim the plain-English takeaway. Open original text only when you need the exact wording.</p>`;
      els.clausesBody.appendChild(intro);
    }
    list.forEach((c, idx) => {
      const fields = c.extracted_fields || {};
      const fieldHtml = c.facts?.length
        ? renderFactRows(c.facts)
        : Object.keys(fields).length
        ? Object.entries(fields)
            .map(([k, v]) => {
              const val = Array.isArray(v) ? v.join(", ") : typeof v === "object" ? JSON.stringify(v) : v;
              return `<span class="field"><em>${escapeHtml(k)}</em><b>${escapeHtml(val)}</b></span>`;
            })
            .join("")
        : "";
      const label = String(c.clause_type || "other").replaceAll("_", " ");
      const section = c.section_title ? escapeHtml(c.section_title) : "";
      const confPct = c.confidence == null ? null : Math.round(Number(c.confidence) * 100);
      const pageLabel =
        c.page_start != null && c.page_end != null && c.page_start !== c.page_end
          ? `Pages ${c.page_start}–${c.page_end}`
          : `Page ${c.page_start ?? c.page_end ?? "?"}`;
      const original = (c.original_excerpt || "").trim();
      const summary = (c.plain_summary || "").trim() || "No plain-English summary for this clause.";
      const article = document.createElement("article");
      article.className = `clause ${clauseTone(c.clause_type)}`;
      article.innerHTML = `
        <div class="clause-index" aria-hidden="true">${String(idx + 1).padStart(2, "0")}</div>
        <div class="clause-body">
          <div class="clause-head">
            <div class="clause-head-main">
              <p class="clause-eyebrow">Clause type</p>
              <h3>${escapeHtml(label)}</h3>
              <div class="clause-tags">
                <span class="clause-tag">${escapeHtml(pageLabel)}</span>
                ${section ? `<span class="clause-tag clause-tag-section">${section}</span>` : ""}
                ${confPct != null ? `<span class="clause-tag clause-tag-conf">${confPct}% match</span>` : ""}
              </div>
            </div>
            ${
              original
                ? `<button type="button" class="btn secondary clause-original-btn" aria-expanded="false">Show original info</button>`
                : ""
            }
          </div>
          <div class="clause-takeaway">
            <p class="clause-takeaway-label">What it means</p>
            <p class="clause-summary">${escapeHtml(summary)}</p>
          </div>
          ${fieldHtml ? `<div class="fields">${fieldHtml}</div>` : ""}
          ${
            original
              ? `<div class="clause-original" hidden>
              <h4>Original legal text</h4>
              <div class="box">${escapeHtml(original)}</div>
            </div>`
              : ""
          }
        </div>`;
      const toggle = article.querySelector(".clause-original-btn");
      const panel = article.querySelector(".clause-original");
      if (toggle && panel) {
        toggle.addEventListener("click", () => {
          const open = panel.hasAttribute("hidden");
          if (open) panel.removeAttribute("hidden");
          else panel.setAttribute("hidden", "");
          toggle.setAttribute("aria-expanded", open ? "true" : "false");
          toggle.textContent = open ? "Hide original info" : "Show original info";
        });
      }
      els.clausesBody.appendChild(article);
    });
  }

  function formatRelativeTime(value) {
    if (!value) return "";
    const then = new Date(value);
    if (Number.isNaN(then.getTime())) return "";
    const sec = Math.max(0, Math.round((Date.now() - then.getTime()) / 1000));
    if (sec < 45) return "just now";
    const min = Math.round(sec / 60);
    if (min < 60) return min === 1 ? "1 min ago" : `${min} mins ago`;
    const hr = Math.round(min / 60);
    if (hr < 24) return hr === 1 ? "1 hr ago" : `${hr} hrs ago`;
    const day = Math.round(hr / 24);
    if (day < 7) return day === 1 ? "1 day ago" : `${day} days ago`;
    const week = Math.round(day / 7);
    if (week < 5) return week === 1 ? "1 week ago" : `${week} weeks ago`;
    return then.toLocaleDateString(undefined, { day: "numeric", month: "short", year: then.getFullYear() !== new Date().getFullYear() ? "numeric" : undefined });
  }

  async function loadDocuments(activeId) {
    els.docList.innerHTML = `<li class="skeleton" aria-hidden="true"><div class="skel"></div><div class="skel" style="width:60%"></div></li>`;
    try {
      const docs = await api("/documents");
      els.docList.innerHTML = "";
      if (!docs.length) {
        els.docList.innerHTML = `<li class="muted drawer-empty">No recent documents yet.</li>`;
        return;
      }
      docs.forEach((doc) => {
        const li = document.createElement("li");
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "doc";
        btn.setAttribute("role", "option");
        btn.setAttribute("aria-selected", activeId && doc.id === activeId ? "true" : "false");
        const when = formatRelativeTime(doc.created_at);
        const absolute = doc.created_at ? new Date(doc.created_at).toLocaleString() : "";
        btn.title = absolute ? `${doc.filename || ""} · ${absolute}` : (doc.filename || "");
        btn.innerHTML = `<strong>${escapeHtml(doc.filename)}</strong>
          <small>${escapeHtml(doc.status)} · ${doc.page_count ?? 0} pages${when ? ` · <span class="doc-when">${escapeHtml(when)}</span>` : ""}</small>`;
        btn.addEventListener("click", async () => {
          els.documentId.value = doc.id;
          els.docList.querySelectorAll(".doc").forEach((n) => n.setAttribute("aria-selected", "false"));
          btn.setAttribute("aria-selected", "true");
          els.resultsTitle.textContent = doc.filename || "Document ready";
          closeDrawer();
          await loadClauseReport(doc.id);
          setStage("results");
          switchTab("overview");
        });
        li.appendChild(btn);
        els.docList.appendChild(li);
      });
    } catch (err) {
      els.docList.innerHTML = `<li class="muted drawer-empty">Could not load: ${escapeHtml(err.message)}</li>`;
    }
  }

  async function loadClauseReport(documentId) {
    setLive(els.askFeedback, "Loading clause report…");
    try {
      const result = await api(`/documents/${documentId}/clauses`);
      latestAnalysis = {
        overview: result.answer || "",
        pages_processed: result.pages_processed || result.document?.page_count || 0,
        chunks_created: result.chunks_created || 0,
        languages: result.languages || result.document?.languages || [],
        extraction_methods: result.extraction_methods || [],
        clauses_found: (result.clauses || []).map((c) => c.clause_type),
        clauses: result.clauses || [],
        facts: result.facts || [],
        pipeline: result.pipeline || null,
        document: result.document || null,
      };
      renderOverview(latestAnalysis);
      renderClauses(latestAnalysis.clauses);
      setLive(els.askFeedback, "Clause report ready.", "ok");
    } catch (err) {
      setLive(els.askFeedback, err.message, "error");
    }
  }

  async function ask() {
    const question = els.question.value.trim();
    const documentId = els.documentId.value.trim();
    if (!question) {
      setLive(els.askFeedback, "Type a question first.", "error");
      return;
    }
    els.askBtn.disabled = true;
    setBotsLuring(false);
    appendUserMessage(question);
    els.question.value = "";
    autosizeComposer();
    const typingRow = appendTyping();
    setLive(els.askFeedback, "Thinking…");
    try {
      const body = { question, include_clause_report: true };
      if (documentId) body.document_id = documentId;
      const result = await api("/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });
      typingRow.remove();
      appendAssistantMessage(result);

      if (result.clauses?.length) {
        latestAnalysis = {
          ...(latestAnalysis || {}),
          overview: latestAnalysis?.overview || result.answer,
          pages_processed: result.pages_processed || latestAnalysis?.pages_processed || 0,
          chunks_created: result.chunks_created || latestAnalysis?.chunks_created || 0,
          languages: result.languages || latestAnalysis?.languages || [],
          extraction_methods: result.extraction_methods || latestAnalysis?.extraction_methods || [],
          clauses_found: result.clauses.map((c) => c.clause_type),
          clauses: result.clauses,
          pipeline: result.pipeline || latestAnalysis?.pipeline || null,
          document: result.document || latestAnalysis?.document || null,
        };
        renderOverview(latestAnalysis);
        renderClauses(result.clauses);
      }
      setLive(els.askFeedback, "Enter to send · Shift+Enter for a new line");
      if (window.matchMedia("(max-width: 1024px)").matches) {
        els.assistant.classList.add("is-open-mobile");
      }
    } catch (err) {
      typingRow.remove();
      if (els.chatProgress) els.chatProgress.hidden = true;
      setLive(els.askFeedback, err.message, "error");
    } finally {
      els.askBtn.disabled = false;
      els.question.focus();
    }
  }

  els.splashSkip.addEventListener("click", finishSplash);
  function openPipelineModal() {
    if (!els.pipelineModal) return;
    els.pipelineModal.hidden = false;
    els.pipelineFab?.setAttribute("aria-expanded", "true");
    els.pipelineClose?.focus();
  }

  function closePipelineModal() {
    if (!els.pipelineModal || els.pipelineModal.hidden) return;
    els.pipelineModal.hidden = true;
    els.pipelineFab?.setAttribute("aria-expanded", "false");
    els.pipelineFab?.focus();
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (els.pipelineModal && !els.pipelineModal.hidden) closePipelineModal();
      else if (!els.tutorial.hidden) closeTutorial(true);
      else if (els.drawer.classList.contains("is-open")) closeDrawer();
      else if (stage === "splash") finishSplash();
    }
  });

  els.pipelineFab?.addEventListener("click", openPipelineModal);
  els.pipelineScrim?.addEventListener("click", closePipelineModal);
  els.pipelineClose?.addEventListener("click", closePipelineModal);

  els.menuBtn.addEventListener("click", () => {
    if (els.drawer.classList.contains("is-open")) closeDrawer();
    else openDrawer();
  });
  els.drawerClose.addEventListener("click", closeDrawer);
  els.drawerBackdrop.addEventListener("click", closeDrawer);
  els.newAnalysisBtn.addEventListener("click", goNewAnalysis);
  els.analyzeAnotherBtn.addEventListener("click", goNewAnalysis);
  els.homeMark?.addEventListener("click", (e) => {
    e.preventDefault();
    goNewAnalysis();
  });
  els.downloadReportBtn?.addEventListener("click", downloadReportPdf);

  async function downloadReportPdf() {
    const documentId = els.documentId?.value?.trim();
    if (!documentId) {
      setLive(els.ingestFeedback, "Analyze a document before downloading a report.", "error");
      return;
    }
    const btn = els.downloadReportBtn;
    if (btn) {
      btn.disabled = true;
      btn.textContent = "Preparing PDF…";
    }
    try {
      const res = await fetch(`${apiBase()}/documents/${documentId}/report.pdf`);
      if (!res.ok) {
        let detail = res.statusText;
        try {
          const err = await res.json();
          detail = err.detail || detail;
        } catch { /* ignore */ }
        throw new Error(typeof detail === "string" ? detail : "Could not build PDF");
      }
      const blob = await res.blob();
      const cd = res.headers.get("Content-Disposition") || "";
      const match = /filename=\"([^\"]+)\"/i.exec(cd);
      const name = match?.[1] || `DocIntel_Report_${documentId.slice(0, 8)}.pdf`;
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = name;
      document.body.appendChild(a);
      a.click();
      a.remove();
      URL.revokeObjectURL(url);
    } catch (err) {
      setLive(els.ingestFeedback, err.message || "PDF download failed.", "error");
    } finally {
      if (btn) {
        btn.disabled = false;
        btn.innerHTML = `<svg width="15" height="15" viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M12 3v12m0 0l-4-4m4 4l4-4M5 21h14" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"/></svg> Download PDF`;
      }
    }
  }
  els.refreshDocsBtn.addEventListener("click", () => loadDocuments(els.documentId.value.trim()));
  els.helpBtn.addEventListener("click", () => openTutorial(0));
  els.tutorialSkip.addEventListener("click", () => closeTutorial(true));
  els.tutorialNext.addEventListener("click", () => {
    if (tutorialIndex >= TUTORIAL.length - 1) closeTutorial(true);
    else {
      tutorialIndex += 1;
      renderTutorial();
    }
  });
  els.assistantToggle.addEventListener("click", () => {
    const collapsed = els.assistant.classList.toggle("is-collapsed");
    els.assistantToggle.setAttribute("aria-expanded", collapsed ? "false" : "true");
  });
  els.assistantFab?.addEventListener("click", () => {
    els.assistant.classList.toggle("is-open-mobile");
  });
  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  });
  els.ingestBtn.addEventListener("click", ingest);
  els.askForm?.addEventListener("submit", (e) => {
    e.preventDefault();
    ask();
  });
  els.question.addEventListener("input", autosizeComposer);
  els.question.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      ask();
    }
  });

  function enhanceNiceSelect(select) {
    if (!select) return;
    const host = document.querySelector(`.nice-select[data-for="${select.id}"]`);
    if (!host) return;
    const options = Array.from(select.options);
    const trigger = document.createElement("button");
    trigger.type = "button";
    trigger.className = "nice-select-trigger";
    trigger.setAttribute("aria-haspopup", "listbox");
    trigger.setAttribute("aria-expanded", "false");
    const valueEl = document.createElement("span");
    valueEl.className = "nice-select-value";
    trigger.appendChild(valueEl);
    trigger.insertAdjacentHTML(
      "beforeend",
      `<svg viewBox="0 0 16 16" fill="none" aria-hidden="true"><path d="M4 6l4 4 4-4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"/></svg>`
    );
    const menu = document.createElement("ul");
    menu.className = "nice-select-menu";
    menu.setAttribute("role", "listbox");
    menu.hidden = true;

    function sync() {
      const selected = select.options[select.selectedIndex];
      valueEl.textContent = selected ? selected.textContent : "";
      menu.querySelectorAll(".nice-select-option").forEach((btn) => {
        btn.classList.toggle("is-selected", btn.dataset.value === select.value);
      });
    }

    options.forEach((opt) => {
      const li = document.createElement("li");
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "nice-select-option";
      btn.dataset.value = opt.value;
      btn.setAttribute("role", "option");
      btn.textContent = opt.textContent;
      btn.addEventListener("click", () => {
        select.value = opt.value;
        select.dispatchEvent(new Event("change", { bubbles: true }));
        sync();
        close();
      });
      li.appendChild(btn);
      menu.appendChild(li);
    });

    function open() {
      document.querySelectorAll(".nice-select.is-open").forEach((n) => {
        if (n !== host) {
          n.classList.remove("is-open");
          const m = n.querySelector(".nice-select-menu");
          const t = n.querySelector(".nice-select-trigger");
          if (m) m.hidden = true;
          if (t) t.setAttribute("aria-expanded", "false");
        }
      });
      host.classList.add("is-open");
      menu.hidden = false;
      trigger.setAttribute("aria-expanded", "true");
    }

    function close() {
      host.classList.remove("is-open");
      menu.hidden = true;
      trigger.setAttribute("aria-expanded", "false");
    }

    trigger.addEventListener("click", (e) => {
      e.preventDefault();
      if (host.classList.contains("is-open")) close();
      else open();
    });

    host.appendChild(trigger);
    host.appendChild(menu);
    sync();
  }

  function bindNiceSelects() {
    enhanceNiceSelect(els.documentType);
    enhanceNiceSelect(els.ocrLanguage);
    document.addEventListener("click", (e) => {
      if (e.target.closest(".nice-select")) return;
      document.querySelectorAll(".nice-select.is-open").forEach((n) => {
        n.classList.remove("is-open");
        const m = n.querySelector(".nice-select-menu");
        const t = n.querySelector(".nice-select-trigger");
        if (m) m.hidden = true;
        if (t) t.setAttribute("aria-expanded", "false");
      });
    });
  }

  bindUpload();
  bindNiceSelects();
  loadDocuments();
  autosizeComposer();
  startSplash();
})();
