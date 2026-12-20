// Pair visible English prose only. Form values, original report data and PDF bytes stay unchanged.
const paperChinese = (() => {
 const labels=new Map(Object.entries({
  'arXiv':'预印本库','OpenAlex':'开放学术索引','Crossref':'文献元数据索引','Semantic Scholar':'语义学术搜索',
  'BERT':'双向编码器模型','RoBERTa':'优化版 BERT 模型','GPT':'生成式预训练模型','LLM':'大语言模型',
  'RAG':'检索增强生成','Agentic RAG':'智能体检索增强生成','AI Agent':'人工智能体','Transformer':'变换器架构',
  'AI':'人工智能','Agent':'智能体','PDF':'电子文档','CPU':'中央处理器','GPU':'图形处理器',
  'GLUE':'通用语言理解评测','SQuAD':'斯坦福问答数据集','MNLI':'多领域自然语言推断','F1':'精确率与召回率的调和平均',
  'Abstract':'摘要','Introduction':'引言','Results':'结果','Discussion':'讨论','Methods':'方法',
  'Accuracy':'准确率','Baseline':'基线','Training':'训练','Test':'测试','Validation':'验证',
  'dataset':'数据集','split':'划分','protocol':'协议','metric':'指标','unit':'单位','baseline':'基线','value':'数值',
  'DeepSeek':'深度求索','Zotero':'文献管理器','Ollama':'本地模型服务','BabelDOC':'文档翻译工具','LangGraph':'图工作流框架'
 }))
 const cache=new Map(),waiting=new Map()
 const exclude='script,style,svg,code,pre,kbd,button,[role="button"],a.primary,a.secondary,a[download],a[href^="/download/"],select,option,input,textarea,[contenteditable],.enPair,.bilingual,.config,.eyebrow,.ref,.fileicon,.badge,.tag,.select,time,[lang=zh-CN]:not(html),[data-no-translate]'
 const prioritized='strong,h1,h2,h3,h4,th,.projectPaper,.projectChoices,.sourceRow,.task,.reporthead'
 const known=word=>labels.get(word)||labels.get(word.toUpperCase())
 function pieces(text){
  if(!/[A-Za-z]/.test(text))return []
  if(/^(?:https?:\/\/|www\.|doi:|10\.\d{4,9}\/|[\w.+-]+@)|^\S+\.(?:docx|csv|pptx|xlsx|md|jsonl|zip|bib)$/i.test(text))return []
  if(known(text))return [text]
  if(!/[一-龥]/.test(text)&&/[a-zA-Z]{3,}/.test(text)&&!text.includes(' · '))return [text.replace(/\.pdf$/i,'').trim()]
  return (text.match(/[A-Za-z][A-Za-z0-9 \t.,:;!?%+'’“”"()&\u2010-\u2015_/@=\-]*/g)||[])
    .map(t=>t.trim().replace(/[,;:]$/,'').trim())
    .filter(t=>known(t)||(/[A-Za-z]{3,}/.test(t)&&!/^([EPVTR]\d+[- ]?)+$/i.test(t)))
    .filter(t=>!/^https?:|^www\.|^[^ ]+@|^HTTP \d+$|^API Key$/i.test(t))
 }
 function render(slot,value){
  slot.textContent=value||'本机暂未译出，请对照原文'
  slot.classList.toggle('unavailable',!value)
  slot.classList.remove('pending')
 }
 let running=false
 function enqueue(text,slot,priority){
  if(known(text)||cache.has(text)){render(slot,known(text)||cache.get(text));return}
  const item=waiting.get(text)||{targets:[],priority}
  item.priority=Math.min(priority,item.priority)
  item.targets.push(slot)
  waiting.set(text,item)
  if(!running){running=true;setTimeout(pump,25)}
 }
 async function pump(){
  const todo=[]
  for(const [text,item] of waiting){
   item.targets=item.targets.filter(el=>el.isConnected)
   if(!item.targets.length)waiting.delete(text)
   else todo.push([text,item])
  }
  if(!todo.length){running=false;return}
  todo.sort((a,b)=>a[1].priority-b[1].priority)
  const texts=[]
  let length=0
  for(const [text,item] of todo){
   if(texts.length>=10||length+text.length>4200||item.priority!==todo[0][1].priority)break
   texts.push(text)
   length+=text.length
  }
  let values=[]
  try{
   const result=await fetch('/api/inline-zh',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({texts})})
   if(result.ok)values=(await result.json()).translations
  }catch{}
  texts.forEach((text,i)=>{
   const zh=values?.[i],ok=typeof zh==='string'&&/[\u3400-\u9fff]/.test(zh)
   if(ok){
    cache.set(text,zh)
    if(cache.size>1800)cache.delete(cache.keys().next().value)
   }
   for(const el of waiting.get(text).targets)render(el,ok?zh:'')
   waiting.delete(text)
  })
  setTimeout(pump,0)
 }
 function pair(node){
  const owner=node.parentElement,raw=node.nodeValue,original=raw.trim()
  if(!owner||!owner.isConnected||!original||owner.closest(exclude))return
  const mixed=/[\u3400-\u9fff]/.test(original)
  const segments=pieces(original).filter(t=>!mixed||t.split(/\s+/).length>=2)
  if(!segments.length)return
  const wrap=document.createElement('span')
  wrap.className='enPair'
  const src=document.createElement('span')
  src.className='enOriginal'
  if(!mixed)src.lang='en'
  src.textContent=raw
  wrap.append(src)
  const target=document.createElement('span')
  target.className='zhLine'
  target.lang='zh-CN'
  target.title='本机机器翻译，仅供对照，请以英文原文为准'
  wrap.append(target)
  node.replaceWith(wrap)
  const priority=owner.closest('dialog')?0:owner.closest(prioritized)?1:original.length<160?2:3
  for(const segment of segments){
   let remaining=segment
   while(remaining){
    let end=remaining.length
    if(end>1500)end=remaining.lastIndexOf(' ',1500)>600?remaining.lastIndexOf(' ',1500):1500
    const text=remaining.slice(0,end).trim()
    remaining=remaining.slice(end).trim()
    const slot=document.createElement('span')
    slot.className='pending'
    slot.textContent='本机翻译中…'
    if(target.childNodes.length)target.append(' ')
    target.append(slot)
    enqueue(text,slot,priority)
   }
  }
 }
 function scan(root){
  if(!root.isConnected)return
  if(root.nodeType===Node.TEXT_NODE){pair(root);return}
  if(root.nodeType!==Node.ELEMENT_NODE||root.closest(exclude))return
  const walker=document.createTreeWalker(root,NodeFilter.SHOW_TEXT)
  const nodes=[]
  while(walker.nextNode())nodes.push(walker.currentNode)
  nodes.forEach(pair)
 }
 const observer=new MutationObserver(changes=>{
  for(const change of changes){
   if(change.target.parentElement?.closest('.enPair'))continue
   if(change.type==='characterData')pair(change.target)
   else change.addedNodes.forEach(scan)
  }
 })
 for(const root of [document.querySelector('#app'),document.querySelector('#dialog')]){
  observer.observe(root,{childList:true,subtree:true,characterData:true})
  scan(root)
 }
 return text=>pieces(text||'').map(x=>known(x)||cache.get(x)||'').join(' ')
})()
