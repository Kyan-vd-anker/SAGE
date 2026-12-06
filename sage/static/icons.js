/* Sage dashboard chrome: one stroke-icon set for navigation and toolbar buttons, plus the zone tape tag in the header.
   Pure presentation. It reads the DOM app.js builds and never touches data or routing. */
(()=>{
const P={
chat:'M4 5h16v11H9l-5 4z',studio:'M4 20h4L19 9l-4-4L4 16z M13 7l4 4',planner:'M5 6l1.5 1.5L9 5 M5 12l1.5 1.5L9 11 M5 18l1.5 1.5L9 17 M12 6h8 M12 12h8 M12 18h8',
briefing:'M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8z M12 3v2 M12 19v2 M3 12h2 M19 12h2 M5.6 5.6l1.4 1.4 M17 17l1.4 1.4 M18.4 5.6L17 7 M7 17l-1.4 1.4',
checkins:'M4 12a8 8 0 1 0 16 0 8 8 0 0 0-16 0 M8.5 12l2.5 2.5 4.5-5',focus:'M4 12a8 8 0 1 0 16 0 8 8 0 0 0-16 0 M8.5 12a3.5 3.5 0 1 0 7 0 3.5 3.5 0 0 0-7 0 M12 12h.01',
projects:'M3 7a2 2 0 0 1 2-2h4l2 2h8a2 2 0 0 1 2 2v8a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z','session-review':'M8 4h8v3H8z M6 6H5v14h14V6h-1 M9 12h6 M9 16h4',
decisions:'M12 4v6 M12 10l-5 5v5 M12 10l5 5v5',jobs:'M4 12a8 8 0 1 0 16 0 8 8 0 0 0-16 0 M12 8v4l3 2',
workshop:'M15 4a4 4 0 0 0-3.6 5.6L4 17l3 3 7.4-7.4A4 4 0 0 0 20 9l-2.5 2.2-2.7-.7-.7-2.7z',bench:'M12 4a3 3 0 0 1 3 3v5a3 3 0 0 1-6 0V7a3 3 0 0 1 3-3z M6 11a6 6 0 0 0 12 0 M12 17v3',
measurements:'M3 15l12-12 6 6-12 12z M8 8l2 2 M11 5l1.5 1.5 M5 13l2 2',openscad:'M12 3l8 4.5v9L12 21l-8-4.5v-9z M12 12l8-4.5 M12 12v9 M12 12L4 7.5',
electronics:'M13 3L5 14h6l-1 7 8-11h-6z',prototype:'M12 4l9 5-9 5-9-5z M3 14l9 5 9-5','code-lab':'M9 8l-4 4 4 4 M15 8l4 4-4 4 M13 6l-2 12',
calculations:'M5 4h14v16H5z M8 8h8 M8 13h2 M14 13h2 M8 16.5h2 M14 16.5h2',verification:'M5 4h14v16H5z M8 12l3 3 5-6',
inventory:'M4 8l8-4 8 4v8l-8 4-8-4z M4 8l8 4 8-4 M12 12v8',assets:'M12 4c4.4 0 8 1.1 8 2.5S16.4 9 12 9 4 7.9 4 6.5 7.6 4 12 4z M4 6.5v11C4 18.9 7.6 20 12 20s8-1.1 8-2.5v-11 M4 12c0 1.4 3.6 2.5 8 2.5s8-1.1 8-2.5',
bom:'M4 5h16v14H4z M4 10h16 M10 5v14',versions:'M4 12a8 8 0 1 0 3-6.2 M4 5v4h4 M12 8v4l3 2',handoffs:'M5 12h12 M13 7l5 5-5 5',
failures:'M12 4l9 16H3z M12 10v4 M12 17v.5',troubleshooting:'M4 12a8 8 0 1 0 16 0 8 8 0 0 0-16 0 M9 12a3 3 0 1 0 6 0 3 3 0 0 0-6 0 M6.3 6.3l3.6 3.6 M14.1 14.1l3.6 3.6 M17.7 6.3l-3.6 3.6 M9.9 14.1l-3.6 3.6',
'notebook-search':'M11 4a7 7 0 1 0 0 14 7 7 0 0 0 0-14z M20 20l-4-4','engineering-knowledge':'M6 4h13v16H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2z M9 8h7 M9 12h5',
'engineering-vault':'M4 5h16v4H4z M5 9v10h14V9 M10 13h4',research:'M9 4h6 M10 4v6l-5 9h14l-5-9V4',learner:'M12 4l2 6 6 2-6 2-2 6-2-6-6-2 6-2z',
imports:'M12 16V5 M7 9l5-5 5 5 M5 19h14',memory:'M7 4h10v16l-5-4-5 4z',
knowledge:'M5 6.5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 0 0-3 0 M16 5a1.5 1.5 0 1 0 3 0 1.5 1.5 0 0 0-3 0 M10.5 18a1.5 1.5 0 1 0 3 0 1.5 1.5 0 0 0-3 0 M7.7 7.8l3.3 8.7 M17 6.5l-4.2 10',
system:'M3 5h18v11H3z M9 20h6 M12 16v4',backups:'M5 4h11l3 3v13H5z M8 4v5h7V4 M8 20v-6h8v6',plugins:'M9 3v5 M15 3v5 M6 8h12v3a6 6 0 0 1-12 0z M12 17v4',
tailscale:'M6 11h12v9H6z M8 11V8a4 4 0 0 1 8 0v3',logs:'M5 6h14 M5 12h14 M5 18h9',
speaker:'M4 9v6h4l5 4V5L8 9z M16.5 9a4 4 0 0 1 0 6',clip:'M20 11l-8 8a5 5 0 0 1-7-7l8-8a3.5 3.5 0 0 1 5 5l-8 8a2 2 0 0 1-3-3l7-7',
screen:'M3 5h18v12H3z M8 21h8 M12 17v4',send:'M12 19V5 M6 11l6-6 6 6'
};
const BTN={speakToggle:'speaker',chatFilesBtn:'clip',pcScreenBtn:'system',screenBtn:'screen',micBtn:'bench',sendBtn:'send',dictateWorkshop:'bench',benchDictate:'bench',notifyEnable:'briefing'};
const ZONE_OF={};
const lead=/^\s*(?:[\u{1F300}-\u{1FAFF}←-⇿⌀-➿⬀-⯿]️?|\{ \})\s*/u;
const icon=name=>{const s=document.createElementNS('http://www.w3.org/2000/svg','svg');s.setAttribute('viewBox','0 0 24 24');s.setAttribute('class','ic');s.setAttribute('aria-hidden','true');const p=document.createElementNS('http://www.w3.org/2000/svg','path');p.setAttribute('d',P[name]||P.logs);s.append(p);return s};
const zoneNames={talk:'Talk',plan:'Plan',make:'Make',stock:'Stock',know:'Know',system:'System'};

function decorate(){
  const nav=document.querySelector('#nav');if(!nav)return;
  nav.querySelectorAll('button[data-page]').forEach(b=>{
    const g=b.closest('details.navGroup');if(g&&g.dataset.z)ZONE_OF[b.dataset.page]=g.dataset.z;
    if(b.querySelector(':scope > svg.ic'))return;
    const t=b.firstChild;if(t&&t.nodeType===3)t.remove();
    b.prepend(icon(b.dataset.page));
  });
  for(const [id,name] of Object.entries(BTN)){
    const b=document.getElementById(id);if(!b)continue;
    const t=b.firstChild;
    if(t&&t.nodeType===3&&lead.test(t.nodeValue)){t.nodeValue=t.nodeValue.replace(lead,'');if(!t.nodeValue.trim()&&id!=='speakToggle'&&id!=='sendBtn')t.nodeValue=''}
    if(!b.querySelector(':scope > svg.ic'))b.prepend(icon(name));
    if(id==='sendBtn'&&/↑/.test(b.textContent)){[...b.childNodes].forEach(n=>{if(n.nodeType===3)n.nodeValue=n.nodeValue.replace(/\s*↑/,'')})}
  }
  const rp=document.getElementById('ringPanel'),hr=document.querySelector('main>header .headerRight');
  if(rp&&hr&&rp.parentElement!==hr.parentElement)hr.parentElement.insertBefore(rp,hr);
  const glyph=/^\s*(?:[\u{1F300}-\u{1FAFF}\u23E9-\u23FF\u25A0-\u25FF\u2600-\u27BF]\uFE0F?)\s*/u;
  document.querySelectorAll('main button:not([data-page]),.attachment').forEach(el=>{const t=el.firstChild;if(t&&t.nodeType===3&&glyph.test(t.nodeValue)&&t.nodeValue.trim().length>2)t.nodeValue=t.nodeValue.replace(glyph,'')});
  syncZone();
}
function activePage(){const a=document.querySelector('#nav button.active');return a?a.dataset.page:'chat'}
function syncZone(){
  const z=ZONE_OF[activePage()]||'talk';
  if(document.body.dataset.zone!==z){document.body.dataset.zone=z;const g=document.querySelector('#nav button.active')?.closest('details');if(g)g.open=true}
  const tag=document.getElementById('zoneTag');
  if(tag){tag.dataset.z=z;if(tag.textContent!==zoneNames[z])tag.textContent=zoneNames[z]}
}
let raf=0;const queue=()=>{cancelAnimationFrame(raf);raf=requestAnimationFrame(decorate)};
document.addEventListener('DOMContentLoaded',()=>{decorate();new MutationObserver(queue).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:['class']})});
if(document.readyState!=='loading')decorate();
})();
