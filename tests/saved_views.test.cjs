const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const source=fs.readFileSync(require('node:path').join(__dirname,'../static/js/app.js'),'utf8');
function section(start,end){const from=source.indexOf(start),to=source.indexOf(end,from+start.length);assert.ok(from>=0&&to>from,'Missing source section: '+start);return source.slice(from,to);}
function element(){return {children:[],attributes:{},classList:{values:new Set(),add(v){this.values.add(v);}},appendChild(v){this.children.push(v);},setAttribute(k,v){this.attributes[k]=v;},getAttribute(k){return k==='href'?this.href:this.attributes[k];},innerHTML:'',textContent:''};}
function harness(options={}){
  const store=new Map(Object.entries(options.storage||{})),notices=[],dialog=[],box=element();
  const nodes={q:{value:options.within||''},gsearch:{value:''},gsdesc:{checked:false},fixfilter:{value:''},asgfilter:{value:'__UNASSIGNED__'},typefilter:{selectedOptions:[]},compfilter:{selectedOptions:[]}};
  const ctx={URLSearchParams,APP:{jql:options.jql||'project = YOBO AND assignee is EMPTY ORDER BY updated DESC',maxr:options.max||200,statusColors:{New:'#42526e','Ready for Dev':'#a05a00','Prod Testing':'#087e9b','Prod Tested':'#007f73',Done:'#006644',Cancelled:'#97a0af'}},_initialViewStatuses:options.initial||[],_openOnly:!!options.openOnly,_idKey:'',q:nodes.q,
    statusVals:()=>options.statuses||[],window:{Swal:true},location:{search:options.query===undefined?'?jql=explicit':options.query},
    document:{getElementById:id=>id==='savedviews'?box:nodes[id],querySelector:()=>({value:'UNRUN EDITOR DRAFT'}),createElement:element},
    localStorage:{getItem:k=>store.get(k)||null,setItem:(k,v)=>{if(options.writeFailure)throw Error('Storage denied');store.set(k,v);}},
    Swal:{fire:async value=>{dialog.push(value);return {value:options.name===undefined?'Ready and unassigned':options.name};}},
    notify:(...args)=>notices.push(args),toast:()=>{},confirmDialog:async()=>options.confirm!==false,showLoading:()=>{},
    searchIssueKey:()=>'',isExplicitIssueKeySearch:()=>false,searchTextTerm:()=>'',_q:s=>s.replace(/"/g,''),
  };
  vm.createContext(ctx);
  vm.runInContext(source.match(/function _esc\(s\)\{[^\n]+/)[0],ctx);
  vm.runInContext(source.match(/function jqlValue\(s\)\{[^\n]+/)[0],ctx);
  vm.runInContext(section('function jqlHasOpenOnly()','function statusTransitionHint('),ctx);
  vm.runInContext(section('function savedViews()','function initModalSelect('),ctx);
  vm.runInContext(section('function initOpenOnly()',"document.querySelectorAll('#t th')"),ctx);
  return {ctx,store,notices,dialog,box,nodes,views:()=>JSON.parse(store.get('jiraViews')||'[]')};
}

test('Save captures selected Ready for Dev on top of unassigned base query',async()=>{
  const h=harness({statuses:['Ready for Dev'],max:500});await h.ctx.saveView();
  const [v]=h.views();assert.equal(v.jql,'(project = YOBO AND assignee is EMPTY) AND status in ("Ready for Dev") ORDER BY updated DESC');assert.equal(v.max,500);
  assert.ok(h.dialog[0].html.includes('status in ("Ready for Dev")'));
});

test('Prod Testing saved view retains a quoted status and result limit',async()=>{
  const h=harness({statuses:['Prod Testing'],max:500});await h.ctx.saveView();
  const view=h.views()[0];
  assert.equal(view.jql,'(project = YOBO AND assignee is EMPTY) AND status in ("Prod Testing") ORDER BY updated DESC');
  assert.equal(new URL(h.ctx.savedViewUrl(view),'http://localhost').searchParams.get('jql'),view.jql);
  assert.equal(view.max,500);
});

test('Legacy Prod Testing filter is repaired and forward move hint matches behavior',()=>{
  const h=harness();
  assert.equal(h.ctx.repairLegacyStatusJql('project = YOBO AND status in (Prod Testing)'),
    'project = YOBO AND status in ("Prod Testing")');
  vm.runInContext(section('function statusTransitionHint(', 'function isDoneTarget('),h.ctx);
  assert.match(h.ctx.statusTransitionHint('Prod Testing'),/intermediate workflow statuses/);
  assert.match(h.ctx.statusTransitionHint('Prod Testing'),/until it reaches Prod Testing/);
});

test('Backward confirmation explains the reset and preserves assignment',()=>{
  const h=harness();
  vm.runInContext(section('function statusTransitionHint(', 'function applyRowStatus('),h.ctx);
  const body=h.ctx.statusConfirmBody('Pending Verification','In Progress');
  assert.match(body,/Blocked, then New if needed/);
  assert.match(body,/assignee is preserved/);
  assert.ok(!body.includes('temporarily assign'));
  assert.equal(h.ctx.isBackwardStatusMove('Prod Testing','Ready for Deploy'),true);
  assert.equal(h.ctx.isBackwardStatusMove('New','In Progress'),false);
  assert.equal(h.ctx.isBackwardStatusMove('Unknown','In Progress'),false);
});

test('Status UI uses the visible viewport when mobile layout is wider',()=>{
  const h=harness(),properties=new Map();
  h.ctx.window.visualViewport={width:390,height:600,offsetLeft:12,offsetTop:80};
  h.ctx.document.documentElement={style:{setProperty:(name,value)=>properties.set(name,value)}};
  vm.runInContext(section('function updateStatusViewport()', 'function statusForwardOrder()'),h.ctx);
  h.ctx.updateStatusViewport();
  assert.equal(properties.get('--status-viewport-width'),'390px');
  assert.equal(properties.get('--status-viewport-height'),'600px');
  assert.equal(properties.get('--status-viewport-left'),'12px');
  assert.equal(properties.get('--status-viewport-top'),'80px');
});

test('Bulk status UI retains each verified result after a partial failure',async()=>{
  const h=harness(),makeRow=()=>({classList:{add(){},remove(){}}}),first=makeRow(),second=makeRow();
  const checked=[{dataset:{key:'YOBO-7'},checked:true,closest:()=>first},{dataset:{key:'YOBO-8'},checked:true,closest:()=>second}];
  const nodes={bulkstatus:{value:'In Progress'},bulkstatusbtn:{disabled:false},bulkprog:{classList:{add(){},remove(){}}},progtxt:{textContent:''}};
  const calls=[],updates=[],toasts=[];
  Object.assign(h.ctx,{document:{getElementById:id=>nodes[id]},visibleCheckedRows:()=>checked,selall:{checked:true},
    applyRowStatus:(row,status)=>updates.push([row===first?'YOBO-7':'YOBO-8',status]),
    statusConfirmTitle:()=>'',statusConfirmBody:()=>'',updSel(){},filt(){},toast:(...args)=>toasts.push(args),
    fetch:async(url,options)=>{const payload=JSON.parse(options.body);calls.push(payload);return {json:async()=>payload.key==='YOBO-7'
      ?{ok:true,now:'In Progress',path:['Blocked','New','Ready for Dev','Assigned','In Progress']}
      :{ok:false,now:'Blocked',path:['Blocked'],error:'Next transition unavailable'}};}});
  vm.runInContext(section('async function bulkStatus()', 'async function bulkType()'),h.ctx);
  await h.ctx.bulkStatus();
  assert.deepEqual(calls,[{key:'YOBO-7',status:'In Progress'},{key:'YOBO-8',status:'In Progress'}]);
  assert.deepEqual(updates,[['YOBO-7','In Progress'],['YOBO-8','Blocked']]);
  assert.equal(checked[0].checked,false);assert.equal(checked[1].checked,true);
  assert.equal(nodes.bulkstatusbtn.disabled,false);
  assert.ok(toasts.some(([message])=>message.includes('1 moved, 1 failed')));
});
test('Save keeps executed history/date query rather than unrun editor draft',async()=>{
  const jql='project = YOBO AND status CHANGED TO "Prod Tested" AFTER "2026/10/13 00:00" ORDER BY updated DESC';
  const h=harness({jql});await h.ctx.saveView();assert.equal(h.views()[0].jql,jql);
});
test('Reload does not add remembered open-only filter or rebuild history query',()=>{
  const h=harness({jql:'project = YOBO AND status CHANGED TO "Prod Tested" AFTER "2026/10/13"',storage:{jiraOpenOnly:'1'}});
  let rebuilt=0,filtered=0;h.ctx.setOpenOnly=on=>{h.ctx._openOnly=on;};h.ctx.applyFilters=()=>rebuilt++;h.ctx.filt=()=>filtered++;h.ctx.initOpenOnly();assert.equal(rebuilt,0);assert.equal(filtered,1);assert.equal(h.ctx._openOnly,false);
});
test('Legacy saved queries are not narrowed by remembered open-only setting',()=>{
  const h=harness({storage:{jiraOpenOnly:'1'}});h.ctx.setOpenOnly=on=>{h.ctx._openOnly=on;};h.ctx.filt=()=>{};h.ctx.initOpenOnly();assert.equal(h.ctx._openOnly,false);
});
test('Unfiltered landing page can remember open-only without query navigation',()=>{
  const h=harness({jql:'project = YOBO',query:'',storage:{jiraOpenOnly:'1'}});h.ctx.setOpenOnly=on=>{h.ctx._openOnly=on;};h.ctx.filt=()=>{};h.ctx.initOpenOnly();assert.equal(h.ctx._openOnly,true);
});
test('Existing explicit status is not repeatedly appended on re-save',async()=>{
  const jql='project = YOBO AND status in ("Ready for Dev") ORDER BY updated DESC';
  const h=harness({jql,statuses:['Ready for Dev'],initial:['Ready for Dev']});await h.ctx.saveView();assert.equal(h.views()[0].jql,jql);
});
test('Local text, limit and original search restore in saved URL',async()=>{
  const h=harness({within:'order & outlet',max:500,query:'?jql=explicit&search=1234'});await h.ctx.saveView();const url=new URL(h.ctx.savedViewUrl(h.views()[0]),'http://localhost');assert.equal(url.searchParams.get('within'),'order & outlet');assert.equal(url.searchParams.get('max'),'500');assert.equal(url.searchParams.get('search'),'1234');
});
test('Legacy saved object without max remains readable',()=>{
  const h=harness({max:100});const params=new URL(h.ctx.savedViewUrl({name:'Old view',jql:'project = YOBO'}),'http://localhost').searchParams;assert.equal(params.get('max'),'100');
});
test('Same-name save updates existing view with confirmation',async()=>{
  const original=[{name:'Ready and unassigned',jql:'project = YOBO'},{name:'Other',jql:'project = YOBO AND status = Done'}];
  const h=harness({storage:{jiraViews:JSON.stringify(original)},statuses:['Ready for Dev']});await h.ctx.saveView();assert.equal(h.views().length,2);assert.match(h.views()[0].jql,/status in \("Ready for Dev"\)/);assert.deepEqual(h.views()[1],original[1]);
});
test('Cancelling update keeps original saved data',async()=>{
  const stored=JSON.stringify([{name:'Ready and unassigned',jql:'project = YOBO'}]);const h=harness({storage:{jiraViews:stored},confirm:false});await h.ctx.saveView();assert.equal(h.store.get('jiraViews'),stored);
});
test('Invalid saved JSON does not crash loading or overwrite original data',async()=>{
  const h=harness({storage:{jiraViews:'{broken'}});h.ctx.loadViews();assert.equal(h.box.textContent,'Saved views unavailable');await h.ctx.saveView();assert.equal(h.store.get('jiraViews'),'{broken');assert.equal(h.notices.length,1);
});
test('Storage write failure is reported without discarding saved views',async()=>{
  const h=harness({writeFailure:true});await h.ctx.saveView();assert.equal(h.notices.length,1);assert.equal(h.views().length,0);
});
test('Ordering inside quoted text is not mistaken for sort clause',()=>{
  const h=harness({jql:'project = YOBO OR summary ~ "order by something" ORDER BY key ASC',statuses:['Ready for Dev']});assert.equal(h.ctx.currentSavedView().jql,'(project = YOBO OR summary ~ "order by something") AND status in ("Ready for Dev") ORDER BY key ASC');
});
test('Special characters in status values are quoted safely',()=>{
  const status='Review "A" \\ ready';const h=harness({statuses:[status]});assert.ok(h.ctx.currentSavedView().jql.includes('status in ('+JSON.stringify(status)+')'));
});
test('Saved-view preview escapes JQL and local search HTML',async()=>{
  const h=harness({jql:'summary ~ "<img src=x>"',within:'<script>bad</script>'});await h.ctx.saveView();assert.ok(!h.dialog[0].html.includes('<img'));assert.ok(!h.dialog[0].html.includes('<script>'));
});
test('Filter button quotes multiword statuses, types and components',()=>{
  const h=harness({statuses:['Ready for Dev']});h.nodes.typefilter.selectedOptions=[{value:'New Feature'}];h.nodes.compfilter.selectedOptions=[{value:'Merchant Portal'}];
  vm.runInContext(section('function applyFilters()','function searchIssueKey('),h.ctx);h.ctx.applyFilters();const jql=new URL(h.ctx.location.href,'http://localhost').searchParams.get('jql');assert.ok(jql.includes('status in ("Ready for Dev")'));assert.ok(jql.includes('issuetype in ("New Feature")'));assert.ok(jql.includes('component in ("Merchant Portal")'));
});
test('Legacy saved links with bare multiword status lists are repaired',()=>{
  const h=harness(),jql='project = YOBO AND assignee is EMPTY AND status in (Ready for Dev, New) ORDER BY updated DESC';
  const url=new URL(h.ctx.savedViewUrl({jql,name:'Existing view'}),'http://localhost');
  assert.equal(url.searchParams.get('jql'),'project = YOBO AND assignee is EMPTY AND status in ("Ready for Dev", "New") ORDER BY updated DESC');
});
test('Malformed current URL is repaired while other URL parameters are preserved',()=>{
  const jql='project = YOBO AND assignee is EMPTY AND status in (Ready for Dev) ORDER BY updated DESC';
  const h=harness({jql,query:'?jql='+encodeURIComponent(jql)+'&max=500&within=outlet'});let redirected='';
  Object.assign(h.ctx.location,{pathname:'/',hash:'#tickets',replace:value=>{redirected=value;}});h.ctx.repairLegacyCurrentView();
  const url=new URL(redirected,'http://localhost');assert.equal(url.searchParams.get('jql'),jql.replace('(Ready for Dev)','("Ready for Dev")'));assert.equal(url.searchParams.get('max'),'500');assert.equal(url.searchParams.get('within'),'outlet');assert.equal(url.hash,'#tickets');
});
test('Quoted status syntax is unchanged and never causes redirect loops',()=>{
  const jql='project = YOBO AND status in ("Ready for Dev")',h=harness({jql});
  assert.equal(h.ctx.repairLegacyStatusJql(jql),jql);h.ctx.location.replace=()=>assert.fail('Unexpected redirect');h.ctx.repairLegacyCurrentView();
});
test('Repair ignores status-like text inside quoted search values',()=>{
  const h=harness(),jql='summary ~ "status in (Ready for Dev)" AND status in (Ready for Dev)';
  assert.equal(h.ctx.repairLegacyStatusJql(jql),'summary ~ "status in (Ready for Dev)" AND status in ("Ready for Dev")');
});
test('Unknown, mixed quoted and incomplete status lists remain untouched',()=>{
  const h=harness();for(const jql of ['status in (Unknown Status)','status in (Ready for Dev, Unknown)','status in ("New", Ready for Dev)','status in ()','customstatus in (Ready for Dev)'])assert.equal(h.ctx.repairLegacyStatusJql(jql),jql);
});
test('Re-saving a legacy query repairs its existing status clause',async()=>{
  const h=harness({jql:'project = YOBO AND status in (Ready for Dev)',statuses:['Ready for Dev'],initial:['Ready for Dev']});
  await h.ctx.saveView();assert.equal(h.views()[0].jql,'project = YOBO AND status in ("Ready for Dev")');
});
