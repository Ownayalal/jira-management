const rows=[...document.querySelectorAll('#t tbody tr')],q=document.getElementById('q'),sf=document.getElementById('statusFilter'),c=document.getElementById('count');
const JIRA_BASE=APP.jira;
function statusVals(){const st=document.getElementById('statusFilter');if(!st)return[];if(st.tomselect)return st.tomselect.getValue()||[];return [...st.selectedOptions].map(o=>o.value).filter(Boolean);}
function filt(){const t=q.value.toLowerCase(),sv=statusVals();let n=0;rows.forEach(r=>{const okS=!sv.length||sv.includes(r.dataset.status);const v=okS&&(!t||r.textContent.toLowerCase().includes(t));r.style.display=v?'':'none';if(v)n++});c.textContent=n+' of '+rows.length}
document.querySelectorAll('#t th').forEach(th=>th.onclick=()=>{const i=[...th.parentNode.children].indexOf(th);if(i===0)return;const tb=document.querySelector('#t tbody'),a=th.dataset.a!=='1';th.dataset.a=a?'1':'0';[...tb.querySelectorAll('tr')].sort((x,y)=>{const p=x.children[i].innerText.trim(),r=y.children[i].innerText.trim();return a?p.localeCompare(r,0,{numeric:true}):r.localeCompare(p,0,{numeric:true})}).forEach(r=>tb.appendChild(r))});
function toast(msg,ok){const d=document.createElement('div');d.className='t '+(ok?'ok':'err');d.textContent=msg;document.getElementById('toast').appendChild(d);setTimeout(()=>d.remove(),4000)}
let _confirmCb=null;
function confirmResolve(v){const m=document.getElementById('confirmModal');if(m)m.classList.remove('on');const cb=_confirmCb;_confirmCb=null;if(cb)cb(v);}
function confirmDialog(o){
  return new Promise(res=>{
    const m=document.getElementById('confirmModal');
    if(!m){res(confirm((o.title?o.title+'\\n\\n':'')+((o.html||'').replace(/<[^>]+>/g,' '))));return;}
    document.getElementById('cf-title').textContent=o.title||'Are you sure?';
    document.getElementById('cf-body').innerHTML=o.html||'';
    const ok=document.getElementById('cf-ok');ok.textContent=o.confirm||'Confirm';
    _confirmCb=res;m.classList.add('on');
    if(window.lucide)lucide.createIcons();
    setTimeout(()=>{try{ok.focus();}catch(e){}},40);
  });
}
function notify(text,icon){if(window.Swal){Swal.fire({text:text,icon:icon||'info',confirmButtonColor:'#f89cc4'});}else{alert(text);}}
async function changeFix(sel){
  const key=sel.dataset.key,cur=sel.dataset.cur,nv=sel.value;if(!nv)return;
  const ok=await confirmDialog({title:'Replace fix version of '+key+'?',html:'<div style="font-size:15px;line-height:1.7"><b>'+(cur||'—')+'</b> &rarr; <b style="color:#cd6c98">'+nv+'</b></div><div style="color:#93818c;margin-top:8px;font-size:13px">This writes straight to Jira.</div>',confirm:'Replace'});
  if(!ok){if(sel.tomselect)sel.tomselect.clear(true);else sel.value='';return;}
  const tr=sel.closest('tr');tr.classList.add('saving');
  if(sel.tomselect)sel.tomselect.disable();else sel.disabled=true;
  const anchor=sel.tomselect?sel.tomselect.wrapper:sel;
  const sp=document.createElement('span');sp.className='spin';sp.style.marginLeft='5px';anchor.after(sp);
  fetch('/api/fixversion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,name:nv,old:cur})})
   .then(r=>r.json()).then(d=>{
     if(d.ok){const cf=sel.closest('td').querySelector('.curfix');if(cf)cf.textContent=d.now;sel.dataset.cur=d.now;tr.classList.add('saved');toast(key+'  →  '+d.now+'  ✓',true);}
     else{toast(key+' failed: '+(d.error||d.status),false);}
   }).catch(e=>toast(key+' error: '+e,false))
   .finally(()=>{tr.classList.remove('saving');if(sel.tomselect){sel.tomselect.enable();sel.tomselect.clear(true);}else{sel.disabled=false;sel.value='';}sp.remove();});
}
const selall=document.getElementById('selall'),selcount=document.getElementById('selcount');
function updSel(){const n=document.querySelectorAll('.rowsel:checked').length;selcount.textContent=n+' selected';const bb=document.getElementById('bulkbar');if(bb)bb.classList.toggle('show',n>0);}
document.querySelectorAll('.rowsel').forEach(cb=>cb.addEventListener('change',updSel));
selall.addEventListener('change',()=>{rows.forEach(r=>{if(r.style.display!=='none'){const cb=r.querySelector('.rowsel');if(cb)cb.checked=selall.checked;}});updSel();});
async function bulkApply(){
  const ver=document.getElementById('bulkver').value,checked=[...document.querySelectorAll('.rowsel:checked')];
  if(!ver){notify('Pick a fix version first.','warning');return;}
  if(!checked.length){notify('Select at least one item.','warning');return;}
  const go=await confirmDialog({title:'Bulk set fix version?',html:'Set fix version to <b style="color:#cd6c98">'+ver+'</b> for <b>'+checked.length+'</b> selected issue(s).<div style="color:#93818c;margin-top:8px;font-size:13px">Writes to Jira (replace mode).</div>',confirm:'Apply to '+checked.length});
  if(!go)return;
  const btn=document.getElementById('bulkbtn'),prog=document.getElementById('bulkprog'),ptxt=document.getElementById('progtxt');
  btn.disabled=true;prog.classList.add('on');
  const total=checked.length;let done=0,ok=0,fail=0,idx=0;const C=6;
  checked.forEach(cb=>cb.closest('tr').classList.add('saving'));
  async function worker(){
    while(idx<total){
      const cb=checked[idx++],key=cb.dataset.key,tr=cb.closest('tr');
      const old=(tr.querySelector('.curfix')||{}).textContent||'';
      try{
        const r=await fetch('/api/fixversion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,name:ver,old:old})});
        const d=await r.json();tr.classList.remove('saving');
        if(d.ok){ok++;const cf=tr.querySelector('.curfix');if(cf)cf.textContent=d.now;tr.classList.add('saved');cb.checked=false;}
        else{fail++;toast(key+' failed: '+(d.error||d.status),false);}
      }catch(e){fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }
  }
  await Promise.all(Array.from({length:Math.min(C,total)},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  toast('Bulk done: '+ok+' updated'+(fail?', '+fail+' failed':'')+' → '+ver,fail===0);updSel();
}
async function bulkStatus(){
  const st=document.getElementById('bulkstatus').value,checked=[...document.querySelectorAll('.rowsel:checked')];
  if(!st){notify('Pick a target status first.','warning');return;}
  if(!checked.length){notify('Select at least one item.','warning');return;}
  const go=await confirmDialog({title:'Bulk change status?',html:'Move <b>'+checked.length+'</b> selected issue(s) to <b style="color:#cd6c98">'+st+'</b>.<div style="color:#93818c;margin-top:8px;font-size:13px">Only issues with a direct workflow transition to this status will change; others are reported.</div>',confirm:'Move to '+st});
  if(!go)return;
  const btn=document.getElementById('bulkstatusbtn'),prog=document.getElementById('bulkprog'),ptxt=document.getElementById('progtxt');
  btn.disabled=true;prog.classList.add('on');
  const total=checked.length;let done=0,ok=0,fail=0,idx=0;const C=6;
  checked.forEach(cb=>cb.closest('tr').classList.add('saving'));
  async function worker(){
    while(idx<total){
      const cb=checked[idx++],key=cb.dataset.key,tr=cb.closest('tr');
      try{
        const r=await fetch('/api/transition',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,status:st})});
        const d=await r.json();tr.classList.remove('saving');
        if(d.ok){ok++;const bd=tr.querySelector('.badge');if(bd)bd.textContent=d.now;tr.dataset.status=d.now;tr.classList.add('saved');cb.checked=false;}
        else{fail++;toast(key+': '+(d.error||d.status),false);}
      }catch(e){fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }
  }
  await Promise.all(Array.from({length:Math.min(C,total)},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  toast('Status: '+ok+' moved'+(fail?', '+fail+' failed':'')+' → '+st,fail===0);updSel();filt();
}
// ── description view popup ───────────────────────────────────────────────
function renderDescCell(td){
  const d=td._desc||{key:'',text:''};td.innerHTML='';
  if(d.text.trim()){const h=document.createElement('span');h.className='desc-hidden';h.textContent=d.text;td.appendChild(h);}  // keep text for client-side search
  const b=document.createElement('button');b.type='button';b.className='desc-view';b.setAttribute('onclick','openDesc(this)');
  const i=document.createElement('i');i.setAttribute('data-lucide',d.text.trim()?'eye':'plus');b.appendChild(i);b.appendChild(document.createTextNode(d.text.trim()?' View':' Add'));
  td.appendChild(b);
}
function addDescViewers(){
  document.querySelectorAll('#t tbody td.desc').forEach(td=>{
    if(td._descDone)return;td._descDone=true;
    const det=td.querySelector('details');let text='';
    if(det){const pre=det.querySelector('pre');text=pre?pre.textContent:'';}
    const rc=td.closest('tr').querySelector('.rowsel');const key=rc?rc.dataset.key:'';
    td._desc={key:key,text:text};renderDescCell(td);
  });
}
let _descCur=null;
function openDesc(btn){const td=btn.closest('td.desc');const d=td._desc||{};_descCur={key:d.key,text:d.text||'',td:td};document.getElementById('desc-title').textContent=(d.key?d.key+' — ':'')+'Description';document.getElementById('desc-body').textContent=d.text||'';descViewMode();document.getElementById('descModal').classList.add('on');if(window.lucide)lucide.createIcons();}
function closeDesc(){document.getElementById('descModal').classList.remove('on');}
function _dg(id){return document.getElementById(id);}
function descViewMode(){const has=_descCur&&_descCur.text.trim();_dg('desc-body').style.display='';if(!has)_dg('desc-body').textContent='(no description yet)';_dg('desc-ta').style.display='none';_dg('desc-editbtn').style.display='';_dg('desc-close').style.display='';_dg('desc-cancel').style.display='none';_dg('desc-save').style.display='none';}
function descEdit(){const ta=_dg('desc-ta');ta.value=_descCur?_descCur.text:'';_dg('desc-body').style.display='none';ta.style.display='';ta.focus();_dg('desc-editbtn').style.display='none';_dg('desc-close').style.display='none';_dg('desc-cancel').style.display='';_dg('desc-save').style.display='';}
function descCancel(){descViewMode();}
async function descSave(){
  if(!_descCur||!_descCur.key){notify('No ticket selected.','warning');return;}
  const val=_dg('desc-ta').value,save=_dg('desc-save');save.disabled=true;
  try{
    const r=await fetch('/api/description',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:_descCur.key,description:val})});
    const d=await r.json();
    if(d.ok){_descCur.text=val;if(_descCur.td){_descCur.td._desc.text=val;renderDescCell(_descCur.td);if(window.lucide)lucide.createIcons();}_dg('desc-body').textContent=val;descViewMode();toast(_descCur.key+' description updated  ✓',true);}
    else{toast(_descCur.key+' failed: '+(d.error||d.status),false);save.disabled=false;}
  }catch(e){toast('Error: '+e,false);save.disabled=false;}
  save.disabled=false;
}
function loadViews(){
  const box=document.getElementById('savedviews');box.innerHTML='';
  const v=JSON.parse(localStorage.getItem('jiraViews')||'[]');
  v.forEach((it,i)=>{const a=document.createElement('a');a.className='savedview';a.href='/?jql='+encodeURIComponent(it.jql)+'&max='+APP.maxr+'';a.textContent=it.name;
    const x=document.createElement('b');x.textContent='✕';x.title='remove';x.onclick=(e)=>{e.preventDefault();e.stopPropagation();const arr=JSON.parse(localStorage.getItem('jiraViews')||'[]');arr.splice(i,1);localStorage.setItem('jiraViews',JSON.stringify(arr));loadViews();};
    a.appendChild(x);box.appendChild(a);});
}
async function saveView(){const jql=document.querySelector('input[name=jql]').value;if(!jql){notify('Nothing to save.','warning');return;}
  let name;
  if(window.Swal){const r=await Swal.fire({title:'Save current view',input:'text',inputPlaceholder:'Name this view…',showCancelButton:true,confirmButtonText:'Save',confirmButtonColor:'#f89cc4',cancelButtonColor:'#cdc1c8',reverseButtons:true});name=r.value;}
  else{name=prompt('Name this saved view:');}
  if(!name)return;
  const arr=JSON.parse(localStorage.getItem('jiraViews')||'[]');arr.push({name:name,jql:jql});localStorage.setItem('jiraViews',JSON.stringify(arr));loadViews();}
let modalTSinit=false;
function initModalTS(){
  if(modalTSinit||!window.TomSelect)return;modalTSinit=true;
  const inst={};
  ['#nt-type','#nt-fix','#nt-comp','#nt-asg'].forEach(s=>{const el=document.querySelector(s);if(el)inst[s]=new TomSelect(el,{allowEmptyOption:true,maxOptions:null});});
  // Auto-match component from the chosen fix version's product (e.g. "Merchant Portal 1.25" → component "Merchant Portal").
  const fx=inst['#nt-fix'],cp=inst['#nt-comp'];
  if(fx&&cp){
    cp.on('change',()=>{if(!cp._suppress)cp._autoSet=false;});
    fx.on('change',v=>{
      if(!v)return;
      const prod=v.replace(/\s+[0-9].*$/,'').trim();   // strip the trailing version number
      if(!prod||cp.options[prod]===undefined)return;   // no matching component → leave it
      if(cp.getValue()&&!cp._autoSet)return;           // respect a manual component choice
      cp._suppress=true;cp.setValue(prod);cp._suppress=false;cp._autoSet=true;
    });
  }
}
function ntRenderFiles(){
  const inp=document.getElementById('nt-file'),list=document.getElementById('nt-filelist');if(!inp||!list)return;
  list.innerHTML='';[...inp.files].forEach((f,i)=>{
    const chip=document.createElement('span');chip.className='dz-file';
    if(f.type&&f.type.indexOf('image')===0){const img=document.createElement('img');img.className='dz-thumb';const u=URL.createObjectURL(f);img.src=u;img.onload=()=>URL.revokeObjectURL(u);chip.appendChild(img);}
    chip.appendChild(document.createTextNode(f.name));
    const x=document.createElement('b');x.textContent='✕';x.title='remove';x.onclick=(e)=>{e.stopPropagation();ntRemoveFile(i);};chip.appendChild(x);
    list.appendChild(chip);
  });
}
function ntRemoveFile(i){const inp=document.getElementById('nt-file');const dt=new DataTransfer();[...inp.files].forEach((f,j)=>{if(j!==i)dt.items.add(f);});inp.files=dt.files;ntRenderFiles();}
function ntAddFiles(fl){const inp=document.getElementById('nt-file');if(!inp)return;const dt=new DataTransfer();[...inp.files].forEach(f=>dt.items.add(f));[...fl].forEach(f=>dt.items.add(f));inp.files=dt.files;ntRenderFiles();}
function insertAtCursor(ta,text){const s=ta.selectionStart||0,en=ta.selectionEnd||0;ta.value=ta.value.slice(0,s)+text+ta.value.slice(en);ta.selectionStart=ta.selectionEnd=s+text.length;ta.focus();}
// Paste an image into the description → attach it AND embed a Jira image marker (!filename!) at the cursor.
function onDescPaste(e){
  const items=(e.clipboardData&&e.clipboardData.items)||[];const added=[];let n=0;
  for(const it of items){
    if(it.kind==='file'&&it.type.indexOf('image')===0){
      const f=it.getAsFile();if(!f)continue;
      const ext=((f.type.split('/')[1]||'png').split('+')[0]).replace(/[^a-z0-9]/gi,'')||'png';
      added.push(new File([f],'pasted-'+Date.now()+(n?('-'+n):'')+'.'+ext,{type:f.type}));n++;
    }
  }
  if(!added.length)return;            // no image on the clipboard → let normal paste happen
  e.preventDefault();
  ntAddFiles(added);
  const ta=e.target,marker=added.map(f=>'!'+f.name+'!').join('\n');
  insertAtCursor(ta,(ta.value&&!ta.value.endsWith('\n')?'\n':'')+marker+'\n');
}
function setupDropzone(){
  const dz=document.getElementById('nt-drop'),inp=document.getElementById('nt-file'),desc=document.getElementById('nt-desc');
  if(!dz||!inp||dz._wired)return;dz._wired=true;
  inp.addEventListener('change',ntRenderFiles);
  ['dragenter','dragover'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();e.stopPropagation();dz.classList.add('drag');}));
  dz.addEventListener('dragleave',e=>{e.preventDefault();e.stopPropagation();if(!dz.contains(e.relatedTarget))dz.classList.remove('drag');});
  dz.addEventListener('drop',e=>{e.preventDefault();e.stopPropagation();dz.classList.remove('drag');if(e.dataTransfer&&e.dataTransfer.files)ntAddFiles(e.dataTransfer.files);});
  if(desc)desc.addEventListener('paste',onDescPaste);
}
function openNew(){document.getElementById('newModal').classList.add('on');initModalTS();setupDropzone();const nf=document.getElementById('nt-file');if(nf)nf.value='';const nl=document.getElementById('nt-filelist');if(nl)nl.innerHTML='';setTimeout(()=>{const s=document.getElementById('nt-sum');if(s)s.focus();},60);}
function closeNew(){document.getElementById('newModal').classList.remove('on');}
document.addEventListener('keydown',e=>{if(e.key!=='Escape')return;if(document.getElementById('confirmModal').classList.contains('on'))confirmResolve(false);else if(document.getElementById('descModal').classList.contains('on'))closeDesc();else if(document.getElementById('createdModal').classList.contains('on'))closeCreated();else if(document.getElementById('versionsModal').classList.contains('on'))closeVersions();else if(document.getElementById('newModal').classList.contains('on'))closeNew();});
async function submitNew(){
  const g=id=>document.getElementById(id);
  const sum=g('nt-sum').value.trim();
  if(!sum){notify('Summary is required.','warning');g('nt-sum').focus();return;}
  const btn=g('nt-submit'),orig=btn.innerHTML;btn.disabled=true;btn.innerHTML='<span class="spin" style="border-color:rgba(255,255,255,.5);border-top-color:#fff"></span> Creating…';
  const comp=g('nt-comp').value;
  const payload={summary:sum,description:g('nt-desc').value,issuetype:g('nt-type').value,fixVersion:g('nt-fix').value,components:comp?[comp]:[],assignee:g('nt-asg').value};
  try{
    const r=await fetch('/api/create-issue',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(!d.ok){toast('Create failed: '+(d.error||d.status),false);btn.disabled=false;btn.innerHTML=orig;return;}
    const key=d.key,files=g('nt-file').files;let aok=0,afail=0;
    for(const f of files){
      try{const ar=await fetch('/api/attach?key='+encodeURIComponent(key),{method:'POST',headers:{'X-Filename':encodeURIComponent(f.name)},body:f});const ad=await ar.json();ad.ok?aok++:afail++;}catch(e){afail++;}
    }
    closeNew();
    const amsg=files.length?(aok+' / '+files.length+' file(s) attached'+(afail?' · '+afail+' failed':'')):'';
    showCreated(key,amsg);
  }catch(e){toast('Create error: '+e,false);btn.disabled=false;btn.innerHTML=orig;}
}
let _crKey='';
function showCreated(key,msg){
  _crKey=key;
  document.getElementById('cr-key').textContent=key;
  document.getElementById('cr-msg').textContent=msg||'Created successfully in Jira.';
  document.getElementById('cr-open').href=JIRA_BASE+'/browse/'+key;
  const cc=document.getElementById('cr-copy');if(cc)cc.innerHTML='<i data-lucide="copy"></i> Copy link';
  document.getElementById('createdModal').classList.add('on');
  if(window.lucide)lucide.createIcons();
}
function closeCreated(){document.getElementById('createdModal').classList.remove('on');}
function crCopy(){copyLink(_crKey);const b=document.getElementById('cr-copy');if(b)b.innerHTML='✓ Copied link';}
// ── inline summary edit ──────────────────────────────────────────────────
function addSummaryButtons(){
  document.querySelectorAll('#t tbody td.summary').forEach(td=>{
    if(td.querySelector('.sum-edit'))return;
    const cp=document.createElement('button');cp.type='button';cp.className='sum-copy';cp.title='Copy summary + Jira link';cp.setAttribute('onclick','copySummary(this)');
    const ci=document.createElement('i');ci.setAttribute('data-lucide','copy');cp.appendChild(ci);td.appendChild(cp);
    const b=document.createElement('button');b.type='button';b.className='sum-edit';b.title='Edit summary';b.setAttribute('onclick','editSummary(this)');
    const i=document.createElement('i');i.setAttribute('data-lucide','pencil');b.appendChild(i);td.appendChild(b);
  });
}
function copySummary(btn){
  const td=btn.closest('td.summary');const summary=(td.textContent||'').trim();
  const rc=td.closest('tr').querySelector('.rowsel');const key=rc?rc.dataset.key:'';
  const text=key?(summary+' '+JIRA_BASE+'/browse/'+key):summary;   // "{summary} {jira link}"
  const done=()=>toast('Copied summary + link  ✓',true);
  if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(done).catch(()=>_copyFallback(text,done));}
  else _copyFallback(text,done);
}
function editSummary(btn){
  const td=btn.closest('td.summary');if(td.classList.contains('editing'))return;
  const tr=td.closest('tr'),rc=tr.querySelector('.rowsel'),key=rc?rc.dataset.key:'';
  const cur=(td.textContent||'').trim(),orig=td.innerHTML;
  td.classList.add('editing');td.innerHTML='';
  const ta=document.createElement('textarea');ta.className='sum-input';ta.value=cur;ta.rows=3;
  const bar=document.createElement('div');bar.className='sum-bar';
  const cancel=document.createElement('button');cancel.type='button';cancel.className='btn-ghost';cancel.textContent='Cancel';
  const save=document.createElement('button');save.type='button';save.textContent='Save';
  bar.appendChild(cancel);bar.appendChild(save);td.appendChild(ta);td.appendChild(bar);ta.focus();ta.select();
  const restore=()=>{td.innerHTML=orig;td.classList.remove('editing');if(window.lucide)lucide.createIcons();};
  cancel.onclick=restore;
  save.onclick=async()=>{
    const val=ta.value.trim();
    if(!val){notify('Summary cannot be empty.','warning');return;}
    if(val===cur){restore();return;}
    save.disabled=true;save.textContent='Saving…';
    try{
      const r=await fetch('/api/summary',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,summary:val,old:cur})});
      const d=await r.json();
      if(d.ok){td.classList.remove('editing');td.textContent=d.now;addSummaryButtons();if(window.lucide)lucide.createIcons();toast(key+' summary updated  ✓',true);}
      else{toast(key+' failed: '+(d.error||d.status),false);save.disabled=false;save.textContent='Save';}
    }catch(e){toast(key+' error: '+e,false);save.disabled=false;save.textContent='Save';}
  };
  ta.addEventListener('keydown',ev=>{if(ev.key==='Enter'&&(ev.metaKey||ev.ctrlKey)){ev.preventDefault();save.onclick();}else if(ev.key==='Escape'){ev.preventDefault();restore();}});
}
// ── manage fix versions ──────────────────────────────────────────────────
function openVersions(){document.getElementById('versionsModal').classList.add('on');loadVersions();}
function closeVersions(){document.getElementById('versionsModal').classList.remove('on');}
async function loadVersions(){
  const box=document.getElementById('ver-list');box.innerHTML='<div class="ver-loading">Loading…</div>';
  try{
    const r=await fetch('/api/versions');const d=await r.json();
    if(!d.ok){box.innerHTML='<div class="ver-loading">Failed to load versions.</div>';return;}
    box.innerHTML='';
    if(!d.versions.length){box.innerHTML='<div class="ver-loading">No versions yet.</div>';return;}
    d.versions.slice().reverse().forEach(v=>box.appendChild(verRow(v)));
    if(window.lucide)lucide.createIcons();
  }catch(e){box.innerHTML='<div class="ver-loading">Error: '+e+'</div>';}
}
function verRow(v){
  const row=document.createElement('div');row.className='ver-row'+(v.archived?' archived':'');row.dataset.id=v.id;
  const nm=document.createElement('input');nm.className='vr-name';nm.type='text';nm.value=v.name||'';
  const dt=document.createElement('input');dt.className='vr-date';dt.type='date';dt.value=v.releaseDate||'';
  const rl=document.createElement('label');rl.className='vr-chk';const rlc=document.createElement('input');rlc.type='checkbox';rlc.className='vr-released';rlc.checked=v.released;rl.appendChild(rlc);rl.appendChild(document.createTextNode('released'));
  const ar=document.createElement('label');ar.className='vr-chk';const arc=document.createElement('input');arc.type='checkbox';arc.className='vr-archived';arc.checked=v.archived;ar.appendChild(arc);ar.appendChild(document.createTextNode('archived'));
  const sv=document.createElement('button');sv.type='button';sv.className='vr-save';sv.textContent='Save';sv.setAttribute('onclick','saveVersion(this)');
  row.appendChild(nm);row.appendChild(dt);row.appendChild(rl);row.appendChild(ar);row.appendChild(sv);
  return row;
}
async function saveVersion(btn){
  const row=btn.closest('.ver-row'),id=row.dataset.id,name=row.querySelector('.vr-name').value.trim();
  if(!name){notify('Version name cannot be empty.','warning');return;}
  const payload={id:id,name:name,released:row.querySelector('.vr-released').checked,archived:row.querySelector('.vr-archived').checked};
  const dv=row.querySelector('.vr-date').value;if(dv)payload.releaseDate=dv;
  btn.disabled=true;btn.textContent='Saving…';
  try{
    const r=await fetch('/api/update-version',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(d.ok){toast('Version “'+name+'” saved  ✓',true);row.classList.toggle('archived',payload.archived);}
    else{toast('Save failed: '+(d.error||d.status),false);}
  }catch(e){toast('Error: '+e,false);}
  btn.disabled=false;btn.textContent='Save';
}
async function createVersion(){
  const nm=document.getElementById('nv-name'),name=nm.value.trim();
  if(!name){notify('Enter a version name.','warning');nm.focus();return;}
  const payload={name:name,released:document.getElementById('nv-released').checked};
  const dv=document.getElementById('nv-date').value;if(dv)payload.releaseDate=dv;
  const btn=document.getElementById('nv-add');btn.disabled=true;
  try{
    const r=await fetch('/api/create-version',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(d.ok){toast('Version “'+name+'” created  ✓',true);nm.value='';document.getElementById('nv-date').value='';document.getElementById('nv-released').checked=false;loadVersions();}
    else{toast('Create failed: '+(d.error||d.status),false);}
  }catch(e){toast('Error: '+e,false);}
  btn.disabled=false;
}
applyColOrder();loadViews();filt();updSel();addSummaryButtons();addKeyCopyButtons();addDescViewers();setupColDrag();
try{if(window.lucide)lucide.createIcons();}catch(e){}
function mkTS(el,opts){if(!window.TomSelect||el.tomselect)return null;const ph=(el.options[0]&&el.options[0].value==='')?el.options[0].text:'';return new TomSelect(el,Object.assign({allowEmptyOption:true,maxOptions:null,placeholder:ph},opts||{}));}
function showLoading(){const o=document.getElementById('loadingOverlay');if(o)o.classList.add('on');}
// ── drag-and-drop column reordering (persisted in localStorage) ─────────────
let _dragCol=null;
function colKey(th){return th.classList.contains('selh')?'__sel':th.textContent.trim();}
function moveColCells(from,to){
  const t=document.getElementById('t');if(!t||from===to)return;
  [t.querySelector('thead tr'),...t.querySelectorAll('tbody tr')].forEach(tr=>{
    const cells=[...tr.children],moving=cells[from],ref=cells[to];if(!moving||!ref)return;
    if(from<to)ref.after(moving);else ref.before(moving);
  });
}
function reorderCol(from,to){moveColCells(from,to);saveColOrder();}
function saveColOrder(){const t=document.getElementById('t');if(!t)return;const keys=[...t.querySelectorAll('thead th')].map(colKey);try{localStorage.setItem('jiraColOrder',JSON.stringify(keys));}catch(_){}}
function applyColOrder(){
  const t=document.getElementById('t');if(!t)return;
  let saved;try{saved=JSON.parse(localStorage.getItem('jiraColOrder')||'null');}catch(_){saved=null;}
  if(!saved||!saved.length)return;
  saved.forEach((key,target)=>{
    const heads=[...t.querySelectorAll('thead th')];
    const cur=heads.findIndex(th=>colKey(th)===key);
    if(cur>=0&&cur!==target)moveColCells(cur,target);
  });
}
function setupColDrag(){
  const t=document.getElementById('t');if(!t)return;
  [...t.querySelectorAll('thead th')].forEach(th=>{
    if(th.classList.contains('selh'))return;
    th.setAttribute('draggable','true');
    th.addEventListener('dragstart',e=>{_dragCol=[...th.parentNode.children].indexOf(th);th.classList.add('col-dragging');e.dataTransfer.effectAllowed='move';try{e.dataTransfer.setData('text/plain','col');}catch(_){}});
    th.addEventListener('dragend',()=>{th.classList.remove('col-dragging');[...t.querySelectorAll('thead th')].forEach(h=>h.classList.remove('col-over'));});
    th.addEventListener('dragover',e=>{if(_dragCol==null)return;e.preventDefault();e.dataTransfer.dropEffect='move';th.classList.add('col-over');});
    th.addEventListener('dragleave',()=>th.classList.remove('col-over'));
    th.addEventListener('drop',e=>{e.preventDefault();th.classList.remove('col-over');const to=[...th.parentNode.children].indexOf(th);if(_dragCol!=null&&_dragCol!==to)reorderCol(_dragCol,to);_dragCol=null;});
  });
}
function _q(s){return (s||'').replace(/"/g,'');}
function initMultiFilter(id,ph){
  const el=document.getElementById(id);
  if(!el||!window.TomSelect||el.tomselect)return;
  const ts=new TomSelect(el,{plugins:['remove_button'],maxOptions:null,hideSelected:true,placeholder:el.selectedOptions.length?'':ph});
  ts._applied=(ts.getValue()||[]).slice().sort().join('|');
  const auto=()=>{const c=(ts.getValue()||[]).slice().sort().join('|');if(c!==ts._applied){ts._applied=c;applyFilters();}};
  ts.on('dropdown_close',auto);
  ts.on('change',()=>{if(!ts.isOpen)auto();});
}
// Collapsible JQL: read-only view by default; expand to edit + run.
function toggleJql(){
  const w=document.getElementById('jqlwrap'),f=document.getElementById('jqlform');
  if(f.style.display==='none'){f.style.display='';w.style.display='none';const inp=f.querySelector('input[name=jql]');if(inp){inp.focus();inp.setSelectionRange(inp.value.length,inp.value.length);}}
  else{f.style.display='none';w.style.display='';}
}
// Copy a Jira issue link to the clipboard.
function copyLink(key){
  const url=JIRA_BASE+'/browse/'+key;
  const done=()=>toast('Link copied · '+key+'  ✓',true);
  if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(url).then(done).catch(()=>_copyFallback(url,done));}
  else _copyFallback(url,done);
}
function _copyFallback(text,done){const ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();try{document.execCommand('copy');done();}catch(e){toast('Copy failed',false);}ta.remove();}
function addKeyCopyButtons(){
  document.querySelectorAll('#t tbody td.key').forEach(td=>{
    if(td.querySelector('.key-copy'))return;
    const tr=td.closest('tr'),rc=tr.querySelector('.rowsel'),key=rc?rc.dataset.key:'';
    if(!key)return;
    const b=document.createElement('button');b.type='button';b.className='key-copy';b.title='Copy Jira link';b.setAttribute('onclick',"copyLink('"+key+"')");
    const i=document.createElement('i');i.setAttribute('data-lucide','copy');b.appendChild(i);td.appendChild(b);
  });
}
// All filters combine with AND: reads fix version + components + summary search from the controls and composes ONE JQL.
function applyFilters(){
  const clauses=['project = YOBO'];
  const fvEl=document.getElementById('fixfilter');
  const fv=fvEl?(fvEl.tomselect?fvEl.tomselect.getValue():fvEl.value):'';
  if(fv==='__NONE__')clauses.push('fixVersion is EMPTY');
  else if(fv)clauses.push('fixVersion = "'+_q(fv)+'"');
  const aEl=document.getElementById('asgfilter');
  const asg=aEl?(aEl.tomselect?aEl.tomselect.getValue():aEl.value):'';
  if(asg==='__UNASSIGNED__')clauses.push('assignee is EMPTY');
  else if(asg)clauses.push('assignee = "'+_q(asg)+'"');
  const tEl=document.getElementById('typefilter');
  let types=tEl?(tEl.tomselect?tEl.tomselect.getValue():[...tEl.selectedOptions].map(o=>o.value)):[];
  if(!Array.isArray(types))types=types?[types]:[];
  if(types.length)clauses.push('issuetype in ('+types.map(v=>'"'+_q(v)+'"').join(', ')+')');
  const cEl=document.getElementById('compfilter');
  let comps=cEl?(cEl.tomselect?cEl.tomselect.getValue():[...cEl.selectedOptions].map(o=>o.value)):[];
  if(!Array.isArray(comps))comps=comps?[comps]:[];
  if(comps.length)clauses.push('component in ('+comps.map(v=>'"'+_q(v)+'"').join(', ')+')');
  const term=_q((document.getElementById('gsearch').value||'').trim());
  if(term){const inc=document.getElementById('gsdesc').checked;clauses.push(inc?'(summary ~ "'+term+'" OR description ~ "'+term+'")':'summary ~ "'+term+'"');}
  showLoading();
  location.href='/?jql='+encodeURIComponent(clauses.join(' AND ')+' ORDER BY updated DESC')+'&max='+APP.maxr+'';
}
function globalSearch(){applyFilters();}
try{
  document.querySelectorAll('#bulkver,#bulkstatus,.favsel,select[name="max"]').forEach(el=>mkTS(el));
  // Status filter is a multi-select (client-side): show rows matching ANY chosen status.
  const st=document.getElementById('statusFilter');
  if(st&&window.TomSelect&&!st.tomselect){const sts=new TomSelect(st,{plugins:['remove_button'],maxOptions:null,hideSelected:true,placeholder:'All statuses'});sts.on('change',filt);}
  // Multi-select server filters (component, type) auto-apply when the dropdown closes or a chip is removed.
  initMultiFilter('compfilter','Component…');
  initMultiFilter('typefilter','Type…');
  // Per-row "change…" pickers → Tom Select too. Capped so a huge result set still loads fast (native fallback above the cap).
  const fs=document.querySelectorAll('.fixsel');
  if(fs.length<=300)fs.forEach(el=>{const ts=mkTS(el,{dropdownParent:'body'});if(ts)ts.wrapper.classList.add('fixsel-ts');});
}catch(e){}
if(new URLSearchParams(location.search).get('new'))openNew();
