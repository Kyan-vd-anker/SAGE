/* Sage presence: the header ring is the always-visible orb (tap it to talk), and server events show up as a bubble under it.
   nudge -> bubble (and spoken when read-aloud is on) · offer.ready -> bubble with Yes / No · ui.navigate -> opens that page ("show me the BOM").
   Presentation and event wiring only; it uses the page's own api() and nav buttons. */
(()=>{
const orb=document.getElementById('ringPanel');if(!orb)return;
orb.setAttribute('role','button');orb.tabIndex=0;orb.setAttribute('aria-label','Sage. Tap to talk');
const talk=()=>document.getElementById('micBtn')?.click();
orb.addEventListener('click',talk);
orb.addEventListener('keydown',e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();talk()}});

const bubble=document.createElement('div');bubble.id='nudge';bubble.className='nudge';bubble.setAttribute('role','status');bubble.setAttribute('aria-live','polite');document.body.append(bubble);
let hideTimer=0;
function hide(){bubble.classList.remove('show');clearTimeout(hideTimer)}
function say(text,actions=[],ms=15000){
  bubble.textContent='';
  const p=document.createElement('p');p.textContent=text;bubble.append(p);
  const row=document.createElement('div');row.className='nudgeActions';
  for(const [label,fn] of [...actions,['Dismiss',null]]){
    const b=document.createElement('button');b.type='button';b.textContent=label;if(!fn)b.className='softBtn';
    b.onclick=async()=>{hide();if(fn)try{await fn()}catch(e){}};row.append(b);
  }
  bubble.append(row);bubble.classList.add('show');clearTimeout(hideTimer);if(ms)hideTimer=setTimeout(hide,ms);
}
function speak(text){
  if(!window.sageSpeak||!window.speechSynthesis)return;
  const u=new SpeechSynthesisUtterance(text);speechSynthesis.speak(u);
}
function onEvent(e){
  if(e.kind==='nudge'){say(e.title);speak(e.title)}
  else if(e.kind==='offer.ready'&&e.data?.offer_id){const id=e.data.offer_id;say(e.title,[['Yes',()=>api(`/api/offers/${id}/accept`,{})],['No',()=>api(`/api/offers/${id}/decline`,{})]],0)}
  else if(e.kind==='ui.navigate'&&e.data?.page){document.querySelector(`#nav button[data-page="${CSS.escape(e.data.page)}"]`)?.click()}
}
try{new EventSource('/api/events/stream').onmessage=m=>{try{onEvent(JSON.parse(m.data))}catch{}}}catch{}
window.sagePresence={say};
})();
