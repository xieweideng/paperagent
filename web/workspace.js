const workspaceGroups=[
 ['工作空间',[['home','科研工作台','LayoutDashboard'],['projects','研究项目','FolderOpen'],['search','智能文献检索','Telescope'],['library','文献库','LibraryBig']]],
 ['研读与分析',[['read','精读与翻译','BookOpenText'],['compare','多论文对比','Columns3'],['discover','研究方向与创新点','Compass'],['chat','论文问答','MessagesSquare']]],
 ['记录',[['activity','智能体执行轨迹','Waypoints'],['history','研读历史','History']]]
]
function setupWorkspace(){
 const nav=$('#workspaceNav')
 nav.innerHTML=workspaceGroups.map(([title,items])=>`<section><small>${title}</small>${items.map(([key,label,symbol])=>`<a href="#${key}">${icon(symbol,19)}<span>${label}</span></a>`).join('')}</section>`).join('')
 $('#menuToggle').innerHTML=icon('Menu')
 $('#menuToggle').onclick=()=>toggleMenu(!document.body.classList.contains('drawer'))
 $('#veil').onclick=()=>toggleMenu(false)
 nav.onclick=()=>toggleMenu(false)
 document.addEventListener('keydown',e=>{if(e.key==='Escape')toggleMenu(false)})
}
function toggleMenu(open){
 document.body.classList.toggle('drawer',open)
 $('#menuToggle').setAttribute('aria-expanded',String(open))
}
function markWorkspace(screen,part){
 toggleMenu(false)
 const mode=screen==='run'?({paper:'read',trace:'activity',gaps:'discover',matrix:'compare'}[part]||'history'):screen==='job'?'activity':screen||'home'
 document.body.dataset.screen=mode
 for(const link of $$('#workspaceNav a')){
  link.classList.toggle('active',link.hash==='#'+mode)
  if(link.hash==='#'+mode)link.setAttribute('aria-current','page')
  else link.removeAttribute('aria-current')
 }
}
function deskHeader(search){
 const count=db.tasks?.length||0
 return `<div class="deskTitle"><div><div class="eyebrow">${search?'LITERATURE SEARCH':'RESEARCH DESK'}</div><h1>${search?'智能文献检索':'科研工作台'}</h1></div>
 ${search?'<a href="#library" class="secondary">打开文献库</a>':`<a class="primary" href="#projects">${icon('Plus')} 研究项目</a>`}</div>
 ${search?`<p class="deskLead">按来源和年份筛选论文。深度研读会先让你确认选文，再解析全文、核对证据。</p>`:
 `<section class="deskStats">${[['activity',count,'待处理任务','Waypoints'],['library',db.papers.length,'文献库论文','LibraryBig'],['history',historyRows().length,'研读报告','ScrollText']].map(([key,n,label,sym])=>`<a href="#${key}">${icon(sym,20)}<span>${label}</span><b>${n}</b></a>`).join('')}</section>
 ${count?`<section class="deskPending"><div class="row"><h2 class="flex">继续研读</h2><a href="#activity">查看执行轨迹 →</a></div>${tasks()}</section>`:''}`}
 <div class="deskPrompt">${icon('Search')} ${search?'检索条件':'开始一次研读'}</div>`
}
function deskLinks(){
 return `<section class="deskLinks">${[
  ['projects','研究项目','保存问题与比较版本','FolderOpen'],
  ['read','精读与翻译','查原页，生成双语 PDF','BookOpenText'],
  ['compare','多论文对比','核对方法与实验条件','Columns3'],
  ['discover','研究导航','反查已有工作与差异','Compass']
 ].map(([key,title,desc,sym])=>`<a href="#${key}" class="${key==='projects'?'projectEntry':''}">${icon(sym,22)}<b>${title}</b><small>${desc}</small></a>`).join('')}</section>`
}
function toolInfo(){
 return `<section class="panel toolInfo"><h2>智能体可以调用的工具</h2>
 ${[['search_papers','检索论文','arXiv 预印本库、OpenAlex 开放学术索引、Semantic Scholar 语义学术搜索、Crossref 元数据索引、本地文献'],['citation_papers','扩展引文','通过 OpenAlex 查参考文献与引用该文的论文'],['read_paper','解析论文','读取 PDF，提取正文、页码与证据'],['retrieve_evidence','问答检索','从所选论文的本地索引检索原文']].map(([tool,title,desc])=>`<div><strong>${title}</strong> <code>${tool}</code><p>${desc}</p></div>`).join('')}
 <p>规划、相关性评估和复核是流程步骤。只有任务记录中的操作代表实际执行。</p></section>`
}
function scholarPanel(){
 const s=db.scholar
 return `<section class="panel providerStatus"><div class="row"><h2 class="flex">Semantic Scholar · 语义学术搜索</h2>${s?btn('scholar','检索密钥','Settings','secondary'):''}</div>
 <p>${s?s.cooldown?'HTTP 429 · 正在冷却，约 '+s.cooldown+' 秒后可再试。':s.configured?'已配置检索密钥，额度仍由服务方决定。':'匿名检索共享额度，可能出现 HTTP 429。':'当前后端尚未加载新版限流处理。待研读结束后重启服务生效。'}</p>
 <small>综合检索可使用其他来源。单独指定 Semantic Scholar 时不会将查询转发给其他数据库。</small></section>`
}
function scholarDialog(){
 const state=db.scholar
 if(!state)return
 modal('Semantic Scholar 检索设置',`<div class="config"><p>${state.session?'本次运行已配置。':state.configured?'正在使用环境配置。':'当前使用匿名共享额度。'} 检索密钥与大模型密钥相互独立。</p>
 <label class="field">Semantic Scholar API Key · 检索密钥<input type="password" maxlength="512" id="s2Input" autocomplete="off" spellcheck="false"></label>
 <p>仅存于本机服务进程，随检索请求发给 Semantic Scholar。重启后清除，不写入项目。</p>
 <div class="row wraprow"><button class="primary" id="s2Save">本次运行使用</button>${state.session?'<button class="secondary" id="s2Clear">移除本次配置</button>':''}</div>
 <p id="s2Status" role="status"></p><a class="textLink" href="https://www.semanticscholar.org/product/api" target="_blank" rel="noreferrer">申请官方密钥 ↗</a></div>`)
 const input=$('#s2Input'),status=$('#s2Status')
 async function save(clear){
  const key=clear?'':input.value.trim()
  if(!clear&&!key){status.textContent='请填写密钥';return}
  input.value=''
  try{
   db.scholar=await api('scholar-settings',{key})
   if(status.isConnected)dialog.close()
   if($('.providerStatus'))$('.providerStatus').outerHTML=scholarPanel()
   notice('已更新检索设置')
  }catch{status.textContent='未能保存，请核对密钥格式和服务版本。'}
 }
 $('#s2Save').onclick=()=>save(false)
 if($('#s2Clear'))$('#s2Clear').onclick=()=>save(true)
}
async function activityPage(id,serial){
 const list=db.tasks||[]
 const active=list.find(t=>t.id===id)||list[0]
 app.innerHTML=`<div class="deskTitle"><h1>智能体执行轨迹</h1>${btn('retry-route','刷新','RefreshCw','secondary')}</div>
 <div class="deskGrid"><section><h2>当前任务</h2><div class="list">${list.map(t=>`<a class="item" href="#activity/${t.id}">${icon('Clock3')}<b class="flex">${esc(t.label)}</b><small>${esc(({selecting:'待选文',working:'研读中',paused:'已暂停',saving:'保存中',error:'待恢复'})[t.status])}</small></a>`).join('')||empty('当前没有待处理任务')}</div>
 <div id="liveTrace"></div><h2>已完成的研读</h2><div class="list">${db.runs.slice(0,20).map(x=>`<a class="item" href="#run/${x.id}/trace"><span class="flex">${esc(x.query)}</span>${icon('ChevronRight')}</a>`).join('')||empty('完成研读后可在这里查看记录')}</div></section>
 <aside>${toolInfo()}${scholarPanel()}</aside></div>`
 if(!active)return
 const state=await api('jobs/'+active.id)
 if(serial!==token)return
 const logs=state.trace||[]
 $('#liveTrace').innerHTML=`<div class="panel"><h3>${esc(active.label)}</h3><p>工具检索记录 ${logs.filter(x=>x.step==='工具检索').length} 条 · 提示 ${logs.filter(x=>x.warning).length} 条</p>
 <a class="primary" href="#job/${active.id}">${state.status==='selecting'?'继续选文':'打开任务'}</a>${traceHTML(logs)}</div>`
}
function readingShelf(){
 const items=db.papers.filter(p=>p.level!=='题录')
 app.innerHTML=`<div class="deskTitle"><h1>精读与翻译</h1><a class="primary" href="#search/upload">上传 PDF</a></div>
 <p class="deskLead">选择论文查看贡献、方法、实验与局限。双语 PDF 需要本地全文、Ollama 和 BabelDOC。</p>
 <div class="filters row">${icon('Search')}<input id="shelfQuery" aria-label="筛选论文" placeholder="按标题或作者查找"></div><section class="list" id="shelf"></section>`
 const draw=()=>{
  const q=$('#shelfQuery').value.trim().toLowerCase()
  $('#shelf').innerHTML=items.filter(p=>[p.title,paperChinese(p.title),...p.authors].join(' ').toLowerCase().includes(q)).map(p=>{
   const link='#run/'+p.run+'/paper/'+p.index
   return `<div class="item wraprow">${icon('BookOpen')}<a class="flex" href="${link}"><strong>${esc(p.title)}</strong><small>${esc(p.level)} · ${esc(p.source)}</small></a><a class="textLink" href="${link}">精读</a><a class="secondary" href="${link}/translate">${p.local?'双语翻译':'摘要翻译'}</a></div>`
  }).join('')||empty('未找到可精读论文，请先检索或上传 PDF')
 }
 $('#shelfQuery').oninput=draw
 draw()
}
async function discoveryPage(serial){
 const projects=db.projects?(await api('projects',{action:'list'})).items:[]
 if(serial!==token)return
 app.innerHTML=`<div class="deskTitle"><h1>研究方向与创新点</h1><a class="primary" href="#projects">新建项目</a></div>
 <p class="deskLead">从一个待验证的想法出发，核对已有工作、寻找反证，再设计最小实验。没有搜到相似论文不能证明新颖性。</p>
 <section class="panel"><h2>从项目继续</h2><p>打开项目的研究导航，填写想法后生成版本。仅在确认后才会公开反查。</p>
 ${projects.map(p=>`<a class="item" href="#projects/${p.id}/idea">${icon('Compass')}<strong class="flex">${esc(p.question)}</strong><small>${p.count} 篇</small>${icon('ArrowRight')}</a>`).join('')||'<a class="secondary" href="#projects">保存第一个研究问题</a>'}</section>
 <div class="sectionhead"><h2>从已有多篇报告找研究空白</h2><a href="#compare">选择文献 →</a></div><section class="list">${db.runs.filter(r=>r.count>1).map(r=>`<a class="item" href="#run/${r.id}/gaps">${icon('Lightbulb')}<strong class="flex">${esc(r.query)}</strong><small>${r.count} 篇</small></a>`).join('')||empty('先选择至少两篇文献生成对比报告')}</section>`
}
