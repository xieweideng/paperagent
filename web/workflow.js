function tasks(){
 if(!db.tasks)return '<a class="item task" href="http://127.0.0.1:8768/" target="_blank">当前为旧版服务，打开新版 Paper Agent ↗</a>'
 return (db.tasks||[]).map(t=>`<a class="item task" href="#job/${t.id}">${icon('Clock3')}<strong class="flex">${esc(t.label)}</strong><span class="badge">${t.status==='paused'?'已暂停':t.status==='selecting'?'待选文':t.status==='error'?'待恢复':'进行中'}</span>${icon('ChevronRight')}</a>`).join('')
}
function metrics(r){
 if(!r.usage)return ''
 const u=r.usage
 const cost=u.estimate==null?'':` · 估算费用 ${u.estimate}`
 return `${r.agentGraph?`<p>LangGraph · 学科 ${esc(r.agentGraph.domainLabel||r.agentGraph.domain)} · 检索 ${r.agentGraph.searchRounds} 轮 · 工具 ${r.agentGraph.searchCalls} 次 · 反思 ${r.agentGraph.reflections} 次</p>`:''}<p>已定位 ${r.verified} 条原文 · ${r.audited?'已进行模型复核':'未进行模型语义复核'}<br>模型请求 ${u.calls} 次${u.measured?` · 返回用量 ${u.measured} 次 · 输入 ${u.input} / 输出 ${u.output} tokens`:''}${cost}</p>`
}
let zItems=[],zSelected=new Set()
async function zotero(){
 modal('从 Zotero 导入','<p>正在读取这台 Mac 上的 Zotero 文献库…</p>')
 try{
  const result=await api('zotero')
  if(!dialog.open)return
  zItems=result.items
  zSelected.clear()
  modal('从 Zotero 导入',`<p>找到 ${zItems.length} 条文献。仅读取所选记录，复制每条最近添加的本地 PDF。此次导入不调用外部模型。</p>
  <div class="filters row">${icon('Search')}<input id="zFilter" placeholder="搜索论文、作者或分类" aria-label="搜索 Zotero"></div>
  <div id="zList"></div>
  <div class="row zfooter"><small id="zCount"></small><div class="spacer"></div>${btn('importZ','导入并研读','BookOpen','primary')}</div>`)
  $('#zFilter').oninput=renderZ
  $('#zList').onchange=e=>{
   const el=e.target
   if(el.checked&&zSelected.size>=10){el.checked=false;$('#zCount').textContent='一次最多导入 10 条';return}
   if(el.checked)zSelected.add(el.value);else zSelected.delete(el.value)
   countZ()
  }
  renderZ()
 }catch(e){if(dialog.open)modal('Zotero',`<p>${esc(e.message)}</p>`)}
}
function countZ(){
 $('#zCount').textContent='已选 '+zSelected.size+' / 10'
 $('[data-act=importZ]').disabled=!zSelected.size
}
function renderZ(){
 const q=$('#zFilter').value.toLowerCase().trim()
 $('#zList').innerHTML=zItems.filter(p=>[p.title,...p.collections,...p.authors].join(' ').toLowerCase().includes(q)).map(p=>`<label class="sourceRow"><input type="checkbox" value="${p.id}" ${zSelected.has(p.id)?'checked':''}><span class="flex"><strong>${esc(p.title)}</strong><small>${esc([p.year,...p.authors,...p.collections].filter(Boolean).join(' · '))}</small></span><span class="badge">${p.attachments?'PDF':p.abstract?'摘要':'题录'}</span></label>`).join('')||empty('暂无匹配的文献')
 countZ()
}
async function workflowAction(act,b){
 if(act==='zotero')return zotero()
 if(act==='importZ'){
  b.disabled=true
  const res=await api('jobs',{zotero:[...zSelected],source:'Zotero',model:false})
  dialog.close();location.hash='job/'+res.id
 }
 if(act==='confirm-papers'){
  const selected=$$('#candidates input:checked').map(x=>Number(x.value))
  const n=Number(b.dataset.limit)
  if(!selected.length||selected.length>n)return notice('请选择 1 至 '+n+' 篇论文')
  b.disabled=true
  await api('selection',{id:b.dataset.id,selected})
 }
 if(['pause','resume','cancel'].includes(act)){
  b.disabled=true
  const state=await api('control',{id:b.dataset.id,action:act})
  if(state.status==='cancelled')notice('已取消研读')
 }
}
const selectionDrafts=new Map()
async function working(id,serial){
 while(serial===token){
  const state=await api('jobs/'+id)
  if(serial!==token)return
  if(state.status==='selecting'&&$('#candidates')?.dataset.job!==id){
   const saved=selectionDrafts.get(id)
   app.innerHTML='<section class="panel processing"><h2>确认选文</h2><p>共 '+state.candidates.length+' 篇候选，请选择 1 至 '+state.selectionLimit+' 篇。</p><div class="bilingualHint">标题优先翻译，摘要随后显示 · 简中机译仅供参考，原文保留</div>'
    +'<div id="candidates">'+state.candidates.map((p,i)=>'<label class="item candidate"><input type="checkbox" value="'+p.id+'" '+((saved?saved.has(String(p.id)):i<state.selectionLimit)?'checked':'')+'><div class="flex"><strong>'+esc(p.title)+'</strong><small>'+esc([p.year,p.discovery,p.reason].filter(Boolean).join(' · '))+'</small>'+(p.abstract?'<p>'+esc(p.abstract)+'</p>':'')+'</div></label>').join('')+'</div><div class="row wraprow">'
    +btn('confirm-papers','确认并研读','Check','primary','data-id="'+id+'" data-limit="'+state.selectionLimit+'"')+btn('cancel','取消任务','','secondary','data-id="'+id+'"')+'</div><a class="textLink" href="#activity/'+id+'">查看工具调用与执行轨迹 →</a>'+traceHTML(state.trace)+'</section>'
   const candidates=$('#candidates'),confirm=$('[data-act=confirm-papers]')
   candidates.dataset.job=id
   const sync=()=>{
    const checked=new Set($$('#candidates input:checked').map(el=>el.value))
    selectionDrafts.set(id,checked)
    confirm.disabled=!checked.size||checked.size>state.selectionLimit
    confirm.textContent='确认并研读（'+checked.size+' / '+state.selectionLimit+'）'
   }
   candidates.onchange=sync
   sync()
  }
  if(state.status==='selecting'){await new Promise(resolve=>setTimeout(resolve,650));continue}
  selectionDrafts.delete(id)
  if(state.status==='done'){location.replace('#run/'+id+(state.view?'/'+state.view:''));return}
  const failed=state.status==='error',paused=state.status==='paused',cancelled=state.status==='cancelled'
  const title=failed?'研读未完成':cancelled?'研读已取消':paused?'研读已暂停':state.status==='saving'?'正在保存报告…':'正在研读论文…'
  const hint=failed?state.error:cancelled?'不会再生成报告。已发出的网络请求可能仍在结束。':paused?(state.message||'当前操作结束后暂停。点击继续可恢复研读。'):'可暂时离开，稍后从研读历史查看进度。'
  const controls=(['working','paused'].includes(state.status)||failed&&state.agent)?btn(paused||failed?'resume':'pause',paused||failed?'继续研读':'暂停','','secondary',`data-id="${id}"`)+btn('cancel','取消任务','','secondary',`data-id="${id}"`):''
  const restore=failed&&importDraft?.id===id?'<a class="primary" href="#home/restore">检查文件并重试</a>':''
  const progress=state.importCount&&!failed&&!paused&&!cancelled?'<p role="status">本地导入 · '+Number(state.importCount)+' 份 PDF · '+(state.status==='saving'?'保存报告':'解析正文并提取证据')+'</p>':''
  const content=`<section class="panel processing"><h2>${icon(failed?'CircleAlert':paused||cancelled?'Clock3':'LoaderCircle',23)}${title}</h2>${progress}<p>${esc(hint)}</p><div class="row jobActions">${restore}${controls}<a class="secondary" href="#home">返回工作台</a></div>${traceHTML(state.trace)}</section>`
  if(app.dataset.live!==content||!$('.processing')){app.innerHTML=content;app.dataset.live=content}
  if(cancelled||failed&&!state.agent)return
  await new Promise(resolve=>setTimeout(resolve,550))
 }
}
