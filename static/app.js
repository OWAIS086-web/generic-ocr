/* ──────────────────────────────────────────────────────────────────────
   AgenticOCR – Frontend Logic
   Handles: upload, pipeline progress, KV pairs, tables, regions,
            debug crops, export, modal
────────────────────────────────────────────────────────────────────── */
(() => {
  'use strict';

  // ── State ─────────────────────────────────────────────────────────────
  const state = { jobId: null, file: null, results: null };

  // ── DOM ───────────────────────────────────────────────────────────────
  const $ = id => document.getElementById(id);
  const dropZone      = $('drop-zone');
  const fileInput     = $('file-input');
  const browseBtn     = $('browse-btn');
  const filePreview   = $('file-preview');
  const fpName        = $('fp-name');
  const fpSize        = $('fp-size');
  const fpIcon        = $('fp-icon');
  const clearBtn      = $('clear-btn');
  const processBtn    = $('process-btn');
  const progressWrap  = $('progress-wrap');
  const progressFill  = $('progress-fill');
  const progressLabel = $('progress-label');
  const steps = {
    ocr:    $('step-ocr'),
    order:  $('step-order'),
    layout: $('step-layout'),
    kv:     $('step-kv'),
    table:  $('step-table'),
    debug:  $('step-debug'),
  };

  const statsMini   = $('stats-mini');
  const exportRow   = $('export-row');
  const resultsPanel= $('results-panel');
  const toast       = $('toast');

  // ── Toast ─────────────────────────────────────────────────────────────
  let toastTimer;
  function showToast(msg, type = 'info') {
    toast.textContent = msg;
    toast.className = `toast ${type}`;
    toast.classList.remove('hidden');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => toast.classList.add('hidden'), 3800);
  }

  // ── File handling ─────────────────────────────────────────────────────
  function fmtSize(b) {
    if (b < 1024) return b + ' B';
    if (b < 1048576) return (b / 1024).toFixed(1) + ' KB';
    return (b / 1048576).toFixed(1) + ' MB';
  }
  function fileEmoji(name) {
    const e = name.split('.').pop().toLowerCase();
    if (e === 'pdf') return '📕';
    if (['png','jpg','jpeg','webp','bmp','tiff'].includes(e)) return '🖼️';
    return '📄';
  }
  function setFile(file) {
    state.file = file;
    fpName.textContent = file.name;
    fpSize.textContent = fmtSize(file.size);
    fpIcon.textContent = fileEmoji(file.name);
    filePreview.classList.remove('hidden');
    processBtn.disabled = false;
  }
  function clearFile() {
    state.file = null;
    filePreview.classList.add('hidden');
    processBtn.disabled = true;
    fileInput.value = '';
  }

  browseBtn.addEventListener('click', () => fileInput.click());
  dropZone.addEventListener('click', e => { if (e.target !== browseBtn) fileInput.click(); });
  fileInput.addEventListener('change', () => { if (fileInput.files[0]) setFile(fileInput.files[0]); });
  clearBtn.addEventListener('click', clearFile);
  dropZone.addEventListener('dragover', e => { e.preventDefault(); dropZone.classList.add('drag-over'); });
  dropZone.addEventListener('dragleave', () => dropZone.classList.remove('drag-over'));
  dropZone.addEventListener('drop', e => {
    e.preventDefault(); dropZone.classList.remove('drag-over');
    if (e.dataTransfer.files[0]) setFile(e.dataTransfer.files[0]);
  });

  // ── Progress helpers ──────────────────────────────────────────────────
  function setProg(pct, label) {
    progressFill.style.width = pct + '%';
    progressLabel.textContent = label;
  }
  function activateStep(key) {
    const keys = Object.keys(steps);
    const idx = keys.indexOf(key);
    keys.slice(0, idx).forEach(k => { steps[k].classList.remove('active'); steps[k].classList.add('done'); });
    steps[key].classList.add('active');
  }
  function allDone() { Object.values(steps).forEach(el => { el.classList.remove('active'); el.classList.add('done'); }); }

  // ── Upload & process ──────────────────────────────────────────────────
  processBtn.addEventListener('click', runPipeline);

  async function runPipeline() {
    if (!state.file) return;
    processBtn.disabled = true;
    progressWrap.classList.remove('hidden');
    resultsPanel.classList.add('hidden');
    statsMini.classList.add('hidden');
    exportRow.classList.add('hidden');
    Object.values(steps).forEach(el => el.classList.remove('active', 'done'));

    setProg(5, 'Uploading document…');
    activateStep('ocr');

    const stepSeq = [
      { k: 'ocr',    pct: 20, lbl: 'Running OCR…',              ms: 1100 },
      { k: 'order',  pct: 38, lbl: 'Computing reading order…',  ms: 2000 },
      { k: 'layout', pct: 58, lbl: 'Layout detection…',         ms: 3200 },
      { k: 'kv',     pct: 74, lbl: 'Extracting key-values…',    ms: 4400 },
      { k: 'table',  pct: 88, lbl: 'Reconstructing tables…',    ms: 5600 },
      { k: 'debug',  pct: 96, lbl: 'Saving debug crops…',       ms: 6800 },
    ];
    let si = 0;
    const ticker = setInterval(() => {
      if (si < stepSeq.length) {
        const s = stepSeq[si++];
        setProg(s.pct, s.lbl);
        activateStep(s.k);
      }
    }, 900);

    const fd = new FormData();
    fd.append('file', state.file);

    try {
      const res  = await fetch('/upload', { method: 'POST', body: fd });
      const data = await res.json();
      clearInterval(ticker);
      if (!res.ok || data.error) {
        progressWrap.classList.add('hidden');
        processBtn.disabled = false;
        showToast('❌ ' + (data.error || 'Unknown error'), 'error');
        return;
      }
      allDone();
      setProg(100, 'Complete!');
      state.jobId = data.job_id;
      setTimeout(() => {
        progressWrap.classList.add('hidden');
        processBtn.disabled = false;
        fetchAndRender(data);
      }, 500);
    } catch (err) {
      clearInterval(ticker);
      progressWrap.classList.add('hidden');
      processBtn.disabled = false;
      showToast('Network error: ' + err.message, 'error');
    }
  }

  async function fetchAndRender(summary) {
    try {
      const res  = await fetch(`/results/${summary.job_id}`);
      const data = await res.json();
      state.results = data;
      renderAll(data, summary);
    } catch (e) {
      showToast('Could not load results: ' + e.message, 'error');
    }
  }

  // ── Render everything ─────────────────────────────────────────────────
  function renderAll(data, summary) {
    // Stats mini
    $('sm-pages').textContent   = data.num_pages;
    $('sm-kv').textContent      = data.kv_pairs?.length ?? 0;
    $('sm-tables').textContent  = data.tables?.length ?? 0;
    $('sm-regions').textContent = data.layout_region_count;
    statsMini.classList.remove('hidden');
    exportRow.classList.remove('hidden');
    resultsPanel.classList.remove('hidden');

    const abp = $('agent-brain-panel');
    const btl = $('brain-thoughts-list');
    if (abp && btl) {
      if (data.brain_thoughts && data.brain_thoughts.length > 0) {
        abp.style.display = 'block';
        btl.innerHTML = data.brain_thoughts.map(t => `<div><span style="color:var(--accent);">&gt;</span> ${esc(t)}</div>`).join('');
      } else {
        abp.style.display = 'none';
      }
    }

    renderKV(data.kv_pairs || []);
    renderTables(data.tables || []);
    renderText(data.ordered_text || []);
    
    // Init Workspace
    wsState.data = data;
    wsState.page = 0;
    renderWorkspace();

    renderDebug(data.debug_dir, summary.job_id);

    // Page filter
    const pages = new Set((data.kv_pairs || []).map(k => k.page_idx));
    const pf = $('kv-page-filter');
    pf.innerHTML = '<option value="all">All pages</option>';
    pages.forEach(p => { const o = document.createElement('option'); o.value = p; o.textContent = `Page ${p+1}`; pf.appendChild(o); });

    showToast(`✅ Extracted ${data.kv_pairs?.length ?? 0} KV pairs, ${data.tables?.length ?? 0} tables`, 'success');
  }

  // ── KV Pairs ──────────────────────────────────────────────────────────
  function renderKV(pairs) {
    const grid  = $('kv-grid');
    const empty = $('kv-empty');
    grid.innerHTML = '';
    if (!pairs.length) { empty.classList.remove('hidden'); return; }
    empty.classList.add('hidden');
    pairs.forEach(kv => grid.appendChild(makeKVCard(kv)));
    setupKVFilters(pairs);
  }
  function makeKVCard(kv) {
    const d = document.createElement('div');
    d.className = 'kv-card';
    d.dataset.key      = (kv.key || '').toLowerCase();
    d.dataset.value    = (kv.value || '').toLowerCase();
    d.dataset.page     = kv.page_idx ?? 0;
    d.dataset.strategy = kv.strategy || '';
    d.innerHTML = `
      <div class="kv-key">
        ${esc(kv.key)}
        <span class="strategy-badge s-${kv.strategy||'inline'}">${kv.strategy||'inline'}</span>
      </div>
      <div class="kv-value">${esc(kv.value)}</div>
      <div class="kv-meta">Page ${(kv.page_idx ?? 0) + 1} · ${(kv.confidence * 100).toFixed(0)}% conf</div>`;
    return d;
  }
  function setupKVFilters(pairs) {
    function applyKVFilter() {
      const q  = $('kv-search').value.toLowerCase().trim();
      const pg = $('kv-page-filter').value;
      const st = $('kv-strategy-filter').value;
      document.querySelectorAll('.kv-card').forEach(c => {
        const matchQ  = !q  || c.dataset.key.includes(q) || c.dataset.value.includes(q);
        const matchPg = pg === 'all' || c.dataset.page === pg;
        const matchSt = st === 'all' || c.dataset.strategy === st;
        c.style.display = (matchQ && matchPg && matchSt) ? '' : 'none';
      });
    }
    $('kv-search').addEventListener('input', applyKVFilter);
    $('kv-page-filter').addEventListener('change', applyKVFilter);
    $('kv-strategy-filter').addEventListener('change', applyKVFilter);
  }

  // ── Tables ────────────────────────────────────────────────────────────
  function renderTables(tables) {
    const list  = $('tables-list');
    const empty = $('tables-empty');
    list.innerHTML = '';
    if (!tables.length) { empty.classList.remove('hidden'); return; }
    empty.classList.add('hidden');
    tables.forEach((tbl, i) => {
      const block = document.createElement('div');
      block.className = 'table-block';
      const conf = tbl.confidence != null ? `· ${(tbl.confidence*100).toFixed(0)}% conf` : '';
      const heu  = tbl.heuristic ? ' (heuristic)' : '';
      block.innerHTML = `
        <div class="table-block-header">
          <span class="table-block-title">Table ${i+1}${heu}</span>
          <span class="table-block-meta">Page ${tbl.page_idx+1} ${conf}</span>
        </div>
        <div class="table-scroll">${buildHTMLTable(tbl)}</div>`;
      list.appendChild(block);
    });
  }
  function buildHTMLTable(tbl) {
    let h = '<table class="ext-table">';
    if (tbl.headers && tbl.headers.length) {
      h += '<thead><tr>' + tbl.headers.map(c => `<th>${esc(c)}</th>`).join('') + '</tr></thead>';
    }
    h += '<tbody>';
    (tbl.rows || []).forEach(row => {
      h += '<tr>' + row.map(c => `<td>${esc(String(c ?? ''))}</td>`).join('') + '</tr>';
    });
    h += '</tbody></table>';
    return h;
  }

  // ── Layout Regions ────────────────────────────────────────────────────
  function renderRegions(regions) {
    const types = ['all', ...new Set(regions.map(r => r.region_type))];
    const rf = $('region-filter');
    rf.innerHTML = '';
    types.forEach(t => {
      const c = document.createElement('button');
      c.className = 'filter-chip' + (t === 'all' ? ' active' : '');
      c.textContent = t === 'all' ? `All (${regions.length})` : `${t} (${regions.filter(r=>r.region_type===t).length})`;
      c.addEventListener('click', () => {
        document.querySelectorAll('.filter-chip').forEach(x => x.classList.remove('active'));
        c.classList.add('active');
        document.querySelectorAll('.region-card').forEach(x => {
          x.style.display = (t === 'all' || x.dataset.type === t) ? '' : 'none';
        });
      });
      rf.appendChild(c);
    });

    const rg = $('region-grid');
    rg.innerHTML = '';
    regions.forEach(r => {
      const key  = `page_${r.page_idx}_region_${r.region_id}`;
      const card = document.createElement('div');
      card.className = 'region-card'; card.dataset.type = r.region_type;
      card.innerHTML = `
        <img class="region-thumb" src="/region/${state.jobId}/${key}" loading="lazy"
             onerror="this.style.display='none';this.nextElementSibling.style.display='flex'" />
        <div class="region-thumb-ph" style="display:none">${typeEmoji(r.region_type)}</div>
        <div class="region-card-info">
          <span class="rtype-badge ${typeClass(r.region_type)}">${r.region_type}</span>
          <div class="region-sub">p.${r.page_idx+1} · #${r.region_id}</div>
        </div>`;
      card.addEventListener('click', () => openModal(r, key, 'region'));
      rg.appendChild(card);
    });
  }

  // ── OCR Text ──────────────────────────────────────────────────────────
  function renderText(items) {
    const tl = $('text-list');
    tl.innerHTML = '';
    items.forEach(item => {
      const d = document.createElement('div');
      d.className = 'text-item'; d.dataset.t = item.text.toLowerCase();
      d.innerHTML = `<span class="ti-pos">#${item.position+1}</span><span class="ti-text">${esc(item.text)}</span><span class="ti-conf">${(item.confidence*100).toFixed(0)}%</span>`;
      tl.appendChild(d);
    });
    $('text-search').addEventListener('input', function() {
      const q = this.value.toLowerCase().trim();
      document.querySelectorAll('.text-item').forEach(el => {
        const m = !q || el.dataset.t.includes(q);
        el.style.display = m ? '' : 'none';
        el.classList.toggle('hi', !!q && m);
      });
    });
  }

  // ── Interactive Workspace ─────────────────────────────────────────────
  const wsState = { data: null, page: 0, layer: 'kv' };
  
  function renderWorkspace() {
    if (!wsState.data) return;
    const { jobId, data, page, layer } = wsState;
    if (page < 0) wsState.page = 0;
    if (page >= data.num_pages) wsState.page = data.num_pages - 1;
    
    $('ws-page-num').textContent = `Page ${wsState.page + 1}`;
    $('ws-prev').disabled = (wsState.page === 0);
    $('ws-next').disabled = (wsState.page === data.num_pages - 1);

    const cont = $('workspace-container');
    cont.innerHTML = '<div style="color:var(--txt3);padding:20px;">Loading workspace overlay...</div>';

    // Fetch full size image to get natural bounds
    const imgUrl = `/debug/${state.jobId}/page${wsState.page + 1}_full.png`;
    const img = new Image();
    img.onload = () => {
      const nw = img.naturalWidth;
      const nh = img.naturalHeight;
      
      let html = `<div class="workspace-canvas" style="max-width:${nw}px;">`;
      html += `<img class="workspace-image" src="${imgUrl}" alt="Page" />`;
      
      // Inject Bboxes based on active layer
      let items = [];
      if (layer === 'kv') {
        items = (data.kv_pairs||[]).filter(k => k.page_idx === wsState.page).map(k => ({
          bbox: k.bbox, type: 'kv', text: `Key: ${k.key}\nValue: ${k.value}\n(${k.strategy})`
        }));
      } else if (layer === 'table') {
        items = (data.tables||[]).filter(t => t.page_idx === wsState.page).map(t => ({
          bbox: t.bbox, type: 'table', text: `Extracted Table\nRows: ${(t.rows||[]).length}`
        }));
      } else if (layer === 'ocr') {
        items = (data.ordered_text||[]).filter(t => t.page_idx === wsState.page).map(t => ({
          bbox: t.bbox, type: 'ocr', text: t.text
        }));
      } else if (layer === 'order') {
        items = (data.ordered_text||[]).filter(t => t.page_idx === wsState.page).map((t, idx) => ({
          bbox: t.bbox, type: 'order', text: `#${idx + 1} | ${t.text}`, number: idx + 1
        }));
      }
      
      items.forEach(item => {
        if (!item.bbox || item.bbox.length < 4) return;
        const [x1, y1, x2, y2] = item.bbox;
        const pctL = (x1 / nw) * 100;
        const pctT = (y1 / nh) * 100;
        const pctW = ((x2 - x1) / nw) * 100;
        const pctH = ((y2 - y1) / nh) * 100;
        
        let extra = '';
        if (item.type === 'order') {
          extra = `<div style="position:absolute; top:-10px; left:-10px; background:var(--red); color:#fff; font-size:10px; font-weight:bold; border-radius:50%; width:20px; height:20px; display:flex; align-items:center; justify-content:center; z-index:5;">${item.number}</div>`;
        }
        
        html += `<div class="bbox-overlay layer-${item.type}" 
                      style="left:${pctL}%; top:${pctT}%; width:${pctW}%; height:${pctH}%">
                   ${extra}
                   <div class="bbox-tooltip">${esc(item.text||'')}</div>
                 </div>`;
      });
      
      html += `</div>`;
      cont.innerHTML = html;
    };
    img.onerror = () => {
      cont.innerHTML = '<div style="color:var(--red);padding:20px;">Could not load full page image.</div>';
    };
    img.src = imgUrl;
  }

  // Workspace Toolbar Listeners
  $('ws-prev').addEventListener('click', () => { wsState.page--; renderWorkspace(); });
  $('ws-next').addEventListener('click', () => { wsState.page++; renderWorkspace(); });
  document.querySelectorAll('.workspace-toolbar .filter-chip').forEach(btn => {
    btn.addEventListener('click', (e) => {
      document.querySelectorAll('.workspace-toolbar .filter-chip').forEach(b => b.classList.remove('active'));
      e.target.classList.add('active');
      wsState.layer = e.target.dataset.layer;
      renderWorkspace();
    });
  });

  // ── Debug Crops ───────────────────────────────────────────────────────
  async function renderDebug(debugDir, jobId) {
    $('debug-path').textContent = debugDir || '(not available)';
    try {
      const res  = await fetch(`/debug/${jobId}`);
      const data = await res.json();
      const manifest = data.files || [];

      // Filter chips by type
      const types = ['all', ...new Set(manifest.map(f => f.type))];
      const df = $('debug-filter');
      df.innerHTML = '';
      types.forEach(t => {
        const c = document.createElement('button');
        c.className = 'filter-chip' + (t === 'all' ? ' active' : '');
        c.textContent = t === 'all' ? `All (${manifest.length})` : `${t} (${manifest.filter(f=>f.type===t).length})`;
        c.addEventListener('click', () => {
          document.querySelectorAll('#debug-filter .filter-chip').forEach(x => x.classList.remove('active'));
          c.classList.add('active');
          document.querySelectorAll('.debug-card').forEach(x => {
            x.style.display = (t==='all' || x.dataset.type===t) ? '' : 'none';
          });
        });
        df.appendChild(c);
      });

      const dg = $('debug-grid');
      dg.innerHTML = '';
      manifest.forEach(f => {
        const card = document.createElement('div');
        card.className = 'debug-card'; card.dataset.type = f.type;
        const src = `/debug/${jobId}/${f.file}`;
        card.innerHTML = `
          <img src="${src}" loading="lazy" onerror="this.style.display='none'" />
          <div class="debug-card-info">
            <div class="debug-fname">${f.file}</div>
            <div class="debug-rtype">${f.type} · p.${(f.page_idx??0)+1}</div>
          </div>`;
        card.addEventListener('click', () => openModal(f, src, 'debug'));
        dg.appendChild(card);
      });
    } catch(e) { $('debug-info').textContent = 'Could not load debug manifest: ' + e.message; }
  }

  // ── Modal ─────────────────────────────────────────────────────────────
  let currentModalAction = null;
  function openModal(info, src, mode) {
    const mo = $('modal-overlay');
    const mi = $('modal-img');
    const mt = $('modal-title');
    const mm = $('modal-meta');

    $('vlm-result-box').style.display = 'none';
    $('vlm-result-box').textContent = '';

    if (mode === 'region') {
      mt.textContent = `${typeEmoji(info.region_type)} ${info.region_type} — #${info.region_id}`;
      mi.src = `/region/${state.jobId}/${src}`;
      mm.innerHTML = `Page ${info.page_idx+1} · conf ${(info.confidence*100).toFixed(1)}% · bbox [${(info.bbox||[]).join(', ')}]`;
      currentModalAction = { jobId: state.jobId, regionId: src };
    } else {
      mt.textContent = info.file || info.key || 'Debug Crop';
      mi.src = src;
      mm.innerHTML = `Type: ${info.type} · Page ${(info.page_idx??0)+1}`;
      currentModalAction = { jobId: state.jobId, regionId: info.key || info.region_id || info.file };
    }
    mo.classList.remove('hidden');
  }
  
  $('vlm-ask-btn').addEventListener('click', async () => {
    if (!currentModalAction) return;
    const btn = $('vlm-ask-btn');
    const box = $('vlm-result-box');
    const prompt = $('vlm-prompt').value;
    
    btn.disabled = true;
    btn.textContent = 'Thinking...';
    box.style.display = 'block';
    box.textContent = 'Contacting VLM via OpenRouter...';
    
    try {
      const res = await fetch('/api/analyze', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          job_id: currentModalAction.jobId,
          region_id: currentModalAction.regionId,
          prompt: prompt
        })
      });
      const data = await res.json();
      box.textContent = data.result || data.error || 'Unknown error occurred.';
    } catch (e) {
      box.textContent = 'Network error: ' + e.message;
    } finally {
      btn.disabled = false;
      btn.textContent = 'Ask Agent';
    }
  });

  $('modal-close').addEventListener('click', () => $('modal-overlay').classList.add('hidden'));
  $('modal-overlay').addEventListener('click', e => { if (e.target === $('modal-overlay')) $('modal-overlay').classList.add('hidden'); });

  // ── Export ────────────────────────────────────────────────────────────
  $('export-json').addEventListener('click', () => {
    if (!state.jobId) return;
    window.open(`/export/${state.jobId}/json`, '_blank');
  });
  $('export-csv').addEventListener('click', () => {
    if (!state.jobId) return;
    window.open(`/export/${state.jobId}/csv`, '_blank');
  });
  $('open-debug').addEventListener('click', () => {
    // Switch to debug tab
    document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
    document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
    document.querySelector('[data-tab="debug"]').classList.add('active');
    $('tab-debug').classList.add('active');
  });

  // ── Tabs ──────────────────────────────────────────────────────────────
  document.querySelectorAll('.tab').forEach(btn => {
    btn.addEventListener('click', () => {
      document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
      document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
      btn.classList.add('active');
      $('tab-' + btn.dataset.tab).classList.add('active');
    });
  });

  // ── Helpers ───────────────────────────────────────────────────────────
  function esc(s) {
    return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');
  }
  function typeClass(t) {
    const m = { table:'type-table', figure:'type-figure', chart:'type-chart',
                title:'type-title', paragraph:'type-paragraph', formula:'type-formula', text:'type-text' };
    return m[(t||'').toLowerCase()] || 'type-unknown';
  }
  function typeEmoji(t) {
    const m = { table:'📋', figure:'🖼️', chart:'📈', title:'📌', paragraph:'📝', formula:'🧮' };
    return m[(t||'').toLowerCase()] || '📄';
  }
})();
