const rows=[...document.querySelectorAll('#t tbody tr')],q=document.getElementById('q'),sf=document.getElementById('statusFilter'),c=document.getElementById('count');
const _initialViewStatuses=sf?[...sf.selectedOptions].map(o=>o.value).filter(Boolean):[];
if(q)q.value=new URLSearchParams(location.search).get('within')||'';
const JIRA_BASE=APP.jira;
const REQUIRED_STATUS_COLORS={"Blocked":"#c0173e"};
let _idKey='';              // resolved ticket-id key for the current global search (e.g. "YOBO-2983")
let _openOnly=false;
function ensureRequiredStatuses(){
  APP.statusColors=Object.assign({},REQUIRED_STATUS_COLORS,APP.statusColors||{});
  Object.entries(REQUIRED_STATUS_COLORS).forEach(([status])=>{
    ['bulkstatus'].forEach(id=>{
      const sel=document.getElementById(id);
      if(sel&&![...sel.options].some(o=>o.value===status)){
        const opt=document.createElement('option');opt.value=status;opt.textContent=status;sel.appendChild(opt);
      }
    });
  });
}
ensureRequiredStatuses();
function statusVals(){const st=document.getElementById('statusFilter');if(!st)return[];if(st.tomselect)return st.tomselect.getValue()||[];return [...st.selectedOptions].map(o=>o.value).filter(Boolean);}
function isTerminalStatus(s){return ['cancelled','canceled','done'].includes(String(s||'').toLowerCase());}
function jqlHasOpenOnly(){
  const jql=String((APP&&APP.jql)||document.querySelector('.jqlview')?.textContent||'');
  return /status\s+not\s+in\s*\([^)]*\bDone\b[^)]*\bCancelled\b/i.test(jql)||
    /status\s+not\s+in\s*\([^)]*\bCancelled\b[^)]*\bDone\b/i.test(jql);
}
function jqlHasStatusClause(){
  const jql=String((APP&&APP.jql)||document.querySelector('.jqlview')?.textContent||'');
  return /\bstatus\s*(?:!?=|in\b|not\s+in\b|was\b|changed\b|is\b)/i.test(jql);
}
function updateStatusViewport(){
  const viewport=window.visualViewport,style=document.documentElement.style;
  style.setProperty('--status-viewport-width',(viewport?viewport.width:window.innerWidth)+'px');
  style.setProperty('--status-viewport-height',(viewport?viewport.height:window.innerHeight)+'px');
  style.setProperty('--status-viewport-left',(viewport?viewport.offsetLeft:0)+'px');
  style.setProperty('--status-viewport-top',(viewport?viewport.offsetTop:0)+'px');
}
function setupStatusViewport(){
  updateStatusViewport();window.addEventListener('resize',updateStatusViewport);
  if(window.visualViewport){window.visualViewport.addEventListener('resize',updateStatusViewport);window.visualViewport.addEventListener('scroll',updateStatusViewport);}
}
function statusForwardOrder(){return ['new','ready for dev','assigned','in progress','ready for code review','ready for test','under testing','ready for deploy','prod testing','prod tested','pending verification','done'];}
function isBackwardStatusMove(from,to){
  const order=statusForwardOrder(),source=order.indexOf(String(from||'').toLowerCase()),target=order.indexOf(String(to||'').toLowerCase());
  return source>=0&&target>=0&&target<source;
}
function statusTransitionHint(status,from){
  const s=String(status||'').toLowerCase();
  if(s==='new')return 'If Jira has no direct transition to New, this app will reset through Blocked automatically.';
  const forward=statusForwardOrder().slice(1);
  if(forward.includes(s)){
    const tail=s==='done'?' Done tickets may disappear from open-only views.':'';
    if(isBackwardStatusMove(from,status)||String(from||'').toLowerCase()==='blocked'){
      return 'If Jira has no direct transition, this move can pass through Blocked, then New if needed, and advance one step at a time to '+status+'. Each step is verified. The assignee is preserved; the move stops if Jira refuses a step or another edit is detected.';
    }
    return 'The app uses Jira’s API to move through the intermediate workflow statuses, verifying each step until it reaches '+status+'. Earlier destinations can reset through Blocked and New while preserving the assignee. Forward moves never reset through New, Blocked, or Cancelled. For Lynn’s account, forward pickup may temporarily assign the issue to Lynn, then restore its original assignee. The move stops on detected conflicting edits.'+tail;
  }
  return 'Only issues with a direct workflow transition to this status will change; others are reported.';
}
function isDoneTarget(status){return String(status||'').toLowerCase()==='done';}
function statusConfirmTitle(to,key,count){
  if(isDoneTarget(to))return count?'Move '+count+' issue(s) to Done?':'Move '+key+' to Done?';
  return count?'Bulk change status?':'Change status of '+key+'?';
}
function statusConfirmButton(to){return isDoneTarget(to)?'Move to Done':'Change';}
function statusConfirmBody(from,to,count){
  const change=count
    ? 'Move <b>'+count+'</b> selected issue(s) to <b style="color:#cd6c98">'+_esc(to||'—')+'</b>.'
    : '<b>'+_esc(from||'—')+'</b> &rarr; <b style="color:#cd6c98">'+_esc(to||'—')+'</b>';
  return change+'<div style="color:#93818c;margin-top:8px;font-size:13px">'+statusTransitionHint(to,from)+'</div>';
}
function applyRowStatus(tr,status){
  if(!tr||!status)return;
  const bd=tr.querySelector('.badge');
  if(bd){bd.textContent=status;bd.style.background=(APP.statusColors||{})[status]||'#42526e';}
  tr.dataset.status=status;
}
function statusSortIndex(status){
  const order=Object.keys(APP.statusColors||{});
  const idx=order.indexOf(status||'');
  return idx<0?999:idx;
}
function sortCellValue(tr,i){
  const th=document.querySelectorAll('#t th')[i];
  const label=(th&&th.textContent||'').trim().toLowerCase();
  if(label==='status')return {rank:statusSortIndex(tr.dataset.status||''),text:tr.dataset.status||''};
  return {rank:null,text:(tr.children[i]&&tr.children[i].innerText||'').trim()};
}
function filt(){const t=q.value.toLowerCase(),sv=statusVals();let n=0;rows.forEach(r=>{const okS=!sv.length||sv.includes(r.dataset.status);const okOpen=!_openOnly||!isTerminalStatus(r.dataset.status);const v=okS&&okOpen&&(!t||r.textContent.toLowerCase().includes(t));r.style.display=v?'':'none';if(v)n++;else{const cb=r.querySelector('.rowsel');if(cb)cb.checked=false;}});c.textContent=n+' of '+rows.length;updSel();}
function setOpenOnly(on,opts){
  opts=opts||{};
  _openOnly=!!on;
  if(!opts.noPersist)try{localStorage.setItem('jiraOpenOnly',_openOnly?'1':'0');}catch(_){}
  const b=document.getElementById('openOnlyToggle');if(b){b.classList.toggle('on',_openOnly);b.innerHTML=(_openOnly?'<i data-lucide="eye"></i>Showing open only':'<i data-lucide="eye-off"></i>Hide done/cancelled');}
  if(window.lucide)lucide.createIcons();if(!opts.skipFilter)filt();
}
function toggleOpenOnly(){setOpenOnly(!_openOnly,{skipFilter:true});applyFilters();}
function clearSavedFilterState(){
  try{localStorage.setItem('jiraOpenOnly','0');}catch(_){}
}
function initOpenOnly(){
  const inJql=jqlHasOpenOnly();
  const hasStatus=jqlHasStatusClause();
  let remembered=false;try{remembered=localStorage.getItem('jiraOpenOnly')==='1';}catch(_){}
  const explicitQuery=new URLSearchParams(location.search).has('jql');
  setOpenOnly(inJql||(!explicitQuery&&!hasStatus&&remembered),{skipFilter:true,noPersist:explicitQuery||hasStatus});
  // Loading a view must never rebuild its query from the simpler dropdowns.
  filt();
}
document.querySelectorAll('#t th').forEach(th=>th.onclick=()=>{const i=[...th.parentNode.children].indexOf(th);if(i===0)return;const tb=document.querySelector('#t tbody'),a=th.dataset.a!=='1';th.dataset.a=a?'1':'0';[...tb.querySelectorAll('tr')].sort((x,y)=>{const p=sortCellValue(x,i),r=sortCellValue(y,i);let cmp=p.rank!==null&&r.rank!==null?p.rank-r.rank:p.text.localeCompare(r.text,0,{numeric:true});if(cmp===0)cmp=(x.querySelector('.rowsel')?.dataset.key||'').localeCompare(y.querySelector('.rowsel')?.dataset.key||'',0,{numeric:true});return a?cmp:-cmp;}).forEach(r=>tb.appendChild(r))});
function toastHost(){let h=document.getElementById('toast');if(!h){h=document.createElement('div');h.id='toast';}if(h.parentNode!==document.body)document.body.appendChild(h);return h;}
function toast(msg,ok){const d=document.createElement('div');d.className='t '+(ok?'ok':'err');d.textContent=msg;toastHost().appendChild(d);setTimeout(()=>d.remove(),4000)}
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
function shortMsg(s,max){s=String(s||'').replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();max=max||180;return s.length>max?s.slice(0,max-1)+'…':s;}
function fileSizeLabel(bytes){
  bytes=Number(bytes)||0;if(!bytes)return '';
  if(bytes>=1024*1024)return (bytes/1024/1024).toFixed(bytes>=100*1024*1024?0:1)+' MB';
  if(bytes>=1024)return (bytes/1024).toFixed(1)+' KB';
  return bytes+' B';
}
function uploadFailureMsg(file,data){
  const size=fileSizeLabel(file&&file.size);
  const msg=(data&&(data.error||data.warning))||'Upload failed before Jira returned details.';
  const status=data&&data.status&&String(msg).indexOf('Jira returned')!==0?('Jira HTTP '+data.status+': '):'';
  return (file&&file.name?file.name:'file')+(size?' ('+size+')':'')+': '+status+shortMsg(msg,700);
}
async function uploadFilesForIssue(key,files,onProgress){
  files=[...(files||[])];let ok=0,fail=0,idx=0,done=0,warnings=[],errors=[];
  const serial=files.some(f=>(f.type||'').indexOf('video/')===0||f.size>25*1024*1024);
  const C=serial?Math.min(1,files.length||0):Math.min(3,files.length||0);
  async function worker(){
    while(idx<files.length){
      const f=files[idx++];if(onProgress)onProgress(done+1,files.length,f);
      try{
        const headers={'X-Filename':encodeURIComponent(f.name),'X-File-Size':String(f.size||0)};
        if(f.type)headers['X-File-Type']=f.type;
        const r=await fetch('/api/attach?key='+encodeURIComponent(key),{method:'POST',headers:headers,body:f});
        const d=await r.json();if(d.ok){ok++;if(d.warning)warnings.push(uploadFailureMsg(f,d));}else{fail++;errors.push(uploadFailureMsg(f,d));}
      }catch(e){fail++;errors.push((f&&f.name?f.name:'file')+': Browser upload failed before Jira responded: '+shortMsg(e,500));}
      done++;if(onProgress)onProgress(done,files.length,f);
    }
  }
  await Promise.all(Array.from({length:C},worker));
  return {ok,fail,total:files.length,warnings,errors};
}
async function changeFix(sel){
  const key=sel.dataset.key,cur=sel.dataset.cur,nv=sel.value;if(!nv)return;
  const clearing=(nv==='__NONE__'),label=clearing?'— none —':nv;
  const ok=await confirmDialog({title:(clearing?'Clear fix version of ':'Replace fix version of ')+key+'?',html:'<div style="font-size:15px;line-height:1.7"><b>'+(cur||'—')+'</b> &rarr; <b style="color:#cd6c98">'+label+'</b></div><div style="color:#93818c;margin-top:8px;font-size:13px">This writes straight to Jira.</div>',confirm:clearing?'Clear':'Replace'});
  if(!ok){if(sel.tomselect)sel.tomselect.clear(true);else sel.value='';return;}
  const tr=sel.closest('tr');tr.classList.add('saving');
  if(sel.tomselect)sel.tomselect.disable();else sel.disabled=true;
  const anchor=sel.tomselect?sel.tomselect.wrapper:sel;
  const sp=document.createElement('span');sp.className='spin';sp.style.marginLeft='5px';anchor.after(sp);
  fetch('/api/fixversion',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,name:nv,old:cur})})
   .then(r=>r.json()).then(d=>{
     if(d.ok){const cf=sel.closest('td').querySelector('.curfix');if(cf)cf.innerHTML=d.now?_esc(d.now):'<span class="muted">—</span>';sel.dataset.cur=d.now;tr.classList.add('saved');toast(key+'  →  '+(d.now||'(no fix version)')+'  ✓',true);}
     else{toast(key+' failed: '+(d.error||d.status),false);}
   }).catch(e=>toast(key+' error: '+e,false))
   .finally(()=>{tr.classList.remove('saving');if(sel.tomselect){sel.tomselect.enable();sel.tomselect.clear(true);}else{sel.disabled=false;sel.value='';}sp.remove();});
}
const selall=document.getElementById('selall'),selcount=document.getElementById('selcount');
function visibleRows(){return rows.filter(r=>r.style.display!=='none');}
function visibleCheckedRows(){return visibleRows().map(r=>r.querySelector('.rowsel')).filter(cb=>cb&&cb.checked);}
let _stickyHeaderObserver=null;
function updateStickyTableHeaderOffset(){const w=document.querySelector('.wrap');const px=w?Math.max(0,Math.ceil(w.getBoundingClientRect().top)):0;document.documentElement.style.setProperty('--ticket-list-top',px+'px');}
function scheduleStickyTableHeaderOffset(){updateStickyTableHeaderOffset();requestAnimationFrame(updateStickyTableHeaderOffset);}
function setupStickyTableHeader(){scheduleStickyTableHeaderOffset();window.addEventListener('resize',scheduleStickyTableHeaderOffset);if(window.ResizeObserver){const h=document.querySelector('body>header');if(h){_stickyHeaderObserver=new ResizeObserver(scheduleStickyTableHeaderOffset);_stickyHeaderObserver.observe(h);}}}
function updSel(){const vis=visibleRows(),n=visibleCheckedRows().length;selcount.textContent=n+' selected';const bb=document.getElementById('bulkbar');if(bb)bb.classList.toggle('show',n>0);if(selall){selall.checked=!!vis.length&&n===vis.length;selall.indeterminate=n>0&&n<vis.length;}scheduleStickyTableHeaderOffset();}
document.querySelectorAll('.rowsel').forEach(cb=>cb.addEventListener('change',updSel));
selall.addEventListener('change',()=>{rows.forEach(r=>{if(r.style.display!=='none'){const cb=r.querySelector('.rowsel');if(cb)cb.checked=selall.checked;}});updSel();});
// Click anywhere on a row (except links/buttons/inputs/editable cells) toggles its checkbox.
const _rowIgnore='a,button,select,input,textarea,label,.ts-wrapper,.ts-control,.badge,td.assignee,td.reporter,td.type,td.comp,td.prio,[contenteditable]';
const _tbody=document.querySelector('#t tbody');
if(_tbody)_tbody.addEventListener('click',e=>{
  if(e.target.closest(_rowIgnore))return;
  const tr=e.target.closest('tr');if(!tr||tr.style.display==='none')return;
  const cb=tr.querySelector('.rowsel');if(!cb)return;
  cb.checked=!cb.checked;updSel();
});
async function bulkApply(){
  const ver=document.getElementById('bulkver').value,checked=visibleCheckedRows();
  if(!ver){notify('Pick a fix version first.','warning');return;}
  if(!checked.length){notify('Select at least one item.','warning');return;}
  const clearing=(ver==='__NONE__'),verLabel=clearing?'(no fix version)':ver;
  const go=await confirmDialog({title:'Bulk set fix version?',html:(clearing?'Clear the fix version':'Set fix version to <b style="color:#cd6c98">'+ver+'</b>')+' for <b>'+checked.length+'</b> selected issue(s).<div style="color:#93818c;margin-top:8px;font-size:13px">Writes to Jira (replace mode).</div>',confirm:'Apply to '+checked.length});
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
        if(d.ok){ok++;const cf=tr.querySelector('.curfix');if(cf)cf.innerHTML=d.now?_esc(d.now):'<span class="muted">—</span>';tr.classList.add('saved');cb.checked=false;}
        else{fail++;toast(key+' failed: '+(d.error||d.status),false);}
      }catch(e){fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }
  }
  await Promise.all(Array.from({length:Math.min(C,total)},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  toast('Bulk done: '+ok+' updated'+(fail?', '+fail+' failed':'')+' → '+verLabel,fail===0);updSel();
}
async function bulkStatus(){
  const st=document.getElementById('bulkstatus').value,checked=visibleCheckedRows();
  if(!st){notify('Pick a target status first.','warning');return;}
  if(!checked.length){notify('Select at least one item.','warning');return;}
  const go=await confirmDialog({title:statusConfirmTitle(st,'',checked.length),html:statusConfirmBody('',st,checked.length),confirm:'Move to '+st});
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
        if(d.ok){ok++;applyRowStatus(tr,d.now);tr.classList.add('saved');cb.checked=false;}
        else{fail++;if(d.now)applyRowStatus(tr,d.now);toast(key+': '+(d.error||d.status),false);}
      }catch(e){fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }
  }
  await Promise.all(Array.from({length:Math.min(C,total)},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  toast('Status: '+ok+' moved'+(fail?', '+fail+' failed':'')+' → '+st,fail===0);updSel();filt();
}
async function bulkType(){
  const tp=document.getElementById('bulktype').value,checked=visibleCheckedRows();
  if(!tp){notify('Pick a target type first.','warning');return;}
  if(!checked.length){notify('Select at least one item.','warning');return;}
  const go=await confirmDialog({title:'Bulk change type?',html:'Change <b>'+checked.length+'</b> selected issue(s) to type <b style="color:#cd6c98">'+tp+'</b>.<div style="color:#93818c;margin-top:8px;font-size:13px">Writes to Jira. Some type changes may be blocked by Jira (required fields, sub-tasks).</div>',confirm:'Change to '+tp});
  if(!go)return;
  const btn=document.getElementById('bulktypebtn'),prog=document.getElementById('bulkprog'),ptxt=document.getElementById('progtxt');
  btn.disabled=true;prog.classList.add('on');
  const total=checked.length;let done=0,ok=0,fail=0,idx=0;const C=6;
  checked.forEach(cb=>cb.closest('tr').classList.add('saving'));
  async function worker(){
    while(idx<total){
      const cb=checked[idx++],key=cb.dataset.key,tr=cb.closest('tr');
      try{
        const r=await fetch('/api/issuetype',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,type:tp})});
        const d=await r.json();tr.classList.remove('saving');
        if(d.ok){ok++;tr.dataset.type=d.now;const tc=tr.querySelector('td.type');if(tc){tc.dataset.type=d.now;tc.textContent=d.now;}
          const kc=tr.querySelector('td.key'),oldIc=kc?kc.querySelector('.type-ic'):null;if(kc){const nu=_typeIconEl(d.now);if(oldIc)oldIc.replaceWith(nu);else kc.insertBefore(nu,kc.firstChild);}
          tr.classList.add('saved');cb.checked=false;}
        else{fail++;toast(key+': '+(d.error||d.status),false);}
      }catch(e){fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }
  }
  await Promise.all(Array.from({length:Math.min(C,total)},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  if(window.lucide)lucide.createIcons();
  toast('Type: '+ok+' changed'+(fail?', '+fail+' failed':'')+' → '+tp,fail===0);updSel();
}
async function bulkComponents(){
  const ce=document.getElementById('bulkcomp'),comps=ce.tomselect?(ce.tomselect.getValue()||[]):[...ce.selectedOptions].map(o=>o.value).filter(Boolean);
  const checked=visibleCheckedRows();
  if(!comps.length){notify('Pick at least one component.','warning');return;}
  if(!checked.length){notify('Select at least one item.','warning');return;}
  const go=await confirmDialog({title:'Bulk set components?',html:'Set components to <b style="color:#cd6c98">'+comps.join(', ')+'</b> for <b>'+checked.length+'</b> selected issue(s).<div style="color:#93818c;margin-top:8px;font-size:13px">Replaces existing components. Writes to Jira.</div>',confirm:'Apply to '+checked.length});
  if(!go)return;
  const btn=document.getElementById('bulkcompbtn'),prog=document.getElementById('bulkprog'),ptxt=document.getElementById('progtxt');
  btn.disabled=true;prog.classList.add('on');
  const total=checked.length;let done=0,ok=0,fail=0,idx=0;const C=6;
  checked.forEach(cb=>cb.closest('tr').classList.add('saving'));
  async function worker(){
    while(idx<total){
      const cb=checked[idx++],key=cb.dataset.key,tr=cb.closest('tr');
      try{
        const r=await fetch('/api/components',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,components:comps})});
        const d=await r.json();tr.classList.remove('saving');
        if(d.ok){ok++;const tc=tr.querySelector('td.comp');if(tc){tc.dataset.comp=comps.join(', ');tc.innerHTML=comps.length?comps.map(_esc).join(', '):'<span class="muted">—</span>';}tr.classList.add('saved');cb.checked=false;}
        else{fail++;toast(key+': '+(d.error||d.status),false);}
      }catch(e){fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }
  }
  await Promise.all(Array.from({length:Math.min(C,total)},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  toast('Components: '+ok+' updated'+(fail?', '+fail+' failed':'')+' → '+comps.join(', '),fail===0);updSel();
}
async function bulkReporter(){
  const sel=document.getElementById('bulkreporter'),rep=sel?sel.value:'',checked=visibleCheckedRows();
  if(!rep){notify('Pick a reporter first.','warning');return;}
  if(!checked.length){notify('Select at least one item.','warning');return;}
  const label=sel.options[sel.selectedIndex]?sel.options[sel.selectedIndex].textContent:rep;
  const go=await confirmDialog({title:'Bulk set reporter?',html:'Set reporter to <b style="color:#cd6c98">'+_esc(label)+'</b> for <b>'+checked.length+'</b> selected issue(s).<div style="color:#93818c;margin-top:8px;font-size:13px">Writes to Jira. Jira may reject this if you do not have Modify Reporter permission.</div>',confirm:'Set reporter'});
  if(!go)return;
  const btn=document.getElementById('bulkreporterbtn'),prog=document.getElementById('bulkprog'),ptxt=document.getElementById('progtxt');
  btn.disabled=true;prog.classList.add('on');
  const total=checked.length;let done=0,ok=0,fail=0,idx=0;const C=6;
  checked.forEach(cb=>cb.closest('tr').classList.add('saving'));
  async function worker(){
    while(idx<total){
      const cb=checked[idx++],key=cb.dataset.key,tr=cb.closest('tr');
      try{
        const r=await fetch('/api/reporter',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,reporter:rep})});
        const d=await r.json();tr.classList.remove('saving');
        if(d.ok){ok++;const td=tr.querySelector('td.reporter');if(td){td.dataset.rep=d.name||rep;td.textContent=d.now||label;}tr.classList.add('saved');cb.checked=false;}
        else{fail++;toast(key+': '+(d.error||d.status),false);}
      }catch(e){fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }
  }
  await Promise.all(Array.from({length:Math.min(C,total)},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  if(sel.tomselect)sel.tomselect.clear(true);else sel.value='';
  toast('Reporter: '+ok+' changed'+(fail?', '+fail+' failed':'')+' → '+label,fail===0);updSel();
}
async function bulkPriority(){
  const sel=document.getElementById('bulkpriority'),pri=sel?sel.value:'',checked=visibleCheckedRows();
  if(!pri){notify('Pick a priority first.','warning');return;}
  if(!checked.length){notify('Select at least one item.','warning');return;}
  const go=await confirmDialog({title:'Bulk set priority?',html:'Set priority to <b style="color:#cd6c98">'+_esc(pri)+'</b> for <b>'+checked.length+'</b> selected issue(s).<div style="color:#93818c;margin-top:8px;font-size:13px">Writes straight to Jira.</div>',confirm:'Set priority'});
  if(!go)return;
  const btn=document.getElementById('bulkprioritybtn'),prog=document.getElementById('bulkprog'),ptxt=document.getElementById('progtxt');
  btn.disabled=true;prog.classList.add('on');
  const total=checked.length;let done=0,ok=0,fail=0,idx=0;const C=6;
  checked.forEach(cb=>cb.closest('tr').classList.add('saving'));
  async function worker(){
    while(idx<total){
      const cb=checked[idx++],key=cb.dataset.key,tr=cb.closest('tr');
      try{
        const r=await fetch('/api/priority',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,priority:pri})});
        const d=await r.json();tr.classList.remove('saving');
        if(d.ok){ok++;const now=d.now||pri,td=tr.querySelector('td.prio');if(td){td.dataset.pri=now;td.innerHTML='<span class="pri" style="color:'+((APP.priColors||{})[now]||'#7a869a')+'">'+_esc(now)+'</span>';}tr.classList.add('saved');cb.checked=false;}
        else{fail++;toast(key+': '+(d.error||d.status),false);}
      }catch(e){fail++;tr.classList.remove('saving');toast(key+' error: '+e,false);}
      done++;ptxt.textContent='Updating '+done+' / '+total+'…  ('+ok+' ok'+(fail?', '+fail+' failed':'')+')';
    }
  }
  await Promise.all(Array.from({length:Math.min(C,total)},worker));
  prog.classList.remove('on');ptxt.textContent='';btn.disabled=false;
  if(selall)selall.checked=false;
  if(sel.tomselect)sel.tomselect.clear(true);else sel.value='';
  toast('Priority: '+ok+' changed'+(fail?', '+fail+' failed':'')+' → '+pri,fail===0);updSel();
}
// ── description view popup ───────────────────────────────────────────────
function renderDescCell(td){
  const d=td._desc||{key:'',text:'',known:false};td.innerHTML='';
  const text=(d.text||'').trim(),known=!!d.known;
  if(text){const h=document.createElement('span');h.className='desc-hidden';h.textContent=d.text;td.appendChild(h);}  // keep text for client-side search after this row has loaded it
  const b=document.createElement('button');b.type='button';b.className='desc-view';b.setAttribute('onclick','openDesc(this)');
  const emptyKnown=known&&!text;
  const i=document.createElement('i');i.setAttribute('data-lucide',emptyKnown?'plus':'eye');b.appendChild(i);b.appendChild(document.createTextNode(emptyKnown?' Add':' Details'));
  td.appendChild(b);
}
function addDescViewers(){
  document.querySelectorAll('#t tbody td.desc').forEach(td=>{
    if(td._descDone)return;td._descDone=true;
    const det=td.querySelector('details');let text='',known=false;
    if(det){const pre=det.querySelector('pre');text=pre?pre.textContent:'';}
    known=!!det;
    const rc=td.closest('tr').querySelector('.rowsel');const key=rc?rc.dataset.key:'';
    td._desc={key:key,text:text,known:known};renderDescCell(td);
  });
}
let _descCur=null;
let _descEditInitialWiki=null;
function _dg(id){return document.getElementById(id);}
// ── minimal Jira wiki-markup → HTML (headings, lists, bold/italic/mono, code, links, embedded images) ──
function _esc(s){return (s||'').replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');}
function inlineMarkup(s,attMap){
  attMap=attMap||{};
  s=s.replace(/!([^!|\n]+)(\|[^!\n]*)?!/g,(m,fn)=>{const id=attMap[fn.trim()];return id?('<img class="desc-img" src="/api/attachment/'+id+'" alt="'+fn.trim()+'">'):m;});
  s=s.replace(/\[([^\]|]+)\|((?:https?:|mailto:|\/)[^\]]+)\]/g,(m,t,u)=>'<a href="'+u.trim()+'" target="_blank" rel="noopener">'+t+'</a>');
  s=s.replace(/\[((?:https?:)\/\/[^\]]+)\]/g,(m,u)=>'<a href="'+u+'" target="_blank" rel="noopener">'+u+'</a>');
  s=s.replace(/\{\{([^}]+)\}\}/g,'<code>$1</code>');
  s=s.replace(/(^|[\s(])\*([^*\n]+)\*(?=[\s).,!?:;]|$)/g,'$1<strong>$2</strong>');
  s=s.replace(/(^|[\s(])_([^_\n]+)_(?=[\s).,!?:;]|$)/g,'$1<em>$2</em>');
  return s;
}
function parseJiraTableRow(raw){
  const t=String(raw||'').trim();
  if(!/^\|/.test(t)||!/\|$/.test(t))return null;
  const header=t.startsWith('||')&&t.endsWith('||'),sep=header?'||':'|';
  const body=header?t.slice(2,-2):t.slice(1,-1);
  const cells=body.split(sep).map(c=>c.trim());
  return cells.length>1?{header:header,cells:cells}:null;
}
function renderJiraMarkup(text,attMap){
  const lines=_esc(text||'').split(/\r?\n/);
  let html='',listType=null,inTable=false,inCode=false,codeBuf=[];
  const closeList=()=>{if(listType){html+='</'+listType+'>';listType=null;}};
  const closeTable=()=>{if(inTable){html+='</table></div>';inTable=false;}};
  for(const raw of lines){
    if(/^\s*\{code(:[^}]*)?\}\s*$/.test(raw)){closeList();closeTable();if(!inCode){inCode=true;codeBuf=[];}else{inCode=false;html+='<pre class="desc-code">'+codeBuf.join('\n')+'</pre>';}continue;}
    if(inCode){codeBuf.push(raw);continue;}
    let m,row=parseJiraTableRow(raw);
    if(row){closeList();if(!inTable){inTable=true;html+='<div class="desc-table-wrap"><table class="desc-table">';}const cell=row.header?'th':'td';html+='<tr>'+row.cells.map(c=>'<'+cell+'>'+inlineMarkup(c,attMap)+'</'+cell+'>').join('')+'</tr>';continue;}
    closeTable();
    if(m=raw.match(/^h([1-6])\.\s+(.*)$/)){closeList();const lvl=Math.min(6,parseInt(m[1])+2);html+='<h'+lvl+' class="desc-hh">'+inlineMarkup(m[2],attMap)+'</h'+lvl+'>';continue;}
    if(m=raw.match(/^\s*([\*\-]+)\s+(.*)$/)){const lv=Math.min(3,m[1].length);if(listType!=='ul'){closeList();listType='ul';html+='<ul>';}html+='<li class="lv'+lv+'">'+inlineMarkup(m[2],attMap)+'</li>';continue;}
    if(m=raw.match(/^\s*(#+)\s+(.*)$/)){const lv=Math.min(3,m[1].length);if(listType!=='ol'){closeList();listType='ol';html+='<ol>';}html+='<li class="lv'+lv+'">'+inlineMarkup(m[2],attMap)+'</li>';continue;}
    if(raw.trim()===''){closeList();continue;}
    closeList();html+='<p>'+inlineMarkup(raw,attMap)+'</p>';
  }
  closeList();closeTable();if(inCode)html+='<pre class="desc-code">'+codeBuf.join('\n')+'</pre>';
  return html||'<span class="muted">(no description yet)</span>';
}
function fmtCommentDate(s){if(!s)return '';return String(s).slice(0,16).replace('T',' ');}
function openDesc(btn){
  const td=btn.closest('td.desc');const d=td._desc||{};
  const tr=td.closest('tr'),sumTd=tr?tr.querySelector('td.summary'):null;
  const summary=sumTd?(sumTd.textContent||'').trim():'';
  _descCur={key:d.key,text:d.text||'',td:td,att:{},comments:null,activity:null,summary:summary,sumTd:sumTd,fields:null};
  _dg('desc-title').textContent=(d.key?d.key+' — ':'')+'Details';
  _dg('desc-comments').innerHTML='<div class="cmt-loading">Loading comments…</div>';
  _dg('desc-activity').innerHTML='<div class="cmt-loading">Loading activity…</div>';
  descViewMode();
  _dg('descModal').classList.add('on');
  if(window.lucide)lucide.createIcons();
  if(d.key)loadIssueDetail(d.key);
}
async function loadIssueDetail(key){
  try{
    const r=await fetch('/api/issue/'+encodeURIComponent(key));const d=await r.json();
    if(!d.ok||!_descCur||_descCur.key!==key)return;
    const attMap={};(d.attachments||[]).forEach(a=>{attMap[a.filename]=a.id;});
    _descCur.att=attMap;_descCur.attachments=d.attachments||[];_descCur.comments=d.comments||[];_descCur.activity=d.activity||[];_descCur.links=d.links||[];
    _descCur.fields=d.fields||{};
    if(typeof d.description==='string'){
      _descCur.text=d.description;   // authoritative copy
      if(_descCur.td){_descCur.td._desc.text=d.description;_descCur.td._desc.known=true;renderDescCell(_descCur.td);}
    }
    if(typeof d.summary==='string'){_descCur.summary=d.summary;if(_dg('desc-sum-input').style.display==='none')_dg('desc-sum-view').textContent=d.summary;}
    if(!_descEditing())_dg('desc-body').innerHTML=renderJiraMarkup(_descCur.text,attMap);
    renderDetailFields(_descCur.fields);
    if(!_descEditing())renderAttachments(_descCur.attachments);
    if(!_descEditing()||_dg('desc-links').style.display!=='none')renderLinks(_descCur.links);
    if(!_descEditing())renderActivity(_descCur.activity);
    renderComments(_descCur.comments);
    if(window.lucide)lucide.createIcons();
  }catch(e){}
}
function _selVals(sel){return sel.tomselect?(sel.tomselect.getValue()||[]):[...sel.selectedOptions].map(o=>o.value);}
function _fieldCurrent(field){
  const f=(_descCur&&_descCur.fields)||{};
  if(field==='components')return (f.components||[]).slice();
  if(field==='assignee')return (f.assignee&&f.assignee.name)||'__UNASSIGNED__';
  if(field==='fixVersion')return f.fixVersion||'';
  return f[field]||'';
}
function _sameField(field,a,b){
  if(field!=='components')return String(a||'')===String(b||'');
  const aa=(a||[]).slice().sort().join('|'),bb=(b||[]).slice().sort().join('|');
  return aa===bb;
}
function _selectFromTemplate(id,current,multiple){
  const tmpl=document.getElementById(id);if(!tmpl)return null;
  const sel=tmpl.cloneNode(true);sel.removeAttribute('id');sel.style.display='';sel.className='detail-select';sel.multiple=!!multiple;
  if(multiple){
    const cur=new Set(current||[]);
    [...sel.options].forEach(o=>{o.selected=cur.has(o.value);});
  }else{
    const val=current||'';
    if(val&&![...sel.options].some(o=>o.value===val)){
      const o=document.createElement('option');o.value=val;o.textContent=val;o.selected=true;sel.insertBefore(o,sel.firstChild);
    }
    sel.value=val;
  }
  return sel;
}
function _statusSelect(cur){
  const sel=document.createElement('select');sel.className='detail-select';
  const names=Object.keys(APP.statusColors||{});if(cur&&names.indexOf(cur)<0)names.unshift(cur);
  names.forEach(s=>{const o=document.createElement('option');o.value=s;o.textContent=s;if(s===cur)o.selected=true;sel.appendChild(o);});
  return sel;
}
function renderDetailFields(fields){
  const box=_dg('desc-fields');if(!box)return;
  box.innerHTML='';
  if(!_descCur||!_descCur.key){box.style.display='none';return;}
  box.style.display='';
  if(fields===null||fields===undefined){box.innerHTML='<div class="desc-fields-loading">Loading fields…</div>';return;}
  const defs=[
    ['status','Status',_statusSelect(fields.status||''),false],
    ['fixVersion','Fix version',_selectFromTemplate('fixOptions',fields.fixVersion||'__NONE__',false),false],
    ['type','Type',_selectFromTemplate('typeOptions',fields.type||'',false),false],
    ['priority','Priority',_selectFromTemplate('priOptions',fields.priority||'',false),false],
    ['assignee','Assignee',_selectFromTemplate('asgOptions',(fields.assignee&&fields.assignee.name)||'__UNASSIGNED__',false),false],
    ['components','Components',_selectFromTemplate('compOptions',fields.components||[],true),true],
  ];
  defs.forEach(([field,label,sel,multiple])=>{
    if(!sel)return;
    const wrap=document.createElement('label');wrap.className='desc-field desc-field-'+field;
    const sp=document.createElement('span');sp.textContent=label;wrap.appendChild(sp);wrap.appendChild(sel);box.appendChild(wrap);
    const ts=mkTS(sel,field==='fixVersion'
      ? versionTsOptions({dropdownParent:'body',maxOptions:null})
      : (multiple?{plugins:['remove_button'],dropdownParent:'body',maxOptions:null,hideSelected:true}:{dropdownParent:'body',maxOptions:null}));
    const onChange=()=>saveDetailField(field,multiple?_selVals(sel):(sel.tomselect?sel.tomselect.getValue():sel.value),sel);
    if(ts){ts.wrapper.classList.add('detail-ts');ts.on('change',onChange);}
    else sel.addEventListener('change',onChange);
  });
}
async function saveDetailField(field,value,sel){
  if(!_descCur||!_descCur.key||sel._saving)return;
  const old=_fieldCurrent(field),shownValue=(field==='fixVersion'&&value==='__NONE__')?'':value;
  if(_sameField(field,shownValue,old))return;
  const key=_descCur.key;
  if(field==='status'||field==='type'||field==='fixVersion'){
    const label=field==='fixVersion'?(shownValue||'— none —'):shownValue;
    const title=(field==='status'?'Change status':field==='type'?'Change type':'Change fix version')+' of '+key+'?';
    const note=field==='status'?statusTransitionHint(shownValue,old):'This writes straight to Jira.';
    const ok=await confirmDialog({title:field==='status'?statusConfirmTitle(shownValue,key):title,html:'<b>'+(Array.isArray(old)?old.join(', '):(old||'—'))+'</b> &rarr; <b style="color:#cd6c98">'+_esc(label||'—')+'</b><div style="color:#93818c;margin-top:8px;font-size:13px">'+note+'</div>',confirm:field==='status'?statusConfirmButton(shownValue):'Change'});
    if(!ok){renderDetailFields(_descCur.fields);return;}
  }
  sel._saving=true;if(sel.tomselect)sel.tomselect.disable();else sel.disabled=true;
  const payload={key:key};
  let url='';
  if(field==='status'){url='/api/transition';payload.status=value;}
  else if(field==='fixVersion'){url='/api/fixversion';payload.name=value;payload.old=old;}
  else if(field==='type'){url='/api/issuetype';payload.type=value;}
  else if(field==='priority'){url='/api/priority';payload.priority=value;}
  else if(field==='assignee'){url='/api/assignee';payload.assignee=value;}
  else if(field==='components'){url='/api/components';payload.components=value;}
  try{
    const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(d.ok){_applyDetailField(field,shownValue,d);updateRowFromDetail(key,field,shownValue,d);toast(key+' '+_detailFieldLabel(field)+' updated  ✓',true);}
    else{toast(key+' '+_detailFieldLabel(field)+' failed: '+(d.error||d.status),false);}
  }catch(e){toast(key+' error: '+e,false);}
  renderDetailFields(_descCur.fields);
}
function _detailFieldLabel(field){return ({fixVersion:'fix version',type:'type',status:'status',priority:'priority',assignee:'assignee',components:'components'})[field]||field;}
function _applyDetailField(field,value,data){
  if(!_descCur.fields)_descCur.fields={};
  if(field==='components')_descCur.fields.components=(value||[]).slice();
  else if(field==='assignee')_descCur.fields.assignee={name:data.name||'',display:data.now||''};
  else if(field==='fixVersion')_descCur.fields.fixVersion=data.now||'';
  else if(field==='type')_descCur.fields.type=data.now||value||'';
  else if(field==='status')_descCur.fields.status=data.now||value||'';
  else if(field==='priority')_descCur.fields.priority=data.now||value||'';
}
function _rowByKey(key){
  for(const cb of document.querySelectorAll('.rowsel'))if(cb.dataset.key===key)return cb.closest('tr');
  return null;
}
function updateRowFromDetail(key,field,value,data){
  const tr=_rowByKey(key);if(!tr)return;
  if(field==='status'){const now=data.now||value;tr.dataset.status=now;const b=tr.querySelector('.badge');if(b){b.textContent=now;b.style.background=(APP.statusColors||{})[now]||'#42526e';}filt();}
  else if(field==='fixVersion'){const now=data.now||'';const cf=tr.querySelector('.curfix');if(cf)cf.innerHTML=now?_esc(now):'<span class="muted">—</span>';tr.querySelectorAll('.fixsel').forEach(s=>s.dataset.cur=now);}
  else if(field==='type'){const now=data.now||value;tr.dataset.type=now;const td=tr.querySelector('td.type');if(td){td.dataset.type=now;td.textContent=now;}const kc=tr.querySelector('td.key');if(kc){const oldIc=kc.querySelector('.type-ic'),nu=_typeIconEl(now);if(oldIc)oldIc.replaceWith(nu);else kc.insertBefore(nu,kc.firstChild);}if(window.lucide)lucide.createIcons();}
  else if(field==='priority'){const now=data.now||value;const td=tr.querySelector('td.prio');if(td){td.dataset.pri=now;td.innerHTML='<span class="pri" style="color:'+((APP.priColors||{})[now]||'#7a869a')+'">'+_esc(now)+'</span>';}}
  else if(field==='assignee'){const td=tr.querySelector('td.assignee');if(td){td.dataset.asg=data.name||'';td.innerHTML=data.now?_esc(data.now):'<span class="muted">—</span>';}}
  else if(field==='components'){const vals=value||[],td=tr.querySelector('td.comp');if(td){td.dataset.comp=vals.join(', ');td.innerHTML=vals.length?vals.map(_esc).join(', '):'<span class="muted">—</span>';}}
  tr.classList.add('saved');
}
function _fmtBytes(n){n=+n||0;if(n<1024)return n+' B';if(n<1048576)return (n/1024).toFixed(0)+' KB';return (n/1048576).toFixed(1)+' MB';}
// List ALL of the issue's attachments (images as thumbnails, others as file chips) — regardless of whether they're embedded in the description.
function renderAttachments(list){
  const box=_dg('desc-attachments');if(!box)return;
  list=list||[];
  if(!list.length){box.style.display='none';box.innerHTML='';return;}
  box.style.display='';box.innerHTML='';
  const h=document.createElement('div');h.className='att-h';h.innerHTML='<i data-lucide="paperclip"></i> Attachments <b>'+list.length+'</b>';box.appendChild(h);
  const grid=document.createElement('div');grid.className='att-grid';
  list.forEach(a=>{
    const url='/api/attachment/'+a.id,isImg=/\.(png|jpe?g|gif|webp|bmp|svg)$/i.test(a.filename||'');
    const link=document.createElement('a');link.href=url;link.target='_blank';link.rel='noopener';link.className='att-item'+(isImg?' att-img':'');link.title=a.filename;
    if(isImg){const img=document.createElement('img');img.className='att-thumb';img.loading='lazy';img.src=url;link.appendChild(img);}
    else{const ic=document.createElement('i');ic.setAttribute('data-lucide','file');link.appendChild(ic);}
    const nm=document.createElement('span');nm.className='att-name';nm.textContent=a.filename;link.appendChild(nm);
    if(a.size){const sz=document.createElement('span');sz.className='att-size';sz.textContent=_fmtBytes(a.size);link.appendChild(sz);}
    const item=document.createElement('span');item.className='att-wrap';item.appendChild(link);
    const del=document.createElement('button');del.type='button';del.className='att-del';del.title='Delete attachment';del.innerHTML='<i data-lucide="trash-2"></i>';
    del.onclick=e=>{e.preventDefault();e.stopPropagation();deleteAttachment(a);};
    item.appendChild(del);grid.appendChild(item);
  });
  box.appendChild(grid);
  if(window.lucide)lucide.createIcons();
}
async function deleteAttachment(a){
  if(!_descCur||!_descCur.key||!a||!a.id)return;
  const embedded=!!((_descCur.text||'').indexOf('!'+a.filename+'!')>=0);
  const ok=await confirmDialog({title:'Delete attachment?',html:'Delete <b>'+_esc(a.filename||'attachment')+'</b> from '+_descCur.key+'?<div style="color:#93818c;margin-top:8px;font-size:13px">'+(embedded?'It is referenced in the description; the file will be deleted from Jira, but the description text is unchanged.':'This removes the file from Jira.')+'</div>',confirm:'Delete'});
  if(!ok)return;
  try{
    const r=await fetch('/api/delete-attachment',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:a.id,key:_descCur.key,filename:a.filename||''})});
    const d=await r.json();
    if(d.ok){toast(_descCur.key+' attachment deleted  ✓',true);loadIssueDetail(_descCur.key);}
    else toast('Delete failed: '+(d.error||d.status),false);
  }catch(e){toast('Error: '+e,false);}
}
function renderComments(list){
  const box=_dg('desc-comments');box.innerHTML='';
  const h=document.createElement('div');h.className='cmt-h';h.innerHTML='<i data-lucide="message-square"></i> Comments <b>'+list.length+'</b>';box.appendChild(h);
  list.forEach(c=>{
    const el=document.createElement('div');el.className='cmt';
    const meta=document.createElement('div');meta.className='cmt-meta';meta.textContent=c.author+' · '+fmtCommentDate(c.created);
    const body=document.createElement('div');body.className='cmt-body';body.innerHTML=renderJiraMarkup(c.body,_descCur?_descCur.att:{});
    el.appendChild(meta);el.appendChild(body);box.appendChild(el);
  });
  const add=document.createElement('div');add.className='cmt-add';
  const ta=document.createElement('textarea');ta.className='cmt-input';ta.id='cmt-input';ta.placeholder='Add a comment…';
  const btn=document.createElement('button');btn.type='button';btn.className='cmt-btn';btn.textContent='Comment';btn.onclick=submitComment;
  add.appendChild(ta);add.appendChild(btn);box.appendChild(add);
  setupCommentMentions(ta);
}
let _cmtMention={ta:null,menu:null,from:0,to:0,items:[],active:0};
function commentMentionUsers(){
  const sel=document.getElementById('reporterOptions')||document.getElementById('asgOptions');
  if(!sel)return[];
  return [...sel.options].filter(o=>o.value&&o.value!=='__UNASSIGNED__').map(o=>({id:o.value,name:(o.textContent||o.value).trim()}));
}
function commentMentionMatch(ta){
  const pos=ta.selectionStart||0,before=ta.value.slice(0,pos),m=before.match(/(^|[\s(])@([A-Za-z0-9._ -]{0,40})$/);
  if(!m)return null;
  return {from:pos-m[2].length-1,to:pos,query:m[2].trim().toLowerCase()};
}
function hideCommentMentionMenu(){
  if(_cmtMention.menu)_cmtMention.menu.classList.remove('on');
}
function renderCommentMentionMenu(){
  const menu=_cmtMention.menu;menu.innerHTML='';
  _cmtMention.items.forEach((u,i)=>{
    const b=document.createElement('button');b.type='button';b.className='cmt-mention-option'+(i===_cmtMention.active?' active':'');
    b.innerHTML='<b>'+_esc(u.name)+'</b><span>[~'+_esc(u.id)+']</span>';
    b.addEventListener('mousedown',e=>{e.preventDefault();insertCommentMention(u);});
    menu.appendChild(b);
  });
  menu.classList.toggle('on',!!_cmtMention.items.length);
}
function updateCommentMentionMenu(){
  const ta=_cmtMention.ta,match=ta?commentMentionMatch(ta):null;
  if(!match){hideCommentMentionMenu();return;}
  const q=match.query,users=commentMentionUsers();
  _cmtMention.from=match.from;_cmtMention.to=match.to;
  _cmtMention.items=users.filter(u=>(u.name+' '+u.id).toLowerCase().includes(q)).slice(0,8);
  _cmtMention.active=0;renderCommentMentionMenu();
}
function insertCommentMention(user){
  const ta=_cmtMention.ta;if(!ta||!user)return;
  const before=ta.value.slice(0,_cmtMention.from),after=ta.value.slice(_cmtMention.to),token='[~'+user.id+'] ';
  ta.value=before+token+after;ta.focus();
  const pos=(before+token).length;ta.setSelectionRange(pos,pos);hideCommentMentionMenu();
}
function setupCommentMentions(ta){
  if(!ta||ta._mentions)return;ta._mentions=true;_cmtMention.ta=ta;
  const menu=document.createElement('div');menu.className='cmt-mention-menu';ta.parentNode.appendChild(menu);_cmtMention.menu=menu;
  ta.addEventListener('input',updateCommentMentionMenu);
  ta.addEventListener('click',updateCommentMentionMenu);
  ta.addEventListener('blur',()=>setTimeout(hideCommentMentionMenu,120));
  ta.addEventListener('keydown',e=>{
    if(!_cmtMention.menu||!_cmtMention.menu.classList.contains('on'))return;
    if(e.key==='ArrowDown'||e.key==='ArrowUp'){e.preventDefault();const n=_cmtMention.items.length;if(n){_cmtMention.active=(_cmtMention.active+(e.key==='ArrowDown'?1:-1)+n)%n;renderCommentMentionMenu();}}
    else if(e.key==='Enter'||e.key==='Tab'){e.preventDefault();insertCommentMention(_cmtMention.items[_cmtMention.active]);}
    else if(e.key==='Escape'){e.preventDefault();hideCommentMentionMenu();}
  });
}
function _activityIcon(kind){
  if(kind==='comment')return 'message-square';
  if(kind==='created')return 'sparkles';
  return 'history';
}
function renderActivity(list){
  const box=_dg('desc-activity');if(!box)return;
  list=list||[];
  box.innerHTML='';
  const h=document.createElement('div');h.className='act-h';h.innerHTML='<i data-lucide="history"></i> Activity <b>'+list.length+'</b>';box.appendChild(h);
  if(!list.length){const empty=document.createElement('div');empty.className='act-empty';empty.textContent='No activity returned by Jira.';box.appendChild(empty);return;}
  const feed=document.createElement('div');feed.className='act-feed';
  list.forEach(a=>{
    const row=document.createElement('div');row.className='act-item act-'+(a.kind||'change');
    const ic=document.createElement('div');ic.className='act-ic';ic.innerHTML='<i data-lucide="'+_activityIcon(a.kind)+'"></i>';
    const body=document.createElement('div');body.className='act-body';
    const meta=document.createElement('div');meta.className='act-meta';
    meta.innerHTML='<b>'+_esc(a.author||'?')+'</b> <span>'+_esc(a.summary||'updated this ticket')+'</span> <time>'+_esc(fmtCommentDate(a.created||''))+'</time>';
    body.appendChild(meta);
    if(Array.isArray(a.items)&&a.items.length){
      const changes=document.createElement('div');changes.className='act-changes';
      a.items.forEach(it=>{
        const ch=document.createElement('div');ch.className='act-change';
        ch.innerHTML='<span class="act-field">'+_esc(it.field||'Field')+'</span><span class="act-from">'+_esc(it.from||'—')+'</span><span class="act-arrow">→</span><span class="act-to">'+_esc(it.to||'—')+'</span>';
        changes.appendChild(ch);
      });
      body.appendChild(changes);
    }
    if(a.body){const excerpt=document.createElement('div');excerpt.className='act-comment';excerpt.textContent=a.body;body.appendChild(excerpt);}
    row.appendChild(ic);row.appendChild(body);feed.appendChild(row);
  });
  box.appendChild(feed);
  if(window.lucide)lucide.createIcons();
}
async function submitComment(){
  if(!_descCur||!_descCur.key)return;
  const ta=_dg('cmt-input'),body=(ta.value||'').trim();if(!body){notify('Write a comment first.','warning');return;}
  const btn=ta.nextElementSibling;btn.disabled=true;btn.textContent='Posting…';
  try{
    const r=await fetch('/api/comment',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:_descCur.key,body:body})});
    const d=await r.json();
    if(d.ok){ta.value='';loadIssueDetail(_descCur.key);toast(_descCur.key+' comment added  ✓',true);}
    else{toast('Comment failed: '+(d.error||d.status),false);btn.disabled=false;btn.textContent='Comment';}
  }catch(e){toast('Error: '+e,false);btn.disabled=false;btn.textContent='Comment';}
}
function closeDesc(force){
  // Guard against losing unsaved edits: confirm before closing while editing with changes.
  const editing=_descEditing();
  const initialWiki=_descEditInitialWiki==null?(_descCur?_descCur.text||'':''):_descEditInitialWiki;
  const dirty=editing&&_descCur&&(_currentDescWiki()!==initialWiki||_dg('desc-sum-input').value.trim()!==(_descCur.summary||''));
  if(dirty&&force!==true){
    confirmDialog({title:'Discard unsaved changes?',html:'You have unsaved edits to this ticket. Close without saving?',confirm:'Discard'}).then(ok=>{if(ok)closeDesc(true);});
    return;
  }
  document.getElementById('descModal').classList.remove('on');
  noteDescModalClosed();
}
function descViewMode(){
  _descEditInitialWiki=null;
  _dg('desc-sum-view').style.display='';_dg('desc-sum-view').textContent=_descCur?_descCur.summary:'';
  _dg('desc-copy-summary').style.display=(_descCur&&_descCur.key)?'':'none';
  _dg('desc-copy-summary-footer').style.display=(_descCur&&_descCur.key)?'':'none';
  const ot=_dg('desc-open-tab');if(ot)ot.style.display=(_descCur&&_descCur.key)?'':'none';
  _dg('desc-sum-input').style.display='none';
  renderDetailFields(_descCur?_descCur.fields:null);
  _dg('desc-body').style.display='';_dg('desc-body').innerHTML=renderJiraMarkup(_descCur?_descCur.text:'',_descCur?_descCur.att:{});
  renderAttachments(_descCur?_descCur.attachments:[]);
  renderLinks(_descCur?_descCur.links:[]);
  _dg('desc-activity').style.display='';
  if(_descCur&&_descCur.activity===null)_dg('desc-activity').innerHTML='<div class="cmt-loading">Loading activity…</div>';
  else renderActivity(_descCur?_descCur.activity:[]);
  _dg('desc-comments').style.display='';
  _dg('desc-toolbar').style.display='none';_dg('desc-ta').style.display='none';_dg('desc-rte').style.display='none';_dg('desc-attachwrap').style.display='none';
  _activeEditor=null;_descMarkupMode=false;
  _dg('desc-editbtn').style.display='';_dg('desc-close').style.display='';_dg('desc-cancel').style.display='none';_dg('desc-save').style.display='none';
  if(window.lucide)lucide.createIcons();
}
function descEdit(){
  const si=_dg('desc-sum-input');si.value=_descCur?_descCur.summary:'';si.style.display='';_dg('desc-sum-view').style.display='none';_dg('desc-copy-summary').style.display='none';_dg('desc-copy-summary-footer').style.display='none';
  const rte=_dg('desc-rte'),ta=_dg('desc-ta');
  try{document.execCommand('styleWithCSS',false,false);}catch(_){}   // bold/italic as <b>/<i>, not styles
  _descMarkupMode=false;ta.value=_descCur?_descCur.text:'';
  rte.innerHTML=wikiToRte(_descCur?_descCur.text:'',_descCur?_descCur.att:{});
  _descEditInitialWiki=rteToWiki(rte);
  rte.style.display='';ta.style.display='none';_activeEditor=rte;wireRte();
  const note=document.querySelector('#desc-toolbar .fmt-note');if(note)note.textContent='Rich text';
  const mb=_dg('desc-markup-btn');if(mb)mb.classList.remove('on');
  _dg('desc-body').style.display='none';_dg('desc-comments').style.display='none';_dg('desc-attachments').style.display='none';_dg('desc-activity').style.display='none';
  // Link add/remove writes immediately to Jira, so keep it available while description edits are open.
  renderLinks(_descCur?_descCur.links:[]);
  _dg('desc-toolbar').style.display='';
  // reveal the attach zone (dropzone queues files; pasting into the editor embeds images inline)
  const fi=_dg('desc-file');if(fi)fi.value='';const fl=_dg('desc-filelist');if(fl)fl.innerHTML='';
  _dg('desc-attachwrap').style.display='';
  wireAttachZone(_dg('desc-drop'),fi,fl,null);
  if(window.lucide)lucide.createIcons();
  rte.focus();
  _dg('desc-editbtn').style.display='none';_dg('desc-close').style.display='none';_dg('desc-cancel').style.display='';_dg('desc-save').style.display='';
}
function descCancel(){descViewMode();}
// ── description formatting toolbar (textarea markup for the create modal; WYSIWYG for the edit modal) ──
let _fmtTA=null;            // active textarea (create modal + edit-modal markup mode)
let _activeEditor=null;    // element currently edited: a textarea, or the contenteditable RTE
function _fta(){return _fmtTA||_dg('desc-ta');}
function _isRte(){return !!(_activeEditor&&_activeEditor.isContentEditable);}
function _descEditing(){return _dg('desc-toolbar')&&_dg('desc-toolbar').style.display!=='none';}
function _currentDescWiki(){return _descMarkupMode?_dg('desc-ta').value:rteToWiki(_dg('desc-rte'));}
function _editorHasVisibleContent(root){
  if(!root)return false;
  return !!((root.textContent||'').replace(/\u200b/g,'').trim()||root.querySelector('img'));
}
// Jira wiki markup → editable HTML (real nested lists + inline images).
function wikiToRte(wiki,attMap){
  attMap=attMap||{};
  const lines=String(wiki||'').replace(/\r\n/g,'\n').split('\n');
  const esc=s=>s.replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;');
  const inl=s=>{s=esc(s);
    s=s.replace(/!([^!|\n]+)(\|[^!\n]*)?!/g,(m,fn)=>{const id=attMap[fn.trim()];return id?('<img class="rte-img" src="/api/attachment/'+id+'" data-file="'+esc(fn.trim())+'" alt="'+esc(fn.trim())+'">'):m;});
    s=s.replace(/\{\{([^}]+)\}\}/g,'<code>$1</code>');
    s=s.replace(/\*([^*\n]+)\*/g,'<b>$1</b>');
    s=s.replace(/_([^_\n]+)_/g,'<i>$1</i>');
    s=s.replace(/\[([^\]|]+)\|([^\]]+)\]/g,(m,t,u)=>'<a href="'+u.trim()+'">'+t+'</a>');
    return s;};
  let out='',i=0;
  function renderList(start){
    const items=[];let j=start,mm;
    while(j<lines.length&&(mm=lines[j].match(/^\s*([*#-]+)\s+(.*)$/))){items.push({depth:mm[1].length,tag:mm[1].slice(-1)==='#'?'ol':'ul',text:mm[2]});j++;}
    let h='',stk=[];
    items.forEach(it=>{
      while(stk.length>it.depth){h+='</li></'+stk.pop()+'>';}
      if(stk.length===it.depth&&stk.length>0)h+='</li>';
      while(stk.length<it.depth){h+='<'+it.tag+'>';stk.push(it.tag);}
      h+='<li>'+inl(it.text);
    });
    while(stk.length)h+='</li></'+stk.pop()+'>';
    return {html:h,next:j};
  }
  while(i<lines.length){
    const line=lines[i];let m;
    if(/^\s*\{code(:[^}]*)?\}\s*$/.test(line)){const buf=[];i++;while(i<lines.length&&!/^\s*\{code\}\s*$/.test(lines[i])){buf.push(lines[i]);i++;}i++;out+='<pre>'+esc(buf.join('\n'))+'</pre>';continue;}
    if(m=line.match(/^h([1-6])\.\s+(.*)$/)){const lv=Math.min(3,parseInt(m[1]));out+='<h'+lv+'>'+inl(m[2])+'</h'+lv+'>';i++;continue;}
    if(/^\s*[*#-]+\s+/.test(line)){const r=renderList(i);out+=r.html;i=r.next;continue;}
    if(line.trim()===''){out+='<div><br></div>';i++;continue;}   // keep blank lines as paragraph breaks
    out+='<div>'+inl(line)+'</div>';i++;
  }
  return out||'<div><br></div>';
}
// Editable HTML → Jira wiki markup.
function rteToWiki(root){
  if(!root)return '';
  const lines=[];
  function inl(node){let s='';node.childNodes.forEach(n=>{
    if(n.nodeType===3){s+=n.nodeValue;return;}
    if(n.nodeType!==1)return;
    const t=n.tagName.toLowerCase();
    if(t==='b'||t==='strong'){const x=inl(n);s+=(x.trim()?'*'+x+'*':x);}
    else if(t==='i'||t==='em'){const x=inl(n);s+=(x.trim()?'_'+x+'_':x);}
    else if(t==='code')s+='{{'+n.textContent+'}}';
    else if(t==='a')s+='['+inl(n)+'|'+(n.getAttribute('href')||'')+']';
    else if(t==='img')s+='!'+(n.getAttribute('data-file')||n.getAttribute('alt')||'')+'!';
    else if(t==='br')s+='\n';
    else s+=inl(n);
  });return s;}
  function inlineWithoutLists(node){
    let s='';
    node.childNodes.forEach(c=>{
      if(c.nodeType===1&&/^(ul|ol)$/.test(c.tagName.toLowerCase()))return;
      if(c.nodeType===3){s+=c.nodeValue;return;}
      if(c.nodeType!==1)return;
      const t=c.tagName.toLowerCase();
      if(t==='b'||t==='strong'){const x=inlineWithoutLists(c);s+=(x.trim()?'*'+x+'*':x);}
      else if(t==='i'||t==='em'){const x=inlineWithoutLists(c);s+=(x.trim()?'_'+x+'_':x);}
      else if(t==='code')s+='{{'+c.textContent+'}}';
      else if(t==='a')s+='['+inlineWithoutLists(c)+'|'+(c.getAttribute('href')||'')+']';
      else if(t==='img')s+='!'+(c.getAttribute('data-file')||c.getAttribute('alt')||'')+'!';
      else if(t==='br')s+='\n';
      else s+=inlineWithoutLists(c);
    });
    return s;
  }
  function nestedLists(node){
    const lists=[];
    node.childNodes.forEach(c=>{
      if(c.nodeType!==1)return;
      if(/^(ul|ol)$/.test(c.tagName.toLowerCase()))lists.push(c);
      else lists.push(...nestedLists(c));
    });
    return lists;
  }
  function walkList(listEl,depth){
    const marker=listEl.tagName.toLowerCase()==='ol'?'#':'*';
    [...listEl.children].forEach(child=>{
      const tag=child.tagName.toLowerCase();
      if(tag!=='li'){
        // Browsers can produce orphan nested lists while indenting in contenteditable.
        if(/^(ul|ol)$/.test(tag))walkList(child,depth+1);
        return;
      }
      const direct=inlineWithoutLists(child).trim();
      if(direct)lines.push(marker.repeat(depth)+' '+direct);
      nestedLists(child).forEach(nl=>walkList(nl,depth+1));
    });
  }
  function walkBlock(el){
    const tag=el.tagName.toLowerCase();
    if(/^(ul|ol)$/.test(tag)){walkList(el,1);return;}
    if(/^h[1-6]$/.test(tag)){lines.push('h'+tag[1]+'. '+inl(el).trim());return;}
    if(tag==='pre'){lines.push('{code}');lines.push(el.textContent.replace(/\n$/,''));lines.push('{code}');return;}
    if(tag==='br'){lines.push('');return;}
    const lists=nestedLists(el),direct=inlineWithoutLists(el).replace(/\n+$/,'');
    if(direct.trim()||((tag==='div'||tag==='p')&&!lists.length))lines.push(direct);
    lists.forEach(l=>walkList(l,1));
  }
  [...root.childNodes].forEach(node=>{
    if(node.nodeType===3){if(node.nodeValue.trim())lines.push(node.nodeValue.trim());return;}
    if(node.nodeType!==1)return;
    walkBlock(node);
  });
  return lines.join('\n').replace(/\n{3,}/g,'\n\n').replace(/[ \t]+$/gm,'').trim();
}
// textarea-markup helpers (create modal)
function fmtWrap(pre,post){const ta=_fta();const s=ta.selectionStart,e=ta.selectionEnd,sel=ta.value.slice(s,e)||'text';ta.value=ta.value.slice(0,s)+pre+sel+post+ta.value.slice(e);ta.focus();ta.selectionStart=s+pre.length;ta.selectionEnd=s+pre.length+sel.length;}
function fmtLine(prefix){const ta=_fta(),v=ta.value,s=ta.selectionStart,e=ta.selectionEnd;const ls=v.lastIndexOf('\n',s-1)+1,le=v.indexOf('\n',e),end=le<0?v.length:le;const out=v.slice(ls,end).split('\n').map(l=>prefix+l).join('\n');ta.value=v.slice(0,ls)+out+v.slice(end);ta.focus();ta.selectionStart=ls;ta.selectionEnd=ls+out.length;}
function fmtBlock(pre,post){const ta=_fta(),s=ta.selectionStart,e=ta.selectionEnd,sel=ta.value.slice(s,e)||'code',ins=pre+'\n'+sel+'\n'+post;ta.value=ta.value.slice(0,s)+ins+ta.value.slice(e);ta.focus();ta.selectionStart=s+pre.length+1;ta.selectionEnd=s+pre.length+1+sel.length;}
// editor-aware semantic actions (RTE → execCommand; textarea → markup)
function _ec(cmd,val){_activeEditor.focus();document.execCommand(cmd,false,val);}
function fmtBold(){_isRte()?_ec('bold'):fmtWrap('*','*');}
function fmtItalic(){_isRte()?_ec('italic'):fmtWrap('_','_');}
function fmtMono(){if(_isRte()){_activeEditor.focus();const sel=window.getSelection();const t=sel&&!sel.isCollapsed?sel.toString():'code';document.execCommand('insertHTML',false,'<code>'+t.replace(/&/g,'&amp;').replace(/</g,'&lt;')+'</code>');}else fmtWrap('{{','}}');}
function fmtBullet(){_isRte()?_ec('insertUnorderedList'):fmtLine('* ');}
function fmtNumbered(){_isRte()?_ec('insertOrderedList'):fmtLine('# ');}
function fmtHeading(){_isRte()?_ec('formatBlock','h3'):fmtLine('h3. ');}
function fmtCode(){_isRte()?_ec('formatBlock','pre'):fmtBlock('{code}','{code}');}
function fmtLink(){const url=prompt('Link URL:','https://');if(!url)return;if(_isRte()){_activeEditor.focus();document.execCommand('createLink',false,url);}else{const ta=_fta(),s=ta.selectionStart,e=ta.selectionEnd,sel=ta.value.slice(s,e),ins='['+(sel||url)+'|'+url+']';ta.value=ta.value.slice(0,s)+ins+ta.value.slice(e);ta.focus();ta.selectionStart=ta.selectionEnd=s+ins.length;}}
// Tab-to-indent + image paste for the contenteditable editor.
function wireRte(){
  const rte=_dg('desc-rte');if(!rte||rte._wired)return;rte._wired=true;
  rte.addEventListener('keydown',e=>{if(e.key==='Tab'){e.preventDefault();document.execCommand(e.shiftKey?'outdent':'indent');}});
  rte.addEventListener('focus',()=>{if(!_descMarkupMode)_activeEditor=rte;});
  rte.addEventListener('paste',e=>{
    const items=(e.clipboardData&&e.clipboardData.items)||[];const imgs=[];let n=0;
    for(const it of items){if(it.kind==='file'&&it.type.indexOf('image')===0){const f=it.getAsFile();if(!f)continue;const ext=((f.type.split('/')[1]||'png').split('+')[0]).replace(/[^a-z0-9]/gi,'')||'png';imgs.push(new File([f],'pasted-'+Date.now()+(n?('-'+n):'')+'.'+ext,{type:f.type}));n++;}}
    if(!imgs.length)return;                        // no image → let normal paste run
    e.preventDefault();
    addFilesTo(_dg('desc-file'),_dg('desc-filelist'),imgs);
    imgs.forEach(f=>{const u=URL.createObjectURL(f);document.execCommand('insertHTML',false,'<img class="rte-img" src="'+u+'" data-file="'+f.name+'" alt="'+f.name+'">');});
  });
}
// Toggle between WYSIWYG and raw Jira markup (safety valve for content the editor can't fully model).
let _descMarkupMode=false;
function toggleMarkup(){
  const rte=_dg('desc-rte'),ta=_dg('desc-ta'),note=document.querySelector('#desc-toolbar .fmt-note'),btn=_dg('desc-markup-btn');
  if(!_descMarkupMode){ta.value=rteToWiki(rte);rte.style.display='none';ta.style.display='';_activeEditor=ta;_fmtTA=ta;_descMarkupMode=true;if(note)note.textContent='Raw markup';ta.focus();}
  else{rte.innerHTML=wikiToRte(ta.value,_descCur?_descCur.att:{});ta.style.display='none';rte.style.display='';_activeEditor=rte;_descMarkupMode=false;if(note)note.textContent='Rich text';rte.focus();}
  if(btn)btn.classList.toggle('on',_descMarkupMode);
}
async function descSave(){
  if(!_descCur||!_descCur.key){notify('No ticket selected.','warning');return;}
  const key=_descCur.key,val=_currentDescWiki(),newSum=_dg('desc-sum-input').value.trim(),save=_dg('desc-save');
  if(!newSum){notify('Summary cannot be empty.','warning');_dg('desc-sum-input').focus();return;}
  save.disabled=true;
  const initialWiki=_descEditInitialWiki==null?(_descCur.text||''):_descEditInitialWiki;
  const descChanged=val!==initialWiki;
  if(descChanged&&!_descMarkupMode&&!val.trim()&&_editorHasVisibleContent(_dg('desc-rte'))){
    notify('Description conversion failed. Switch to raw markup before saving this list.','error');
    save.disabled=false;return;
  }
  if(descChanged&&!val.trim()&&(_descCur.text||'').trim()){
    const ok=await confirmDialog({title:'Clear description?',html:'This will replace the current Jira description with an empty one.',confirm:'Clear description'});
    if(!ok){save.disabled=false;return;}
  }
  // Upload any pasted/dropped attachments to the existing ticket first, so the !filename! markers resolve.
  const fi=_dg('desc-file'),files=fi?[...fi.files]:[];let afail=0;
  if(files.length){save.textContent='Uploading…';
    const uploaded=await uploadFilesForIssue(key,files,(done,total)=>{save.textContent='Uploading '+done+'/'+total+'…';});
    afail=uploaded.fail;
    save.textContent='Save';
  }
  try{
    // Summary (only if changed) → also updates the row's summary cell.
    const changed=[];
    if(newSum!==_descCur.summary){
      const sr=await fetch('/api/summary',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,summary:newSum,old:_descCur.summary})});
      const sd=await sr.json();
      if(sd.ok){_descCur.summary=sd.now;if(_descCur.sumTd){_descCur.sumTd.classList.remove('editing');_descCur.sumTd.textContent=sd.now;addSummaryButtons();}changed.push('summary');}
      else{toast(key+' summary failed: '+(sd.error||sd.status),false);save.disabled=false;return;}
    }
    if(descChanged){
      const r=await fetch('/api/description',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,description:val})});
      const d=await r.json();
      if(d.ok){_descCur.text=val;if(_descCur.td){_descCur.td._desc.text=val;_descCur.td._desc.known=true;renderDescCell(_descCur.td);}changed.push('description');}
      else{toast(key+' description failed: '+(d.error||d.status),false);save.disabled=false;return;}
    }
    descViewMode();if(files.length)loadIssueDetail(key);if(window.lucide)lucide.createIcons();toast(key+' updated ('+(changed.join(' + ')||'no text changes')+')'+(files.length?'  ·  '+(files.length-afail)+'/'+files.length+' file(s)':'')+(afail?' ('+afail+' failed)':'')+'  ✓',afail===0);
  }catch(e){toast('Error: '+e,false);save.disabled=false;}
  save.disabled=false;
}
function savedViews(){
  const views=JSON.parse(localStorage.getItem('jiraViews')||'[]');
  if(!Array.isArray(views)||views.some(v=>!v||typeof v.name!=='string'||typeof v.jql!=='string'))throw new Error('Invalid saved views');
  return views;
}
function splitViewOrder(jql){
  let quote='',depth=0;
  for(let i=0;i<jql.length;i++){
    const ch=jql[i];
    if(quote){if(ch==='\\'){i++;continue;}if(ch===quote)quote='';continue;}
    if(ch==='"'||ch==="'"){quote=ch;continue;}
    if(ch==='(')depth++;else if(ch===')')depth--;
    if(!depth&&/\s/.test(ch)&&/^\s+ORDER\s+BY\b/i.test(jql.slice(i)))return [jql.slice(0,i).trim(),jql.slice(i).trim()];
  }
  return [jql.trim(),''];
}
function repairLegacyStatusJql(jql){
  // Older filter links emitted bare status names. Repair only fully recognized,
  // unquoted status lists, outside string literals; leave other JQL untouched.
  const known=new Set(Object.keys(APP.statusColors||{}));let out='',quote='';
  for(let i=0;i<jql.length;i++){
    const ch=jql[i];
    if(quote){out+=ch;if(ch==='\\'&&i+1<jql.length){out+=jql[++i];}else if(ch===quote)quote='';continue;}
    if(ch==='"'||ch==="'"){quote=ch;out+=ch;continue;}
    const match=(i===0||!/[\w]/.test(jql[i-1]))&&jql.slice(i).match(/^(status\s+(?:not\s+)?in\s*\()([^()]*)\)/i);
    if(match&&!/["']/.test(match[2])){
      const values=match[2].split(',').map(s=>s.trim());
      if(values.length&&values.every(s=>known.has(s))){
        out+=match[1]+values.map(jqlValue).join(', ')+')';i+=match[0].length-1;continue;
      }
    }
    out+=ch;
  }
  return out;
}
function repairLegacyCurrentView(){
  const original=String(APP.jql||''),repaired=repairLegacyStatusJql(original);
  if(repaired===original)return;
  const params=new URLSearchParams(location.search);params.set('jql',repaired);
  showLoading();location.replace(location.pathname+'?'+params.toString()+location.hash);
}
function currentSavedView(){
  // APP.jql is the executed query; the hidden editor may contain an unrun draft.
  const base=repairLegacyStatusJql(String(APP.jql||'').trim()),[where,order]=splitViewOrder(base),extra=[];
  const statuses=statusVals().slice().sort(),initial=_initialViewStatuses.slice().sort();
  if(statuses.length&&JSON.stringify(statuses)!==JSON.stringify(initial))extra.push('status in ('+statuses.map(jqlValue).join(', ')+')');
  if(_openOnly&&!jqlHasOpenOnly())extra.push('status not in ("Done", "Cancelled")');
  const jql=extra.length?'('+where+') AND '+extra.join(' AND ')+(order?' '+order:''):base;
  const view={jql:jql,max:APP.maxr,within:q?q.value:''};
  const search=new URLSearchParams(location.search).get('search');if(search!==null)view.search=search;
  return view;
}
function savedViewUrl(view){
  const limit=Number(view.max),max=Number.isInteger(limit)&&limit>=1&&limit<=1000?limit:APP.maxr;
  const params=new URLSearchParams({jql:repairLegacyStatusJql(view.jql),max:String(max)});
  if(view.within)params.set('within',view.within);
  if(typeof view.search==='string')params.set('search',view.search);
  return '/?'+params.toString();
}
function loadViews(){
  const box=document.getElementById('savedviews');box.innerHTML='';
  try{
    const current=savedViewUrl(currentSavedView());
    savedViews().forEach((it,i)=>{
      const a=document.createElement('a');a.className='savedview';a.href=savedViewUrl(it);a.textContent=it.name;a.title=it.jql;
      if(a.getAttribute('href')===current){a.classList.add('on');a.setAttribute('aria-current','page');}
      a.onclick=()=>{clearSavedFilterState();showLoading();};
      const x=document.createElement('b');x.textContent='✕';x.title='remove';x.onclick=(e)=>{e.preventDefault();e.stopPropagation();try{const arr=savedViews();arr.splice(i,1);localStorage.setItem('jiraViews',JSON.stringify(arr));loadViews();}catch(_){notify('Saved views could not be updated. Your existing data was kept.','error');}};
      a.appendChild(x);box.appendChild(a);
    });
  }catch(_){box.textContent='Saved views unavailable';box.setAttribute('role','status');}
}
async function saveView(){
  const view=currentSavedView();if(!view.jql){notify('Nothing to save.','warning');return;}
  try{savedViews();}catch(_){notify('Saved views could not be read. Your existing data was kept.','error');return;}
  let name;
  if(window.Swal){const r=await Swal.fire({
    title:'Save current view',
    html:'<div class="save-view-note">Save the current filters, including selected statuses and the result limit. Use an existing name to update that view.</div><code class="save-view-query">'+_esc(view.jql)+'</code><div class="save-view-note">Limit: '+view.max+(view.within?' · Search within results: '+_esc(view.within):'')+'</div>',
    input:'text',
    inputLabel:'View name',
    inputPlaceholder:'e.g. Merchant Portal open bugs',
    inputAttributes:{maxlength:60,autocomplete:'off'},
    showCancelButton:true,
    confirmButtonText:'Save view',
    cancelButtonText:'Cancel',
    buttonsStyling:false,
    reverseButtons:true,
    customClass:{popup:'save-view-dialog',title:'save-view-title',htmlContainer:'save-view-html',input:'save-view-input',actions:'save-view-actions',confirmButton:'save-view-primary',cancelButton:'save-view-secondary'},
    inputValidator:v=>!(v||'').trim()?'Enter a view name.':undefined,
  });name=(r.value||'').trim();}
  else{name=prompt('Name this saved view:');}
  if(!name)return;
  name=name.trim();if(!name)return;
  try{
    const arr=savedViews(),index=arr.findIndex(v=>v.name.trim().toLowerCase()===name.toLowerCase());
    if(index>=0){
      const ok=await confirmDialog({title:'Update saved view?',html:'Replace the saved filters for <b>'+_esc(arr[index].name)+'</b>?<code class="save-view-query">'+_esc(view.jql)+'</code>',confirm:'Update view'});
      if(!ok)return;
      // Preserve changes made in another tab while the confirmation was open.
      const latest=savedViews();
      if(JSON.stringify(latest)!==JSON.stringify(arr)){notify('Saved views changed in another tab. Try saving again.','warning');return;}
      arr[index]={...view,name:name};
    }else{arr.push({...view,name:name});}
    localStorage.setItem('jiraViews',JSON.stringify(arr));loadViews();toast('View saved.',true);
  }catch(_){notify('Saved view could not be stored. Your existing views were kept.','error');}
}
function initModalSelect(selector,opts){
  const el=document.querySelector(selector);
  if(!el||!window.TomSelect)return null;
  if(el.tomselect)return el.tomselect;
  try{
    const ts=new TomSelect(el,opts);
    ts.wrapper.classList.add('modal-select-ts');
    return ts;
  }
  catch(e){console.warn('Could not initialize '+selector,e);return null;}
}
function versionTsOptions(opts){
  return Object.assign({
    lockOptgroupOrder:true,
    sortField:[{field:'$order'}],
    render:{
      item:function(data,escape){
        const rel=String(data.released||data['data-released']||'')==='1'||String(data.optgroup||'').indexOf('Released')===0;
        return '<div>'+escape(data.text||data.value||'')+(rel?'<span class="ver-rel-tag">Released</span>':'')+'</div>';
      },
      option:function(data,escape){
        const rel=String(data.released||data['data-released']||'')==='1'||String(data.optgroup||'').indexOf('Released')===0;
        return '<div>'+escape(data.text||data.value||'')+(rel?'<span class="ver-rel-tag">Released</span>':'')+'</div>';
      },
    },
    score:function(search){
      const score=this.getScoreFunction(search);
      return function(item){return score(item)>0?1:0;};
    },
  },opts||{});
}
function initModalTS(){
  if(!window.TomSelect)return;
  const inst={};
  inst['#nt-type']=initModalSelect('#nt-type',{allowEmptyOption:true,maxOptions:null,dropdownParent:'body'});
  inst['#nt-fix']=initModalSelect('#nt-fix',versionTsOptions({allowEmptyOption:true,maxOptions:null,dropdownParent:'body'}));
  inst['#nt-comp']=initModalSelect('#nt-comp',{allowEmptyOption:true,maxOptions:null,dropdownParent:'body',plugins:['remove_button'],hideSelected:true});
  inst['#nt-asg']=initModalSelect('#nt-asg',{allowEmptyOption:true,maxOptions:null,dropdownParent:'body'});
  inst['#nt-pri']=initModalSelect('#nt-pri',{allowEmptyOption:true,maxOptions:null,dropdownParent:'body'});
  // Auto-match component from the chosen fix version's product (e.g. "Merchant Portal 1.25" → component "Merchant Portal").
  const fx=inst['#nt-fix'],cp=inst['#nt-comp'];
  if(fx&&cp){
    cp.on('change',()=>{if(!cp._suppress)cp._autoSet=false;});
    fx.on('change',v=>{
      if(!v)return;
      const prod=v.replace(/\s+[0-9].*$/,'').trim();   // strip the trailing version number
      if(!prod||cp.options[prod]===undefined)return;   // no matching component → leave it
      const chosen=cp.getValue()||[];
      if(chosen.length&&!cp._autoSet)return;           // respect a manual component choice
      cp._suppress=true;cp.clear(true);cp.addItem(prod,true);cp._suppress=false;cp._autoSet=true;
    });
  }
}
// ── generic file-chip helpers (shared by the create + edit-description modals) ──
function renderFileChips(inp,list){
  if(!inp||!list)return;
  list.innerHTML='';[...inp.files].forEach((f,i)=>{
    const chip=document.createElement('span');chip.className='dz-file';
    if(f.type&&f.type.indexOf('image')===0){const img=document.createElement('img');img.className='dz-thumb';const u=URL.createObjectURL(f);img.src=u;img.onload=()=>URL.revokeObjectURL(u);chip.appendChild(img);}
    chip.appendChild(document.createTextNode(f.name));
    const x=document.createElement('b');x.textContent='✕';x.title='remove';x.onclick=(e)=>{e.stopPropagation();removeFileAt(inp,list,i);};chip.appendChild(x);
    list.appendChild(chip);
  });
}
function removeFileAt(inp,list,i){const dt=new DataTransfer();[...inp.files].forEach((f,j)=>{if(j!==i)dt.items.add(f);});inp.files=dt.files;renderFileChips(inp,list);}
function addFilesTo(inp,list,fl){if(!inp)return;const dt=new DataTransfer();[...inp.files].forEach(f=>dt.items.add(f));[...fl].forEach(f=>dt.items.add(f));inp.files=dt.files;renderFileChips(inp,list);}
function insertAtCursor(ta,text){const s=ta.selectionStart||0,en=ta.selectionEnd||0;ta.value=ta.value.slice(0,s)+text+ta.value.slice(en);ta.selectionStart=ta.selectionEnd=s+text.length;ta.focus();}
// Paste an image into a description textarea → queue it on `inp` AND embed a Jira image marker (!filename!) at the cursor.
function pasteImages(e,inp,list){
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
  addFilesTo(inp,list,added);
  const ta=e.target,marker=added.map(f=>'!'+f.name+'!').join('\n');
  insertAtCursor(ta,(ta.value&&!ta.value.endsWith('\n')?'\n':'')+marker+'\n');
}
// Wire a dropzone + its textarea's paste to queue files onto `inp`, rendering chips in `list`.
function wireAttachZone(dz,inp,list,ta){
  if(!dz||!inp||dz._wired)return;dz._wired=true;
  inp.addEventListener('change',()=>renderFileChips(inp,list));
  ['dragenter','dragover'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();e.stopPropagation();dz.classList.add('drag');}));
  dz.addEventListener('dragleave',e=>{e.preventDefault();e.stopPropagation();if(!dz.contains(e.relatedTarget))dz.classList.remove('drag');});
  dz.addEventListener('drop',e=>{e.preventDefault();e.stopPropagation();dz.classList.remove('drag');if(e.dataTransfer&&e.dataTransfer.files)addFilesTo(inp,list,e.dataTransfer.files);});
  if(ta)ta.addEventListener('paste',e=>pasteImages(e,inp,list));
}
function ntRenderFiles(){renderFileChips(document.getElementById('nt-file'),document.getElementById('nt-filelist'));}
function ntAddFiles(fl){addFilesTo(document.getElementById('nt-file'),document.getElementById('nt-filelist'),fl);}
function setupDropzone(){
  wireAttachZone(document.getElementById('nt-drop'),document.getElementById('nt-file'),document.getElementById('nt-filelist'),document.getElementById('nt-desc'));
  const nd=document.getElementById('nt-desc');if(nd&&!nd._fmtwired){nd._fmtwired=true;nd.addEventListener('focus',()=>_fmtTA=nd);}
}
let _newLinks=[];
function renderNewLinks(){
  const box=document.getElementById('nt-link-list');if(!box)return;
  if(!_newLinks.length){box.innerHTML='<div class="nt-link-empty">No linked issues queued.</div>';return;}
  box.innerHTML='';
  _newLinks.forEach((l,i)=>{
    const row=document.createElement('div');row.className='lnk-row nt-link-row';
    row.innerHTML='<span class="lnk-rel">'+_esc(l.label||l.type)+'</span> <a class="lnk-key" href="'+JIRA_BASE+'/browse/'+_esc(l.target)+'" target="_blank" rel="noopener">'+_esc(l.target)+'</a>';
    const x=document.createElement('button');x.type='button';x.className='lnk-x';x.title='Remove link';x.innerHTML='<i data-lucide="x"></i>';x.onclick=()=>{_newLinks.splice(i,1);renderNewLinks();};
    row.appendChild(x);box.appendChild(row);
  });
  if(window.lucide)lucide.createIcons();
}
async function setupNewLinks(){
  const st=document.getElementById('nt-link-type'),inp=document.getElementById('nt-link-target'),menu=document.getElementById('nt-link-suggest');
  if(!st||!inp||!menu)return;
  if(!st.options.length){
    const types=await ensureLinkTypes();
    st.innerHTML='';
    (types.length?types:[{type:'Relates',dir:'outward',label:'relates to'}]).forEach((t,i)=>{const o=document.createElement('option');o.value=i;o.textContent=t.label;st.appendChild(o);});
  }
  if(st&&!st.tomselect)mkTS(st,{dropdownParent:'body'});
  if(!inp._wired){
    inp._wired=true;let to=null;
    inp.addEventListener('input',()=>{const q=inp.value.trim();clearTimeout(to);if(q.length<2){menu.style.display='none';return;}
      to=setTimeout(async()=>{try{const r=await fetch('/api/ticket-suggest?q='+encodeURIComponent(q));const d=await r.json();const res=(d&&d.results)||[];
        if(!res.length){menu.style.display='none';return;}
        menu.innerHTML='';res.forEach(t=>{const it=document.createElement('div');it.className='lnk-suggest-it';it.innerHTML='<b>'+_esc(t.key)+'</b> '+_esc(t.summary);
          it.addEventListener('mousedown',e=>{e.preventDefault();inp.value=t.key;menu.style.display='none';});menu.appendChild(it);});
        menu.style.display='';}catch(e){menu.style.display='none';}},250);});
    inp.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();menu.style.display='none';addNewLink();}else if(e.key==='Escape'){menu.style.display='none';}});
    inp.addEventListener('blur',()=>setTimeout(()=>menu.style.display='none',150));
  }
  renderNewLinks();
}
async function addNewLink(){
  const st=document.getElementById('nt-link-type'),inp=document.getElementById('nt-link-target');
  const types=await ensureLinkTypes(),idx=+(st?(st.tomselect?st.tomselect.getValue():st.value):0),t=(types[idx]||{type:'Relates',dir:'outward',label:'relates to'}),target=(inp&&inp.value||'').trim().toUpperCase();
  if(!target){notify('Enter a target ticket key.','warning');if(inp)inp.focus();return;}
  if(_newLinks.some(l=>l.target===target&&l.type===t.type&&l.dir===t.dir)){toast('That link is already queued.',false);return;}
  _newLinks.push({target:target,type:t.type,dir:t.dir,label:t.label});if(inp)inp.value='';renderNewLinks();
}
let _newSubmitting=false,_newStatusRequest=0;
function newStatusChanged(){
  const status=document.getElementById('nt-status').value;
  document.getElementById('nt-ready-review').hidden=status!=='Ready for Dev';
  document.getElementById('nt-ready-final').checked=false;
  document.getElementById('nt-status-hint').textContent=status?'Create the ticket, then move it through Jira’s available workflow steps.':'Use Jira’s initial status.';
}
async function loadNewStatuses(){
  const select=document.getElementById('nt-status'),type=document.getElementById('nt-type').value;
  const request=++_newStatusRequest,previous=select.value;
  select.disabled=true;select.replaceChildren(new Option('New (Jira default)',''));
  newStatusChanged();
  document.getElementById('nt-status-retry').hidden=true;
  document.getElementById('nt-status-hint').textContent='Loading status options… You can still create in Jira’s default status.';
  try{
    const r=await fetch('/api/create-statuses?issuetype='+encodeURIComponent(type));const d=await r.json();
    if(request!==_newStatusRequest)return;
    if(!d.ok||!Array.isArray(d.statuses)||!d.statuses.length)throw new Error('No status options');
    d.statuses.forEach(s=>select.add(new Option(s,s)));
    if(previous&&d.statuses.includes(previous))select.value=previous;
    select.disabled=false;newStatusChanged();
    if(previous&&!select.value)document.getElementById('nt-status-hint').textContent='The previous status is unavailable for this type. Reset to Jira’s default status.';
  }catch(e){
    if(request!==_newStatusRequest)return;
    document.getElementById('nt-status-hint').textContent='Status options could not be loaded. You can create in Jira’s default status, or retry.';
    document.getElementById('nt-status-retry').hidden=false;
  }
}
function openNew(){
  if(_newSubmitting)return;
  document.getElementById('newModal').classList.add('on');initModalTS();setupDropzone();setupNewLinks();
  const type=document.getElementById('nt-type');
  if(!type._statusWired){
    type._statusWired=true;type.addEventListener('change',loadNewStatuses);
    ['nt-sum','nt-desc'].forEach(id=>document.getElementById(id).addEventListener('input',()=>{document.getElementById('nt-ready-final').checked=false;}));
  }
  loadNewStatuses();
  const nf=document.getElementById('nt-file');if(nf)nf.value='';const nl=document.getElementById('nt-filelist');if(nl)nl.innerHTML='';
  setTimeout(()=>{const s=document.getElementById('nt-sum');if(s)s.focus();},60);
}
function closeNew(force){if(_newSubmitting&&!force)return;document.getElementById('newModal').classList.remove('on');}
function openSummaryLookup(){
  const m=document.getElementById('summaryLookupModal');if(!m)return;
  m.classList.add('on');
  const ta=document.getElementById('sl-input');if(ta&&!ta.value)ta.focus();
  if(window.lucide)lucide.createIcons();
}
function closeSummaryLookup(){const m=document.getElementById('summaryLookupModal');if(m)m.classList.remove('on');}
function _lookupCopyButtons(){return ['sl-copy','sl-copy-footer'].map(id=>document.getElementById(id)).filter(Boolean);}
function setLookupCopy(label,show){
  _lookupCopyButtons().forEach(b=>{b.style.display=show?'':'none';b.innerHTML='<i data-lucide="copy"></i>'+label;});
  if(window.lucide)lucide.createIcons();
}
function clearSummaryLookup(){
  const ta=document.getElementById('sl-input');if(ta)ta.value='';
  const sum=document.getElementById('sl-summary');if(sum)sum.textContent='Paste one summary per line, then click Lookup.';
  const box=document.getElementById('sl-results');
  if(box)box.innerHTML='<div class="lookup-empty">Results will appear here after lookup.</div>';
  setLookupCopy('Copy report',false);_lookupCopyText='';
  if(ta)ta.focus();
}
function _lookupEsc(s){return _esc(String(s||''));}
function _lookupMatchClass(mt,resolved){
  if(resolved)return 'ok';
  if(mt==='partial')return 'warn';
  if(mt==='ambiguous')return 'neutral';
  if(mt==='missing')return 'bad';
  if(mt==='error')return 'bad';
  return 'neutral';
}
function _lookupMatchLabel(row){
  if(row.matchType==='key')return 'Key';
  if(row.matchType==='exact')return 'Exact';
  if(row.matchType==='partial')return 'Partial';
  if(row.matchType==='ambiguous')return 'Ambiguous';
  if(row.matchType==='missing')return 'Missing';
  if(row.matchType==='error')return 'Error';
  if(row.matchType==='empty')return 'Empty';
  return row.matchType||'Result';
}
function _lookupNote(row){
  const bits=[];
  if(row.note)bits.push(_lookupEsc(row.note));
  if(Array.isArray(row.candidates)&&row.candidates.length){
    const cand=row.candidates.map(c=>c.key+(c.status?' · '+c.status:'')).join(', ');
    bits.push('Matches: '+_lookupEsc(cand));
  }
  return bits.join('<br>');
}
function _lookupCandidateCard(c,idx,cols){
  const key=c&&c.key?String(c.key):'';
  const url=(c&&c.url)||((key&&typeof JIRA_BASE!=='undefined')?JIRA_BASE+'/browse/'+key:'#');
  const status=c&&c.status?String(c.status):'';
  const fixv=c&&c.fixVersion?String(c.fixVersion):'';
  const assignee=c&&c.assignee?String(c.assignee):'';
  const summary=c&&c.summary?String(c.summary):'';
  const statusHtml=status?'<span class="lookup-status" style="background:'+(cols[status]||'#42526e')+'">'+_lookupEsc(status)+'</span>':'<span class="muted">—</span>';
  const keyHtml=key?'<a class="lookup-link lookup-candidate-key" href="'+_lookupEsc(url)+'" target="_blank" rel="noopener">'+_lookupEsc(key)+'</a>':'<span class="muted">—</span>';
  return '<div class="lookup-candidate-card">'+
    '<div class="lookup-candidate-top"><span class="lookup-candidate-num">'+(idx+1)+'</span>'+keyHtml+statusHtml+'</div>'+
    '<div class="lookup-candidate-summary">'+(summary?_lookupEsc(summary):'<span class="muted">No summary</span>')+'</div>'+
    '<div class="lookup-candidate-meta">'+
      '<span>'+(fixv?_lookupEsc(fixv):'No fix version')+'</span>'+
      '<span>'+(assignee?_lookupEsc(assignee):'Unassigned')+'</span>'+
    '</div>'+
  '</div>';
}
function _lookupAmbiguousDetail(row,cols){
  const candidates=Array.isArray(row.candidates)?row.candidates:[];
  if(!candidates.length)return '<div class="lookup-note">'+(_lookupNote(row)||'<span class="muted">No candidates returned.</span>')+'</div>';
  return '<div class="lookup-ambiguous-detail">'+
    '<div class="lookup-ambiguous-head"><span>'+candidates.length+' matching ticket'+(candidates.length===1?'':'s')+'</span><span>Review all candidates before using this line.</span></div>'+
    '<div class="lookup-candidate-grid">'+candidates.map((c,i)=>_lookupCandidateCard(c,i,cols)).join('')+'</div>'+
  '</div>';
}
function renderSummaryLookupResults(data){
  const box=document.getElementById('sl-results'),sum=document.getElementById('sl-summary');
  if(!box||!sum)return;
  const rows=data&&data.rows?data.rows:[];
  const stats=data&&data.stats?data.stats:{resolved:0,missing:0,ambiguous:0,errors:0};
  sum.innerHTML='<span>Lookup complete</span><span class="lookup-stats">'+
    '<span class="lookup-chip">Resolved <b>'+(stats.resolved||0)+'</b></span>'+
    '<span class="lookup-chip">Ambiguous <b>'+(stats.ambiguous||0)+'</b></span>'+
    '<span class="lookup-chip">Missing <b>'+(stats.missing||0)+'</b></span>'+
    '<span class="lookup-chip">Errors <b>'+(stats.errors||0)+'</b></span></span>';
  if(!rows.length){box.innerHTML='<div class="lookup-empty">No non-empty lines were found in the pasted text.</div>';return;}
  const cols=APP.statusColors||{};
  let html='<div class="lookup-table-wrap"><table class="lookup-table summary-lookup-table"><thead><tr>'+
    '<th class="lookup-col-line">#</th><th class="lookup-col-input">Input</th><th class="lookup-col-match">Match</th><th class="lookup-col-key">Key</th><th class="lookup-col-status">Status</th><th class="lookup-col-fixv">Fix Version</th><th class="lookup-col-assignee">Assignee</th><th class="lookup-col-note">Note</th><th class="lookup-col-summary">Summary</th>'+
    '</tr></thead><tbody>';
  rows.forEach(r=>{
    const mt=r.matchType||'';
    const badgeClass=_lookupMatchClass(mt,r.resolved);
    const key=r.key?'<a class="lookup-link" href="'+_lookupEsc(r.url||JIRA_BASE+'/browse/'+r.key)+'" target="_blank" rel="noopener">'+_lookupEsc(r.key)+'</a>':'<span class="muted">—</span>';
    const summary=r.summary?'<span class="lookup-input">'+_lookupEsc(r.summary)+'</span>':'<span class="muted">—</span>';
    const status=r.status?'<span class="lookup-status" style="background:'+(cols[r.status]||'#42526e')+'">'+_lookupEsc(r.status)+'</span>':'<span class="muted">—</span>';
    const fixv=r.fixVersion?'<span class="lookup-fixv">'+_lookupEsc(r.fixVersion)+'</span>':'<span class="muted">—</span>';
    const assignee=r.assignee?'<span class="lookup-input">'+_lookupEsc(r.assignee)+'</span>':'<span class="muted">—</span>';
    const note=_lookupNote(r)||'<span class="muted">—</span>';
    if(mt==='ambiguous'&&Array.isArray(r.candidates)&&r.candidates.length){
      html+='<tr class="lookup-ambiguous-row"><td class="lookup-line lookup-col-line">'+(r.lineNo||'')+'</td><td class="lookup-input lookup-col-input">'+_lookupEsc(r.input||r.query||'')+'</td><td class="lookup-col-match"><span class="lookup-match '+badgeClass+'">'+_lookupEsc(_lookupMatchLabel(r))+'</span></td><td class="lookup-col-ambiguous" colspan="6">'+_lookupAmbiguousDetail(r,cols)+'</td></tr>';
    }else{
      html+='<tr><td class="lookup-line lookup-col-line">'+(r.lineNo||'')+'</td><td class="lookup-input lookup-col-input">'+_lookupEsc(r.input||r.query||'')+'</td><td class="lookup-col-match"><span class="lookup-match '+badgeClass+'">'+_lookupEsc(_lookupMatchLabel(r))+'</span></td><td class="lookup-col-key">'+key+'</td><td class="lookup-col-status">'+status+'</td><td class="lookup-col-fixv">'+fixv+'</td><td class="lookup-col-assignee">'+assignee+'</td><td class="lookup-col-note"><div class="lookup-note">'+note+'</div></td><td class="lookup-col-summary">'+summary+'</td></tr>';
    }
  });
  html+='</tbody></table></div>';
  box.innerHTML=html;
}
async function runSummaryLookup(){
  const ta=document.getElementById('sl-input'),btn=document.getElementById('sl-run'),box=document.getElementById('sl-results');
  if(!ta||!btn||!box)return;
  const raw=(ta.value||'').trim();
  if(!raw){notify('Paste one or more summaries first.','warning');ta.focus();return;}
  btn.disabled=true;const orig=btn.innerHTML;btn.innerHTML='<span class="spin" style="border-color:rgba(255,255,255,.5);border-top-color:#fff"></span> Looking up…';
  setLookupCopy('Copy report',false);_lookupCopyText='';
  box.innerHTML='<div class="lookup-loading">Looking up Jira statuses…</div>';
  try{
    const r=await fetch('/api/summary-lookup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:raw})});
    const d=await r.json();
    if(d.ok){renderSummaryLookupResults(d);}
    else{box.innerHTML='<div class="lookup-empty">Lookup failed: '+_lookupEsc(d.error||d.status||'unknown error')+'</div>';}
  }catch(e){
    box.innerHTML='<div class="lookup-empty">Lookup failed: '+_lookupEsc(e)+'</div>';
  }
  btn.disabled=false;btn.innerHTML=orig;
}
// ── progress share report: group pasted tickets by Jira workflow status while preserving pasted order ──
let _lookupCopyText='';
function _statusOrderIndex(st){
  const order=Object.keys(APP.statusColors||{}),idx=order.indexOf(st);
  return idx<0?999:idx;
}
function _statusHeading(st){
  const s=String(st||'').trim();
  return s?s.charAt(0).toUpperCase()+s.slice(1).toLowerCase():'Unknown';
}
function _groupResolvedByStatus(rows){
  const by={};
  (rows||[]).forEach(r=>{if(r&&r.resolved&&r.status){(by[r.status]=by[r.status]||[]).push(r);}});
  return Object.keys(by).sort((a,b)=>{
    const oa=_statusOrderIndex(a),ob=_statusOrderIndex(b);
    if(oa!==ob)return oa-ob;
    return a.localeCompare(b);
  }).map(status=>({status:status,rows:by[status]}));
}
function renderProgressList(data){
  const box=document.getElementById('sl-results'),sum=document.getElementById('sl-summary'),rows=(data&&data.rows)||[];
  if(!box||!sum)return;
  const groups=_groupResolvedByStatus(rows),unresolved=rows.filter(r=>r&&!r.resolved);
  const resolvedCount=groups.reduce((n,g)=>n+g.rows.length,0);
  sum.innerHTML='<span>Progress list</span><span class="lookup-stats"><span class="lookup-chip">Tickets <b>'+resolvedCount+'</b></span>'+((unresolved.length)?'<span class="lookup-chip">Unresolved <b>'+unresolved.length+'</b></span>':'')+'</span>';
  if(!resolvedCount){
    box.innerHTML='<div class="lookup-empty">No tickets resolved from the pasted lines.</div>';
    setLookupCopy('Copy progress list',false);_lookupCopyText='';
    return;
  }
  const cols=APP.statusColors||{};
  let html='<div class="progress-report">',txt=[];
  groups.forEach(g=>{
    const heading=_statusHeading(g.status);
    html+='<div class="progress-status"><span class="age-badge" style="background:'+(cols[g.status]||'#42526e')+'">'+_lookupEsc(heading)+'</span><b>'+g.rows.length+'</b></div><ul class="progress-list">';
    txt.push(heading);
    g.rows.forEach(r=>{
      html+='<li><a class="lookup-link" href="'+_lookupEsc(r.url||JIRA_BASE+'/browse/'+r.key)+'" target="_blank" rel="noopener">'+_lookupEsc(r.summary||r.input||r.key)+'</a></li>';
      txt.push('• '+(r.summary||r.input||r.key||''));
    });
    html+='</ul>';
    txt.push('');
  });
  if(unresolved.length){
    html+='<div class="lookup-empty progress-unresolved">'+unresolved.length+' pasted line'+(unresolved.length===1?' was':'s were')+' unresolved or ambiguous and not included in the copied report.</div>';
  }
  html+='</div>';
  box.innerHTML=html;_lookupCopyText=txt.join('\n').trim();
  setLookupCopy('Copy progress list',true);
}
async function runProgressList(){
  const ta=document.getElementById('sl-input'),btn=document.getElementById('sl-progress'),box=document.getElementById('sl-results');
  if(!ta||!btn||!box)return;
  const raw=(ta.value||'').trim();
  if(!raw){notify('Paste one or more summaries first.','warning');ta.focus();return;}
  btn.disabled=true;const orig=btn.innerHTML;btn.innerHTML='<span class="spin"></span> Grouping…';
  setLookupCopy('Copy progress list',false);_lookupCopyText='';
  box.innerHTML='<div class="lookup-loading">Resolving tickets and grouping by workflow status…</div>';
  try{
    const r=await fetch('/api/summary-lookup',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:raw})});
    const d=await r.json();
    if(d.ok)renderProgressList(d);else box.innerHTML='<div class="lookup-empty">Failed: '+_lookupEsc(d.error||d.status||'error')+'</div>';
  }catch(e){box.innerHTML='<div class="lookup-empty">Error: '+_lookupEsc(e)+'</div>';}
  btn.disabled=false;btn.innerHTML=orig;
}
// ── time-in-status report: days each ticket has sat in its current status, grouped by status → assignee ──
const _AGE_ALERT=7;
async function runStatusAging(){
  const ta=document.getElementById('sl-input'),btn=document.getElementById('sl-aging'),box=document.getElementById('sl-results');
  if(!ta||!btn||!box)return;
  const raw=(ta.value||'').trim();
  if(!raw){notify('Paste one or more summaries first.','warning');ta.focus();return;}
  btn.disabled=true;const orig=btn.innerHTML;btn.innerHTML='<span class="spin"></span> Computing…';
  setLookupCopy('Copy report',false);
  box.innerHTML='<div class="lookup-loading">Reading changelogs…</div>';
  try{
    const r=await fetch('/api/status-aging',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({text:raw})});
    const d=await r.json();
    if(d.ok)renderAging(d);else box.innerHTML='<div class="lookup-empty">Failed: '+_lookupEsc(d.error||d.status||'error')+'</div>';
  }catch(e){box.innerHTML='<div class="lookup-empty">Error: '+_lookupEsc(e)+'</div>';}
  btn.disabled=false;btn.innerHTML=orig;
}
function renderAging(d){
  const box=document.getElementById('sl-results'),sum=document.getElementById('sl-summary'),rows=d.rows||[],cols=APP.statusColors||{},order=Object.keys(cols);
  const byStatus={};rows.forEach(r=>{(byStatus[r.status]=byStatus[r.status]||{});(byStatus[r.status][r.assignee]=byStatus[r.status][r.assignee]||[]).push(r);});
  const statuses=Object.keys(byStatus).sort((a,b)=>{const ia=order.indexOf(a),ib=order.indexOf(b);return (ia<0?99:ia)-(ib<0?99:ib);});
  let html='',txt='Time-in-status report · '+new Date().toISOString().slice(0,10)+'\n';
  sum.innerHTML='<span>Time-in-status</span><span class="lookup-stats"><span class="lookup-chip">Tickets <b>'+rows.length+'</b></span>'+((d.unresolved&&d.unresolved.length)?'<span class="lookup-chip">Unresolved <b>'+d.unresolved.length+'</b></span>':'')+'</span>';
  statuses.forEach(st=>{
    const asgs=Object.keys(byStatus[st]).sort((a,b)=>a==='Unassigned'?1:(b==='Unassigned'?-1:a.localeCompare(b)));
    const n=asgs.reduce((s,a)=>s+byStatus[st][a].length,0);
    html+='<div class="age-status"><span class="age-badge" style="background:'+(cols[st]||'#42526e')+'">'+_lookupEsc(st)+'</span> <b>'+n+'</b></div>';
    txt+='\n'+st+' ('+n+')\n';
    asgs.forEach(as=>{
      const items=byStatus[st][as].slice().sort((a,b)=>(b.days==null?-1:b.days)-(a.days==null?-1:a.days));
      html+='<div class="age-asg">'+_lookupEsc(as)+'</div>';txt+='  '+as+'\n';
      items.forEach(it=>{const dd=(it.days==null?'?':it.days),al=(it.days!=null&&it.days>=_AGE_ALERT);
        html+='<div class="age-row'+(al?' age-alert':'')+'"><span class="age-days">'+dd+'d</span><a class="lookup-link" href="'+JIRA_BASE+'/browse/'+_lookupEsc(it.key)+'" target="_blank" rel="noopener">'+_lookupEsc(it.key)+'</a><span class="age-sum">'+_lookupEsc(it.summary)+'</span></div>';
        txt+='    - '+dd+'d  '+it.key+'  '+it.summary+'\n';});
    });
  });
  if(!rows.length)html='<div class="lookup-empty">No tickets resolved from the pasted lines.</div>';
  box.innerHTML=html;_lookupCopyText=txt.trim();
  setLookupCopy('Copy report',!!rows.length);
}
function copyLookupReport(){
  if(!_lookupCopyText){toast('Nothing to copy yet.',false);return;}
  const buttons=_lookupCopyButtons(),label=(buttons[0]&&buttons[0].textContent)||'Copy report',ta=document.createElement('textarea');
  ta.value=_lookupCopyText;document.body.appendChild(ta);ta.select();
  try{
    document.execCommand('copy');
    buttons.forEach(b=>{b.innerHTML='✓ Copied';});
    setTimeout(()=>setLookupCopy(label,true),1800);
  }catch(e){toast('Copy failed',false);}
  ta.remove();
}
function copyAging(){copyLookupReport();}
document.addEventListener('keydown',e=>{if(e.key!=='Escape')return;if(document.getElementById('confirmModal').classList.contains('on'))confirmResolve(false);else if(document.getElementById('summaryLookupModal').classList.contains('on'))closeSummaryLookup();else if(document.getElementById('descModal').classList.contains('on')){if(!_descEditing())closeDesc();}else if(document.getElementById('createdModal').classList.contains('on'))closeCreated();else if(document.getElementById('componentsModal').classList.contains('on'))closeComponents();else if(document.getElementById('versionsModal').classList.contains('on'))closeVersions();else if(document.getElementById('newModal').classList.contains('on'))closeNew();});
async function submitNew(){
  if(_newSubmitting)return;
  const g=id=>document.getElementById(id);
  const sum=g('nt-sum').value.trim();
  if(!sum){notify('Summary is required.','warning');g('nt-sum').focus();return;}
  const status=g('nt-status').value;
  if(status==='Ready for Dev'&&(!g('nt-ready-final').checked||!g('nt-desc').value.trim())){
    notify('Review the description and acceptance criteria and resolve open decisions before selecting Ready for Dev.','warning');
    (!g('nt-desc').value.trim()?g('nt-desc'):g('nt-ready-final')).focus();return;
  }
  const btn=g('nt-submit'),orig=btn.innerHTML;_newSubmitting=true;btn.disabled=true;btn.innerHTML='<span class="spin" style="border-color:rgba(255,255,255,.5);border-top-color:#fff"></span> '+(status?'Creating and setting status…':'Creating…');
  const ce=g('nt-comp'),comps=ce.tomselect?(ce.tomselect.getValue()||[]):[...ce.selectedOptions].map(o=>o.value).filter(Boolean);
  const pe=g('nt-pri'),priority=pe?(pe.tomselect?pe.tomselect.getValue():pe.value):'';
  const payload={summary:sum,description:g('nt-desc').value,issuetype:g('nt-type').value,fixVersion:g('nt-fix').value,components:comps,assignee:g('nt-asg').value,priority:priority,status:status,requirementsFinal:g('nt-ready-final').checked,verifyStatus:true};
  const files=[...g('nt-file').files],links=_newLinks.slice();let createdKey='',creationMessage='';
  try{
    const r=await fetch('/api/create-issue',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(!d.key){toast('Create failed: '+(d.error||d.status||'No issue key returned. Search before retrying.'),false);return;}
    const key=d.key;createdKey=key;
    creationMessage='Current verified status: '+(d.currentStatus||'unverified — open the existing ticket to check')+'.';
    if(d.warning)creationMessage+=' '+d.warning;
    if(!d.ok&&d.error)creationMessage+=' '+d.error;
    let aok=0,afail=0,uploadErrors=[],lok=0,lfail=0,linkErrors=[];
    if(files.length){
      const uploaded=await uploadFilesForIssue(key,files,(done,total)=>{
        btn.innerHTML='<span class="spin" style="border-color:rgba(255,255,255,.5);border-top-color:#fff"></span> Uploading '+done+'/'+total+'…';
      });
      aok=uploaded.ok;afail=uploaded.fail;
      if(afail)uploadErrors.push(afail+' file upload(s) failed');
      uploadErrors=uploadErrors.concat(uploaded.errors||[]);
      uploadErrors=uploadErrors.concat(uploaded.warnings||[]);
    }
    for(const l of links){
      btn.innerHTML='<span class="spin" style="border-color:rgba(255,255,255,.5);border-top-color:#fff"></span> Linking '+(lok+lfail+1)+'/'+links.length+'…';
      try{
        const lr=await fetch('/api/link-issue',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,target:l.target,type:l.type,dir:l.dir})});
        const ld=await lr.json();
        if(ld.ok)lok++;
        else{lfail++;linkErrors.push(l.target+': '+(ld.error||ld.status||'link failed'));}
      }catch(e){lfail++;linkErrors.push(l.target+': '+e);}
    }
    _newLinks=[];renderNewLinks();
    closeNew(true);
    let msgBits=[creationMessage];
    if(files.length)msgBits.push(aok+' / '+files.length+' file(s) attached'+(afail?' · '+afail+' failed':''));
    if(links.length)msgBits.push(lok+' / '+links.length+' link(s) created'+(lfail?' · '+lfail+' failed':''));
    let amsg=msgBits.join(' · ');
    if(uploadErrors.length)amsg+=' · '+uploadErrors.join(' · ');
    if(linkErrors.length)amsg+=' · '+linkErrors.slice(0,2).join(' · ')+(linkErrors.length>2?' · …':'');
    showCreated(key,amsg,sum);
  }catch(e){
    if(createdKey){
      _newLinks=[];renderNewLinks();closeNew(true);
      showCreated(createdKey,creationMessage+' Finishing attachments or links failed: '+e+'. Open this existing ticket; do not create another.',sum);
    }else{toast('Creation response could not be confirmed. The ticket may already exist; search Jira before retrying. '+e,false);}
  }finally{_newSubmitting=false;btn.disabled=false;btn.innerHTML=orig;}
}
let _crKey='',_crSummary='',_crNeedsReload=false;
function showCreated(key,msg,summary){
  _crKey=key;_crSummary=summary||'';
  _crNeedsReload=true;
  document.getElementById('cr-key').textContent=key;
  document.getElementById('cr-msg').textContent=msg||'Created successfully in Jira.';
  document.getElementById('cr-open').href=JIRA_BASE+'/browse/'+key;
  const cc=document.getElementById('cr-copy');if(cc)cc.innerHTML='<i data-lucide="copy"></i> Copy link';
  document.getElementById('createdModal').classList.add('on');
  if(window.lucide)lucide.createIcons();
}
function reloadAfterCreate(){_crNeedsReload=false;showLoading();location.reload();}
function closeCreated(){document.getElementById('createdModal').classList.remove('on');if(_crNeedsReload)reloadAfterCreate();}
// Jump straight from the "Ticket created" modal into editing the new ticket's details.
function editCreated(){const key=_crKey,summary=_crSummary;if(!key)return;_crNeedsReload=false;document.getElementById('createdModal').classList.remove('on');openDetailsForKey(key,summary,true);}
// Open the details (summary + description + comments) editor for a key that isn't in the loaded table.
function openDetailsForKey(key,summary,startEditing){
  _descCur={key:key,text:'',td:null,sumTd:null,att:{},comments:null,activity:null,summary:summary||'',fields:null};
  _dg('desc-title').textContent=key+' — Details';
  _dg('desc-comments').innerHTML='<div class="cmt-loading">Loading comments…</div>';
  _dg('desc-activity').innerHTML='<div class="cmt-loading">Loading activity…</div>';
  descViewMode();
  _dg('descModal').classList.add('on');
  if(window.lucide)lucide.createIcons();
  loadIssueDetail(key).then(()=>{if(startEditing&&_descCur&&_descCur.key===key)descEdit();});
}
function crCopy(){
  const link=JIRA_BASE+'/browse/'+_crKey;
  const text=(_crSummary?_crSummary+' ':'')+link;   // "{summary} {jira link}"
  const b=document.getElementById('cr-copy');
  const done=()=>{if(b)b.innerHTML='✓ Copied';};
  if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(done).catch(()=>{_copyFallback(text,()=>{});done();});}
  else{_copyFallback(text,()=>{});done();}
}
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
function copyDescSummary(){
  if(!_descCur||!_descCur.key)return;
  const text=((_descCur.summary||'').trim()+' '+JIRA_BASE+'/browse/'+_descCur.key).trim();
  const b=document.getElementById('desc-copy-summary'),fb=document.getElementById('desc-copy-summary-footer'),orig=b?b.innerHTML:'',forig=fb?fb.innerHTML:'';
  const done=()=>{toast('Copied summary + link  ✓',true);if(b)b.innerHTML='<i data-lucide="check"></i>';if(fb)fb.innerHTML='<i data-lucide="check"></i>Copied';if(window.lucide)lucide.createIcons();setTimeout(()=>{if(b)b.innerHTML=orig;if(fb)fb.innerHTML=forig;if(window.lucide)lucide.createIcons();},1400);};
  if(navigator.clipboard&&navigator.clipboard.writeText){navigator.clipboard.writeText(text).then(done).catch(()=>_copyFallback(text,done));}
  else _copyFallback(text,done);
}
function openDescEditTab(){
  if(!_descCur||!_descCur.key){toast('No ticket selected.',false);return;}
  try{
    sessionStorage.setItem('ticketEdit:'+_descCur.key,JSON.stringify({
      key:_descCur.key,
      summary:_descCur.summary||'',
      description:_descCur.text||'',
      ts:Date.now()
    }));
  }catch(_){}
  window.open('/ticket/'+encodeURIComponent(_descCur.key)+'/edit','_blank','noopener');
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
// ── manage components ────────────────────────────────────────────────────
function openComponents(){document.getElementById('componentsModal').classList.add('on');loadComponents();}
function closeComponents(){document.getElementById('componentsModal').classList.remove('on');}
async function loadComponents(){
  const box=document.getElementById('comp-list');box.innerHTML='<div class="ver-loading">Loading…</div>';
  try{
    const r=await fetch('/api/components');const d=await r.json();
    if(!d.ok){box.innerHTML='<div class="ver-loading">Failed to load components.</div>';return;}
    box.innerHTML='';
    if(!d.components.length){box.innerHTML='<div class="ver-loading">No components yet.</div>';return;}
    d.components.forEach(c=>box.appendChild(componentRow(c)));
    if(window.lucide)lucide.createIcons();
  }catch(e){box.innerHTML='<div class="ver-loading">Error: '+e+'</div>';}
}
function componentRow(c){
  const row=document.createElement('div');row.className='comp-row';
  const name=document.createElement('b');name.textContent=c.name||'—';
  const desc=document.createElement('span');desc.textContent=c.description||'No description';
  row.appendChild(name);row.appendChild(desc);
  return row;
}
async function createComponent(){
  const nm=document.getElementById('nc-name'),desc=document.getElementById('nc-desc'),name=nm.value.trim();
  if(!name){notify('Enter a component name.','warning');nm.focus();return;}
  const btn=document.getElementById('nc-add'),orig=btn.innerHTML;btn.disabled=true;btn.innerHTML='<span class="spin" style="border-color:rgba(255,255,255,.5);border-top-color:#fff"></span> Adding…';
  try{
    const payload={name:name,description:desc.value.trim()};
    const r=await fetch('/api/create-component',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const d=await r.json();
    if(d.ok){toast('Component “'+name+'” created  ✓',true);nm.value='';desc.value='';await syncComponentOptions({silent:true});loadComponents();}
    else{toast('Create failed: '+(d.error||d.status),false);}
  }catch(e){toast('Error: '+e,false);}
  btn.disabled=false;btn.innerHTML=orig;
  try{if(window.lucide)lucide.createIcons();}catch(e){}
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
repairLegacyCurrentView();applyColOrder();loadViews();initOpenOnly();updSel();addSummaryButtons();addKeyCopyButtons();addDescViewers();addStatusEditors();addAssigneeEditors();addReporterEditors();addTypeEditors();addComponentEditors();addPriorityEditors();setupColDrag();setupStatusViewport();
try{if(window.lucide)lucide.createIcons();}catch(e){}
function mkTS(el,opts){if(!window.TomSelect||el.tomselect)return null;const ph=(el.options[0]&&el.options[0].value==='')?el.options[0].text:'';return new TomSelect(el,Object.assign({allowEmptyOption:true,maxOptions:null,placeholder:ph},opts||{}));}
function fitTomSelectDropdown(ts){
  if(!ts||!ts.dropdown||!ts.control)return;
  const r=ts.control.getBoundingClientRect(),g=8,minH=150,maxH=280,v=window.visualViewport;
  const vw=v?v.width:window.innerWidth,vh=v?v.height:window.innerHeight,ox=v?v.offsetLeft:0,oy=v?v.offsetTop:0;
  const below=vh-(r.bottom-oy)-g,above=r.top-oy-g;
  const up=below<minH&&above>below;
  const h=Math.max(72,Math.min(maxH,up?above:below));
  const w=Math.min(Math.max(r.width,180),vw-2*g),left=Math.max(g,Math.min(r.left-ox,vw-w-g));
  ts.dropdown.classList.toggle('ts-drop-up',up);
  const y=up?Math.max(g,r.top-oy-h-g):Math.min(r.bottom-oy+g,vh-h-g);
  Object.assign(ts.dropdown.style,{width:w+'px',left:(left+window.scrollX+ox)+'px',top:(y+window.scrollY+oy)+'px',zIndex:'180'});
  if(ts.dropdown_content)ts.dropdown_content.style.maxHeight=h+'px';
}
function openInlineTomSelect(ts){
  if(!ts)return;
  const fit=()=>fitTomSelectDropdown(ts);
  ts.on('dropdown_open',fit);ts.on('type',()=>requestAnimationFrame(fit));ts.on('item_add',()=>requestAnimationFrame(fit));
  ts.focus();ts.open();requestAnimationFrame(fit);
}
function attachRowTomSelect(ts){
  if(!ts||ts._rowFitAttached)return ts;
  ts._rowFitAttached=true;
  const fit=()=>requestAnimationFrame(()=>fitTomSelectDropdown(ts));
  ts.on('dropdown_open',fit);ts.on('type',fit);ts.on('item_add',fit);
  return ts;
}
function _selectValue(el){
  if(!el)return '';
  try{return el.tomselect?el.tomselect.getValue():el.value;}
  catch(e){console.warn('Could not read select value',el.id||el.className,e);return el.value||'';}
}
function _replaceSelectOptions(el,html,value,init){
  if(!el)return null;
  if(el.tomselect){
    try{el.tomselect.destroy();}
    catch(e){console.warn('Could not destroy select widget',el.id||el.className,e);}
  }
  el.innerHTML=html;
  if(Array.isArray(value)){
    const vals=new Set(value);
    [...el.options].forEach(o=>{o.selected=vals.has(o.value);});
  }else if(value&&[...el.options].some(o=>o.value===value))el.value=value;else el.value='';
  if(!init)return null;
  try{return init(el);}
  catch(e){console.warn('Could not rebuild select widget',el.id||el.className,e);return null;}
}
async function syncVersionOptions(){
  const btn=document.getElementById('syncVersionsBtn'),fixfilter=document.getElementById('fixfilter');
  if(btn){btn.disabled=true;btn.classList.add('is-syncing');btn.innerHTML='<i data-lucide="refresh-cw"></i>Syncing…';if(window.lucide)lucide.createIcons();}
  const selected=_selectValue(fixfilter);
  try{
    const r=await fetch('/api/version-options?fresh=1&selected='+encodeURIComponent(selected||''));const d=await r.json();
    if(!d.ok)throw new Error(d.error||'failed');
    const rowHtml='<option value="">⤳ change…</option>'+d.changeOptions;
    const bulkHtml='<option value="">⤳ set fix version to…</option>'+d.changeOptions;
    const filterHtml='<option value="">Fix version…</option>'+d.filterOptions;
    const createHtml='<option value="">— none —</option>'+d.createOptions;
    const hidden=document.getElementById('fixOptions');if(hidden)hidden.innerHTML=d.changeOptions;
    const bulk=document.getElementById('bulkver'),bulkVal=_selectValue(bulk);
    _replaceSelectOptions(bulk,bulkHtml,bulkVal,el=>mkTS(el,versionTsOptions({dropdownParent:'body'})));
    const nt=document.getElementById('nt-fix'),ntVal=_selectValue(nt);
    _replaceSelectOptions(nt,createHtml,ntVal,el=>mkTS(el,versionTsOptions({dropdownParent:'body'})));
    _replaceSelectOptions(fixfilter,filterHtml,selected,el=>{
      const ts=mkTS(el,versionTsOptions({plugins:['clear_button']}));
      if(ts){const upd=()=>ts.wrapper.classList.toggle('ts-has-val',!!ts.getValue());upd();ts.on('change',upd);}
      return ts;
    });
    const fs=document.querySelectorAll('.fixsel');
    fs.forEach(el=>_replaceSelectOptions(el,rowHtml,'',e=>{
      if(fs.length>300)return null;
      const ts=mkTS(e,versionTsOptions({dropdownParent:'body'}));if(ts){ts.wrapper.classList.add('fixsel-ts');attachRowTomSelect(ts);}return ts;
    }));
    if(btn){btn.classList.remove('is-syncing');btn.classList.add('is-synced');btn.innerHTML='<i data-lucide="check"></i>Synced';if(window.lucide)lucide.createIcons();setTimeout(()=>{btn.classList.remove('is-synced');btn.innerHTML='<i data-lucide="refresh-cw"></i>Sync versions';if(window.lucide)lucide.createIcons();},1600);}
    toast('Version options synced  ✓',true);
  }catch(e){
    toast('Version sync failed: '+e,false);
    if(btn){btn.classList.remove('is-syncing');btn.innerHTML='<i data-lucide="refresh-cw"></i>Sync versions';if(window.lucide)lucide.createIcons();}
  }
  if(btn)btn.disabled=false;
}
function _multiSelectValue(el){
  if(!el)return [];
  const vals=el.tomselect?el.tomselect.getValue():[...el.selectedOptions].map(o=>o.value);
  return Array.isArray(vals)?vals:(vals?[vals]:[]);
}
async function syncComponentOptions(opts){
  opts=opts||{};
  const silent=!!opts.silent;
  const btn=document.getElementById('syncComponentsBtn'),compfilter=document.getElementById('compfilter');
  const selected=_multiSelectValue(compfilter);
  if(btn&&!silent){btn.disabled=true;btn.classList.add('is-syncing');btn.innerHTML='<i data-lucide="refresh-cw"></i>Syncing…';if(window.lucide)lucide.createIcons();}
  try{
    const r=await fetch('/api/component-options?fresh=1&selected='+encodeURIComponent(selected.join('|')));const d=await r.json();
    if(!d.ok)throw new Error(d.error||'failed');
    const hidden=document.getElementById('compOptions');if(hidden)hidden.innerHTML=d.options;
    const bulk=document.getElementById('bulkcomp'),bulkVal=_multiSelectValue(bulk);
    _replaceSelectOptions(bulk,d.options,bulkVal,el=>new TomSelect(el,{plugins:['remove_button'],dropdownParent:'body',maxOptions:null,hideSelected:true,placeholder:'⤳ set components to…'}));
    const nt=document.getElementById('nt-comp'),ntVal=_multiSelectValue(nt);
    _replaceSelectOptions(nt,d.options,ntVal,el=>new TomSelect(el,{plugins:['remove_button'],dropdownParent:'body',maxOptions:null,hideSelected:true,placeholder:'— none —'}));
    _replaceSelectOptions(compfilter,d.filterOptions,selected,el=>initMultiFilter('compfilter','Component…'));
    if(_descCur&&_descCur.key&&_descCur.fields)renderDetailFields(_descCur.fields);
    if(btn&&!silent){btn.classList.remove('is-syncing');btn.classList.add('is-synced');btn.innerHTML='<i data-lucide="check"></i>Synced';if(window.lucide)lucide.createIcons();setTimeout(()=>{btn.classList.remove('is-synced');btn.innerHTML='<i data-lucide="refresh-cw"></i>Sync components';if(window.lucide)lucide.createIcons();},1600);}
    if(!silent)toast('Component options synced  ✓',true);
  }catch(e){
    if(!silent)toast('Component sync failed: '+e,false);
    if(btn&&!silent){btn.classList.remove('is-syncing');btn.innerHTML='<i data-lucide="refresh-cw"></i>Sync components';if(window.lucide)lucide.createIcons();}
  }
  if(btn&&!silent)btn.disabled=false;
}
function showTicketListSkeleton(){
  const t=document.getElementById('t'),tb=t?t.querySelector('tbody'):null;
  if(!t||!tb)return false;
  if(tb.dataset.loading==='1')return true;
  const heads=[...t.querySelectorAll('thead th')],cols=heads.length||1;
  const current=Math.max(tb.querySelectorAll('tr').length,8),total=Math.min(current,12);
  const widths=['18px','84px','64px','min(360px,76%)','90px','76px','118px','118px','128px','96px','92px','150px','84px','96px','96px','72px','210px'];
  const frag=document.createDocumentFragment();
  for(let r=0;r<total;r++){
    const tr=document.createElement('tr');tr.className='ticket-skeleton';tr.setAttribute('aria-hidden','true');
    for(let i=0;i<cols;i++){
      const td=document.createElement('td');
      const sk=document.createElement('span');sk.className=i===0?'skel-dot':'skel-line';
      if(i>0)sk.style.setProperty('--w',widths[i%widths.length]);
      td.appendChild(sk);tr.appendChild(td);
    }
    frag.appendChild(tr);
  }
  tb.replaceChildren(frag);
  tb.dataset.loading='1';tb.setAttribute('aria-busy','true');t.classList.add('ticket-list-loading');t.setAttribute('aria-busy','true');
  const c=document.getElementById('count');if(c)c.textContent='Loading tickets...';
  return true;
}
function showLoading(){
  const listLoading=showTicketListSkeleton();
  document.body.classList.toggle('ticket-list-loading-active',listLoading);
  const o=document.getElementById('loadingOverlay');if(o)o.classList.add('on');
}
// ── optional auto-refresh (off by default; skips while a dialog is open or editing) ──
let _autoTimer=null,_autoSnoozeUntil=0;
function noteDescModalClosed(){
  const sec=parseInt((document.getElementById('autoref')||{}).value||'0',10)||0;
  if(sec>0)_autoSnoozeUntil=Date.now()+sec*1000;
}
function setAutoRefresh(sec){
  sec=parseInt(sec||'0',10)||0;
  try{localStorage.setItem('jiraAutoRefresh',String(sec));}catch(_){}
  if(_autoTimer){clearInterval(_autoTimer);_autoTimer=null;}
  _autoSnoozeUntil=0;
  if(sec>0)_autoTimer=setInterval(()=>{
    if(document.querySelector('.modal-bg.on'))return;                 // a dialog is open
    if(Date.now()<_autoSnoozeUntil)return;                             // just closed ticket details; preserve current ordering
    if(document.querySelector('.editing,.status-edit,.sum-input,.ver-row'))return;  // mid-edit
    if(document.querySelector('.rowsel:checked'))return;              // rows selected for a bulk action
    showLoading();location.reload();
  },sec*1000);
}
function initAutoRefresh(){let s='0';try{s=localStorage.getItem('jiraAutoRefresh')||'0';}catch(_){}const el=document.getElementById('autoref');if(el)el.value=s;setAutoRefresh(s);}
// ── theme switcher (pink default; overrides live in CSS via <html data-theme>) ──
function setTheme(name){
  name=name||'pink';
  if(name==='pink')document.documentElement.removeAttribute('data-theme');
  else document.documentElement.setAttribute('data-theme',name);
  try{localStorage.setItem('jiraTheme',name);}catch(_){}
  document.querySelectorAll('.themepick .swatch').forEach(b=>b.classList.toggle('on',b.dataset.theme===name));
}
function initTheme(){let t='pink';try{t=localStorage.getItem('jiraTheme')||'pink';}catch(_){}setTheme(t);}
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
function jqlValue(s){return JSON.stringify(String(s));}
function _textSearchTerm(s){
  return (s||'').replace(/[+\-&|!(){}\[\]^~*?:\\/"#]/g,' ').replace(/\s+/g,' ').trim();
}
const _JIRA_TEXT_STOP_WORDS=new Set(['a','an','and','are','as','at','be','but','by','for','from','if','in','into','is','it','no','not','of','on','or','the','to','with']);
function _textSearchTokens(s){
  return _textSearchTerm(s).split(' ').map(w=>w.trim()).filter(w=>w.length>1&&!_JIRA_TEXT_STOP_WORDS.has(w.toLowerCase()));
}
function _textSearchWildcardTerm(s){
  const term=_textSearchTerm(s);
  const tokens=_textSearchTokens(term);
  return tokens.length?tokens.map(w=>w+'*').join(' '):'';
}
function _textSearchClause(field,term){
  const exact=_textSearchTerm(term),tokens=_textSearchTokens(exact),parts=[];
  if(tokens.length){
    parts.push('('+tokens.map(w=>field+' ~ "'+_q(w)+'*"').join(' AND ')+')');
  }
  if(exact)parts.push(field+' ~ "'+exact+'"');
  return parts.length>1?'('+parts.join(' OR ')+')':(parts[0]||'');
}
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
    const dp=document.createElement('button');dp.type='button';dp.className='key-copy dup-btn';dp.title='Duplicate ticket';dp.setAttribute('onclick',"duplicateTicket('"+key+"')");
    const di=document.createElement('i');di.setAttribute('data-lucide','copy-plus');dp.appendChild(di);td.appendChild(dp);
  });
}
// Duplicate a ticket: copies summary (prefixed), description, fix version(s), components + type.
async function duplicateTicket(key){
  const ok=await confirmDialog({title:'Duplicate '+key+'?',html:'Creates a new ticket copying the <b>summary</b> (prefixed “Copy of ”), <b>description</b>, <b>fix version(s)</b>, <b>components</b>, and <b>type</b>.<div style="color:#93818c;margin-top:8px;font-size:13px">Status, assignee and priority are not copied.</div>',confirm:'Duplicate'});
  if(!ok)return;
  toast('Duplicating '+key+'…',true);
  try{
    const r=await fetch('/api/duplicate-issue',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key})});
    const d=await r.json();
    if(d.ok)showCreated(d.key,'Duplicated from '+key+'.',d.summary);
    else toast('Duplicate failed: '+(d.error||d.status),false);
  }catch(e){toast('Error: '+e,false);}
}
// ── inline status edit: click the status badge → pick a status → workflow transition ──
function addStatusEditors(){
  document.querySelectorAll('#t tbody tr').forEach(tr=>{
    const badge=tr.querySelector('td .badge');if(!badge||badge._stw)return;badge._stw=true;
    badge.classList.add('badge-edit');badge.title='Click to change status';
    badge.addEventListener('click',()=>openStatusEdit(tr));
  });
}
async function openStatusEdit(tr){
  if(tr._stEditing)return;
  const badge=tr.querySelector('td .badge');if(!badge)return;
  const td=badge.closest('td'),orig=td.innerHTML,rc=tr.querySelector('.rowsel'),key=rc?rc.dataset.key:'';
  const cols=APP.statusColors||{},cur=tr.dataset.status||td.textContent.trim();
  tr._stEditing=true;
  const sel=document.createElement('select');sel.className='status-edit';
  const names=Object.keys(cols).slice();if(names.indexOf(cur)<0)names.unshift(cur);
  names.forEach(s=>{const o=document.createElement('option');o.value=s;o.textContent=s;if(s===cur)o.selected=true;sel.appendChild(o);});
  td.innerHTML='';td.appendChild(sel);
  let ts=null,handled=false;
  const restore=()=>{tr._stEditing=false;if(ts)ts.destroy();td.innerHTML=orig;addStatusEditors();if(window.lucide)lucide.createIcons();};
  const revert=()=>{if(handled)return;handled=true;restore();};
  const commit=async(to)=>{
    if(to===cur){revert();return;}
    handled=true;if(ts)ts.disable();
    const ok=await confirmDialog({title:statusConfirmTitle(to,key),html:statusConfirmBody(cur,to),confirm:statusConfirmButton(to)});
    if(!ok){restore();return;}
    try{
      const r=await fetch('/api/transition',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,status:to})});
      const d=await r.json();tr._stEditing=false;if(ts)ts.destroy();
      if(d.ok){tr.dataset.status=d.now;const b=document.createElement('span');b.className='badge';b.style.background=cols[d.now]||'#42526e';b.textContent=d.now;td.innerHTML='';td.appendChild(b);addStatusEditors();toast(key+'  →  '+d.now+'  ✓',true);filt();}
      else{td.innerHTML=orig;addStatusEditors();if(d.now)applyRowStatus(tr,d.now);toast(key+' status failed: '+(d.error||d.status),false);filt();}
    }catch(e){tr._stEditing=false;if(ts)ts.destroy();td.innerHTML=orig;addStatusEditors();toast(key+' error: '+e,false);}
  };
  ts=mkTS(sel,{dropdownParent:'body'});
  if(ts){ts.wrapper.classList.add('fixsel-ts');ts.on('change',v=>commit(v));ts.on('blur',()=>setTimeout(revert,150));openInlineTomSelect(ts);}
  else{sel.addEventListener('change',()=>commit(sel.value));sel.addEventListener('blur',()=>setTimeout(revert,150));sel.addEventListener('keydown',e=>{if(e.key==='Escape')revert();});sel.focus();}
}
// ── inline assignee edit: click the assignee cell → pick a user (Tom Select) → write ──
// ── inline issue-type edit: click the type cell → pick a type (Tom Select) → write ──
// ── inline component edit: click the components cell → multi-select → write ──
function addComponentEditors(){
  document.querySelectorAll('#t tbody td.comp').forEach(td=>{
    if(td._cw)return;td._cw=true;td.classList.add('comp-editcell');
    td.addEventListener('click',()=>openComponentEdit(td));
  });
}
function openComponentEdit(td){
  if(td._editing)return;
  const key=td.dataset.key,cur=(td.dataset.comp||'').split(',').map(s=>s.trim()).filter(Boolean),orig=td.innerHTML;
  const tmpl=document.getElementById('compOptions');if(!tmpl)return;
  td._editing=true;
  const sel=tmpl.cloneNode(true);sel.removeAttribute('id');sel.style.display='';sel.className='comp-select';sel.multiple=true;
  [...sel.options].forEach(o=>{o.selected=cur.includes(o.value);});
  td.innerHTML='';td.appendChild(sel);
  let ts=null,committed=false;
  const restore=()=>{td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;};
  const commit=async()=>{
    if(committed)return;committed=true;
    const vals=ts?(ts.getValue()||[]):[...sel.selectedOptions].map(o=>o.value);
    if(vals.slice().sort().join('|')===cur.slice().sort().join('|')){restore();return;}
    if(ts)ts.disable();
    try{
      const r=await fetch('/api/components',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,components:vals})});
      const d=await r.json();td._editing=false;if(ts)ts.destroy();
      if(d.ok){td.dataset.comp=vals.join(', ');td.innerHTML=vals.length?vals.map(_esc).join(', '):'<span class="muted">—</span>';const tr=td.closest('tr');if(tr)tr.classList.add('saved');toast(key+' components updated  ✓',true);}
      else{td.innerHTML=orig;toast(key+' failed: '+(d.error||d.status),false);}
    }catch(e){td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;toast(key+' error: '+e,false);}
  };
  ts=mkTS(sel,{plugins:['remove_button'],dropdownParent:'body',maxOptions:null,hideSelected:true});
  if(ts){ts.wrapper.classList.add('fixsel-ts');ts.on('dropdown_close',commit);openInlineTomSelect(ts);}
  else{sel.addEventListener('blur',commit);sel.focus();}
}
// ── linked issues (in the details modal) ──────────────────────────────────
let _linkTypes=null;
async function ensureLinkTypes(){if(_linkTypes)return _linkTypes;try{const r=await fetch('/api/link-types');const d=await r.json();_linkTypes=(d&&d.ok)?d.types:[];}catch(e){_linkTypes=[];}return _linkTypes;}
async function renderLinks(list){
  const box=_dg('desc-links');if(!box)return;
  list=list||[];box.style.display='';box.innerHTML='';
  const h=document.createElement('div');h.className='lnk-h';h.innerHTML='<i data-lucide="link-2"></i> Linked issues <b>'+list.length+'</b>';box.appendChild(h);
  list.forEach(l=>{
    const row=document.createElement('div');row.className='lnk-row';
    row.innerHTML='<span class="lnk-rel">'+_esc(l.rel)+'</span> <a class="lnk-key" href="'+JIRA_BASE+'/browse/'+_esc(l.key)+'" target="_blank" rel="noopener">'+_esc(l.key)+'</a> <span class="lnk-sum">'+_esc(l.summary)+'</span>'+(l.status?' <span class="lnk-st">'+_esc(l.status)+'</span>':'');
    const x=document.createElement('button');x.type='button';x.className='lnk-x';x.title='Remove link';x.innerHTML='<i data-lucide="x"></i>';x.onclick=()=>removeLink(l.id);row.appendChild(x);
    box.appendChild(row);
  });
  const types=await ensureLinkTypes();
  const add=document.createElement('div');add.className='lnk-add';
  const st=document.createElement('select');st.className='lnk-type';(types.length?types:[{type:'Relates',dir:'outward',label:'relates to'}]).forEach((t,i)=>{const o=document.createElement('option');o.value=i;o.textContent=t.label;st.appendChild(o);});
  // target input with a ticket typeahead (search by key or summary)
  const wrap=document.createElement('div');wrap.className='lnk-typeahead';
  const inp=document.createElement('input');inp.type='text';inp.className='lnk-target';inp.placeholder='Search a ticket by key or summary…';
  const menu=document.createElement('div');menu.className='lnk-suggest';menu.style.display='none';
  let _to=null;
  inp.addEventListener('input',()=>{const q=inp.value.trim();clearTimeout(_to);if(q.length<2){menu.style.display='none';return;}
    _to=setTimeout(async()=>{try{const r=await fetch('/api/ticket-suggest?q='+encodeURIComponent(q));const d=await r.json();const res=(d&&d.results)||[];
      if(!res.length){menu.style.display='none';return;}
      menu.innerHTML='';res.forEach(t=>{const it=document.createElement('div');it.className='lnk-suggest-it';it.innerHTML='<b>'+_esc(t.key)+'</b> '+_esc(t.summary);
        it.addEventListener('mousedown',e=>{e.preventDefault();inp.value=t.key;menu.style.display='none';});menu.appendChild(it);});
      menu.style.display='';}catch(e){menu.style.display='none';}},250);});
  inp.addEventListener('keydown',e=>{if(e.key==='Enter'){e.preventDefault();menu.style.display='none';addLink(st,inp);}else if(e.key==='Escape'){menu.style.display='none';}});
  inp.addEventListener('blur',()=>setTimeout(()=>menu.style.display='none',150));
  wrap.appendChild(inp);wrap.appendChild(menu);
  const btn=document.createElement('button');btn.type='button';btn.className='lnk-addbtn';btn.innerHTML='<i data-lucide="link"></i> Link';btn.onclick=()=>addLink(st,inp);
  add.appendChild(st);add.appendChild(wrap);add.appendChild(btn);box.appendChild(add);
  if(window.TomSelect&&!st.tomselect)mkTS(st,{dropdownParent:'body'});
  if(window.lucide)lucide.createIcons();
}
async function addLink(st,inp){
  const types=await ensureLinkTypes(),idx=+(st?(st.tomselect?st.tomselect.getValue():st.value):0),t=(types[idx]||{type:'Relates',dir:'outward',label:'relates to'}),target=(inp.value||'').trim().toUpperCase();
  if(!t)return;if(!target){notify('Enter a target ticket key.','warning');inp.focus();return;}
  try{
    const r=await fetch('/api/link-issue',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:_descCur.key,target:target,type:t.type,dir:t.dir})});
    const d=await r.json();
    if(d.ok){toast(_descCur.key+' '+t.label+' '+target+'  ✓',true);loadIssueDetail(_descCur.key);}
    else toast('Link failed: '+(d.error||d.status),false);
  }catch(e){toast('Error: '+e,false);}
}
async function removeLink(id){
  const ok=await confirmDialog({title:'Remove link?',html:'Remove this issue link? (The tickets are not deleted.)',confirm:'Remove'});
  if(!ok)return;
  try{const r=await fetch('/api/unlink-issue',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({id:id})});const d=await r.json();
    if(d.ok){toast('Link removed  ✓',true);loadIssueDetail(_descCur.key);}else toast('Failed: '+(d.error||d.status),false);}catch(e){toast('Error: '+e,false);}
}
function _typeIconEl(name){
  const m=(APP.typeIcons||{})[name]||['circle-dot','#7a869a'];
  const i=document.createElement('i');i.className='type-ic';i.setAttribute('data-lucide',m[0]);i.style.color=m[1];i.title=name;return i;
}
function addTypeEditors(){
  document.querySelectorAll('#t tbody td.type').forEach(td=>{
    if(td._tyw)return;td._tyw=true;td.classList.add('type-edit');
    td.addEventListener('click',()=>openTypeEdit(td));
  });
}
function openTypeEdit(td){
  if(td._editing)return;td._editing=true;
  const key=td.dataset.key,cur=td.dataset.type||'',orig=td.innerHTML;
  const tmpl=document.getElementById('typeOptions');if(!tmpl){td._editing=false;return;}
  const sel=tmpl.cloneNode(true);sel.removeAttribute('id');sel.style.display='';sel.className='type-select';
  [...sel.options].forEach(o=>{o.selected=(o.value===cur);});
  td.innerHTML='';td.appendChild(sel);
  let ts=null,handled=false;
  const restore=()=>{td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;};
  const revert=()=>{if(handled)return;handled=true;restore();};
  const commit=async(v)=>{
    if(!v||v===cur){revert();return;}
    handled=true;if(ts)ts.disable();
    const ok=await confirmDialog({title:'Change type of '+key+'?',html:'<b>'+cur+'</b> &rarr; <b style="color:#cd6c98">'+v+'</b><div style="color:#93818c;margin-top:8px;font-size:13px">Writes straight to Jira.</div>',confirm:'Change'});
    if(!ok){td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;return;}
    try{
      const r=await fetch('/api/issuetype',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,type:v})});
      const d=await r.json();td._editing=false;if(ts)ts.destroy();
      if(d.ok){
        td.dataset.type=d.now;td.textContent=d.now;
        const tr=td.closest('tr');if(tr){tr.dataset.type=d.now;const kc=tr.querySelector('td.key');
          if(kc){const oldIc=kc.querySelector('.type-ic'),nu=_typeIconEl(d.now);if(oldIc)oldIc.replaceWith(nu);else kc.insertBefore(nu,kc.firstChild);}}
        if(window.lucide)lucide.createIcons();
        toast(key+'  →  '+d.now+'  ✓',true);
      }else{td.innerHTML=orig;toast(key+' type failed: '+(d.error||d.status),false);}
    }catch(e){td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;toast(key+' error: '+e,false);}
  };
  ts=mkTS(sel,{dropdownParent:'body'});
  if(ts){ts.wrapper.classList.add('fixsel-ts');ts.on('change',v=>commit(v));ts.on('blur',()=>setTimeout(revert,150));openInlineTomSelect(ts);}
  else{sel.addEventListener('change',()=>commit(sel.value));sel.addEventListener('blur',()=>setTimeout(revert,150));sel.focus();}
}
// ── inline priority edit: click the priority cell → pick a priority → write ──
function addPriorityEditors(){
  document.querySelectorAll('#t tbody td.prio').forEach(td=>{
    if(td._pw)return;td._pw=true;td.classList.add('prio-edit');
    td.addEventListener('click',()=>openPriorityEdit(td));
  });
}
function openPriorityEdit(td){
  if(td._editing)return;
  const key=td.dataset.key,cur=td.dataset.pri||'',orig=td.innerHTML;
  const tmpl=document.getElementById('priOptions');if(!tmpl)return;
  td._editing=true;
  const sel=tmpl.cloneNode(true);sel.removeAttribute('id');sel.style.display='';sel.className='type-select';
  [...sel.options].forEach(o=>{o.selected=(o.value===cur);});
  td.innerHTML='';td.appendChild(sel);
  let ts=null,handled=false;
  const restore=()=>{td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;};
  const revert=()=>{if(handled)return;handled=true;restore();};
  const commit=async(v)=>{
    if(!v||v===cur){revert();return;}
    handled=true;if(ts)ts.disable();
    try{
      const r=await fetch('/api/priority',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,priority:v})});
      const d=await r.json();td._editing=false;if(ts)ts.destroy();
      if(d.ok){td.dataset.pri=d.now;const col=(APP.priColors||{})[d.now]||'#7a869a';td.innerHTML='<span class="pri" style="color:'+col+'">'+_esc(d.now)+'</span>';td.closest('tr').classList.add('saved');toast(key+'  →  '+d.now+'  ✓',true);}
      else{td.innerHTML=orig;toast(key+' priority failed: '+(d.error||d.status),false);}
    }catch(e){td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;toast(key+' error: '+e,false);}
  };
  ts=mkTS(sel,{dropdownParent:'body'});
  if(ts){ts.wrapper.classList.add('fixsel-ts');ts.on('change',v=>commit(v));ts.on('blur',()=>setTimeout(revert,150));openInlineTomSelect(ts);}
  else{sel.addEventListener('change',()=>commit(sel.value));sel.addEventListener('blur',()=>setTimeout(revert,150));sel.focus();}
}
function addAssigneeEditors(){
  document.querySelectorAll('#t tbody td.assignee').forEach(td=>{
    if(td._asgw)return;td._asgw=true;td.classList.add('asg-edit');
    td.addEventListener('click',()=>openAssigneeEdit(td));
  });
}
function openAssigneeEdit(td){
  if(td._editing)return;td._editing=true;
  const key=td.dataset.key,cur=td.dataset.asg||'',orig=td.innerHTML;
  const tmpl=document.getElementById('asgOptions');if(!tmpl){td._editing=false;return;}
  const sel=tmpl.cloneNode(true);sel.removeAttribute('id');sel.style.display='';sel.className='asg-select';
  [...sel.options].forEach(o=>{o.selected=(cur?o.value===cur:o.value==='__UNASSIGNED__');});
  td.innerHTML='';td.appendChild(sel);
  let ts=null,handled=false;
  const restore=()=>{td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;};
  const revert=()=>{if(handled)return;handled=true;restore();};
  const commit=async(v)=>{
    const nv=(v==='__UNASSIGNED__')?'':v;
    if(nv===cur){revert();return;}
    handled=true;if(ts)ts.disable();
    try{
      const r=await fetch('/api/assignee',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,assignee:v})});
      const d=await r.json();td._editing=false;if(ts)ts.destroy();
      if(d.ok){td.dataset.asg=d.name||'';if(d.now){td.textContent=d.now;}else{td.innerHTML='<span class="muted">—</span>';}toast(key+'  →  '+(d.now||'Unassigned')+'  ✓',true);}
      else{td.innerHTML=orig;toast(key+' failed: '+(d.error||d.status),false);}
    }catch(e){td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;toast(key+' error: '+e,false);}
  };
  // clear_button "×" = unassign directly (the "— Unassigned —" row can scroll out of view on open).
  ts=mkTS(sel,{dropdownParent:'body',plugins:['clear_button']});
  if(ts){ts.wrapper.classList.add('fixsel-ts','asg-ts');ts.on('change',v=>commit(v));ts.on('blur',()=>setTimeout(revert,150));openInlineTomSelect(ts);}
  else{sel.addEventListener('change',()=>commit(sel.value));sel.addEventListener('blur',()=>setTimeout(revert,150));sel.focus();}
}
function addReporterEditors(){
  document.querySelectorAll('#t tbody td.reporter').forEach(td=>{
    if(td._repw)return;td._repw=true;td.classList.add('rep-edit');
    td.addEventListener('click',()=>openReporterEdit(td));
  });
}
function openReporterEdit(td){
  if(td._editing)return;td._editing=true;
  const key=td.dataset.key,cur=td.dataset.rep||'',orig=td.innerHTML;
  const tmpl=document.getElementById('reporterOptions');if(!tmpl){td._editing=false;return;}
  const sel=tmpl.cloneNode(true);sel.removeAttribute('id');sel.style.display='';sel.className='asg-select';
  [...sel.options].forEach(o=>{o.selected=o.value===cur;});
  td.innerHTML='';td.appendChild(sel);
  let ts=null,handled=false;
  const restore=()=>{td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;};
  const revert=()=>{if(handled)return;handled=true;restore();};
  const commit=async(v)=>{
    if(!v||v===cur){revert();return;}
    handled=true;if(ts)ts.disable();
    try{
      const r=await fetch('/api/reporter',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,reporter:v})});
      const d=await r.json();td._editing=false;if(ts)ts.destroy();
      if(d.ok){td.dataset.rep=d.name||v;td.textContent=d.now||v;toast(key+' reporter → '+(d.now||v)+'  ✓',true);}
      else{td.innerHTML=orig;toast(key+' reporter failed: '+(d.error||d.status),false);}
    }catch(e){td._editing=false;if(ts)ts.destroy();td.innerHTML=orig;toast(key+' error: '+e,false);}
  };
  ts=mkTS(sel,{dropdownParent:'body'});
  if(ts){ts.wrapper.classList.add('fixsel-ts','asg-ts');ts.on('change',v=>commit(v));ts.on('blur',()=>setTimeout(revert,150));openInlineTomSelect(ts);}
  else{sel.addEventListener('change',()=>commit(sel.value));sel.addEventListener('blur',()=>setTimeout(revert,150));sel.focus();}
}
// All filters combine with AND: reads fix version + components + summary search from the controls and composes ONE JQL.
function applyFilters(){
  const rawSearch=(document.getElementById('gsearch').value||'').trim();
  const localIdKey=searchIssueKey(rawSearch);
  if(localIdKey)_idKey=localIdKey;
  const explicitIdSearch=isExplicitIssueKeySearch(rawSearch);
  const term=searchTextTerm(rawSearch,explicitIdSearch);
  if(_idKey&&explicitIdSearch&&!term){
    showLoading();
    location.href='/?jql='+encodeURIComponent('project = YOBO AND key = "'+_idKey+'" ORDER BY updated DESC')+'&max='+APP.maxr+(rawSearch?'&search='+encodeURIComponent(rawSearch):'');
    return;
  }
  const clauses=['project = YOBO'];
  const fvEl=document.getElementById('fixfilter');
  const fv=fvEl?(fvEl.tomselect?fvEl.tomselect.getValue():fvEl.value):'';
  if(fv==='__NONE__')clauses.push('fixVersion is EMPTY');
  else if(fv)clauses.push('fixVersion = "'+_q(fv)+'"');
  const aEl=document.getElementById('asgfilter');
  const asg=aEl?(aEl.tomselect?aEl.tomselect.getValue():aEl.value):'';
  if(asg==='__UNASSIGNED__')clauses.push('assignee is EMPTY');
  else if(asg)clauses.push('assignee = "'+_q(asg)+'"');
  let statuses=statusVals();
  if(!Array.isArray(statuses))statuses=statuses?[statuses]:[];
  if(statuses.length)clauses.push('status in ('+statuses.map(jqlValue).join(', ')+')');
  if(_openOnly)clauses.push('status not in ("Done", "Cancelled")');
  const tEl=document.getElementById('typefilter');
  let types=tEl?(tEl.tomselect?tEl.tomselect.getValue():[...tEl.selectedOptions].map(o=>o.value)):[];
  if(!Array.isArray(types))types=types?[types]:[];
  if(types.length)clauses.push('issuetype in ('+types.map(jqlValue).join(', ')+')');
  const cEl=document.getElementById('compfilter');
  let comps=cEl?(cEl.tomselect?cEl.tomselect.getValue():[...cEl.selectedOptions].map(o=>o.value)):[];
  if(!Array.isArray(comps))comps=comps?[comps]:[];
  const noComponent=comps.includes('__NONE__');
  comps=comps.filter(c=>c!=='__NONE__');
  const componentClause=comps.length?'component in ('+comps.map(jqlValue).join(', ')+')':'';
  if(noComponent&&componentClause)clauses.push('(component is EMPTY OR '+componentClause+')');
  else if(noComponent)clauses.push('component is EMPTY');
  else if(componentClause)clauses.push(componentClause);
  if(term||_idKey){
    const inc=document.getElementById('gsdesc').checked,parts=[];
    if(_idKey)parts.push('key = "'+_idKey+'"');                    // exact ticket-id match for numeric/key searches
    if(term){
      const wild=_textSearchWildcardTerm(term);
      parts.push(_textSearchClause('summary',term));
      if(wild&&wild!==term)parts.push('summary ~ "'+wild+'"');
      if(inc){
        parts.push(_textSearchClause('description',term));
        if(wild&&wild!==term)parts.push('description ~ "'+wild+'"');
      }
    }
    clauses.push(parts.length>1?'('+parts.join(' OR ')+')':parts[0]);
  }
  showLoading();
  location.href='/?jql='+encodeURIComponent(clauses.join(' AND ')+' ORDER BY updated DESC')+'&max='+APP.maxr+(rawSearch?'&search='+encodeURIComponent(rawSearch):'');
}
function searchIssueKey(raw){
  const m=(raw||'').trim().match(/^(?:yobo-)?(\d+)\*?$/i);
  return m?'YOBO-'+m[1]:'';
}
function isExplicitIssueKeySearch(raw){
  return /^(?:yobo-\d+|\d+\*)$/i.test((raw||'').trim());
}
function searchTextTerm(raw,explicitIdSearch){
  if(explicitIdSearch)return '';
  return _textSearchTerm(raw);
}
// Search also matches ticket ids: "2983" searches text plus YOBO-2983; "2983*" or "yobo-2983" jumps to YOBO-2983.
function globalSearch(){
  _idKey='';
  const raw=(document.getElementById('gsearch').value||'').trim();
  _idKey=searchIssueKey(raw);
  applyFilters();
}
try{
  function initBulkSelects(){
    const bulkver=document.getElementById('bulkver');if(bulkver)mkTS(bulkver,versionTsOptions({dropdownParent:'body'}));
    document.querySelectorAll('#bulkstatus,#bulktype,#bulkreporter,#bulkpriority').forEach(el=>mkTS(el,{dropdownParent:'body'}));
    document.querySelectorAll('select[name="max"]').forEach(el=>mkTS(el));
    const bc=document.getElementById('bulkcomp');if(bc&&window.TomSelect&&!bc.tomselect)new TomSelect(bc,{plugins:['remove_button'],dropdownParent:'body',maxOptions:null,hideSelected:true,placeholder:'⤳ set components to…'});
  }
  initBulkSelects();
  // Single-select filters (fix version, assignee) get a clear "×" so a chosen value can be unselected.
  // The × only shows when a real (non-empty) value is picked — toggled via the ts-has-val flag.
  document.querySelectorAll('.favsel').forEach(el=>{
    const ts=mkTS(el,el.id==='fixfilter'?versionTsOptions({plugins:['clear_button']}):{plugins:['clear_button']});
    if(ts){const upd=()=>ts.wrapper.classList.toggle('ts-has-val',!!ts.getValue());upd();ts.on('change',upd);}
  });
  // Status filter is a multi-select (client-side): show rows matching ANY chosen status.
  const st=document.getElementById('statusFilter');
  if(st&&window.TomSelect&&!st.tomselect){const sts=new TomSelect(st,{plugins:['remove_button'],maxOptions:null,hideSelected:true,placeholder:'All statuses'});sts.on('change',filt);}
  // Multi-select server filters (component, type) auto-apply when the dropdown closes or a chip is removed.
  initMultiFilter('compfilter','Component…');
  initMultiFilter('typefilter','Type…');
  // Per-row "change…" pickers → Tom Select too. Capped so a huge result set still loads fast (native fallback above the cap).
  const fs=document.querySelectorAll('.fixsel');
  if(fs.length<=300)fs.forEach(el=>{const ts=mkTS(el,versionTsOptions({dropdownParent:'body'}));if(ts){ts.wrapper.classList.add('fixsel-ts');attachRowTomSelect(ts);}});
}catch(e){}
initAutoRefresh();   // called last: reads `_autoTimer` which is `let`-declared above, so must run after its TDZ
initTheme();
setupStickyTableHeader();
if(new URLSearchParams(location.search).get('new'))openNew();
