const rows=[...document.querySelectorAll('#t tbody tr')],q=document.getElementById('q'),sf=document.getElementById('statusFilter'),c=document.getElementById('count');
const JIRA_BASE=APP.jira;
let _idKey='';              // resolved ticket-id key for the current global search (e.g. "YOBO-2983")
function statusVals(){const st=document.getElementById('statusFilter');if(!st)return[];if(st.tomselect)return st.tomselect.getValue()||[];return [...st.selectedOptions].map(o=>o.value).filter(Boolean);}
function aiVals(){const el=document.getElementById('aifilter');if(!el)return[];if(el.tomselect)return el.tomselect.getValue()||[];return [...el.selectedOptions].map(o=>o.value).filter(Boolean);}
function filt(){const t=q.value.toLowerCase(),sv=statusVals(),av=aiVals();let n=0;rows.forEach(r=>{const okS=!sv.length||sv.includes(r.dataset.status);const okAI=!av.length||av.includes(r.dataset.aistatus||'');const v=okS&&okAI&&(!t||r.textContent.toLowerCase().includes(t));r.style.display=v?'':'none';if(v)n++});c.textContent=n+' of '+rows.length}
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
        if(d.ok){ok++;const bd=tr.querySelector('.badge');if(bd){bd.textContent=d.now;bd.style.background=(APP.statusColors||{})[d.now]||'#42526e';}tr.dataset.status=d.now;tr.classList.add('saved');cb.checked=false;}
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
function renderJiraMarkup(text,attMap){
  const lines=_esc(text||'').split(/\r?\n/);
  let html='',listType=null,inCode=false,codeBuf=[];
  const closeList=()=>{if(listType){html+='</'+listType+'>';listType=null;}};
  for(const raw of lines){
    if(/^\s*\{code(:[^}]*)?\}\s*$/.test(raw)){if(!inCode){inCode=true;codeBuf=[];}else{inCode=false;html+='<pre class="desc-code">'+codeBuf.join('\n')+'</pre>';}continue;}
    if(inCode){codeBuf.push(raw);continue;}
    let m;
    if(m=raw.match(/^h([1-6])\.\s+(.*)$/)){closeList();const lvl=Math.min(6,parseInt(m[1])+2);html+='<h'+lvl+' class="desc-hh">'+inlineMarkup(m[2],attMap)+'</h'+lvl+'>';continue;}
    if(m=raw.match(/^\s*([\*\-]+)\s+(.*)$/)){const lv=Math.min(3,m[1].length);if(listType!=='ul'){closeList();listType='ul';html+='<ul>';}html+='<li class="lv'+lv+'">'+inlineMarkup(m[2],attMap)+'</li>';continue;}
    if(m=raw.match(/^\s*(#+)\s+(.*)$/)){const lv=Math.min(3,m[1].length);if(listType!=='ol'){closeList();listType='ol';html+='<ol>';}html+='<li class="lv'+lv+'">'+inlineMarkup(m[2],attMap)+'</li>';continue;}
    if(raw.trim()===''){closeList();continue;}
    closeList();html+='<p>'+inlineMarkup(raw,attMap)+'</p>';
  }
  closeList();if(inCode)html+='<pre class="desc-code">'+codeBuf.join('\n')+'</pre>';
  return html||'<span class="muted">(no description yet)</span>';
}
function fmtCommentDate(s){if(!s)return '';return String(s).slice(0,16).replace('T',' ');}
function openDesc(btn){
  const td=btn.closest('td.desc');const d=td._desc||{};
  const tr=td.closest('tr'),sumTd=tr?tr.querySelector('td.summary'):null;
  const summary=sumTd?(sumTd.textContent||'').trim():'';
  _descCur={key:d.key,text:d.text||'',td:td,att:{},comments:null,summary:summary,sumTd:sumTd};
  _dg('desc-title').textContent=(d.key?d.key+' — ':'')+'Details';
  _dg('desc-comments').innerHTML='<div class="cmt-loading">Loading comments…</div>';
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
    _descCur.att=attMap;_descCur.attachments=d.attachments||[];_descCur.comments=d.comments||[];
    if(typeof d.description==='string')_descCur.text=d.description;   // authoritative copy
    if(typeof d.summary==='string'){_descCur.summary=d.summary;if(_dg('desc-sum-input').style.display==='none')_dg('desc-sum-view').textContent=d.summary;}
    if(!_descEditing())_dg('desc-body').innerHTML=renderJiraMarkup(_descCur.text,attMap);
    renderComments(_descCur.comments);
    if(window.lucide)lucide.createIcons();
  }catch(e){}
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
  const dirty=editing&&_descCur&&(_currentDescWiki()!==(_descCur.text||'')||_dg('desc-sum-input').value.trim()!==(_descCur.summary||''));
  if(dirty&&force!==true){
    confirmDialog({title:'Discard unsaved changes?',html:'You have unsaved edits to this ticket. Close without saving?',confirm:'Discard'}).then(ok=>{if(ok)closeDesc(true);});
    return;
  }
  document.getElementById('descModal').classList.remove('on');
}
function descViewMode(){
  _dg('desc-sum-view').style.display='';_dg('desc-sum-view').textContent=_descCur?_descCur.summary:'';
  _dg('desc-sum-input').style.display='none';
  _dg('desc-body').style.display='';_dg('desc-body').innerHTML=renderJiraMarkup(_descCur?_descCur.text:'',_descCur?_descCur.att:{});
  _dg('desc-comments').style.display='';
  _dg('desc-toolbar').style.display='none';_dg('desc-ta').style.display='none';_dg('desc-rte').style.display='none';_dg('desc-attachwrap').style.display='none';
  _activeEditor=null;_descMarkupMode=false;
  _dg('desc-editbtn').style.display='';_dg('desc-close').style.display='';_dg('desc-cancel').style.display='none';_dg('desc-save').style.display='none';
  if(window.lucide)lucide.createIcons();
}
function descEdit(){
  const si=_dg('desc-sum-input');si.value=_descCur?_descCur.summary:'';si.style.display='';_dg('desc-sum-view').style.display='none';
  const rte=_dg('desc-rte'),ta=_dg('desc-ta');
  try{document.execCommand('styleWithCSS',false,false);}catch(_){}   // bold/italic as <b>/<i>, not styles
  _descMarkupMode=false;ta.value=_descCur?_descCur.text:'';
  rte.innerHTML=wikiToRte(_descCur?_descCur.text:'',_descCur?_descCur.att:{});
  rte.style.display='';ta.style.display='none';_activeEditor=rte;wireRte();
  const note=document.querySelector('#desc-toolbar .fmt-note');if(note)note.textContent='Rich text';
  const mb=_dg('desc-markup-btn');if(mb)mb.classList.remove('on');
  _dg('desc-body').style.display='none';_dg('desc-comments').style.display='none';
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
  function walkList(listEl,depth){
    const marker=listEl.tagName.toLowerCase()==='ol'?'#':'*';
    [...listEl.children].forEach(li=>{
      if(li.tagName.toLowerCase()!=='li')return;
      let direct='';const nested=[];
      li.childNodes.forEach(c=>{
        if(c.nodeType===1&&/^(ul|ol)$/.test(c.tagName.toLowerCase()))nested.push(c);
        else if(c.nodeType===3)direct+=c.nodeValue;else direct+=inl(c);
      });
      lines.push(marker.repeat(depth)+' '+direct.trim());
      nested.forEach(nl=>walkList(nl,depth+1));
    });
  }
  [...root.childNodes].forEach(node=>{
    if(node.nodeType===3){if(node.nodeValue.trim())lines.push(node.nodeValue.trim());return;}
    if(node.nodeType!==1)return;
    const t=node.tagName.toLowerCase();
    if(/^(ul|ol)$/.test(t))walkList(node,1);
    else if(/^h[1-6]$/.test(t))lines.push('h'+t[1]+'. '+inl(node).trim());
    else if(t==='pre'){lines.push('{code}');lines.push(node.textContent.replace(/\n$/,''));lines.push('{code}');}
    else if(t==='div'||t==='p')lines.push(inl(node).replace(/\n+$/,''));
    else if(t==='br')lines.push('');
    else lines.push(inl(node));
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
  // Upload any pasted/dropped attachments to the existing ticket first, so the !filename! markers resolve.
  const fi=_dg('desc-file'),files=fi?[...fi.files]:[];let afail=0;
  if(files.length){save.textContent='Uploading…';
    for(const f of files){try{const ar=await fetch('/api/attach?key='+encodeURIComponent(key),{method:'POST',headers:{'X-Filename':encodeURIComponent(f.name)},body:f});const ad=await ar.json();if(!ad.ok)afail++;}catch(e){afail++;}}
    save.textContent='Save';
  }
  try{
    // Summary (only if changed) → also updates the row's summary cell.
    let sumMsg='';
    if(newSum!==_descCur.summary){
      const sr=await fetch('/api/summary',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,summary:newSum,old:_descCur.summary})});
      const sd=await sr.json();
      if(sd.ok){_descCur.summary=sd.now;if(_descCur.sumTd){_descCur.sumTd.classList.remove('editing');_descCur.sumTd.textContent=sd.now;addSummaryButtons();}sumMsg=' · summary';}
      else{toast(key+' summary failed: '+(sd.error||sd.status),false);save.disabled=false;return;}
    }
    const r=await fetch('/api/description',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,description:val})});
    const d=await r.json();
    if(d.ok){_descCur.text=val;if(_descCur.td){_descCur.td._desc.text=val;renderDescCell(_descCur.td);}descViewMode();if(files.length)loadIssueDetail(key);if(window.lucide)lucide.createIcons();toast(key+' updated ('+('description'+sumMsg)+')'+(files.length?'  ·  '+(files.length-afail)+'/'+files.length+' file(s)':'')+(afail?' ('+afail+' failed)':'')+'  ✓',afail===0);}
    else{toast(key+' description failed: '+(d.error||d.status),false);save.disabled=false;}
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
  ['#nt-type','#nt-fix','#nt-comp','#nt-asg'].forEach(s=>{const el=document.querySelector(s);if(el)inst[s]=new TomSelect(el,{allowEmptyOption:true,maxOptions:null,dropdownParent:'body'});});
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
function openNew(){document.getElementById('newModal').classList.add('on');initModalTS();setupDropzone();const nf=document.getElementById('nt-file');if(nf)nf.value='';const nl=document.getElementById('nt-filelist');if(nl)nl.innerHTML='';setTimeout(()=>{const s=document.getElementById('nt-sum');if(s)s.focus();},60);}
function closeNew(){document.getElementById('newModal').classList.remove('on');}
function openSummaryLookup(){
  const m=document.getElementById('summaryLookupModal');if(!m)return;
  m.classList.add('on');
  const ta=document.getElementById('sl-input');if(ta&&!ta.value)ta.focus();
  if(window.lucide)lucide.createIcons();
}
function closeSummaryLookup(){const m=document.getElementById('summaryLookupModal');if(m)m.classList.remove('on');}
function clearSummaryLookup(){
  const ta=document.getElementById('sl-input');if(ta)ta.value='';
  const sum=document.getElementById('sl-summary');if(sum)sum.textContent='Paste one summary per line, then click Lookup.';
  const box=document.getElementById('sl-results');
  if(box)box.innerHTML='<div class="lookup-empty">Results will appear here after lookup.</div>';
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
  let html='<div class="lookup-table-wrap"><table class="lookup-table"><thead><tr>'+
    '<th>#</th><th>Input</th><th>Match</th><th>Key</th><th>Summary</th><th>Status</th><th>Fix Version</th><th>Assignee</th><th>Note</th>'+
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
    html+='<tr><td class="lookup-line">'+(r.lineNo||'')+'</td><td class="lookup-input">'+_lookupEsc(r.input||r.query||'')+'</td><td><span class="lookup-match '+badgeClass+'">'+_lookupEsc(_lookupMatchLabel(r))+'</span></td><td>'+key+'</td><td>'+summary+'</td><td>'+status+'</td><td>'+fixv+'</td><td>'+assignee+'</td><td><div class="lookup-note">'+note+'</div></td></tr>';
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
document.addEventListener('keydown',e=>{if(e.key!=='Escape')return;if(document.getElementById('confirmModal').classList.contains('on'))confirmResolve(false);else if(document.getElementById('summaryLookupModal').classList.contains('on'))closeSummaryLookup();else if(document.getElementById('descModal').classList.contains('on')){if(!_descEditing())closeDesc();}else if(document.getElementById('createdModal').classList.contains('on'))closeCreated();else if(document.getElementById('versionsModal').classList.contains('on'))closeVersions();else if(document.getElementById('newModal').classList.contains('on'))closeNew();});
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
    showCreated(key,amsg,sum);
  }catch(e){toast('Create error: '+e,false);btn.disabled=false;btn.innerHTML=orig;}
}
let _crKey='',_crSummary='';
function showCreated(key,msg,summary){
  _crKey=key;_crSummary=summary||'';
  document.getElementById('cr-key').textContent=key;
  document.getElementById('cr-msg').textContent=msg||'Created successfully in Jira.';
  document.getElementById('cr-open').href=JIRA_BASE+'/browse/'+key;
  const cc=document.getElementById('cr-copy');if(cc)cc.innerHTML='<i data-lucide="copy"></i> Copy link';
  document.getElementById('createdModal').classList.add('on');
  if(window.lucide)lucide.createIcons();
}
function closeCreated(){document.getElementById('createdModal').classList.remove('on');}
// Jump straight from the "Ticket created" modal into editing the new ticket's details.
function editCreated(){const key=_crKey,summary=_crSummary;if(!key)return;closeCreated();openDetailsForKey(key,summary,true);}
// Open the details (summary + description + comments) editor for a key that isn't in the loaded table.
function openDetailsForKey(key,summary,startEditing){
  _descCur={key:key,text:'',td:null,sumTd:null,att:{},comments:null,summary:summary||''};
  _dg('desc-title').textContent=key+' — Details';
  _dg('desc-comments').innerHTML='<div class="cmt-loading">Loading comments…</div>';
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
applyColOrder();loadViews();filt();updSel();addSummaryButtons();addKeyCopyButtons();addDescViewers();addStatusEditors();addAssigneeEditors();addTypeEditors();setupColDrag();
try{if(window.lucide)lucide.createIcons();}catch(e){}
function mkTS(el,opts){if(!window.TomSelect||el.tomselect)return null;const ph=(el.options[0]&&el.options[0].value==='')?el.options[0].text:'';return new TomSelect(el,Object.assign({allowEmptyOption:true,maxOptions:null,placeholder:ph},opts||{}));}
function showLoading(){const o=document.getElementById('loadingOverlay');if(o)o.classList.add('on');}
// ── optional auto-refresh (off by default; skips while a dialog is open or editing) ──
let _autoTimer=null;
function setAutoRefresh(sec){
  sec=parseInt(sec||'0',10)||0;
  try{localStorage.setItem('jiraAutoRefresh',String(sec));}catch(_){}
  if(_autoTimer){clearInterval(_autoTimer);_autoTimer=null;}
  if(sec>0)_autoTimer=setInterval(()=>{
    if(document.querySelector('.modal-bg.on'))return;                 // a dialog is open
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
    const ok=await confirmDialog({title:'Change status of '+key+'?',html:'<b>'+cur+'</b> &rarr; <b style="color:#cd6c98">'+to+'</b><div style="color:#93818c;margin-top:8px;font-size:13px">Only works if a direct workflow transition to this status exists.</div>',confirm:'Change'});
    if(!ok){restore();return;}
    try{
      const r=await fetch('/api/transition',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:key,status:to})});
      const d=await r.json();tr._stEditing=false;if(ts)ts.destroy();
      if(d.ok){tr.dataset.status=d.now;const b=document.createElement('span');b.className='badge';b.style.background=cols[d.now]||'#42526e';b.textContent=d.now;td.innerHTML='';td.appendChild(b);addStatusEditors();toast(key+'  →  '+d.now+'  ✓',true);filt();}
      else{td.innerHTML=orig;addStatusEditors();toast(key+' status failed: '+(d.error||d.status),false);}
    }catch(e){tr._stEditing=false;if(ts)ts.destroy();td.innerHTML=orig;addStatusEditors();toast(key+' error: '+e,false);}
  };
  ts=mkTS(sel,{dropdownParent:'body'});
  if(ts){ts.wrapper.classList.add('fixsel-ts');ts.on('change',v=>commit(v));ts.on('blur',()=>setTimeout(revert,150));ts.focus();ts.open();}
  else{sel.addEventListener('change',()=>commit(sel.value));sel.addEventListener('blur',()=>setTimeout(revert,150));sel.addEventListener('keydown',e=>{if(e.key==='Escape')revert();});sel.focus();}
}
// ── inline assignee edit: click the assignee cell → pick a user (Tom Select) → write ──
// ── inline issue-type edit: click the type cell → pick a type (Tom Select) → write ──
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
  if(ts){ts.wrapper.classList.add('fixsel-ts');ts.on('change',v=>commit(v));ts.on('blur',()=>setTimeout(revert,150));ts.focus();ts.open();}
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
  if(ts){ts.wrapper.classList.add('fixsel-ts','asg-ts');ts.on('change',v=>commit(v));ts.on('blur',()=>setTimeout(revert,150));ts.focus();ts.open();}
  else{sel.addEventListener('change',()=>commit(sel.value));sel.addEventListener('blur',()=>setTimeout(revert,150));sel.focus();}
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
  if(term||_idKey){
    const inc=document.getElementById('gsdesc').checked,parts=[];
    if(_idKey)parts.push('key = "'+_idKey+'"');                    // exact ticket-id match (verified to exist)
    if(term){parts.push('summary ~ "'+term+'"');if(inc)parts.push('description ~ "'+term+'"');}
    clauses.push(parts.length>1?'('+parts.join(' OR ')+')':parts[0]);
  }
  showLoading();
  location.href='/?jql='+encodeURIComponent(clauses.join(' AND ')+' ORDER BY updated DESC')+'&max='+APP.maxr+'';
}
// Search also matches a Jira ticket id: "2983" or "yobo-2983" → include YOBO-2983 (if it exists) in the results.
async function globalSearch(){
  _idKey='';
  const raw=(document.getElementById('gsearch').value||'').trim();
  const m=raw.match(/^(?:yobo-)?(\d+)$/i);
  if(m){
    const key='YOBO-'+m[1];
    try{const r=await fetch('/api/issue-exists/'+key);const d=await r.json();if(d&&d.exists)_idKey=key;}catch(e){}
  }
  applyFilters();
}
try{
  document.querySelectorAll('#bulkver,#bulkstatus,select[name="max"]').forEach(el=>mkTS(el));
  // Single-select filters (fix version, assignee) get a clear "×" so a chosen value can be unselected.
  // The × only shows when a real (non-empty) value is picked — toggled via the ts-has-val flag.
  document.querySelectorAll('.favsel').forEach(el=>{
    const ts=mkTS(el,{plugins:['clear_button']});
    if(ts){const upd=()=>ts.wrapper.classList.toggle('ts-has-val',!!ts.getValue());upd();ts.on('change',upd);}
  });
  // Status filter is a multi-select (client-side): show rows matching ANY chosen status.
  const st=document.getElementById('statusFilter');
  if(st&&window.TomSelect&&!st.tomselect){const sts=new TomSelect(st,{plugins:['remove_button'],maxOptions:null,hideSelected:true,placeholder:'All statuses'});sts.on('change',filt);}
  // AI Status filter is a multi-select (client-side, exact match on the free-text AI Status value).
  const aif=document.getElementById('aifilter');
  if(aif&&window.TomSelect&&!aif.tomselect){const ai=new TomSelect(aif,{plugins:['remove_button'],maxOptions:null,hideSelected:true,placeholder:'AI Status…'});ai.on('change',filt);}
  // Multi-select server filters (component, type) auto-apply when the dropdown closes or a chip is removed.
  initMultiFilter('compfilter','Component…');
  initMultiFilter('typefilter','Type…');
  // Per-row "change…" pickers → Tom Select too. Capped so a huge result set still loads fast (native fallback above the cap).
  const fs=document.querySelectorAll('.fixsel');
  if(fs.length<=300)fs.forEach(el=>{const ts=mkTS(el,{dropdownParent:'body'});if(ts)ts.wrapper.classList.add('fixsel-ts');});
}catch(e){}
initAutoRefresh();   // called last: reads `_autoTimer` which is `let`-declared above, so must run after its TDZ
initTheme();
if(new URLSearchParams(location.search).get('new'))openNew();
