// Research projects own their view. Keep all inputs and in-flight work scoped to this route.
async function projectPage(id,serial){
 const call=(action,body={})=>api('projects',{action,id,...body})
 const initial=await call(id?'get':'list')
 if(serial!==token)return
 app.innerHTML='<section class="projects"></section>'
 const root=app.firstChild
 const find=s=>root.querySelector(s)
 const checked=name=>Array.from(root.querySelectorAll('input[name="'+name+'"]:checked'),el=>el.value)
 const button=(key,label,cls='secondary')=>`<button class="${cls}" data-project="${key}">${label}</button>`
 const trace=logs=>`<details><summary>检索与处理记录 · ${logs.length}</summary><ol>${logs.map(x=>'<li>'+esc(x)+'</li>').join('')}</ol></details>`
 const external=p=>/^https?:\/\//.test(p.url||'')?`<a class="textLink" href="${esc(p.url)}" target="_blank" rel="noreferrer">来源 ↗</a>`:''
 const pdf=(key,page=1)=>`<a class="textLink" href="/project/${id}/${key}.pdf#page=${Number(page)}" target="_blank" rel="noopener">PDF · 第 ${Number(page)} 页 ↗</a>`
 let p=initial, report, idea=p.idea||''
 const sections=['方法','数据集','划分或协议','指标','单位','基线','结果']
 function render(){
  if(!id){
   root.innerHTML=`<a class="back" href="#home">← 工作台</a><h1>研究项目</h1>
   <div class="panel"><h2>从一个研究问题开始</h2><p>问题与项目副本仅保存在本机。检索公开文献前可单独编辑关键词。</p>
   <div class="row wraprow"><input type="text" id="projectQuestion" maxlength="400" aria-label="研究问题" placeholder="例如，BERT 的训练策略如何影响 GLUE 结果？">${button('create','保存并进入','primary')}</div></div>
   <h2>最近项目</h2><div class="list">${p.items.map(x=>`<a class="item" href="#projects/${x.id}"><strong class="flex">${esc(x.question)}</strong><small>${x.count} 篇 · ${esc(x.updated.slice(0,10))}</small></a>`).join('')||empty('还没有项目，请先保存研究问题。')}</div>`
   return
  }
  const choices=(papers,name)=>`<div class="projectChoices">${papers.map((x,i)=>`<div class="row"><label class="flex"><input type="checkbox" name="${name}" value="${esc(x.key||i)}"> ${esc(x.title)} <small>${esc([x.year,x.source,x.level].filter(Boolean).join(' · '))}</small></label>${external(x)}</div>`).join('')||'<p>没有可选文献</p>'}</div>`
  root.innerHTML=`<a href="#projects" class="back">← 研究项目</a><h1>${esc(p.question)}</h1>
  <div class="panel"><h2>文献范围 · ${p.papers.length} / 12</h2>
  <p>添加会在本机项目中保留独立副本，删除原库记录不会删除副本。每次最多 10 篇。</p>
  <details><summary>从本机添加 PDF</summary><div class="row wraprow"><input type="file" multiple accept=".pdf" id="projectFiles">${button('upload','添加 PDF')}</div></details>
  <details><summary>从已有文献库选择</summary>${choices(db.papers,'library')}${button('library','加入所选文献')}</details>
  <details ${p.searchId&&!p.papers.length?'open':''}><summary>检索公开论文</summary>
  <p>只将下方关键词发给所选公开来源。按标题和摘要相关性、来源及全文可用性排序。</p>
  <div class="row wraprow"><input type="text" id="publicQuery" aria-label="公开检索词" maxlength="240" value="${esc(p.query||'')}" placeholder="输入英文检索词或 arXiv 编号">
  <select id="provider" aria-label="公开来源"><option value="both">arXiv + Crossref · 联合检索</option><option value="arXiv">arXiv · 预印本库</option><option value="Crossref">Crossref · 文献元数据</option></select>${button('search','发送关键词并检索')}</div>
  ${p.searchId?choices(p.candidates,'candidate')+(p.candidates.length?button('select','加入所选并获取公开 PDF'):'<p>请查看检索记录，调整关键词或改用本地 PDF。</p>'):''}</details>
  ${p.papers.map((x,i)=>`<div class="row projectPaper"><b>P${i+1}</b><span class="flex">${esc(x.title)}</span>${x.file?pdf(x.id):x.abstract?'仅摘要':'仅题录'} ${external(x)}</div>`).join('')}
  <p role="status">${esc(p.log.at(-1)||'尚未添加文献')}</p>${trace(p.log)}</div>
  <div class="panel"><h2>比较与研究导航</h2>
  <p>本地扫描选文，最多定向补查 15 次。候选想法仅用于寻找相关工作和反证。</p>
  <label>候选想法（选填）<input type="text" maxlength="240" id="projectIdea" value="${esc(idea)}" placeholder="例如，用 dynamic masking 替换 static masking"></label>
  <details><summary>可选 · 公开反查</summary><p>勾选后，只将下方关键词发送到 arXiv 与 Crossref。研究问题、想法和正文不会自动发送。</p>
  <input type="text" maxlength="240" id="reverseQuery" aria-label="公开反查词" placeholder="例：BERT dynamic masking">
  <label><input type="checkbox" id="reverseConsent"> 同意本次公开反查</label></details>
  <div class="row wraprow">${button('review','生成比较版本','primary')}<small>${p.dirty?'有新文献，旧版本保持不变':'每次运行保留快照'}</small></div></div>
  <div class="row wraprow">${p.versions.slice().reverse().map(v=>button('v'+v.n,'V'+v.n+' · '+v.count+' 篇')).join('')}</div><div id="projectReport"></div>`
  if(!p.papers.length)find('[data-project=review]').disabled=true
 }
 async function show(n){
  const x=await call('version',{version:n})
  if(serial!==token)return
  report=x
  const field=(e,i,j)=>e?`<button class="ref" data-project="cite-${i}-${j}">${esc(e.id)} · p.${e.page}</button><small>${esc(e.kind)}</small><p>${esc(e.quote.slice(0,95))}${e.quote.length>95?'…':''}</p>`:'<small>未定位</small>'
  const d=x.direction
  const clue=h=>`<article><b>${esc(h.title)}</b> · ${esc(h.kind)} ${h.page?pdf(h.paper,h.page):external(h)}<p>${esc(h.quote)}</p></article>`
  find('#projectReport').innerHTML=`<div class="panel"><div class="row wraprow"><h2 class="flex">证据对照 · V${n}</h2>
  <a class="secondary" download href="/project/${id}/${n}.md">Markdown ↓</a><a class="secondary" download href="/project/${id}/${n}.csv">CSV ↓</a></div>
  <strong>${esc(x.verdict)}</strong><p>以下为分字段检索的候选片段，可能来自不同实验。单位可能属于其他量，表格按列重建。点击编号核对原页。</p>
  ${x.values.map((v,i)=>`<p>P${i+1} · ${esc(v.kind)} · ${esc(v.quote)} ${pdf(x.rows[i].id,v.page)}</p>`).join('')}
  <div class="tablewrap"><table><thead><tr><th>核对项</th>${x.rows.map((r,i)=>`<th>P${i+1} · ${esc(r.title)}<small>${esc(r.status)}</small></th>`).join('')}</tr></thead>
  <tbody>${sections.map((k,j)=>`<tr><th>${k}</th>${x.rows.map((r,i)=>'<td>'+field(r.fields[k],i,j)+'</td>').join('')}</tr>`).join('')}</tbody></table></div></div>
  ${x.rows.some(r=>r.table)?'<div class="panel"><h2>原表复查</h2><p>保留原始列名与单行对应关系。列对齐和方法归属需核对 PDF。</p>'+x.rows.filter(r=>r.table).map(r=>clue({...r.table,paper:r.id,title:r.table.id+' · '+r.title})).join('')+'</div>':''}
  <div class="panel"><h2>研究导航 · ${esc(d.status)}</h2><p>${esc(d.idea)}</p>
  ${d.limitation?'<h3>原文中的限制或后续工作</h3>'+clue(d.limitation):''}
  <h3>最接近的已有工作与潜在反证</h3><p>按关键词重合排序。重合可能削弱新颖性，未覆盖的词只是待查差异。</p>
  ${d.closest.map(h=>clue(h)+'<p>重合：'+esc(h.overlap.join('、'))+' · 此片段未确认：'+esc(h.unconfirmed.join('、')||'无')+'</p>').join('')||'未找到有词项重合的工作，不能判定新颖。'}
  ${d.challenge?'<h3>优先排查 · 已有对比或消融</h3>'+clue(d.challenge)+'<p>该段同时出现 '+esc(d.challenge.overlap.join('、'))+' 和比较措辞。核对是否已做相同干预；若已覆盖，请改查不同条件下的适用边界。</p>':'<p>未定位到同时含多个关键词和比较措辞的段落，仍需人工反查。</p>'}
  ${d.contrast?.length===2?'<details><summary>对照两篇方法原句，核对候选差异</summary>'+d.contrast.map(clue).join('')+'</details>':''}
  <h3>最小实验建议</h3><p>${esc(d.experiment)}</p>${trace([...x.history,...x.log])}</div>`
 }
 root.addEventListener('click',async e=>{
  const b=e.target.closest('[data-project]')
  if(!b||root.ariaBusy==='true')return
  const action=b.dataset.project
  if(action.startsWith('cite-')){
   const [,i,j]=action.split('-'),row=report.rows[i],hit=row.fields[sections[j]]
   modal(hit.id+' · '+sections[j],`<h3>${esc(row.title)}</h3><p>${esc(hit.section)}</p><blockquote>${esc(hit.quote)}</blockquote>${pdf(row.id,hit.page)}`)
   return
  }
  root.ariaBusy='true'
  const old=b.textContent
  const controls=Array.from(root.querySelectorAll('button:not(:disabled),input,select'))
  controls.forEach(c=>c.disabled=true)
  b.textContent='处理中，请稍候…'
  try{
   if(action==='create'){
    const saved=await call('create',{question:find('#projectQuestion').value})
    if(serial===token)location.hash='projects/'+saved.id
    return
   }
   if(action.startsWith('v')){await show(+action.slice(1));return}
   idea=find('#projectIdea').value
   let data={revision:p.revision}
   if(action==='search')Object.assign(data,{query:find('#publicQuery').value,provider:find('#provider').value,consent:true})
   if(action==='library')data.keys=checked('library')
   if(action==='select')Object.assign(data,{indexes:checked('candidate').map(Number),searchId:p.searchId,consent:true})
   if(action==='upload'){
    const files=Array.from(find('#projectFiles').files)
    if(files.length>10||files.some(f=>f.size>33554432)||files.reduce((a,f)=>a+f.size,0)>67108864)throw Error('每批最多 10 份，单份 32 MB，合计 64 MB')
    data.files=await Promise.all(files.map(toBase64))
   }
   if(action==='review'){
    const consent=find('#reverseConsent').checked,reverse=find('#reverseQuery').value.trim()
    if(consent!==Boolean(reverse))throw Error('请同时填写公开反查词并确认，或清空后仅在本地运行')
    Object.assign(data,{idea,consent,reverse})
   }
   p=await call(['search','review'].includes(action)?action:'add',data)
   if(serial!==token)return
   render()
   if(p.versions.length)await show(p.versions.length)
   if(action==='review')find('#projectReport').scrollIntoView()
  }catch(err){notice(err.message)}
  finally{controls.forEach(c=>c.disabled=false);root.ariaBusy='false';b.textContent=old}
 })
 render()
 if(id&&p.versions.length)await show(p.versions.length)
 window.scrollTo(0,0)
}
