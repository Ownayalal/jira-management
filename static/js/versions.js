// Dedicated Fix Versions page: lazy ticket counts + progress, filtering, and full management.
function toastHost(){let h=document.getElementById('toast');if(!h){h=document.createElement('div');h.id='toast';}if(h.parentNode!==document.body)document.body.appendChild(h);return h;}
function toast(msg,ok){const d=document.createElement('div');d.className='t '+(ok?'ok':'err');d.textContent=msg;toastHost().appendChild(d);setTimeout(()=>d.remove(),4000);}
function _g(id){return document.getElementById(id);}
const CARDS=[...document.querySelectorAll('.vp-card')];
let _vrfdCard=null,_vrfdPreview=null;

// ── lazy per-version stats (concurrency-limited) ──────────────────────────
async function loadStats(){
  let i=0;const N=CARDS.length,C=6;
  async function worker(){
    while(i<N){
      const card=CARDS[i++],id=card.dataset.id,box=card.querySelector('[data-stats]');
      try{
        const r=await fetch('/api/version-stats/'+id+'?name='+encodeURIComponent(card.dataset.name));const d=await r.json();
        if(!d||!d.ok){box.querySelector('.vp-count-txt').textContent='—';continue;}
        const total=d.total||0,resolved=d.resolved||0,pct=total?Math.round(resolved/total*100):0;
        card.dataset.total=total;
        box.querySelector('.vp-bar-fill').style.width=pct+'%';
        if(total===0)box.querySelector('.vp-bar').classList.add('empty');
        box.querySelector('.vp-count-txt').innerHTML=total?('<b>'+total+'</b> ticket'+(total===1?'':'s')+' · '+resolved+' done ('+pct+'%)'):'no tickets';
      }catch(e){box.querySelector('.vp-count-txt').textContent='—';}
      // Released cards: disable "To PV" when no ticket is Ready for Deploy.
      const promote=card.querySelector('.vp-promote-btn');
      if(promote){
        try{
          const rr=await fetch('/api/version-ready-count?name='+encodeURIComponent(card.dataset.name));
          const rd=await rr.json();
          if(rd&&rd.ok){
            if(rd.ready===0){promote.disabled=true;promote.title='No tickets are Ready for Deploy';}
            else{promote.title=rd.ready+' ticket'+(rd.ready===1?'':'s')+' Ready for Deploy → Pending Verification';}
          }
        }catch(e){}
      }
    }
  }
  await Promise.all(Array.from({length:Math.min(C,N)},worker));
}

// ── filtering (name search + product + archived toggle) ───────────────────
function selectVal(id){const el=_g(id);return el?(el.tomselect?el.tomselect.getValue():el.value):'';}
function filterVersions(){
  const q=(_g('vsearch').value||'').toLowerCase().trim(),prod=selectVal('vprod'),showArch=_g('vshowarch').checked,vst=selectVal('vstatus');
  document.querySelectorAll('.vp-group').forEach(sec=>{
    let shown=0;
    sec.querySelectorAll('.vp-card').forEach(card=>{
      const okP=!prod||card.dataset.product===prod;
      const okA=showArch||card.dataset.archived!=='1';
      const okS=!vst||(vst==='released'?card.dataset.released==='1':card.dataset.released!=='1');
      const okQ=!q||card.dataset.name.toLowerCase().includes(q);
      const v=okP&&okA&&okS&&okQ;card.style.display=v?'':'none';if(v)shown++;
    });
    sec.style.display=shown?'':'none';
  });
}
function initVersionSelects(){
  if(!window.TomSelect)return;
  ['vprod','vstatus'].forEach(id=>{
    const el=_g(id);
    if(!el||el.tomselect)return;
    const ph=(el.options[0]&&el.options[0].value==='')?el.options[0].text:'';
    const ts=new TomSelect(el,{allowEmptyOption:true,maxOptions:null,plugins:['clear_button'],placeholder:ph,dropdownParent:'body'});
    const upd=()=>ts.wrapper.classList.toggle('ts-has-val',!!ts.getValue());
    ts.on('change',()=>{upd();filterVersions();});
    upd();
  });
  initMoveSelect();
}
function initMoveSelect(){
  const el=_g('vdel-move');
  if(!el||!window.TomSelect||el.tomselect)return;
  const ph=(el.options[0]&&el.options[0].value==='')?el.options[0].text:'';
  new TomSelect(el,{allowEmptyOption:true,maxOptions:null,placeholder:ph,dropdownParent:'body'});
}
// ── product groups: collapse/expand + drag-to-reorder (persisted in localStorage) ──
function _grpLS(k,d){try{return JSON.parse(localStorage.getItem(k)||d);}catch(_){return JSON.parse(d);}}
function toggleGroup(sec){
  sec.classList.toggle('collapsed');
  const set=new Set(_grpLS('vpCollapsed','[]'));
  const p=sec.dataset.product;sec.classList.contains('collapsed')?set.add(p):set.delete(p);
  try{localStorage.setItem('vpCollapsed',JSON.stringify([...set]));}catch(_){}
}
function saveGroupOrder(){
  const order=[...document.querySelectorAll('.vp-group')].map(s=>s.dataset.product);
  try{localStorage.setItem('vpOrder',JSON.stringify(order));}catch(_){}
}
function applyGroupPrefs(){
  const wrap=document.querySelector('.vp-wrap');if(!wrap)return;
  const order=_grpLS('vpOrder','[]');
  order.forEach(p=>{const s=document.querySelector('.vp-group[data-product="'+CSS.escape(p)+'"]');if(s)wrap.appendChild(s);});
  const collapsed=new Set(_grpLS('vpCollapsed','[]'));
  document.querySelectorAll('.vp-group').forEach(s=>{if(collapsed.has(s.dataset.product))s.classList.add('collapsed');});
}
let _gdrag=null,_gmoved=false;
function setupGroups(){
  document.querySelectorAll('.vp-group').forEach(sec=>{
    const h=sec.querySelector('.vp-group-h');if(!h)return;
    h.addEventListener('click',()=>{if(_gmoved){_gmoved=false;return;}toggleGroup(sec);});
    h.addEventListener('dragstart',e=>{_gdrag=sec;_gmoved=false;sec.classList.add('vp-gdragging');e.dataTransfer.effectAllowed='move';try{e.dataTransfer.setData('text/plain','g');}catch(_){}});
    h.addEventListener('dragend',()=>{sec.classList.remove('vp-gdragging');document.querySelectorAll('.vp-gover').forEach(x=>x.classList.remove('vp-gover'));_gdrag=null;});
    sec.addEventListener('dragover',e=>{if(!_gdrag||_gdrag===sec)return;e.preventDefault();_gmoved=true;sec.classList.add('vp-gover');});
    sec.addEventListener('dragleave',()=>sec.classList.remove('vp-gover'));
    sec.addEventListener('drop',e=>{e.preventDefault();sec.classList.remove('vp-gover');if(!_gdrag||_gdrag===sec)return;
      const wrap=sec.parentNode,secs=[...wrap.querySelectorAll('.vp-group')];
      if(secs.indexOf(_gdrag)<secs.indexOf(sec))sec.after(_gdrag);else sec.before(_gdrag);
      saveGroupOrder();});
  });
}

// ── create / edit modal ───────────────────────────────────────────────────
let _vmCard=null;
function openCreate(){
  _vmCard=null;_g('vm-title').textContent='New version';
  _g('vm-name').value='';_g('vm-date').value='';_g('vm-released').checked=false;_g('vm-archived').checked=false;
  _g('vm-arch-wrap').style.display='none';_g('vm-danger').style.display='none';
  _g('vmodal').classList.add('on');lucide.createIcons();setTimeout(()=>_g('vm-name').focus(),50);
}
function editVersion(btn){
  const card=btn.closest('.vp-card');_vmCard=card;
  _g('vm-title').textContent='Edit version';
  _g('vm-name').value=card.dataset.name;_g('vm-date').value=card.dataset.date||'';
  _g('vm-released').checked=card.dataset.released==='1';_g('vm-archived').checked=card.dataset.archived==='1';
  _g('vm-arch-wrap').style.display='';_g('vm-danger').style.display='';
  _g('vmodal').classList.add('on');lucide.createIcons();setTimeout(()=>_g('vm-name').focus(),50);
}
function closeVModal(){_g('vmodal').classList.remove('on');}
async function saveVModal(){
  const name=_g('vm-name').value.trim();
  if(!name){toast('Version name is required.',false);_g('vm-name').focus();return;}
  const btn=_g('vm-save');btn.disabled=true;
  const payload={name:name,released:_g('vm-released').checked};
  const dv=_g('vm-date').value;if(dv)payload.releaseDate=dv;
  let url;
  if(_vmCard){url='/api/update-version';payload.id=_vmCard.dataset.id;payload.archived=_g('vm-archived').checked;}
  else{url='/api/create-version';}
  try{
    const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(d.ok){toast('Version “'+name+'” saved  ✓',true);setTimeout(()=>location.reload(),400);}
    else{toast('Save failed: '+(d.error||d.status),false);btn.disabled=false;}
  }catch(e){toast('Error: '+e,false);btn.disabled=false;}
}

// ── bulk create modal ───────────────────────────────────────────────────────
function openBulkCreate(){
  _g('vb-names').value='';_g('vb-date').value='';_g('vb-released').checked=false;_g('vb-result').innerHTML='';
  _g('vbulkModal').classList.add('on');lucide.createIcons();setTimeout(()=>_g('vb-names').focus(),50);
}
function closeBulkCreate(){_g('vbulkModal').classList.remove('on');}
function bulkVersionNames(){
  return (_g('vb-names').value||'').split(/\r?\n/).map(s=>s.trim()).filter(Boolean);
}
function renderBulkResult(data){
  const box=_g('vb-result'),rows=data.rows||[],c=data.counts||{};
  if(!rows.length){box.innerHTML='';return;}
  let html='<div class="vb-summary"><span>Created <b>'+(c.created||0)+'</b></span><span>Skipped <b>'+(c.skipped||0)+'</b></span><span>Failed <b>'+(c.failed||0)+'</b></span></div>';
  html+='<div class="vb-list">';
  rows.forEach(r=>{
    const cls=r.created?'ok':(r.skipped?'skip':'fail');
    const note=r.created?'created':(r.skipped?(r.note||'skipped'):(r.error||r.status||'failed'));
    html+='<div class="vb-row '+cls+'"><b>'+_esc(r.name||'')+'</b><span>'+_esc(note)+'</span></div>';
  });
  html+='</div>';
  box.innerHTML=html;
}
async function saveBulkCreate(){
  const names=bulkVersionNames(),btn=_g('vb-save');
  if(!names.length){toast('Add at least one version name.',false);_g('vb-names').focus();return;}
  btn.disabled=true;btn.innerHTML='<i data-lucide="loader-circle"></i>Creating...';lucide.createIcons();
  const payload={names:names,released:_g('vb-released').checked};
  const dv=_g('vb-date').value;if(dv)payload.releaseDate=dv;
  try{
    const r=await fetch('/api/create-versions-bulk',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();renderBulkResult(d);
    const c=d.counts||{};
    if(d.ok){toast('Created '+(c.created||0)+' version(s)'+(c.skipped?' · '+c.skipped+' skipped':''),true);setTimeout(()=>location.reload(),700);}
    else{toast('Bulk create finished with '+(c.failed||0)+' failed',false);btn.disabled=false;btn.innerHTML='<i data-lucide="check-check"></i> Create versions';lucide.createIcons();}
  }catch(e){
    toast('Error: '+e,false);btn.disabled=false;btn.innerHTML='<i data-lucide="check-check"></i> Create versions';lucide.createIcons();
  }
}

// ── delete flow ─────────────────────────────────────────────────────────────
function deleteVersion(){
  if(!_vmCard)return;
  const name=_vmCard.dataset.name,total=_vmCard.dataset.total,id=_vmCard.dataset.id;
  closeVModal();
  const cnt=(total===undefined)?'':' It is currently the fix version on <b>'+total+'</b> ticket(s).';
  _g('vdel-msg').innerHTML='Delete <b style="color:var(--pink-ink)">'+name+'</b>?'+cnt+' This cannot be undone.';
  // populate "move to" with every OTHER version
  const sel=_g('vdel-move');if(sel.tomselect)sel.tomselect.destroy();
  sel.innerHTML='<option value="">— just remove the version from those tickets —</option>';
  CARDS.filter(c=>c.dataset.id!==id).forEach(c=>{const o=document.createElement('option');o.value=c.dataset.id;o.textContent=c.dataset.name;sel.appendChild(o);});
  initMoveSelect();
  sel.dataset.delid=id;
  _g('vdelModal').classList.add('on');lucide.createIcons();
}
function closeVDel(){_g('vdelModal').classList.remove('on');}
async function confirmDelete(){
  const sel=_g('vdel-move'),id=sel.dataset.delid,ok=_g('vdel-ok');
  if(!id)return;ok.disabled=true;
  const payload={id:id};if(sel.value)payload.moveFixIssuesTo=sel.value;
  try{
    const r=await fetch('/api/delete-version',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(d.ok){toast('Version deleted  ✓',true);setTimeout(()=>location.reload(),400);}
    else{toast('Delete failed: '+(d.error||d.status),false);ok.disabled=false;}
  }catch(e){toast('Error: '+e,false);ok.disabled=false;}
}

document.addEventListener('keydown',e=>{if(e.key!=='Escape')return;
  if(_g('vrnModal').classList.contains('on'))closeReleaseNotes();
  else if(_g('vrfdModal').classList.contains('on'))closeReleaseMove();
  else if(_g('vbulkModal').classList.contains('on'))closeBulkCreate();
  else if(_g('vdelModal').classList.contains('on'))closeVDel();
  else if(_g('vmodal').classList.contains('on'))closeVModal();});

// ── released-version status move: Ready for Deploy -> Pending Verification ─
function _esc(s){return String(s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function _statusBadge(st){const cols={'Ready for Deploy':'#00857a','Prod Testing':'#087e9b','Pending Verification':'#008da6','Done':'#006644','Cancelled':'#97a0af','In Progress':'#0052cc','Under Testing':'#ff8b00','Ready for Test':'#6554c0','New':'#42526e','Assigned':'#5243aa','Ready for Code Review':'#0747a6'};return '<span class="lookup-status" style="background:'+(cols[st]||'#42526e')+'">'+_esc(st||'—')+'</span>';}
function _ticketRows(rows,empty){
  if(!rows||!rows.length)return '<div class="lookup-empty">'+_esc(empty)+'</div>';
  let out='<div class="lookup-table-wrap"><table class="lookup-table"><thead><tr><th>Key</th><th>Summary</th><th>Status</th><th>Assignee</th><th>Note</th></tr></thead><tbody>';
  rows.forEach(r=>{
    const key=r.url?'<a class="lookup-link" href="'+_esc(r.url)+'" target="_blank" rel="noopener">'+_esc(r.key)+'</a>':_esc(r.key||'');
    out+='<tr><td>'+key+'</td><td class="lookup-input">'+_esc(r.summary)+'</td><td>'+_statusBadge(r.status)+'</td><td>'+(r.assignee?_esc(r.assignee):'<span class="muted">—</span>')+'</td><td><div class="lookup-note">'+_esc(r.error||r.note||'')+'</div></td></tr>';
  });
  out+='</tbody></table></div>';
  return out;
}
function renderReleasePreview(data){
  const sum=_g('vrfd-summary'),box=_g('vrfd-results'),run=_g('vrfd-run');
  const c=data.counts||{};
  sum.innerHTML='<span><b>'+_esc(data.version)+'</b></span><span class="lookup-stats">'+
    '<span class="lookup-chip">Total <b>'+(c.total||0)+'</b></span>'+
    '<span class="lookup-chip">Ready for Deploy <b>'+(c.ready||0)+'</b></span>'+
    '<span class="lookup-chip">Review <b>'+(c.review||0)+'</b></span></span>';
  box.innerHTML='<div class="vrfd-section"><div class="vrfd-title">Eligible to move</div>'+_ticketRows(data.ready,'No Ready for Deploy tickets found.')+'</div>'+
    '<div class="vrfd-section"><div class="vrfd-title">Needs review</div>'+_ticketRows(data.review,'No tickets need review.')+'</div>';
  run.disabled=!data.ready||!data.ready.length;
}
function renderReleaseResult(data){
  const sum=_g('vrfd-summary'),box=_g('vrfd-results'),run=_g('vrfd-run');
  const c=data.counts||{};
  sum.innerHTML='<span><b>'+_esc(data.version)+'</b> completed</span><span class="lookup-stats">'+
    '<span class="lookup-chip">Updated <b>'+(c.updated||0)+'</b></span>'+
    '<span class="lookup-chip">Failed <b>'+(c.failed||0)+'</b></span>'+
    '<span class="lookup-chip">Review <b>'+(c.review||0)+'</b></span></span>';
  box.innerHTML='<div class="vrfd-section"><div class="vrfd-title">Moved to Pending Verification</div>'+_ticketRows(data.updated,'No tickets were moved.')+'</div>'+
    '<div class="vrfd-section"><div class="vrfd-title">Failed</div>'+_ticketRows(data.failed,'No failures.')+'</div>'+
    '<div class="vrfd-section"><div class="vrfd-title">Still needs review</div>'+_ticketRows(data.review,'No tickets need review.')+'</div>';
  run.disabled=true;
}
async function openReleaseMove(btn){
  const card=btn.closest('.vp-card');_vrfdCard=card;_vrfdPreview=null;
  _g('vrfdModal').classList.add('on');_g('vrfd-run').disabled=true;
  _g('vrfd-summary').textContent='Loading tickets…';
  _g('vrfd-results').innerHTML='<div class="lookup-loading">Checking statuses…</div>';
  lucide.createIcons();
  try{
    const r=await fetch('/api/version-release-preview',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:card.dataset.name})});
    const d=await r.json();
    if(!d.ok){_g('vrfd-results').innerHTML='<div class="lookup-empty">Preview failed: '+_esc(d.error||d.status)+'</div>';return;}
    _vrfdPreview=d;renderReleasePreview(d);lucide.createIcons();
  }catch(e){_g('vrfd-results').innerHTML='<div class="lookup-empty">Preview failed: '+_esc(e)+'</div>';}
}
function closeReleaseMove(){_g('vrfdModal').classList.remove('on');}
async function confirmReleaseMove(){
  if(!_vrfdCard||!_vrfdPreview||!_vrfdPreview.ready.length)return;
  const btn=_g('vrfd-run'),orig=btn.innerHTML;btn.disabled=true;btn.innerHTML='<span class="spin" style="border-color:rgba(255,255,255,.5);border-top-color:#fff"></span>Moving…';
  try{
    const r=await fetch('/api/version-rfd-to-pv',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:_vrfdCard.dataset.name})});
    const d=await r.json();
    if(d.ok||d.updated||d.failed){renderReleaseResult(d);toast('Moved '+((d.counts||{}).updated||0)+' ticket(s)  ✓',!(d.failed&&d.failed.length));}
    else{_g('vrfd-results').innerHTML='<div class="lookup-empty">Move failed: '+_esc(d.error||d.status)+'</div>';btn.disabled=false;}
  }catch(e){_g('vrfd-results').innerHTML='<div class="lookup-empty">Move failed: '+_esc(e)+'</div>';btn.disabled=false;}
  btn.innerHTML=orig;
}

// ── one-click release notes (Anthropic Claude, prompt editable at /release-notes) ──
let _vrnVer='',_vrnMd='';
function openReleaseNotes(btn){
  _vrnVer=btn.closest('.vp-card').dataset.name;
  _g('vrn-ver').textContent=_vrnVer;
  _vrnHideActions();_vrnEndEdit();
  _g('vrnModal').classList.add('on');
  if(window.lucide)lucide.createIcons();
  loadOrGenerate();
}
function closeReleaseNotes(){_g('vrnModal').classList.remove('on');}
function _vrnHideActions(){['vrn-copy','vrn-edit','vrn-savebtn'].forEach(id=>{const el=_g(id);if(el)el.style.display='none';});}
function _vrnEndEdit(){_g('vrn-ta').style.display='none';_g('vrn-out').style.display='';}
function _fmtWhen(s){return s?String(s).slice(0,16).replace('T',' '):'';}
// Load the saved note first; only generate when there isn't one yet.
async function loadOrGenerate(){
  const out=_g('vrn-out');_vrnEndEdit();
  out.innerHTML='<div class="rn-loading"><span class="spin"></span> Loading…</div>';
  try{
    const r=await fetch('/api/release-note?name='+encodeURIComponent(_vrnVer));const d=await r.json();
    if(d&&d.ok&&d.exists){showNote(d.markdown,'Saved '+_fmtWhen(d.updatedAt)+(d.ticketCount?(' · '+d.ticketCount+' tickets'):''));return;}
  }catch(e){}
  genReleaseNotes();
}
function showNote(md,meta){
  _vrnMd=md||'';_vrnEndEdit();
  _g('vrn-out').innerHTML=(meta?'<div class="rn-meta">'+_esc(meta)+'</div>':'')+'<div class="rn-md">'+_mdToHtml(_vrnMd)+'</div>';
  _g('vrn-copy').style.display='';_g('vrn-edit').style.display='';_g('vrn-savebtn').style.display='none';
  if(window.lucide)lucide.createIcons();
}
function markCardNoted(){
  const card=[...document.querySelectorAll('.vp-card')].find(c=>c.dataset.name===_vrnVer);
  if(card){const b=card.querySelector('.vp-notes-btn');if(b&&!b.classList.contains('has-notes')){b.classList.add('has-notes');b.insertAdjacentHTML('beforeend',' <span class="vp-notes-dot" title="Saved release note">✓</span>');}}
}
function editNotes(){
  const ta=_g('vrn-ta');ta.value=_vrnMd;ta.style.display='';_g('vrn-out').style.display='none';
  _g('vrn-edit').style.display='none';_g('vrn-copy').style.display='none';_g('vrn-savebtn').style.display='';ta.focus();
}
async function saveNotes(){
  const md=_g('vrn-ta').value,btn=_g('vrn-savebtn');btn.disabled=true;
  try{
    const r=await fetch('/api/release-note',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:_vrnVer,markdown:md})});
    const d=await r.json();
    if(d.ok){markCardNoted();showNote(md,'Saved '+_fmtWhen(d.updatedAt));toast('Release note saved  ✓',true);}
    else toast('Save failed: '+(d.error||''),false);
  }catch(e){toast('Error: '+e,false);}
  btn.disabled=false;
}
function _mdToHtml(md){
  const esc=s=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  const lines=(md||'').split('\n');let html='',list=null;
  const inline=t=>esc(t).replace(/\*\*([^*]+)\*\*/g,'<b>$1</b>').replace(/`([^`]+)`/g,'<code>$1</code>').replace(/\[([^\]]+)\]\(([^)]+)\)/g,'<a href="$2" target="_blank">$1</a>');
  const close=()=>{if(list){html+='</'+list+'>';list=null;}};
  for(let raw of lines){const l=raw.trimEnd();let m;
    if(m=l.match(/^(#{1,4})\s+(.*)$/)){close();const n=m[1].length;html+='<h'+n+'>'+inline(m[2])+'</h'+n+'>';continue;}
    if(m=l.match(/^\s*[-*]\s+(.*)$/)){if(list!=='ul'){close();list='ul';html+='<ul>';}html+='<li>'+inline(m[1])+'</li>';continue;}
    if(m=l.match(/^\s*\d+\.\s+(.*)$/)){if(list!=='ol'){close();list='ol';html+='<ol>';}html+='<li>'+inline(m[1])+'</li>';continue;}
    if(!l.trim()){close();continue;}
    close();html+='<p>'+inline(l)+'</p>';
  }
  close();return html;
}
async function genReleaseNotes(){
  const out=_g('vrn-out'),regen=_g('vrn-regen');
  _vrnEndEdit();regen.disabled=true;_vrnHideActions();
  out.innerHTML='<div class="rn-loading"><span class="spin"></span> Generating release notes with Claude… this can take several seconds.</div>';
  try{
    const r=await fetch('/api/generate-release-note',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({name:_vrnVer})});
    const d=await r.json();
    if(d.ok){markCardNoted();showNote(d.markdown,d.ticketCount+' tickets · '+(d.model||'')+' · saved '+_fmtWhen(d.updatedAt));}
    else{_vrnMd='';out.innerHTML='<div class="rn-err">'+(d.error||'Generation failed')+(/claude code|CLAUDE_BIN|logged in/i.test(String(d.error||''))?' <a href="/release-notes" target="_blank">Open settings</a>':'')+'</div>';if(window.lucide)lucide.createIcons();}
  }catch(e){out.innerHTML='<div class="rn-err">Error: '+e+'</div>';}
  regen.disabled=false;
}
function copyNotes(){
  const b=_g('vrn-copy'),ta=document.createElement('textarea');ta.value=_vrnMd;document.body.appendChild(ta);ta.select();
  try{document.execCommand('copy');b.innerHTML='✓ Copied';setTimeout(()=>{b.innerHTML='<i data-lucide=\"copy\"></i> Copy';if(window.lucide)lucide.createIcons();},1800);}catch(e){toast('Copy failed',false);}
  ta.remove();
}
// ── drag-to-reorder within a product group (persists to Jira's version sequence) ──
let _drag=null;
function setupReorder(){
  document.querySelectorAll('.vp-group').forEach(sec=>{
    sec.querySelectorAll('.vp-card').forEach(card=>{
      card.setAttribute('draggable','true');
      card.addEventListener('dragstart',e=>{_drag=card;card.classList.add('vp-dragging');e.dataTransfer.effectAllowed='move';try{e.dataTransfer.setData('text/plain','v');}catch(_){}});
      card.addEventListener('dragend',()=>{card.classList.remove('vp-dragging');document.querySelectorAll('.vp-over').forEach(c=>c.classList.remove('vp-over'));_drag=null;});
      card.addEventListener('dragover',e=>{
        if(!_drag||_drag===card)return;
        if(_drag.closest('.vp-group')!==sec){e.dataTransfer.dropEffect='none';return;}  // same product only
        e.preventDefault();e.dataTransfer.dropEffect='move';card.classList.add('vp-over');
      });
      card.addEventListener('dragleave',()=>card.classList.remove('vp-over'));
      card.addEventListener('drop',e=>{
        e.preventDefault();card.classList.remove('vp-over');
        if(!_drag||_drag===card||_drag.closest('.vp-group')!==sec)return;
        // insert before the drop target, then persist the single move that realises the new order
        card.parentNode.insertBefore(_drag,card);
        persistOrder(_drag,sec);
      });
    });
  });
}
async function persistOrder(card,sec){
  const cards=[...sec.querySelectorAll('.vp-card')],idx=cards.indexOf(card);
  card.classList.add('vp-saving');
  let payload;
  if(idx>0)payload={id:card.dataset.id,after:cards[idx-1].dataset.id};        // follow the card above
  else if(cards[1])payload={id:cards[1].dataset.id,after:card.dataset.id};    // moved to top: put old-first after it
  else{card.classList.remove('vp-saving');return;}
  try{
    const r=await fetch('/api/move-version',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(d.ok)toast('Order updated  ✓',true);
    else{toast('Reorder failed: '+(d.error||d.status),false);setTimeout(()=>location.reload(),700);}
  }catch(e){toast('Error: '+e,false);setTimeout(()=>location.reload(),700);}
  card.classList.remove('vp-saving');
}

try{if(window.lucide)lucide.createIcons();}catch(e){}
initVersionSelects();
applyGroupPrefs();
setupGroups();
setupReorder();
loadStats();
