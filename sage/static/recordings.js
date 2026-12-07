// Recordings page: upload, live status, minutes/summary, transcript, audio. Globals from app.js: $, api, esc, toast.
window.sageRecordings = (() => {
  let openId = null, timer = null;
  const running = r => !['done', 'failed'].includes(r.status);
  const clock = s => { s = Math.round(s || 0); const h = Math.floor(s / 3600), m = Math.floor(s % 3600 / 60); return (h ? h + ':' + String(m).padStart(2, '0') : m) + ':' + String(s % 60).padStart(2, '0'); };
  const state = r => ({ uploading: 'Uploading', uploaded: 'Waiting for Sage to be idle', transcribing: 'Transcribing ' + Math.round(r.progress * 200) + '%', summarizing: 'Summarizing ' + Math.round((r.progress - 0.5) * 250) + '%', done: 'Done', failed: 'Failed' }[r.status] || r.status);
  const active = () => $('#page-recordings').classList.contains('active');

  function schedule(list) {
    clearTimeout(timer);
    if (active() && list.some(running)) timer = setTimeout(load, 3000);
  }

  async function load() {
    try {
      const { recordings } = await api('/api/recordings');
      $('#recList').innerHTML = recordings.length ? '<div class="cards">' + recordings.map(r =>
        `<article class="card" data-rec="${r.id}" style="cursor:pointer"><h3>${esc(r.title || 'Recording ' + r.id)} <span class="pill">${esc(r.kind)}</span> <span class="pill ${r.status === 'failed' ? 'pending_approval' : ''}">${esc(state(r))}</span></h3>` +
        `<p class="meta">${esc(r.created_at)}${r.duration_s ? ' · ' + clock(r.duration_s) : ''}${r.error ? ' · ' + esc(r.error) : ''}</p></article>`).join('') + '</div>'
        : '<p class="meta">No recordings yet. Upload a file here or send one from your iPhone Shortcut.</p>';
      if (openId && recordings.some(r => r.id === openId)) await detail(openId); else if (!recordings.some(r => r.id === openId)) { openId = null; $('#recDetail').innerHTML = ''; }
      schedule(recordings);
    } catch (e) { toast(e.message); }
  }

  const stamps = items => items.map(i => i.at ? ` <span class="pill">${esc(i.at)}</span>` : '').join('');

  async function detail(id) {
    openId = id;
    const r = await api('/api/recordings/' + id), res = r.result;
    let html = `<article class="card"><h3>${esc(r.title || 'Recording ' + id)}</h3>`;
    if (r.status === 'failed') html += `<p>${esc(r.error)}</p>`;
    else if (!res) html += `<p class="meta">${esc(state(r))}…</p>`;
    else {
      html += res.partial ? '<p class="meta">The model did not return a structured summary; showing its raw answer.</p>' : '';
      html += `<p>${esc(res.summary)}</p>`;
      if (res.decisions?.length) html += '<h4>Decisions</h4><ul>' + res.decisions.map((d, i) => `<li>${esc(d.text)}${stamps([d])}</li>`).join('') + '</ul>';
      if (res.action_items?.length) html += '<h4>Action items</h4><ul>' + res.action_items.map((a, i) => `<li>${esc(a.text)}${a.owner ? ' — ' + esc(a.owner) : ''}${stamps([a])} <button type="button" data-plan="${i}">Add to planner</button></li>`).join('') + '</ul>';
      if (res.outline?.length) html += '<h4>Outline</h4>' + res.outline.map(o => `<h5>${esc(o.title)}${stamps([o])}</h5><ul>${(o.points || []).map(p => `<li>${esc(p)}</li>`).join('')}</ul>`).join('');
    }
    if (r.transcript.length) html += '<details><summary>Transcript</summary>' + r.transcript.map(t => `<p><span class="pill">${esc(t.at)}</span> ${esc(t.text)}</p>`).join('') + '</details>';
    html += `<p><audio controls preload="none" src="/api/recordings/${id}/audio" style="width:100%"></audio></p><p><button type="button" id="recDelete">Delete</button></p></article>`;
    const box = $('#recDetail'), playing = box.querySelector('audio');
    if (playing && !playing.paused && box.dataset.id == id) return;   // keep playback alive while the poll refreshes
    box.dataset.id = id; box.innerHTML = html;
  }

  document.addEventListener('click', async e => {
    if (!e.target.closest('#page-recordings')) return;
    const card = e.target.closest('[data-rec]');
    if (card) { try { await detail(+card.dataset.rec); } catch (err) { toast(err.message); } return; }
    const plan = e.target.closest('[data-plan]');
    if (plan) { try { await api(`/api/recordings/${openId}/plan`, { index: +plan.dataset.plan }); plan.disabled = true; plan.textContent = 'Added'; } catch (err) { toast(err.message); } return; }
    if (e.target.id === 'recDelete' && confirm('Delete this recording, its transcript and its summary?')) {
      try { await api(`/api/recordings/${openId}/delete`, {}); openId = null; $('#recDetail').innerHTML = ''; load(); } catch (err) { toast(err.message); }
    }
    if (e.target.id === 'recUploadBtn') $('#recFile').click();
  });

  document.addEventListener('change', e => {
    if (e.target.id !== 'recFile' || !e.target.files[0]) return;
    const file = e.target.files[0], xhr = new XMLHttpRequest(), out = $('#recUploadState');
    xhr.open('POST', '/api/recordings?name=' + encodeURIComponent(file.name) + '&title=' + encodeURIComponent(file.name.replace(/\.[^.]+$/, '')));
    xhr.upload.onprogress = p => { if (p.lengthComputable) out.textContent = 'Uploading ' + Math.round(p.loaded / p.total * 100) + '%'; };
    xhr.onload = () => { out.textContent = ''; let body = {}; try { body = JSON.parse(xhr.responseText); } catch (_) {} xhr.status === 200 ? (toast('Uploaded. Sage will process it when idle.'), load()) : toast(body.error || 'Upload failed'); };
    xhr.onerror = () => { out.textContent = ''; toast('Upload failed'); };
    xhr.send(file); e.target.value = '';
  });

  return { load };
})();
