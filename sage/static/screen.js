(() => {
  const token = new URLSearchParams(location.hash.slice(1)).get('token') || '';
  const stage = document.getElementById('stage'), titleEl = document.getElementById('title');
  let seq = -1, current = null, spin = null, shown = false;

  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };

  function svgImage(svg) {   // as an <img> so scripts inside the SVG never run
    const img = el('img'); img.alt = 'Schematic';
    img.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    return img;
  }

  function modelCanvas(triangles) {
    const canvas = el('canvas'); canvas.width = 900; canvas.height = 700;
    const ctx = canvas.getContext('2d');
    let yaw = 0.6, pitch = -0.5, dragging = null;
    const tris = [];
    for (let i = 0; i + 8 < triangles.length; i += 9) tris.push(triangles.slice(i, i + 9).map(v => v - 0.5));
    function draw() {
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const cy = Math.cos(yaw), sy = Math.sin(yaw), cp = Math.cos(pitch), sp = Math.sin(pitch);
      const project = (x, y, z) => { const x1 = x * cy + z * sy, z1 = -x * sy + z * cy, y1 = y * cp - z1 * sp, z2 = y * sp + z1 * cp; return [x1, y1, z2]; };
      const drawn = tris.map(t => { const p = [0, 3, 6].map(o => project(t[o], t[o + 1], t[o + 2])); return { p, depth: (p[0][2] + p[1][2] + p[2][2]) / 3 }; });
      drawn.sort((a, b) => b.depth - a.depth);
      const scale = Math.min(canvas.width, canvas.height) * 0.8;
      for (const { p } of drawn) {
        const ux = p[1][0] - p[0][0], uy = p[1][1] - p[0][1], uz = p[1][2] - p[0][2], vx = p[2][0] - p[0][0], vy = p[2][1] - p[0][1], vz = p[2][2] - p[0][2];
        let nx = uy * vz - uz * vy, ny = uz * vx - ux * vz, nz = ux * vy - uy * vx;
        const len = Math.hypot(nx, ny, nz) || 1, shade = Math.abs((nx * -0.3 + ny * 0.5 + nz * 0.8) / len);
        const c = Math.round(70 + 150 * shade);
        ctx.fillStyle = `rgb(${c},${c + 10},${c + 25})`;
        ctx.beginPath();
        p.forEach((q, i) => { const x = canvas.width / 2 + q[0] * scale, y = canvas.height / 2 - q[1] * scale; i ? ctx.lineTo(x, y) : ctx.moveTo(x, y); });
        ctx.closePath(); ctx.fill();
      }
    }
    canvas.onpointerdown = e => { dragging = [e.clientX, e.clientY]; canvas.setPointerCapture(e.pointerId); };
    canvas.onpointerup = () => { dragging = null; };
    canvas.onpointermove = e => { if (!dragging) return; yaw += (e.clientX - dragging[0]) / 100; pitch += (e.clientY - dragging[1]) / 100; dragging = [e.clientX, e.clientY]; draw(); };
    draw();
    spin = setInterval(() => { if (!dragging) { yaw += 0.01; draw(); } }, 50);
    return canvas;
  }

  function loadLeaflet() {
    if (window.L) return Promise.resolve();
    return new Promise((resolve, reject) => {
      const css = el('link'); css.rel = 'stylesheet'; css.href = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.css'; css.integrity = 'sha256-p4NxAoJBhIIN+hmNHrzRCf9tD/miZyoHS5obTRR9BMY='; css.crossOrigin = ''; document.head.append(css);
      const js = el('script'); js.src = 'https://unpkg.com/leaflet@1.9.4/dist/leaflet.js'; js.integrity = 'sha256-20nQCchB9co0qIjJZRGuk2/Z9VM+kNiyxNV1lvTlZBo='; js.crossOrigin = ''; js.onload = resolve; js.onerror = () => reject(Error('The map needs an internet connection.')); document.head.append(js);
    });
  }

  async function render(item) {
    clearInterval(spin);
    stage.replaceChildren();
    titleEl.textContent = item.title || 'Sage';
    const d = item.data || {};
    if (item.kind === 'map') {
      const box = el('div'); box.id = 'map'; stage.append(box);
      try { await loadLeaflet(); } catch (e) { stage.replaceChildren(el('p', 'text', e.message)); return; }
      const map = L.map(box).setView([d.lat, d.lon], d.zoom || 13);
      L.tileLayer('https://tile.openstreetmap.org/{z}/{x}/{y}.png', { maxZoom: 19, attribution: '© OpenStreetMap' }).addTo(map);
      L.marker([d.lat, d.lon]).addTo(map).bindPopup(el('span', '', d.label || '')).openPopup();      // a DOM node, never an HTML string
    } else if (item.kind === 'model') {
      const panel = el('div', 'panel'); panel.append(modelCanvas(d.triangles || [])); stage.append(panel);
    } else if (item.kind === 'schematic') {
      const panel = el('div', 'panel'); panel.append(svgImage(d.svg || '')); stage.append(panel);
    } else if (item.kind === 'prototype') {
      const panel = el('div', 'panel');
      const side = el('div');
      side.append(el('p', 'summary', d.summary || ''));
      const list = el('ul', 'parts');
      (d.components || []).forEach(c => list.append(el('li', '', `${c.ref} ${c.name}${c.role ? ' — ' + c.role : ''}`)));
      side.append(list); panel.append(side);
      if (d.svg) panel.append(svgImage(d.svg));
      if (d.triangles && d.triangles.length) panel.append(modelCanvas(d.triangles));
      stage.append(panel);
    } else if (item.kind === 'search') {
      const box = el('div', 'results');
      (d.items || []).forEach(r => {
        const a = el('article'); a.append(el('h2', '', r.title)); if (r.url) a.append(el('div', 'url', r.url)); if (r.snippet) a.append(el('p', '', r.snippet)); box.append(a);
      });
      stage.append(box);
    } else if (item.kind === 'image') {
      const panel = el('div', 'panel'), img = el('img'); img.src = d.src; panel.append(img); stage.append(panel);
    } else {
      stage.append(el('div', 'text', d.text || ''));
    }
  }

  function idle() { clearInterval(spin); stage.replaceChildren(el('p', '', 'Waiting for Sage…')); stage.firstChild.id = 'idle'; titleEl.textContent = 'Sage'; }

  async function dismiss() {
    let closed = true;
    try {
      const r = await fetch('/api/screen/dismiss', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ token, seq }) });
      closed = (await r.json()).closed !== false;
    } catch (e) { /* the helper also closes on its own */ }
    if (closed) closeWindow();      // a newer item arrived meanwhile: keep the window, the poll loop draws it
  }
  function closeWindow() { idle(); window.close(); }
  document.getElementById('close').onclick = dismiss;
  addEventListener('keydown', e => { if (e.key === 'Escape') dismiss(); });

  async function loop() {
    for (;;) {
      try {
        const r = await fetch(`/api/screen/poll?token=${encodeURIComponent(token)}&since=${seq}&wait=25`, { cache: 'no-store' });
        if (!r.ok) throw Error('Sage refused the screen token.');
        const data = await r.json();
        if (data.seq !== seq) { seq = data.seq; current = data.item; if (current) { shown = true; await render(current); } else if (shown) closeWindow(); else idle(); }
      } catch (e) { stage.replaceChildren(el('p', 'text', e.message || 'Cannot reach Sage.')); await new Promise(r => setTimeout(r, 5000)); }
    }
  }
  loop();
})();
