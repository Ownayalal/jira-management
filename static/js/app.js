const rows=[...document.querySelectorAll('#t tbody tr')],q=document.getElementById('q'),sf=document.getElementById('statusFilter'),c=document.getElementById('count');
const JIRA_BASE=APP.jira;
function filt(){const t=q.value.toLowerCase(),s=sf.value;let n=0;rows.forEach(r=>{const v=(!s||r.dataset.status===s)&&(!t||r.textContent.toLowerCase().includes(t));r.style.display=v?'':'none';if(v)n++});c.textContent=n+' of '+rows.length}
document.querySelectorAll('#t th').forEach((th,i)=>th.onclick=()=>{if(i===0)return;const tb=document.querySelector('#t tbody'),a=th.dataset.a!=='1';th.dataset.a=a?'1':'0';[...tb.querySelectorAll('tr')].sort((x,y)=>{const p=x.children[i].innerText.trim(),r=y.children[i].innerText.trim();return a?p.localeCompare(r,0,{numeric:true}):r.localeCompare(p,0,{numeric:true})}).forEach(r=>tb.appendChild(r))});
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
function initModalTS(){if(modalTSinit||!window.TomSelect)return;modalTSinit=true;['#nt-type','#nt-fix','#nt-comp','#nt-asg'].forEach(s=>{const el=document.querySelector(s);if(el)new TomSelect(el,{allowEmptyOption:true,maxOptions:null});});}
function openNew(){document.getElementById('newModal').classList.add('on');initModalTS();setTimeout(()=>{const s=document.getElementById('nt-sum');if(s)s.focus();},60);}
function closeNew(){document.getElementById('newModal').classList.remove('on');}
document.addEventListener('keydown',e=>{if(e.key!=='Escape')return;if(document.getElementById('confirmModal').classList.contains('on'))confirmResolve(false);else if(document.getElementById('newModal').classList.contains('on'))closeNew();});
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
    const amsg=files.length?(' · '+aok+'/'+files.length+' file(s)'+(afail?' ('+afail+' failed)':'')):'';
    toast(key+' created'+amsg+'  ✓',true);
    if(window.Swal){await Swal.fire({title:key+' created 🎉',html:'<a href="'+JIRA_BASE+'/browse/'+key+'" target="_blank" style="color:#f07fb0;font-weight:600">Open '+key+' in Jira ↗</a>'+(amsg?'<div style="color:#93818c;margin-top:6px;font-size:13px">'+amsg.replace(/^ · /,'')+'</div>':''),icon:'success',confirmButtonText:'Reload list',confirmButtonColor:'#f89cc4'});}
    location.reload();
  }catch(e){toast('Create error: '+e,false);btn.disabled=false;btn.innerHTML=orig;}
}
loadViews();filt();updSel();
try{if(window.lucide)lucide.createIcons();}catch(e){}
function mkTS(el,opts){if(!window.TomSelect||el.tomselect)return null;const ph=(el.options[0]&&el.options[0].value==='')?el.options[0].text:'';return new TomSelect(el,Object.assign({allowEmptyOption:true,maxOptions:null,placeholder:ph},opts||{}));}
function showLoading(){const o=document.getElementById('loadingOverlay');if(o)o.classList.add('on');}
function _q(s){return (s||'').replace(/"/g,'');}
// All filters combine with AND: reads fix version + components + summary search from the controls and composes ONE JQL.
function applyFilters(){
  const clauses=['project = YOBO'];
  const fvEl=document.getElementById('fixfilter');
  const fv=fvEl?(fvEl.tomselect?fvEl.tomselect.getValue():fvEl.value):'';
  if(fv==='__NONE__')clauses.push('fixVersion is EMPTY');
  else if(fv)clauses.push('fixVersion = "'+_q(fv)+'"');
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
  document.querySelectorAll('#statusFilter,#bulkver,.favsel,select[name="max"]').forEach(el=>mkTS(el));
  const cf=document.getElementById('compfilter');
  if(cf&&window.TomSelect&&!cf.tomselect){
    const cts=new TomSelect(cf,{plugins:['remove_button'],maxOptions:null,hideSelected:true,placeholder:cf.selectedOptions.length?'':'Component…'});
    // Auto-apply the moment the picking is done (dropdown closes) or a chip is removed — no separate button click needed.
    cts._applied=(cts.getValue()||[]).slice().sort().join('|');
    const autoComp=()=>{const c=(cts.getValue()||[]).slice().sort().join('|');if(c!==cts._applied){cts._applied=c;applyFilters();}};
    cts.on('dropdown_close',autoComp);
    cts.on('change',()=>{if(!cts.isOpen)autoComp();});
  }
  // Per-row "change…" pickers → Tom Select too. Capped so a huge result set still loads fast (native fallback above the cap).
  const fs=document.querySelectorAll('.fixsel');
  if(fs.length<=300)fs.forEach(el=>{const ts=mkTS(el,{dropdownParent:'body'});if(ts)ts.wrapper.classList.add('fixsel-ts');});
}catch(e){}
if(new URLSearchParams(location.search).get('new'))openNew();
