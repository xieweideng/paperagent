const $=s=>document.querySelector(s), $$=s=>Array.from(document.querySelectorAll(s))
const app=$('#app'), dialog=$('#dialog')
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]))
const icon=(name,size=18)=>`<svg width="${size}" height="${size}" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.8" fill="none" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[name]||''}</svg>`
const btn=(action,text,ico='',cls='',attrs='')=>`<button class="${cls}" data-act="${action}" ${attrs}>${ico?icon(ico):''}${text}</button>`
const api=async(path,body)=>{
 const timeout=path==='jobs'?90000:path==='catalog'||path.startsWith('jobs/')?15000:0
 const options=body?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)}:{}
 if(timeout&&AbortSignal.timeout)options.signal=AbortSignal.timeout(timeout)
 let res
 try{res=await fetch('/api/'+path,options)}
 catch(e){throw Error(e.name==='TimeoutError'?'等待服务响应超时':'无法连接本机服务，请检查 Paper Agent 是否正在运行')}
 const obj=await res.json()
 if(!res.ok)throw Error(obj.error||'请求失败')
 return obj
}
let db,r,tab='review',files=[],chosen=new Set(),timer,token=0
const historyRows=()=>db.runs.filter(x=>x.source!=='示例').sort((a,b)=>b.created.localeCompare(a.created))
const model=()=>Boolean(db.model&&localStorage.paperModel==='on')
function notice(message){
 $('#notice').textContent=message
 $('#notice').classList.add('active')
 clearTimeout(timer);timer=setTimeout(()=>$('#notice').classList.remove('active'),3200)
}
function modal(title,html){
 dialog.innerHTML=`<div class="row"><h2>${esc(title)}</h2><div class="spacer"></div>${btn('close','','X','icon','aria-label="关闭"')}</div>${html}`
 dialog.showModal()
}
function select(id,ic,values){
 return `<label class="select">${icon(ic,16)}<span>${values[0][1]}</span>${icon('ChevronDown',14)}<select aria-label="${id==='source'?'检索来源':id==='year'?'出版时间':'研读篇数'}" id="${id}">${values.map(([v,t])=>`<option value="${v}">${t}</option>`).join('')}</select></label>`
}
function home(search=false){
 files=[]
 const y=new Date().getFullYear()
 const rows=historyRows().slice(0,4)
 const hasExamples=db.examples.some(x=>db.runs.some(a=>a.id===x.id))
 app.innerHTML=`${deskHeader(search)}
 <section class="composer">
 <div class="query">${icon('Search',23)}<textarea id="topic" maxlength="400" rows="2" aria-label="研究主题" placeholder="输入研究主题、论文标题或关键词…"></textarea></div>
 <div id="attachments"></div><div id="importStatus" role="status" aria-live="polite"></div>
 <div class="tools"><div class="toolsleft">
 ${select('source','Database',[['综合检索','综合检索'],['arXiv','arXiv · 预印本库'],['OpenAlex','OpenAlex · 开放学术索引'],['Semantic Scholar','Semantic Scholar · 语义学术搜索'],['Crossref','Crossref · 文献元数据'],['本地文献','本地文献']])}
 ${select('n','Layers', [5,1,3,8,10].map(x=>[x,x+' 篇']))}
 ${select('year','CalendarDays',[[0,'不限年份'],[y,'今年'],[y-2,'近三年'],[y-4,'近五年'],[y-9,'近十年']])}
 </div><label class="deep" title="Agent 自主检索、评估相关性，选文后逐项核查证据"><input type="checkbox" id="deep" checked>深度研读</label><div class="spacer"></div>
 ${btn('upload','上传 PDF','Paperclip','upload')}
 ${btn('start','开始研读 '+icon('ArrowRight',18),'','primary start')}
 </div></section>
 <div class="suggest"><span>试试这些</span>${['Agentic RAG','多模态大模型','图神经网络','扩散模型'].map(t=>btn('suggest',t)).join('')}</div>
 ${search?scholarPanel():deskLinks()}
 <div class="sectionhead" ${hasExamples?'':'hidden'}><h2>${icon('BookOpen',21)}研读示例</h2><span>点击查看完整报告</span></div>
 <section class="examples">${db.examples.map((x,i)=>{
 let info=db.runs.find(a=>a.id===x.id)
 if(!info)return ''
 return `<a class="card" href="#run/${x.id}"><div class="cover"><img src="/${x.id}.svg" alt=""><span class="chip">${['RAG','Transformer','AI Agent'][i]}</span></div>
 <div class="body"><h3>${esc(x.title)}${icon('ArrowUpRight',18)}</h3>
 <div class="meta">${icon('Files',15)} ${info.count} 篇论文 <em></em> ${icon('Quote',15)} ${info.evidence} 条证据</div></div></a>`
 }).join('')}</section>
 <div class="sectionhead"><h2>${icon('History',21)}最近研读</h2><a href="#history">全部记录 ${icon('ChevronRight',16)}</a></div>
 <section class="list">${rows.map(historyRow).join('')||empty('暂无研读记录，从上方输入研究主题开始')}</section>`
 $('#topic').value=topicDraft
 if(search&&location.hash==='#search/upload'){
  $('#topic').placeholder='给这次研读命名，再点击下方「上传 PDF」'
  $('[data-act=upload]').focus()
 }
 $('#topic').onkeydown=e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.isComposing){e.preventDefault();start()}}
 $$('select').forEach(s=>s.onchange=()=>s.parentNode.querySelector('span').textContent=s.selectedOptions[0].text)
 const box=$('.composer')
 box.ondragover=e=>{e.preventDefault();box.classList.add('over')}
 box.ondragleave=()=>box.classList.remove('over')
 box.ondrop=e=>{e.preventDefault();box.classList.remove('over');attach(e.dataTransfer.files)}
}
const empty=t=>`<div class="empty">${icon('BookOpen',24)}${esc(t)}</div>`
function historyRow(x,canDelete=false){
 const content=`<span class="fileicon">${icon('FileText',19)}</span><div class="flex"><strong>${esc(x.query)}</strong><small>${esc(x.source)} · ${x.count} 篇论文 · ${x.evidence} 条证据</small></div><time>${esc(x.created.replace('T',' ').slice(0,16))}</time>${icon('ChevronRight',18)}`
 const link=`href="#run/${esc(x.id)}"`
 if(!canDelete)return `<a class="item" ${link}>${content}</a>`
 return `<div class="item history-row"><a class="row flex" ${link}>${content}</a>
 ${btn('history-purge','彻底删除','Trash2','secondary library-destructive',`data-id="${esc(x.id)}" aria-label="彻底删除 ${esc(x.query)}"`)}
 </div>`
}
function collection(lib,initialSearch="",comparing=false){
 chosen.clear()
 const items=lib?db.papers:historyRows()
 app.innerHTML=`<section class="pagehead row"><h1>${comparing?'多论文对比':lib?'文献库':'研读历史'}</h1><div class="spacer"></div>${lib?btn('zotero','导入 Zotero','BookMarked','secondary')+btn('ask-selected','提问','MessagesSquare','secondary','disabled')+(db.insights?btn('gap-selected','研究空白','FlaskConical','secondary','disabled'):'')+btn('compare','对比研读','GitCompareArrows','primary','id="compare" disabled'):'<a class="primary" href="#home">新建研读</a>'}</section>
 ${lib?'<div class="bilingualHint">英文标题自动配简中机译 · 在本机处理，保留原文</div>':''}
 ${comparing?'<div class="compareGuide"><b>选择 2–10 篇有全文或摘要的文献</b><p>勾选后点击「对比研读」查看方法、结果与出处。要核对可比条件或保留多个版本，请使用研究项目。</p><a class="textLink" href="#projects">项目证据对照 →</a> · <a class="textLink" href="#chat">两篇结构化条件核对 →</a></div>':''}
 ${lib&&!db.insights&&location.port==='8767'?'<div class="upgrade"><a class="textLink" href="http://127.0.0.1:8768/#library" target="_blank" rel="noopener">打开新版文献库，使用一键精读、对比和研究空白分析 ↗</a></div>':''}
 <div class="filters row ${lib?'library-filters':''}">${icon('Search')}<input aria-label="筛选" placeholder="${lib?'搜索中英文标题或作者':'搜索研读记录'}"><small>共 ${items.length} ${lib?'篇':'条'}</small>
 ${lib&&db.libraryTrash?`<div class="library-actions">
 ${btn('library-remove','删除所选','Trash2','secondary','disabled')}
 ${btn('library-trash',db.libraryTrash.length?'回收站（'+db.libraryTrash.length+'）':'回收站','','secondary')}
 </div>`:''}</div>
 ${lib?'':tasks()}<section class="list" id="collection"></section>`
 const render=()=>{
 const filter=$('.filters input').value.trim().toLowerCase()
 $('#collection').innerHTML=items.filter(p=>[p.title,p.query,p.authors,p.year,p.source,paperChinese(p.title||p.query)].join(' ').toLowerCase().includes(filter)).map(p=>lib?`<div class="item"><input type="checkbox" aria-label="选择 ${esc(p.title)}" data-key="${p.key}" ${chosen.has(p.key)?'checked':''}><a class="flex" href="#run/${p.run}/paper/${p.index}"><strong>${esc(p.title)}</strong><small>${esc([p.year,p.source,...p.authors].filter(Boolean).join(' · '))}</small></a>${db.insights&&p.level!=='题录'?`<a class="readLink" href="#run/${p.run}/paper/${p.index}">一键精读</a>`:''}<span class="badge">${p.level}</span>${p.local?`<a href="/pdf/${p.run}/${p.index}" target="_blank">PDF ${icon('ArrowUpRight',15)}</a>`:''}</div>`:historyRow(p,db.historyDeletion)).join('')||(filter?empty('没有匹配的记录')+btn('clear-filter','清空筛选','','secondary'):
  empty(lib?'文献库还是空的，导入 PDF 后即可精读和提问。':'完成研读后，报告会保存在这里。')+'<a href="#home" class="secondary">前往工作台</a>')
 }
 $('.filters input').value=initialSearch
 $('.filters input').oninput=render;render()
 $('#collection').onchange=e=>{
  const el=e.target
  if(el.checked)chosen.add(el.dataset.key);else chosen.delete(el.dataset.key)
  const readable=items.filter(p=>chosen.has(p.key)&&p.level!=='题录').length
  const enough=readable>=Math.min(2,chosen.size)
  $('[data-act=ask-selected]').disabled=!readable
  $('#compare').disabled=!chosen.size||!enough||chosen.size>10||(comparing&&readable<2)
  if(db.insights)$('[data-act=gap-selected]').disabled=readable<2||chosen.size>10
  $('.filters small').textContent='共 '+items.length+' 篇 · 已选 '+chosen.size+(chosen.size>10?'（对比上限 10 篇）':readable<chosen.size?'（仅全文和摘要可研读）':'')
  const remove=$('[data-act=library-remove]')
  if(remove)remove.disabled=!chosen.size
  $('#compare').innerHTML=icon('GitCompareArrows')+(chosen.size===1&&!comparing?'单篇精读':'对比研读')+(chosen.size?' ('+chosen.size+')':'')
 }
}
async function historyAction(act,b){
 const id=b.dataset.id
 if(act==='history-purge'){
  const report=historyRows().find(x=>x.id===id)
  if(!report)return
  modal('彻底删除研读记录',`<strong>${esc(report.query)}</strong>
  <p>研读报告、笔记和执行记录将永久删除，无法恢复。文献库里的论文、PDF、单篇精读和已下载到本机的文件将保留。</p>
  <p data-history-error role="alert" hidden></p>
  <div class="row wraprow">${btn('close','取消','','secondary')}
  ${btn('history-purge-confirm','确认彻底删除','Trash2','secondary library-destructive',`data-id="${esc(id)}"`)}</div>`)
  dialog.querySelector('.wraprow [data-act=close]').focus()
  return
 }
 const serial=token
 const filter=$('.filters input').value
 const error=dialog.querySelector('[data-history-error]')
 b.disabled=true
 error.hidden=true
 let result
 try{result=await api('history',{action:'purge',id})}
 catch(err){error.textContent=err.message;error.hidden=false;return}
 matrixSelections.delete(id)
 if(serial!==token)return
 db.runs=db.runs.filter(x=>x.id!==id)
 if(r?.id===id)r=null
 dialog.close()
 collection(false,filter)
 $('.filters input').focus()
 notice(result.cleanupPending?'记录已移除，重新打开应用时会重试清理报告文件':'已彻底删除研读记录')
}
function libraryTrash(){
 const papers=db.libraryTrash
 const items=papers.map(p=>`<div class="item"><div class="flex">
 <strong>${esc(p.title)}</strong><small>${esc([p.year,p.source].filter(Boolean).join(' · '))}</small></div>
 <div class="trash-buttons">
 ${btn('library-restore','恢复','','secondary',`data-key="${esc(p.key)}" aria-label="恢复 ${esc(p.title)}"`)}
 ${btn('library-purge','彻底删除','','secondary library-destructive',`data-key="${esc(p.key)}" aria-label="彻底删除 ${esc(p.title)}"`)}
 </div></div>`).join('')
 modal('回收站',items||empty('回收站为空'))
}
async function libraryAction(act,b){
 if(act==='library-trash'){libraryTrash();return}
 if(act==='library-purge'){
  const paper=db.libraryTrash.find(p=>p.key===b.dataset.key)
  if(!paper)return
  modal('彻底删除文献',`<strong>${esc(paper.title)}</strong>
  <p>将永久移除这篇文献、问答索引及其Paper Agent 中专用的 PDF 副本和精读缓存，无法从回收站恢复。其他文献共用的文件、已有研读报告和已导出的文件将保留。</p>
  <div class="row wraprow">
  ${btn('library-trash','返回回收站','','secondary')}
  ${btn('library-purge-confirm','确认彻底删除','Trash2','secondary library-destructive',`data-key="${esc(paper.key)}"`)}
  </div>`)
  dialog.querySelector('.row.wraprow [data-act=library-trash]').focus()
  return
 }
 if(act==='library-remove'){
  const selected=db.papers.filter(p=>chosen.has(p.key))
  if(!selected.length)return
  const titles=selected.map(p=>'<li>'+esc(p.title)+'</li>').join('')
  modal('删除 '+selected.length+' 篇文献',`<p>所选文献将移入回收站，并从文献库和论文问答中移除。原 PDF 和已有研读报告仍可打开。</p>
  <ul class="library-remove-list">${titles}</ul><div class="row wraprow">
  ${btn('close','取消','','secondary')}
  ${btn('library-confirm','移入回收站','Trash2','secondary library-destructive',`data-keys="${esc(selected.map(p=>p.key).join(','))}"`)}
  </div>`)
  dialog.querySelector('.row.wraprow [data-act=close]').focus()
  return
 }
 const action=act==='library-confirm'?'remove':act==='library-purge-confirm'?'purge':'restore'
 const keys=action==='remove'?b.dataset.keys.split(','):[b.dataset.key]
 const serial=token
 const filter=$('.filters input').value
 b.disabled=true
 const state=await api('library',{action,keys})
 if(serial!==token)return
 db=state
 dialog.close()
 collection(true,filter,location.hash==='#compare')
 if(action!=='remove')libraryTrash()
 if(state.cleanupPending)notice('文献已移除，部分缓存文件仍待清理')
 else notice({remove:'已移入回收站',restore:'已恢复文献',purge:'已彻底删除'}[action])
}
function attach(list){
 if(!$('.composer')||$('.composer').ariaBusy==='true')return
 const status=$('#importStatus')
 let next=[...files,...list]
 if(next.length>10||next.some(f=>f.size>32*1024*1024||!f.name.toLowerCase().endsWith('.pdf'))||next.reduce((s,f)=>s+f.size,0)>64*1024*1024){
  status.textContent='本次选择未添加。请选 PDF 文件，最多 10 份，单份 ≤32 MB，合计 ≤64 MB。'
  return
 }
 status.textContent=next.length?'已选 '+next.length+' 份 PDF · '+(next.reduce((s,f)=>s+f.size,0)/1048576).toFixed(2)+' MB · 点击文件名可移除':''
 files=next
 $('#attachments').innerHTML=files.map((f,i)=>btn('remove',esc(f.name)+icon('X',14),'FileText','tag',`data-i="${i}"`)).join('')
 $('.toolsleft').hidden=files.length>0
 $('#topic').placeholder=files.length?'为这次研读命名（可选）':'输入研究主题、论文标题或关键词…'
}
$('#upload').onchange=e=>{attach(e.target.files);e.target.value=''}
function toBase64(f){
 return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve({name:f.name,data:reader.result.split(',')[1]});reader.onerror=reject;reader.readAsDataURL(f)})
}
let importDraft
async function start(){
 const box=$('.composer'),status=$('#importStatus')
 if(!box||box.ariaBusy==='true')return
 const topic=$('#topic').value.trim()
 if(!topic&&!files.length){$('#topic').focus();status.textContent='请输入研究主题，或选择 PDF 文件。';return}
 const serial=token,selected=[...files],deep=$('#deep').checked
 const body={topic,deep,source:$('#source').value,n:$('#n').value,year:$('#year').value,files:[]}
 const controls=[...box.querySelectorAll('button,textarea,input,select')]
 box.ariaBusy='true'
 controls.forEach(el=>el.disabled=true)
 try{
  for(const [i,file] of selected.entries()){
   status.textContent='正在读取 '+(i+1)+' / '+selected.length+' · '+file.name
   if(await file.slice(0,5).text()!=='%PDF-')throw Error(file.name+' 缺少 PDF 文件头，请移除后重新选择。')
   body.files.push(await toBase64(file))
   if(serial!==token)return
  }
  status.textContent=selected.length?'正在将 '+selected.length+' 份 PDF 提交到本机…':'正在创建研读任务…'
  const id=await submit(body,serial)
  if(serial===token&&selected.length)importDraft={id,topic,deep,files:selected}
 }catch(e){
  status.textContent=(e.message||'文件读取失败，请重新选择。')+' '
  if(body.files.length===selected.length)status.append('请先查看研读历史，确认任务未创建后再重试。')
  status.insertAdjacentHTML('beforeend',btn('start','重新尝试','','secondary'))
 }finally{
  controls.forEach(el=>el.disabled=false)
  box.ariaBusy='false'
 }
}
async function submit(body,serial=token){
 const res=await api('jobs',{...body,model:model(),confirm:Boolean(db.researchFlow&&body.deep&&!body.files?.length&&!body.zotero&&!body.select&&!body.direction)})
 if(serial===token)location.hash='job/'+res.id
 return res.id
}
const traceHTML=trace=>trace.map(t=>`<div class="step ${t.warning?'warn':''}">${icon(t.warning?'CircleAlert':'CircleCheck',17)}<b>${esc(t.step)}</b><span>${esc(t.detail)}</span><small>${t.seconds}s</small></div>`).join('')
const claims=()=>r.papers.flatMap(p=>p.claims)
const reportEvidence=()=>[...claims(),...(r.paragraphs||[])]
const ref=c=>btn('evidence',`P${c.paper} · ${c.page?'第 '+c.page+' 页':'摘要'}`,'','ref',`data-id="${c.id}"`)
const pdfLink=(p,i,page=1)=>p.local?`<a class="secondary" target="_blank" href="/pdf/${r.id}/${i}#page=${page}">${icon('FileText',16)} PDF${page>1?' · 第 '+page+' 页':''}${icon('ArrowUpRight',14)}</a>`:''
const original=p=>/^https?:\/\//.test(p.url||'')?`<a class="secondary" target="_blank" rel="noreferrer" href="${esc(p.url)}">论文来源 ${icon('ExternalLink',14)}</a>`:''
function evidence(id){
 const c=[...reportEvidence(),...(r.analysis?.profiles||[]).flatMap(x=>Object.values(x)),
          ...(r.modelGaps?.evidence||[]),...(r.customMatrix?.cells||[]).flat().filter(Boolean)].find(a=>a.id===id)
 const p=r.papers[c.paper-1]
 modal('原文证据 · '+c.id,`<h3>${esc(p.title)}</h3><p>${esc(c.kind)} · ${esc(c.section)} ${c.page?' · 第 '+c.page+' 页':''}</p><blockquote>${esc(c.quote)}</blockquote><div class="row">${pdfLink(p,c.paper-1,c.page)}${original(p)}</div>`)
}
function review(){
 const byId=Object.fromEntries(reportEvidence().map(x=>[x.id,x]))
 return `<div class="panel"><h2>核心发现</h2><p class="hint">${r.mode==='模型综述'?'模型生成的结论需结合引文核实。':'点击页码或摘要标签核对原文。示例论文附中文方法解读。'}</p>
 ${r.review.map(x=>`<div class="finding"><span>${esc(x.text)}</span> ${x.refs.map(id=>ref(byId[id])).join(' ')}</div>`).join('')||empty('没有提取到充分证据，请查阅原文。')}</div>
 <div class="sectionhead"><h2>入选论文</h2></div><div class="list">${r.papers.map((p,i)=>`<a class="item" href="#run/${r.id}/paper/${i}"><span class="fileicon">P${i+1}</span><div class="flex"><strong>${esc(p.title)}</strong><small>${esc([p.year,...p.authors.slice(0,3),p.source].filter(Boolean).join(' · '))}</small></div><span class="badge">${p.level}</span>${icon('ChevronRight')}</a>`).join('')}</div>`
}
function paper(i){
 const p=r.papers[i]
 const expand=!p.purged&&(p.oa||p.arxiv||p.doi)
 return `${r.libraryOnly?'':`<div class="paperNav">${r.papers.map((a,k)=>`<a class="${i===k?'active':''}" title="${esc(a.title)}" href="#run/${r.id}/paper/${k}">P${k+1}</a>`).join('')}</div>`}
 <div class="panel"><h2>${esc(p.title)}</h2><p>${esc([p.year,p.source,p.level,p.pages?p.pages+' 页':'',...p.authors].filter(Boolean).join(' · '))}</p><div class="row wraprow">${!p.purged&&p.level!=='题录'?`<a class="secondary" href="#chat/${p.key}">${icon('MessagesSquare',16)} 向本文提问</a>`:''}${pdfLink(p,i)}${original(p)}${expand?btn('citations','引用该文','Network','secondary',`data-i="${i}"`)+btn('references','参考文献','BookOpen','secondary',`data-i="${i}"`):''}</div>
 ${p.purged?'<p class="hint">该文献已从文献库彻底删除，以下内容来自历史报告。</p>':''}
 ${p.abstract?`<details><summary>${p.source==='本地 PDF'?'原文预览':'论文摘要'}</summary><p>${esc(p.abstract)}</p></details>`:''}
 ${!p.purged&&(p.local||p.abstract)?translationPanel(i,p):''}
 ${db.visualEvidence&&p.local&&!p.purged?visualPanel(i):''}
 ${r.analysis?reading(i):['贡献','方法','实验','局限'].map(k=>{let c=p.claims.find(x=>x.kind===k);return `<div class="finding"><b>${k} ${c?ref(c):''}</b><div>${c?esc(c.quote):'未提取到相关证据'}</div></div>`}).join('')}</div>`
}
function matrix(){
 return `<div class="panel"><h2>方法与实验对比</h2><p>原文可能涉及其他研究，请结合上下文核实。不同任务与指标不可直接排名。</p><div class="tablewrap"><table><thead><tr><th>论文</th>${['贡献','方法','实验','局限'].map(t=>'<th>'+t+'</th>').join('')}</tr></thead><tbody>
 ${r.papers.map((p,i)=>`<tr><th><a href="#run/${r.id}/paper/${i}">P${i+1} · ${esc(p.title)}</a></th>${['贡献','方法','实验','局限'].map(k=>{let c=p.claims.find(x=>x.kind===k);return `<td>${c?esc(c.gloss||c.quote)+' '+ref(c):'未提取'}</td>`}).join('')}</tr>`).join('')}</tbody></table></div></div>`
}
function renderRun(part='review',i=0){
 if(r.libraryOnly){
  app.innerHTML=`<a class="back" href="#library">${icon('ArrowLeft',16)} 返回文献库</a>${paper(0)}`
  return
 }
 tab=part||'review'
 let warnings=r.trace.filter(t=>t.warning).length
 let info=r.papers.map(p=>p.level)
 let body=tab==='review'?review():tab==='paper'?paper(i):tab==='matrix'?(r.analysis?insightMatrix(i):matrix()):tab==='gaps'&&r.analysis?gapAnalysis():tab==='notes'?`<div class="panel"><h2>研读笔记</h2><textarea id="notes" maxlength="30000" placeholder="记录你的想法、待验证的结论或后续问题…">${esc(r.notes)}</textarea>${btn('save-notes','保存笔记','Check','primary')}</div>`:`<div class="panel"><h2>执行记录</h2><p>共 ${r.elapsed} 秒 · ${info.filter(x=>x==='全文').length} 篇全文 · ${info.filter(x=>x==='摘要').length} 篇摘要 · ${info.filter(x=>x==='题录').length} 篇题录 · 四类证据覆盖率 ${Math.round(claims().length/(4*info.length)*100)}%</p>${metrics(r)}${traceHTML(r.trace)}</div>`
 app.innerHTML=`<a class="back" href="#home">${icon('ArrowLeft',16)} 返回工作台</a><div class="row reporthead"><div class="flex"><h1>${esc(r.query)}</h1><p>${r.agentGraph?'Agent 工作流 · ':r.deep?'深度研读 · ':''}${esc(r.mode)} · ${info.length} 篇论文 · ${claims().length} 条证据 ${warnings?`· <a href="#run/${r.id}/trace">${warnings} 条提示</a>`:''}</p></div>${r.papers.some(p=>!p.purged&&p.level!=='题录')?`<a class="secondary" href="${qaLink(r.papers.filter(p=>!p.purged&&p.level!=='题录').map(p=>p.key))}">${icon('MessagesSquare',16)} 论文问答</a>`:''}${btn('export','导出报告','Download','primary')}</div>
 <div class="tabs">${[['review','研读综述'],['paper','单篇精读'],['matrix','论文对比'],...(db.insights&&r.papers.length>1?[['gaps','研究空白']]:[]),['notes','我的笔记'],['trace','执行记录']].map(([k,t])=>`<a href="#run/${r.id}/${k}" class="${tab===k?'active':''}">${t}</a>`).join('')}</div>${body}`
}
function exportsDialog(){
 modal('导出报告','<p class="hint">报告不含临时译文。双语 PDF 请在单篇精读的简中翻译区单独下载。</p>'+Object.entries({'report.zip':'基础数据包（6 项）','office.zip':'办公文件包（4 项）','review.docx':'Word 研读报告','comparison.xlsx':'Excel 对比与证据','briefing.pptx':'PowerPoint 组会汇报','review.pdf':'PDF 研读报告','review.md':'文献综述','papers.bib':'BibTeX 引用','comparison.csv':'论文对比','evidence.jsonl':'原文证据','trace.jsonl':'执行记录','eval_summary.md':'评测摘要'}).filter(([f])=>db.tasks||!['office.zip','review.docx','comparison.xlsx','briefing.pptx','review.pdf'].includes(f)).map(([f,t])=>`<a class="item" href="/download/${r.id}/${f}" download>${icon('Download',16)}${t}<div class="spacer"></div><small>${f}</small></a>`).join(''))
}
let topicDraft=''
async function route(){
 if($('#topic')&&!location.hash.startsWith('#job/'))topicDraft=$('#topic').value
 if(location.hash.startsWith('#job/'))topicDraft=''
 const serial=++token
 dialog.close()
 const [screen,id,part,num,focus]=location.hash.slice(1).split('/')
 markWorkspace(screen,part)
 window.scrollTo(0,0)
 try{
 const nextCatalog=await api('catalog')
 if(serial!==token)return
 db=nextCatalog
 $('#mode').textContent=model()?'模型模式':'本地模式'
 document.body.classList.toggle('legacy',!db.tasks)
 if(screen==='projects'){
  if(!db.projects)throw Error('当前后端未加载研究项目，请在任务完成后重启服务。')
  await projectPage(id,serial)
  if(serial===token&&!id&&topicDraft)$('#projectQuestion').value=topicDraft
  if(serial===token&&part==='idea')$('#projectIdea')?.focus()
  return
 }
 if(screen==='activity')return await activityPage(id,serial)
 if(screen==='discover')return await discoveryPage(serial)
 if(screen==='read')return readingShelf()
 if(screen==='search')return home(true)
 if(screen==='compare')return collection(true,'',true)
 if(screen==='job')return await working(id,serial)
 if(screen==='home'&&id==='restore'&&importDraft){
  history.replaceState(null,'','#home')
  home()
  $('#topic').value=importDraft.topic
  $('#deep').checked=importDraft.deep
  attach(importDraft.files)
  importDraft=null
  return
 }
 importDraft=null
 if(screen==='chat'){await chatPage(id,serial);window.scrollTo(0,0);return}
 if(screen==='run'){
  const analyze=db.insights&&['paper','matrix','gaps'].includes(part)
  if(analyze&&db.visualEvidence)app.innerHTML='<div class="panel" aria-busy="true"><h2>正在解析论文证据…</h2><p>长文档和表格首次分析需要一些时间。</p></div>'
  const params=analyze?'?analysis=1'+(part==='paper'&&db.visualEvidence?'&paper='+Number(num||0):''):''
  const report=await api('runs/'+id+params)
  if(serial!==token)return
  r=report
  if(part==='matrix')Object.assign(r,matrixSelections.get(r.id))
  renderRun(part,Number(num||0))
  if(focus==='translate'&&$('.translation')){
   $('.translation').open=true
   $('.translation').scrollIntoView({block:'start'})
   return
  }
 }else if(['library','history','chat'].includes(screen))collection(screen==='library')
 else home()
 window.scrollTo(0,0)
 }catch(e){
  if(serial!==token)return
  app.innerHTML='<section class="panel" role="alert"><h2>页面加载失败</h2><p>'+esc(e.message)+'</p><div class="row">'+btn('retry-route','重新加载','','primary')+'<a href="#home">返回工作台</a></div></section>'
 }
}
document.addEventListener('click',async e=>{
 let b=e.target.closest('[data-act]')
 if(!b)return
 const act=b.dataset.act
 try{
 if(act==='retry-route')return await route()
 if(act==='clear-filter'){$('.filters input').value='';$('.filters input').oninput();return}
 if(act.startsWith('library-'))return await libraryAction(act,b)
 if(act.startsWith('history-'))return await historyAction(act,b)
 if(act.startsWith('visual-'))return await visualAction(act,b)
 if(act==='scholar')return scholarDialog()
 if(act==='settings'){toggleMenu(false);settings();return}
 await workflowAction(act,b)
 await qaAction(act,b)
 if(act==='close')dialog.close()
 if(act==='upload')$('#upload').click()
 if(act==='remove'){files.splice(+b.dataset.i,1);attach([])}
 if(act==='suggest'){$('#topic').value=b.dataset.original||b.textContent;$('#topic').focus()}
 if(act==='start')return await start()
 if(act==='evidence')evidence(b.dataset.id)
 if(act.startsWith('detail-')||['model-gaps','matrix-columns','matrix-apply','matrix-csv'].includes(act))await readingAction(act,b)
 if(act==='export')exportsDialog()
 if(act==='save-notes'){await api('notes',{id:r.id,notes:$('#notes').value});notice('笔记已保存到本机')}
 if(act==='compare'||act==='gap-selected'){
 if(!chosen.size)return notice('请先勾选文献')
 if(chosen.size>10)return notice('对比研读或研究空白分析最多选择 10 篇')
 const selected=db.papers.filter(x=>chosen.has(x.key))
 if(db.insights&&selected.length===1){
  const p=selected[0]
  if(p.level==='题录')return notice('该文献缺少全文或摘要')
  location.hash='run/'+p.run+'/paper/'+p.index;return
 }
 if(db.insights&&selected.filter(p=>p.level!=='题录').length<2)return notice('请至少选择两篇有全文或摘要的论文')
 b.disabled=true
 const view=act==='gap-selected'?'gaps':'matrix'
 await submit({select:selected.map(x=>({run:x.run,index:x.index})),...(db.insights?{view,topic:view==='gaps'?'多篇文献研究空白分析':'多篇文献对比'}:{})})
 }
 if(['citations','references'].includes(act)){
 b.disabled=true;await submit({run:r.id,index:b.dataset.i,direction:act})
 }
 }catch(err){notice(err.message)}finally{if(act!=='library-remove')b.disabled=false}
})
dialog.addEventListener('click',e=>{
 const rect=dialog.getBoundingClientRect()
 if(e.target===dialog&&(e.clientX<rect.left||e.clientX>rect.right||e.clientY<rect.top||e.clientY>rect.bottom))dialog.close()
})
dialog.addEventListener('close',()=>{if(!dialog.open)dialog.replaceChildren()})
setupWorkspace()
$('#settings').innerHTML=icon('Settings',19)+' 模型与系统设置'
window.addEventListener('hashchange',route)
route()

function translationPanel(i,p){
 return `<details class="translation" data-index="${i}" data-run="${esc(r.id)}">
 <summary>简中翻译 · 要点与双语 PDF</summary>
 <p>英文 → 简体中文。要点翻译会把摘要、提取原句和匹配段落发送给本机 Ollama（127.0.0.1:11434）。双语 PDF 会将整份副本交给本机 BabelDOC，向同一模型发送全文片段，可能联网下载字体和模型资源。请确认服务不会转发内容。</p>
 <p><label>本机模型 <input type="text" placeholder="ollama list 中的完整名称" maxlength="100"></label></p>
 <p><label><input type="checkbox"> 我确认使用本机离线模型处理所选内容</label></p>
 <div class="row wraprow"><button class="secondary" data-translate="text">翻译要点与关键段落</button>
 ${p.local?'<button class="secondary" data-translate="pdf">生成双语 PDF</button>':'<small>没有本地 PDF，仅可翻译摘要及其要点</small>'}</div>
 <p role="status"></p><div class="dual"></div><div class="bilingual"></div></details>`
}

app.addEventListener('click',async event=>{
 const button=event.target.closest('[data-translate]')
 if(!button)return
 const panel=button.closest('.translation'), status=panel.querySelector('[role=status]')
 const body={id:panel.dataset.run,paper:Number(panel.dataset.index),mode:button.dataset.translate,
   model:panel.querySelector('[type=text]').value.trim(),consent:panel.querySelector('[type=checkbox]').checked}
 if(!body.model||!body.consent){status.textContent='请填写模型名并勾选确认。';return}
 const pdf=body.mode==='pdf'
 const busy=value=>panel.querySelectorAll('button').forEach(b=>b.disabled=value)
 busy(true)
 status.textContent=pdf?'正在生成双语 PDF，最长等待 20 分钟。请保持页面打开。':'正在翻译，请保持页面打开。'
 try{
  const response=await fetch('/api/translate',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
  if(!response.ok)throw Error((await response.json()).error||'翻译失败')
  if(pdf){
   const blob=await response.blob(), link=document.createElement('a')
   link.textContent='下载双语 PDF'
   link.download='paper-'+(body.paper+1)+'-dual.pdf'
   link.href=URL.createObjectURL(blob)
   const target=panel.querySelector('.dual')
   if(target.firstChild)URL.revokeObjectURL(target.firstChild.href)
   target.replaceChildren(link)
   const observer=new MutationObserver(()=>{
    if(!panel.isConnected){URL.revokeObjectURL(link.href);observer.disconnect()}
   })
   observer.observe(app,{childList:true,subtree:true})
  }else{
   const {rows}=await response.json()
   panel.querySelector('.bilingual').innerHTML=rows.map(row=>
    `<section class="finding"><b>${esc(row.label)} · ${row.page?`<a target="_blank" href="/pdf/${esc(body.id)}/${body.paper}#page=${Number(row.page)}">第 ${Number(row.page)} 页</a>`:'未定位'}</b>
    <div><p>${esc(row.original)}</p><p lang="zh-CN">${esc(row.zh)}</p></div></section>`).join('')
  }
  status.textContent='已生成，请对照原文核实。离开本页前请保存结果。'
 }catch(error){status.textContent=error.message}
 finally{busy(false)}
})
