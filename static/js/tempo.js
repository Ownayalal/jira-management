let tempoData=null;
let tempoIssueTimer=null;
let tempoSuggestTimer=null;
let tempoIssueState={key:'',exists:null,checking:false};

function tempoEl(id){return document.getElementById(id);}
function tempoHtml(s){return String(s==null?'':s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;');}
function tempoMsg(text,kind){
  const box=tempoEl('tempo-message'); if(!box)return;
  box.textContent=text; box.className='tempo-message '+(kind||''); box.style.display='';
}
function tempoBusy(on){
  document.querySelectorAll('.tempo-controls button,#tempo-add-btn').forEach(b=>b.disabled=!!on);
}
function setTempoIssueStatus(text,kind){
  const el=tempoEl('tempo-issue-status'); if(!el)return;
  el.textContent=text; el.className=kind||'';
}
function normalizeTempoIssue(){
  const inp=tempoEl('tempo-add-issue');
  const key=(inp&&inp.value||'').trim().toUpperCase();
  if(inp&&inp.value!==key)inp.value=key;
  return key;
}
function hideTempoIssueSuggest(){
  const menu=tempoEl('tempo-issue-suggest'); if(menu)menu.style.display='none';
}
function renderTempoIssueSuggest(items){
  const menu=tempoEl('tempo-issue-suggest'); if(!menu)return;
  if(!items.length){menu.style.display='none';return;}
  menu.innerHTML=items.map(t=>{
    return '<button type="button" class="tempo-issue-option" data-key="'+tempoHtml(t.key)+'" data-summary="'+tempoHtml(t.summary||'')+'"><b>'+tempoHtml(t.key)+'</b><span>'+tempoHtml(t.summary||'')+'</span></button>';
  }).join('');
  menu.querySelectorAll('.tempo-issue-option').forEach(btn=>{
    btn.addEventListener('mousedown',e=>{e.preventDefault();selectTempoIssue(btn.dataset.key,btn.dataset.summary||'');});
  });
  menu.style.display='';
}
async function searchTempoIssue(q){
  if(!q||q.length<2){hideTempoIssueSuggest();return;}
  try{
    const res=await fetch('/api/ticket-suggest?q='+encodeURIComponent(q));
    const data=await res.json();
    renderTempoIssueSuggest((data&&data.results)||[]);
  }catch(e){
    hideTempoIssueSuggest();
  }
}
function selectTempoIssue(key,summary){
  const inp=tempoEl('tempo-add-issue');
  if(inp)inp.value=key;
  tempoIssueState={key:key,exists:true,checking:false};
  hideTempoIssueSuggest();
  setTempoIssueStatus('Issue exists'+(summary?': '+summary:'')+'.','ok');
}
function tempoIssueBlur(){
  setTimeout(()=>hideTempoIssueSuggest(),160);
  const value=(tempoEl('tempo-add-issue').value||'').trim();
  if(/^[A-Z][A-Z0-9]+-\d+$/i.test(value))validateTempoIssue();
}
function scheduleTempoIssueValidation(){
  clearTimeout(tempoIssueTimer); clearTimeout(tempoSuggestTimer);
  const inp=tempoEl('tempo-add-issue');
  const raw=(inp&&inp.value||'').trim();
  const key=raw.toUpperCase();
  if(/^[A-Z][A-Z0-9]+-\d+$/i.test(raw)&&inp&&inp.value!==key)inp.value=key;
  tempoIssueState={key:key,exists:null,checking:false};
  if(!raw){hideTempoIssueSuggest();setTempoIssueStatus('Enter a Jira key or search summary.','');return;}
  if(/^[A-Z][A-Z0-9]+-\d+$/.test(key)){
    setTempoIssueStatus('Checking issue...','');
    tempoIssueTimer=setTimeout(()=>validateTempoIssue(),450);
  }else{
    setTempoIssueStatus('Select a matching ticket.','');
  }
  tempoSuggestTimer=setTimeout(()=>searchTempoIssue(raw),250);
}
async function validateTempoIssue(){
  clearTimeout(tempoIssueTimer);
  const key=normalizeTempoIssue();
  if(!key){tempoIssueState={key:'',exists:null,checking:false};setTempoIssueStatus('Enter a Jira key or search summary.','');return false;}
  if(!/^[A-Z][A-Z0-9]+-\d+$/.test(key)){
    tempoIssueState={key:key,exists:false,checking:false};
    setTempoIssueStatus('Search by key or summary, then select a ticket.','err');
    return false;
  }
  if(tempoIssueState.key===key&&tempoIssueState.exists===true)return true;
  tempoIssueState={key:key,exists:null,checking:true};
  setTempoIssueStatus('Checking issue...','');
  try{
    const res=await fetch('/api/issue-exists/'+encodeURIComponent(key));
    const data=await res.json();
    const ok=!!(data&&data.ok&&data.exists);
    tempoIssueState={key:key,exists:ok,checking:false};
    setTempoIssueStatus(ok?'Issue exists.':'Issue key was not found.',ok?'ok':'err');
    return ok;
  }catch(e){
    tempoIssueState={key:key,exists:false,checking:false};
    setTempoIssueStatus('Could not validate issue key.','err');
    return false;
  }
}
function tempoParams(){
  return {
    from:tempoEl('tempo-from').value,
    to:tempoEl('tempo-to').value
  };
}
function tempoDateValue(day){
  const y=day.getFullYear();
  const m=String(day.getMonth()+1).padStart(2,'0');
  const d=String(day.getDate()).padStart(2,'0');
  return y+'-'+m+'-'+d;
}
function tempoCurrentWorkWeek(today){
  const day=new Date(today.getFullYear(),today.getMonth(),today.getDate());
  const weekday=day.getDay()||7;
  const monday=new Date(day);monday.setDate(day.getDate()-weekday+1);
  const friday=new Date(monday);friday.setDate(monday.getDate()+4);
  return {from:tempoDateValue(monday),to:tempoDateValue(friday),today:tempoDateValue(day)};
}
function initTempoDefaults(){
  const w=tempoCurrentWorkWeek(new Date());
  tempoEl('tempo-from').value=w.from;
  tempoEl('tempo-to').value=w.to;
  tempoEl('tempo-add-date').value=w.today;
}
function setTempoPreset(which){
  if(which==='future'){
    tempoEl('tempo-from').value='2026-08-06';
    tempoEl('tempo-to').value='2026-08-12';
  }else{
    tempoEl('tempo-from').value='2026-07-20';
    tempoEl('tempo-to').value='2026-08-05';
  }
  loadTempo();
}
async function loadTempo(){
  const p=tempoParams();
  if(!p.from||!p.to){tempoMsg('Choose both dates.','err');return;}
  tempoBusy(true); tempoMsg('Loading Tempo worklogs...','');
  try{
    const q=new URLSearchParams({from:p.from,to:p.to,offsetDays:'0'});
    const res=await fetch('/api/tempo-worklogs?'+q.toString());
    const data=await res.json();
    if(!res.ok||!data.ok)throw new Error(data.error||'Tempo load failed');
    tempoData=data; renderTempo(data);
    tempoMsg('Loaded '+data.totals.count+' worklog(s), '+data.totals.hours.toFixed(2)+'h.','ok');
  }catch(e){
    tempoMsg(e.message||String(e),'err');
  }finally{
    tempoBusy(false);
    try{if(window.lucide)lucide.createIcons();}catch(e){}
  }
}
function renderTempo(data){
  tempoEl('tempo-total-hours').textContent=data.totals.hours.toFixed(2)+'h';
  tempoEl('tempo-total-count').textContent=String(data.totals.count);
  tempoEl('tempo-user').textContent=(data.user&&data.user.displayName)||'--';
  tempoEl('tempo-issues').textContent=String(data.issuesMatched||0);
  tempoEl('tempo-range-label').textContent=tempoEl('tempo-from').value+' to '+tempoEl('tempo-to').value;
  renderTempoDaily(data.daily||[]);
  renderTempoRows(data.worklogs||[]);
}
function renderTempoDaily(days){
  const box=tempoEl('tempo-daily');
  if(!days.length){box.innerHTML='<div class="tempo-empty">No worklogs in this range.</div>';return;}
  box.innerHTML=days.map(d=>{
    return '<div class="tempo-day"><span>'+tempoHtml(d.date)+'</span><b>'+Number(d.hours).toFixed(2)+'h</b><em>'+d.count+' log'+(d.count===1?'':'s')+'</em></div>';
  }).join('');
}
function renderTempoRows(rows){
  const body=tempoEl('tempo-rows');
  tempoEl('tempo-results').textContent=rows.length?rows.length+' matching worklog(s)':'No matching worklogs';
  if(!rows.length){body.innerHTML='<tr><td colspan="5" class="tempo-empty-cell">No worklogs in this range.</td></tr>';return;}
  body.innerHTML=rows.map(r=>{
    const comment=(r.comment||'').replace(/\s+/g,' ').trim();
    const started=(r.oldStarted||'').slice(11,16);
    return '<tr>'+
      '<td>'+tempoHtml(r.date)+'</td>'+
      '<td>'+tempoHtml(started||'-')+'</td>'+
      '<td><a href="'+tempoHtml(r.issueUrl)+'" target="_blank" rel="noopener">'+tempoHtml(r.issue)+'</a><small>'+tempoHtml(r.summary)+'</small></td>'+
      '<td><b>'+Number(r.hours).toFixed(2)+'h</b></td>'+
      '<td class="tempo-comment">'+tempoHtml(comment||'-')+'</td>'+
    '</tr>';
  }).join('');
}
function tempoAddPayload(){
  return {
    issue:(tempoEl('tempo-add-issue').value||'').trim().toUpperCase(),
    date:tempoEl('tempo-add-date').value,
    time:tempoEl('tempo-add-time').value||'09:00',
    hours:parseFloat(tempoEl('tempo-add-hours').value||'0'),
    minutes:parseInt(tempoEl('tempo-add-minutes').value||'0',10),
    comment:(tempoEl('tempo-add-comment').value||'').trim()
  };
}
async function addTempo(){
  const payload=tempoAddPayload();
  if(!payload.issue){tempoMsg('Enter a Jira issue key.','err');tempoEl('tempo-add-issue').focus();return;}
  const issueOk=await validateTempoIssue();
  if(!issueOk){tempoMsg('Issue key was not found. Check the key before adding time.','err');tempoEl('tempo-add-issue').focus();return;}
  if(!payload.date){tempoMsg('Choose a worklog date.','err');tempoEl('tempo-add-date').focus();return;}
  if(!(payload.hours>0)&&!(payload.minutes>0)){tempoMsg('Enter hours or minutes greater than 0.','err');tempoEl('tempo-add-hours').focus();return;}
  if(payload.minutes<0||payload.minutes>59){tempoMsg('Minutes must be between 0 and 59.','err');tempoEl('tempo-add-minutes').focus();return;}
  tempoBusy(true); tempoMsg('Adding Tempo worklog...','');
  try{
    const res=await fetch('/api/tempo-worklog',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(payload)});
    const data=await res.json();
    if(!res.ok||!data.ok)throw new Error(data.error||'Add worklog failed');
    tempoEl('tempo-add-hours').value='';
    tempoEl('tempo-add-minutes').value='';
    tempoEl('tempo-add-comment').value='';
    tempoMsg('Added '+Number(data.hours).toFixed(2)+'h to '+data.issue+'.','ok');
    await loadTempo();
  }catch(e){
    tempoMsg(e.message||String(e),'err');
  }finally{
    tempoBusy(false);
  }
}
function initTempo(){
  initTempoDefaults();
  loadTempo();
}
try{if(window.lucide)lucide.createIcons();}catch(e){}
initTempo();
