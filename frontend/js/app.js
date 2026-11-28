(() => {
  const apiBase = () => (window.DOCINTEL_API_BASE || "").replace(/\/$/, "");

  const els = {
    healthPill: document.getElementById("healthPill"),
    dropzone: document.getElementById("dropzone"),
    fileInput: document.getElementById("fileInput"),
    fileName: document.getElementById("fileName"),
    documentType: document.getElementById("documentType"),
    ocrLanguage: document.getElementById("ocrLanguage"),
    forceOcr: document.getElementById("forceOcr"),
    ingestBtn: document.getElementById("ingestBtn"),
    ingestFeedback: document.getElementById("ingestFeedback"),
    refreshDocsBtn: document.getElementById("refreshDocsBtn"),
    docList: document.getElementById("docList"),
    documentId: document.getElementById("documentId"),
    question: document.getElementById("question"),
    askBtn: document.getElementById("askBtn"),
    clauseBtn: document.getElementById("clauseBtn"),
    askFeedback: document.getElementById("askFeedback"),
    overviewEmpty: document.getElementById("overviewEmpty"),
    overviewBody: document.getElementById("overviewBody"),
    overviewLead: document.getElementById("overviewLead"),
    statGrid: document.getElementById("statGrid"),
    pipelineKv: document.getElementById("pipelineKv"),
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
  };

  let selectedFile = null;
  let latestAnalysis = null;

  function setLive(el, message, kind = "") {
    el.textContent = message || "";
    el.classList.remove("is-ok", "is-error");
    if (kind === "ok") el.classList.add("is-ok");
    if (kind === "error") el.classList.add("is-error");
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

  async function checkHealth() {
    try {
      const health = await api("/health");
      els.healthPill.textContent = [
        "API online",
        health.embedding_provider,
        health.llm_configured ? "LLM" : "no LLM",
        health.database_configured ? "DB" : "local",
      ].join(" · ");
      els.healthPill.className = "health is-ok";
    } catch (err) {
      els.healthPill.textContent = `API offline: ${err.message}`;
      els.healthPill.className = "health is-bad";
    }
  }

  function bindUpload() {
    els.fileInput.addEventListener("change", () => {
      selectedFile = els.fileInput.files?.[0] || null;
      els.fileName.textContent = selectedFile ? selectedFile.name : "PDF, DOCX, TXT, or image…";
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
      if (!file) return;
      selectedFile = file;
      els.fileName.textContent = file.name;
    });
  }

  async function ingest() {
    if (!selectedFile) {
      setLive(els.ingestFeedback, "Choose a file first.", "error");
      return;
    }
    els.ingestBtn.disabled = true;
    setLive(els.ingestFeedback, "Indexing… extraction, chunking, classification, summaries.");
    const form = new FormData();
    form.append("file", selectedFile, selectedFile.name);
    form.append("document_type", els.documentType.value);
    form.append("force_ocr", els.forceOcr.checked ? "true" : "false");
    form.append("ocr_language", els.ocrLanguage.value);
    try {
      const result = await api("/documents/ingest", { method: "POST", body: form });
      els.documentId.value = result.document?.id || "";
      setLive(
        els.ingestFeedback,
        `Indexed ${result.pages_processed} pages · ${result.chunks_created} chunks · ${result.clauses_found?.length || 0} clause types`,
        "ok"
      );
      renderAnalysisFromIngest(result);
      await loadDocuments(result.document?.id);
      switchTab("overview");
    } catch (err) {
      setLive(els.ingestFeedback, `${err.message} Check the file and try again.`, "error");
      els.fileInput.focus();
    } finally {
      els.ingestBtn.disabled = false;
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
      ? chips
          .map((c) => `<span class="chip ready">${escapeHtml(String(c).replaceAll("_", " "))}</span>`)
          .join("")
      : `<span class="chip">none detected</span>`;
    if (els.factTable) els.factTable.innerHTML = renderFactRows(data.facts || []);
  }

  function renderClauses(clauses) {
    const list = clauses || [];
    els.clausesEmpty.hidden = list.length > 0;
    els.clausesBody.innerHTML = "";
    list.forEach((c) => {
      const fields = c.extracted_fields || {};
      const fieldHtml = c.facts?.length
        ? renderFactRows(c.facts)
        : Object.keys(fields).length
        ? Object.entries(fields)
            .map(([k, v]) => {
              const val = Array.isArray(v) ? v.join(", ") : typeof v === "object" ? JSON.stringify(v) : v;
              return `<span class="field">${escapeHtml(k)}: <b>${escapeHtml(val)}</b></span>`;
            })
            .join("")
        : `<span class="field">No numeric terms in this clause</span>`;
      const section = c.section_title ? ` · ${escapeHtml(c.section_title)}` : "";
      const check = c.summary_check ? `<p class="meta small">${escapeHtml(c.summary_check)}</p>` : "";

      const conf =
        c.confidence == null ? null : `${Math.round(Number(c.confidence) * 100)}% match`;
      const article = document.createElement("article");
      article.className = "clause";
      article.innerHTML = `
        <div class="clause-head">
          <h3>${escapeHtml(String(c.clause_type || "").replaceAll("_", " "))}</h3>
          <p class="meta">pages ${c.page_start ?? "?"}-${c.page_end ?? "?"}${section}${conf ? ` · ${escapeHtml(conf)}` : ""}</p>
        </div>
        <div class="split">
          <div>
            <h4>Original legal text</h4>
            <div class="box">${escapeHtml(c.original_excerpt || "")}</div>
          </div>
          <div>
            <h4>Plain-English summary</h4>
            <div class="box plain">${escapeHtml(c.plain_summary || "")}</div>
            ${check}
          </div>
        </div>
        <div class="fields">${fieldHtml}</div>`;
      els.clausesBody.appendChild(article);
    });
  }

  async function loadDocuments(activeId) {
    els.docList.innerHTML = `<li class="skeleton" aria-hidden="true"><div class="skel"></div><div class="skel" style="width:60%"></div></li>`;
    try {
      const docs = await api("/documents");
      els.docList.innerHTML = "";
      if (!docs.length) {
        els.docList.innerHTML = `<li class="muted">No indexed documents yet.</li>`;
        return;
      }
      docs.forEach((doc) => {
        const li = document.createElement("li");
        const btn = document.createElement("button");
        btn.type = "button";
        btn.className = "doc";
        btn.setAttribute("role", "option");
        btn.setAttribute("aria-selected", activeId && doc.id === activeId ? "true" : "false");
        btn.innerHTML = `<strong>${escapeHtml(doc.filename)}</strong>
          <small>${escapeHtml(doc.status)} · ${doc.page_count ?? 0} pages<br>${escapeHtml(doc.id)}</small>`;
        btn.addEventListener("click", async () => {
          els.documentId.value = doc.id;
          els.docList.querySelectorAll(".doc").forEach((n) => n.setAttribute("aria-selected", "false"));
          btn.setAttribute("aria-selected", "true");
          await loadClauseReport(doc.id);
          switchTab("overview");
        });
        li.appendChild(btn);
        els.docList.appendChild(li);
      });
    } catch (err) {
      els.docList.innerHTML = `<li class="muted">Could not load documents: ${escapeHtml(err.message)}</li>`;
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
      setLive(els.askFeedback, "Enter a question.", "error");
      return;
    }
    els.askBtn.disabled = true;
    setLive(els.askFeedback, "Retrieving passages and writing answer…");
    try {
      const body = {
        question,
        include_clause_report: true,
      };
      if (documentId) body.document_id = documentId;
      const result = await api("/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      });

      els.answerCard.hidden = false;
      els.answerText.textContent = result.answer || "";
      const metaBits = [
        result.abstained
          ? "insufficient evidence"
          : result.grounded === false
          ? "unverified"
          : "grounded & verified",
        `rounds ${result.retrieval_rounds ?? 0}`,
      ];
      if (result.confidence != null) metaBits.push(`confidence ${Math.round(result.confidence * 100)}%`);
      els.answerMeta.textContent = metaBits.join(" · ");

      // Agentic RAG trace
      const trace = result.agent_trace || [];
      const subs = result.sub_questions || [];
      if (els.agentWrap) {
        els.agentWrap.hidden = trace.length === 0;
        if (els.agentSubs) {
          els.agentSubs.textContent = subs.length
            ? `Plan: ${subs.length} sub-question(s) — ${subs.join("  •  ")}`
            : "";
        }
        if (els.agentTrace) {
          els.agentTrace.innerHTML = trace
            .map((t) => {
              const tag = t.decision ? ` [${escapeHtml(t.decision)}]` : "";
              const q = t.query ? ` — “${escapeHtml(t.query)}”` : "";
              const h = t.hits != null ? ` (${t.hits} hits)` : "";
              return `<li><b>${escapeHtml(t.action)}</b>${tag}: ${escapeHtml(t.detail || "")}${q}${h}</li>`;
            })
            .join("");
        }
      }

      const sources = result.sources || [];
      els.sourcesWrap.hidden = sources.length === 0;
      els.sourcesList.innerHTML = "";
      sources.forEach((s, i) => {
        const node = document.createElement("article");
        node.className = "source";
        node.innerHTML = `
          <h3>[${i + 1}] p.${s.page_start ?? "?"} · ${escapeHtml(s.section_title || s.chunk_title || "section")}</h3>
          <p class="meta">score ${Number(s.score || 0).toFixed(3)}${s.clause_label ? ` · ${escapeHtml(s.clause_label)}` : ""}</p>
          <pre class="excerpt">${escapeHtml(s.chunk_text || "")}</pre>`;
        els.sourcesList.appendChild(node);
      });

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

      setLive(els.askFeedback, "Answer ready.", "ok");
      switchTab("ask");
    } catch (err) {
      setLive(els.askFeedback, err.message, "error");
    } finally {
      els.askBtn.disabled = false;
    }
  }

  function escapeHtml(value) {
    return String(value ?? "")
      .replaceAll("&", "&amp;")
      .replaceAll("<", "&lt;")
      .replaceAll(">", "&gt;")
      .replaceAll('"', "&quot;");
  }

  document.querySelectorAll(".tab").forEach((tab) => {
    tab.addEventListener("click", () => switchTab(tab.dataset.tab));
  });
  els.ingestBtn.addEventListener("click", ingest);
  els.refreshDocsBtn.addEventListener("click", () => loadDocuments(els.documentId.value.trim()));
  els.askBtn.addEventListener("click", ask);
  els.clauseBtn.addEventListener("click", async () => {
    const id = els.documentId.value.trim();
    if (!id) {
      setLive(els.askFeedback, "Select an indexed document first.", "error");
      return;
    }
    await loadClauseReport(id);
    switchTab("clauses");
  });

  bindUpload();
  checkHealth();
  loadDocuments();
  switchTab("overview");
})();
