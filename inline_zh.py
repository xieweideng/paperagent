"""Local-only, bounded English → Simplified Chinese for the web UI.

Argos English-Chinese 1.9 (OPUS-MT, Tiedemann & Thottingal, CC BY 4.0).
The download is explicit, never triggered by a page or a translation request.
"""
from functools import lru_cache
import hashlib
import json
from pathlib import Path
import re
import threading

DIR = Path(__file__).resolve().parent / 'data/english_zh/translate-en_zh-1_9'
URL = 'https://argos-net.com/v1/translate-en_zh-1_9.argosmodel'
SHA = '433e7c4f034d87fbe2353161e05f18646d7999452f801a4e1f0378522b9850ab'
PARTS = ['sentencepiece.model','model/config.json','model/model.bin','model/shared_vocabulary.json']
LOCK = threading.Lock()
PHRASES = {
    'attention is all you need':'注意力机制就是你所需要的一切',
    'bert: pre-training of deep bidirectional transformers for language understanding':'BERT：面向语言理解的深层双向 Transformer 预训练',
    'roberta: a robustly optimized bert pretraining approach':'RoBERTa：稳健优化的 BERT 预训练方法',
    'retrieval-augmented generation for knowledge-intensive nlp tasks':'面向知识密集型自然语言处理任务的检索增强生成',
    'self-rag: learning to retrieve, generate, and critique through self-reflection':'Self-RAG：通过自我反思学习检索、生成与评判',
    'abstract':'摘要','introduction':'引言','conclusion':'结论','conclusions':'结论',
    'results':'结果','method':'方法','methods':'方法','methodology':'研究方法',
    'discussion':'讨论','limitations':'局限性','related work':'相关工作',
    'experiments':'实验','evaluation':'评估','references':'参考文献','background':'背景',
    'baseline':'基线','baselines':'基线方法','accuracy':'准确率','precision':'精确率',
    'recall':'召回率','dataset':'数据集','datasets':'数据集','model':'模型',
    'training':'训练','pre-training':'预训练','pretraining':'预训练','transformer':'变换器架构',
    'agentic rag':'智能体检索增强生成','research desk':'科研工作台','literature search':'文献检索',
}
# Exact, locally reviewed titles take priority over statistical decoding.
def reviewed_titles():
    try:
        entries=json.loads((DIR.parent/'reviewed.json').read_text(encoding='utf8'))
        return {k.casefold():v for k,v in entries.items() if isinstance(v,str)}
    except (OSError,ValueError,AttributeError):
        return {}


PHRASES.update(reviewed_titles())
TERMS = {
    'training': [('培训','训练'),('预训方法','预训练方法'),('预训,','预训练，')],
    'inference': [('推论','推理')], 'distillation':[('知识沉淀','知识蒸馏'),('知识消化','知识蒸馏'),('知识蒸发','知识蒸馏')],
    'discriminator':[('歧视者','判别器'),('歧视器','判别器')],
    'masked language':[('蒙面语言','掩码语言'),('遮蔽语言','掩码语言')],
    'masking':[('装模作样','掩码'),('面罩','掩码')],
    'electra':[('EELCTRA','ELECTRA')],
    'attention':[('注意机制','注意力机制')], 'fine-tun':[('微调谐','微调')],
    'language model':[('大型语言模型','大语言模型')],
    'retrieval':[('取回','检索')], 'baseline':[('基准线','基线')],
}


def install():
    import subprocess,tempfile,zipfile
    with tempfile.TemporaryDirectory() as tmp:
        archive=Path(tmp)/'en-zh.zip'
        subprocess.run(['curl','-fsSL','--proto','=https','--max-time','240','--retry','2',URL,'-o',str(archive)],check=True)
        if hashlib.sha256(archive.read_bytes()).hexdigest()!=SHA:
            raise ValueError('英译中模型校验未通过')
        with zipfile.ZipFile(archive) as z:
            for name in PARTS+['README.md']:
                dest=DIR/name
                dest.parent.mkdir(parents=True,exist_ok=True)
                temp=dest.with_suffix('.part')
                temp.write_bytes(z.read(DIR.name+'/'+name))
                temp.replace(dest)


@lru_cache(maxsize=1)
def engine():
    import ctranslate2, sentencepiece
    tokenizer=sentencepiece.SentencePieceProcessor(model_file=str(DIR/'sentencepiece.model'))
    model=ctranslate2.Translator(str(DIR/'model'),device='cpu',compute_type='int8',intra_threads=4)
    return tokenizer,model


def chunks(text):
    for sentence in re.split(r'(?<=[.!?;])\s+(?=[A-Z0-9(])|\n+',text):
        sentence=sentence.strip()
        while len(sentence)>360:
            cut=sentence.rfind(' ',160,360)
            if cut<0:cut=360
            yield sentence[:cut]
            sentence=sentence[cut:].strip()
        if sentence:yield sentence


def polish(source,zh):
    zh=zh.replace('▁',' ').strip()
    for term,edits in TERMS.items():
        if term in source.lower():
            for old,new in edits:zh=zh.replace(old,new)
    for token in set(re.findall(r'\b[A-Za-z][A-Za-z0-9-]{1,25}\b',source)):
        if sum(c.isupper() for c in token)>1:
            zh=re.sub(r'(?<![a-zA-Z0-9])'+re.escape(token)+r'(?![a-zA-Z0-9])',token,zh,flags=re.I)
    if re.search(r'pre[- ]?train',source,re.I):
        zh=re.sub('预训(?!练)|预培训|训练前文本','预训练',zh)
    return zh.replace(',', '，').replace('?', '？')


def translate(texts):
    if (not isinstance(texts,list) or not 1<=len(texts)<=12
            or any(not isinstance(t,str) or not 1<=len(t)<=4000 for t in texts)
            or sum(map(len,texts))>8000):
        raise ValueError('翻译请求过长')
    with LOCK:
        tokenizer,model=engine()
        results=[[] for _ in texts]
        work=[]
        for i,text in enumerate(texts):
            if text.strip().casefold() in PHRASES:
                results[i].append(PHRASES[text.strip().casefold()])
                continue
            for part in chunks(text):
                key=part.casefold()
                if key in PHRASES:
                    results[i].append(PHRASES[key])
                elif not re.search('[A-Za-z]',part):
                    results[i].append(part)
                else:
                    piece=tokenizer.encode(part,out_type=str)
                    for start in range(0,len(piece),140):
                        work.append((i,len(results[i]),part,piece[start:start+140]))
                        results[i].append('')
        if len(work)>96:raise ValueError('片段过多')
        if work:
            translations=model.translate_batch([w[3] for w in work],beam_size=2,max_batch_size=12,
                    max_decoding_length=230,repetition_penalty=1.1)
            for (i,j,source,_),result in zip(work,translations):
                results[i][j]=polish(source,tokenizer.decode(result.hypotheses[0]))
        return [' '.join(r).strip() for r in results]


if __name__=='__main__':
    install()
