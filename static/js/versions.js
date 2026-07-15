// Dedicated Fix Versions page: lazy ticket counts + progress, filtering, and full management.
function toast(msg,ok){const d=document.createElement('div');d.className='t '+(ok?'ok':'err');d.textContent=msg;document.getElementById('toast').appendChild(d);setTimeout(()=>d.remove(),4000);}
function _g(id){return document.getElementById(id);}
const CARDS=[...document.querySelectorAll('.vp-card')];

// ── lazy per-version stats (concurrency-limited) ──────────────────────────
async function loadStats(){
  let i=0;const N=CARDS.length,C=6;
  async function worker(){
    while(i<N){
      const card=CARDS[i++],id=card.dataset.id,box=card.querySelector('[data-stats]');
      try{
        const r=await fetch('/api/version-stats/'+id);const d=await r.json();
        if(!d||!d.ok){box.querySelector('.vp-count-txt').textContent='—';continue;}
        const total=d.total||0,resolved=d.resolved||0,pct=total?Math.round(resolved/total*100):0;
        card.dataset.total=total;
        box.querySelector('.vp-bar-fill').style.width=pct+'%';
        if(total===0)box.querySelector('.vp-bar').classList.add('empty');
        box.querySelector('.vp-count-txt').innerHTML=total?('<b>'+total+'</b> ticket'+(total===1?'':'s')+' · '+resolved+' done ('+pct+'%)'):'no tickets';
      }catch(e){box.querySelector('.vp-count-txt').textContent='—';}
    }
  }
  await Promise.all(Array.from({length:Math.min(C,N)},worker));
}

// ── filtering (name search + product + archived toggle) ───────────────────
function filterVersions(){
  const q=(_g('vsearch').value||'').toLowerCase().trim(),prod=_g('vprod').value,showArch=_g('vshowarch').checked;
  document.querySelectorAll('.vp-group').forEach(sec=>{
    let shown=0;
    sec.querySelectorAll('.vp-card').forEach(card=>{
      const okP=!prod||card.dataset.product===prod;
      const okA=showArch||card.dataset.archived!=='1';
      const okQ=!q||card.dataset.name.toLowerCase().includes(q);
      const v=okP&&okA&&okQ;card.style.display=v?'':'none';if(v)shown++;
    });
    sec.style.display=shown?'':'none';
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

// ── delete flow ─────────────────────────────────────────────────────────────
function deleteVersion(){
  if(!_vmCard)return;
  const name=_vmCard.dataset.name,total=_vmCard.dataset.total,id=_vmCard.dataset.id;
  closeVModal();
  const cnt=(total===undefined)?'':' It is currently the fix version on <b>'+total+'</b> ticket(s).';
  _g('vdel-msg').innerHTML='Delete <b style="color:var(--pink-ink)">'+name+'</b>?'+cnt+' This cannot be undone.';
  // populate "move to" with every OTHER version
  const sel=_g('vdel-move');sel.innerHTML='<option value="">— just remove the version from those tickets —</option>';
  CARDS.filter(c=>c.dataset.id!==id).forEach(c=>{const o=document.createElement('option');o.value=c.dataset.id;o.textContent=c.dataset.name;sel.appendChild(o);});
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
  if(_g('vdelModal').classList.contains('on'))closeVDel();
  else if(_g('vmodal').classList.contains('on'))closeVModal();});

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
setupReorder();
loadStats();
