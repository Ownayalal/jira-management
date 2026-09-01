const TE=window.TICKET_EDIT||{};
const TE_KEY=String(TE.key||'').trim().toUpperCase();
const TE_JIRA=String(TE.jiraBase||'').replace(/\/$/,'');
let _teOrigSummary='';
let _teOrigDesc='';
let _teLoaded=false;
let _teCached=null;

function te(id){return document.getElementById(id);}
function teEsc(s){return String(s==null?'':s).replace(/[&<>"']/g,m=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[m]));}
function teToastHost(){let h=te('toast');if(!h){h=document.createElement('div');h.id='toast';}if(h.parentNode!==document.body)document.body.appendChild(h);return h;}
function teToast(msg,ok){const d=document.createElement('div');d.className='t '+(ok?'ok':'err');d.textContent=msg;teToastHost().appendChild(d);setTimeout(()=>d.remove(),4000);}
function teSetStatus(msg,ok){const el=te('te-status-msg');if(!el)return;el.textContent=msg||'';el.classList.toggle('ok',ok===true);el.classList.toggle('err',ok===false);}
function teText(v){return (v&&String(v).trim())?String(v):'—';}
function teShortMsg(s,max){s=String(s||'').replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();max=max||180;return s.length>max?s.slice(0,max-1)+'…':s;}
function teFileSizeLabel(bytes){
  bytes=Number(bytes)||0;if(!bytes)return '';
  if(bytes>=1024*1024)return (bytes/1024/1024).toFixed(bytes>=100*1024*1024?0:1)+' MB';
  if(bytes>=1024)return (bytes/1024).toFixed(1)+' KB';
  return bytes+' B';
}
function teUploadFailureMsg(file,data){
  const size=teFileSizeLabel(file&&file.size);
  const msg=(data&&(data.error||data.warning))||'Upload failed before Jira returned details.';
  const status=data&&data.status&&String(msg).indexOf('Jira returned')!==0?('Jira HTTP '+data.status+': '):'';
  return (file&&file.name?file.name:'file')+(size?' ('+size+')':'')+': '+status+teShortMsg(msg,700);
}
async function teUploadFiles(key,files,onProgress){
  files=[...(files||[])];let ok=0,fail=0,idx=0,done=0,warnings=[],errors=[];
  const serial=files.some(f=>(f.type||'').indexOf('video/')===0||f.size>25*1024*1024);
  const C=serial?Math.min(1,files.length||0):Math.min(3,files.length||0);
  async function worker(){
    while(idx<files.length){
      const f=files[idx++];if(onProgress)onProgress(done+1,files.length,f);
      try{
        const headers={'X-Filename':encodeURIComponent(f.name),'X-File-Size':String(f.size||0)};
        if(f.type)headers['X-File-Type']=f.type;
        const ar=await fetch('/api/attach?key='+encodeURIComponent(key),{method:'POST',headers:headers,body:f});
        const ad=await ar.json();if(ad.ok){ok++;if(ad.warning)warnings.push(teUploadFailureMsg(f,ad));}else{fail++;errors.push(teUploadFailureMsg(f,ad));}
      }catch(e){fail++;errors.push((f&&f.name?f.name:'file')+': Browser upload failed before Jira responded: '+teShortMsg(e,500));}
      done++;if(onProgress)onProgress(done,files.length,f);
    }
  }
  await Promise.all(Array.from({length:C},worker));
  return {ok,fail,total:files.length,warnings,errors};
}
function teFields(f){
  f=f||{};
  te('te-status').textContent=teText(f.status);
  te('te-fix').textContent=teText(f.fixVersion);
  te('te-type').textContent=teText(f.type);
  te('te-priority').textContent=teText(f.priority);
  te('te-assignee').textContent=teText((f.assignee&&f.assignee.display)||'');
  te('te-components').textContent=teText((f.components||[]).join(', '));
}
function teDirty(){
  if(!_teLoaded)return false;
  return te('te-summary').value.trim()!==_teOrigSummary||te('te-desc').value!==_teOrigDesc||[...te('te-file').files].length>0;
}
function teFmtWrap(pre,post){const ta=te('te-desc'),s=ta.selectionStart,e=ta.selectionEnd,sel=ta.value.slice(s,e)||'text';ta.value=ta.value.slice(0,s)+pre+sel+post+ta.value.slice(e);ta.focus();ta.selectionStart=s+pre.length;ta.selectionEnd=s+pre.length+sel.length;}
function teFmtLine(prefix){const ta=te('te-desc'),v=ta.value,s=ta.selectionStart,e=ta.selectionEnd,ls=v.lastIndexOf('\n',s-1)+1,le=v.indexOf('\n',e),end=le<0?v.length:le,out=v.slice(ls,end).split('\n').map(l=>prefix+l).join('\n');ta.value=v.slice(0,ls)+out+v.slice(end);ta.focus();ta.selectionStart=ls;ta.selectionEnd=ls+out.length;}
function teFmtBlock(pre,post){const ta=te('te-desc'),s=ta.selectionStart,e=ta.selectionEnd,sel=ta.value.slice(s,e)||'code',ins=pre+'\n'+sel+'\n'+post;ta.value=ta.value.slice(0,s)+ins+ta.value.slice(e);ta.focus();ta.selectionStart=s+pre.length+1;ta.selectionEnd=s+pre.length+1+sel.length;}
function teFmtLink(){const url=prompt('Link URL:','https://');if(!url)return;const ta=te('te-desc'),s=ta.selectionStart,e=ta.selectionEnd,sel=ta.value.slice(s,e),ins='['+(sel||url)+'|'+url+']';ta.value=ta.value.slice(0,s)+ins+ta.value.slice(e);ta.focus();ta.selectionStart=ta.selectionEnd=s+ins.length;}
function teRenderFiles(inp,list){
  if(!inp||!list)return;
  list.innerHTML='';
  [...inp.files].forEach((f,i)=>{
    const chip=document.createElement('span');chip.className='dz-file';
    if(f.type&&f.type.indexOf('image')===0){const img=document.createElement('img');img.className='dz-thumb';const u=URL.createObjectURL(f);img.src=u;img.onload=()=>URL.revokeObjectURL(u);chip.appendChild(img);}
    chip.appendChild(document.createTextNode(f.name));
    const x=document.createElement('b');x.textContent='x';x.title='remove';x.onclick=e=>{e.stopPropagation();teRemoveFileAt(inp,list,i);};
    chip.appendChild(x);list.appendChild(chip);
  });
}
function teRemoveFileAt(inp,list,i){const dt=new DataTransfer();[...inp.files].forEach((f,j)=>{if(j!==i)dt.items.add(f);});inp.files=dt.files;teRenderFiles(inp,list);}
function teAddFiles(inp,list,files){const dt=new DataTransfer();[...inp.files].forEach(f=>dt.items.add(f));[...files].forEach(f=>dt.items.add(f));inp.files=dt.files;teRenderFiles(inp,list);}
function teInsertAtCursor(ta,text){const s=ta.selectionStart||0,en=ta.selectionEnd||0;ta.value=ta.value.slice(0,s)+text+ta.value.slice(en);ta.selectionStart=ta.selectionEnd=s+text.length;ta.focus();}
function tePasteImages(e,inp,list){
  const items=(e.clipboardData&&e.clipboardData.items)||[],added=[];let n=0;
  for(const it of items){if(it.kind==='file'&&it.type.indexOf('image')===0){const f=it.getAsFile();if(!f)continue;const ext=((f.type.split('/')[1]||'png').split('+')[0]).replace(/[^a-z0-9]/gi,'')||'png';added.push(new File([f],'pasted-'+Date.now()+(n?('-'+n):'')+'.'+ext,{type:f.type}));n++;}}
  if(!added.length)return;
  e.preventDefault();teAddFiles(inp,list,added);
  const ta=e.target,marker=added.map(f=>'!'+f.name+'!').join('\n');
  teInsertAtCursor(ta,(ta.value&&!ta.value.endsWith('\n')?'\n':'')+marker+'\n');
}
function teWireAttach(){
  const dz=te('te-drop'),inp=te('te-file'),list=te('te-filelist'),ta=te('te-desc');
  if(!dz||!inp||dz._wired)return;dz._wired=true;
  inp.addEventListener('change',()=>teRenderFiles(inp,list));
  ['dragenter','dragover'].forEach(ev=>dz.addEventListener(ev,e=>{e.preventDefault();e.stopPropagation();dz.classList.add('drag');}));
  dz.addEventListener('dragleave',e=>{e.preventDefault();e.stopPropagation();if(!dz.contains(e.relatedTarget))dz.classList.remove('drag');});
  dz.addEventListener('drop',e=>{e.preventDefault();e.stopPropagation();dz.classList.remove('drag');if(e.dataTransfer&&e.dataTransfer.files)teAddFiles(inp,list,e.dataTransfer.files);});
  ta.addEventListener('paste',e=>tePasteImages(e,inp,list));
}
function teLoadCached(){
  if(_teCached!==null)return _teCached;
  _teCached=false;
  try{
    const raw=sessionStorage.getItem('ticketEdit:'+TE_KEY);
    if(!raw)return false;
    const cached=JSON.parse(raw);
    if(!cached||cached.key!==TE_KEY)return false;
    if(Date.now()-(cached.ts||0)>10*60*1000)return false;
    _teCached=cached;
  }catch(_){_teCached=false;}
  return _teCached;
}
async function loadTicketEdit(){
  if(!TE_KEY){teSetStatus('Missing ticket key.',false);te('te-save').disabled=true;return;}
  const url=TE_JIRA+'/browse/'+encodeURIComponent(TE_KEY);
  te('te-jira').href=url;te('te-jira-meta').href=url;te('te-jira-meta').textContent=url;
  teWireAttach();
  const cached=teLoadCached();
  if(cached&&cached.description){
    te('te-desc').value=cached.description;
    teSetStatus('Loading latest Jira fields…',true);
  }
  try{
    const r=await fetch('/api/issue/'+encodeURIComponent(TE_KEY)),d=await r.json();
    if(!d.ok)throw new Error(d.error||d.status||'failed to load ticket');
    const apiDesc=typeof d.description==='string'?d.description:(d.text||'');
    const fallbackDesc=(!apiDesc&&cached&&cached.description)?cached.description:'';
    _teOrigSummary=d.summary||((cached&&cached.summary)||'');
    _teOrigDesc=apiDesc||'';
    _teLoaded=true;
    te('te-summary').value=_teOrigSummary;
    te('te-desc').value=apiDesc||fallbackDesc;
    teFields(d.fields||{});
    if(!apiDesc&&fallbackDesc)teSetStatus('Jira returned an empty description, so this tab is showing the text from the popup. Press Save to write it back to Jira.',false);
    else if(!apiDesc)teSetStatus('Loaded, but Jira returned an empty description for this ticket.',false);
    else teSetStatus('Loaded. You can keep this tab open while using the main list.',true);
  }catch(e){teSetStatus('Load failed: '+e.message,false);teToast('Load failed: '+e.message,false);te('te-save').disabled=true;}
  if(window.lucide)lucide.createIcons();
}
async function saveTicketEdit(){
  if(!TE_KEY)return;
  const btn=te('te-save'),orig=btn.innerHTML,summary=te('te-summary').value.trim(),desc=te('te-desc').value;
  if(!summary){teToast('Summary cannot be empty.',false);te('te-summary').focus();return;}
  btn.disabled=true;btn.innerHTML='<i data-lucide="loader-2"></i>Saving';if(window.lucide)lucide.createIcons();
  try{
    let parts=[];
    if(summary!==_teOrigSummary){
      const sr=await fetch('/api/summary',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:TE_KEY,summary:summary,old:_teOrigSummary})});
      const sd=await sr.json();if(!sd.ok)throw new Error('summary failed: '+(sd.error||sd.status));_teOrigSummary=sd.now||summary;parts.push('summary');
    }
    if(desc!==_teOrigDesc){
      const dr=await fetch('/api/description',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({key:TE_KEY,description:desc})});
      const dd=await dr.json();if(!dd.ok)throw new Error('description failed: '+(dd.error||dd.status));_teOrigDesc=desc;parts.push('description');
    }
    const inp=te('te-file'),files=[...inp.files];let afail=0,uploadNotes=[];
    if(files.length){
      const uploaded=await teUploadFiles(TE_KEY,files,(done,total)=>{
        btn.innerHTML='<i data-lucide="loader-2"></i>Uploading '+done+'/'+total;if(window.lucide)lucide.createIcons();
      });
      afail=uploaded.fail;
      uploadNotes=(uploaded.errors||[]).concat(uploaded.warnings||[]);
    }
    if(files.length){parts.push((files.length-afail)+'/'+files.length+' file(s)');inp.value='';teRenderFiles(inp,te('te-filelist'));}
    if(uploadNotes.length)parts.push(uploadNotes.join(' · '));
    const msg=parts.length?TE_KEY+' saved: '+parts.join(', '):'No changes to save.';
    teSetStatus(msg,afail===0);teToast(msg,afail===0);
  }catch(e){teSetStatus('Save failed: '+e.message,false);teToast('Save failed: '+e.message,false);}
  btn.disabled=false;btn.innerHTML=orig;if(window.lucide)lucide.createIcons();
}
function teCancel(){
  if(teDirty()&&!confirm('Discard unsaved changes?'))return;
  if(history.length>1)history.back();else location.href='/';
}
window.addEventListener('beforeunload',e=>{if(teDirty()){e.preventDefault();e.returnValue='';}});
document.addEventListener('DOMContentLoaded',loadTicketEdit);
