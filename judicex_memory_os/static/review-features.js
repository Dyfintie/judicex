(() => {
 const $=id=>document.getElementById(id);
 const node=(tag,value)=>{const e=document.createElement(tag);e.textContent=value;return e;};
 const api=async(path,body,method)=>{const r=await fetch(path,{method:method||(body?'POST':'GET'),headers:{'Content-Type':'application/json'},...(body?{body:JSON.stringify(body)}:{})});const d=await r.json();if(!r.ok)throw Error(d.error||'Request failed');return d;};
 const url=path=>'/api/matter-review/'+encodeURIComponent($('matter').value)+'/'+path;
 const button=(label,fn)=>{const b=node('button',label);b.type='button';b.onclick=async()=>{b.disabled=true;try{await fn();}catch(e){$('status').textContent=e.message;}finally{b.disabled=false;}};return b;};
 const form=(fields,submit,label='Save')=>{const f=document.createElement('form');for(const [key,title,type='text',value=''] of fields){const l=node('label',title);const i=document.createElement(type==='textarea'?'textarea':'input');if(type!=='textarea')i.type=type;i.name=key;i.value=value;i.required=true;l.append(i);f.append(l);}const b=node('button',label);f.append(b);f.onsubmit=async e=>{e.preventDefault();b.disabled=true;try{await submit(Object.fromEntries(new FormData(f)));}catch(err){$('status').textContent=err.message;}finally{b.disabled=false;}};return f;};
 let active='timeline',version=0;
 const tabs={};
 const show=async key=>{active=key;const v=++version;$('status').textContent='';$('timelineView').hidden=key!=='timeline';$('featureView').hidden=key==='timeline';for(const b of $('reviewNav').children)b.setAttribute('aria-pressed',String(b.dataset.key===key));if(key==='timeline')return;const panel=document.createElement('div');$('featureView').replaceChildren(node('p','Loading…'));try{await tabs[key](panel);if(v===version)$('featureView').replaceChildren(panel);}catch(e){if(v===version){$('featureView').replaceChildren();$('status').textContent=e.message;}}};
 const tab=(key,label,render)=>{tabs[key]=render;const b=button(label,()=>show(key));b.dataset.key=key;b.setAttribute('aria-pressed',String(key==='timeline'));$('reviewNav').append(b);};
 tab('timeline','Timeline',()=>{});
 window.reviewSource=async id=>{try{const d=await api(url('sources/'+encodeURIComponent(id)));$('sourceTitle').textContent=d.title;$('sourceText').textContent=d.content;$('sourceDialog').showModal();}catch(e){$('status').textContent=e.message;}};
 $('closeSource').onclick=()=>$('sourceDialog').close();
 window.addEventListener('matterchange',()=>show(active));
 window.ReviewUI={$,node,api,url,button,form,tab,show};
})();
(() => {const {node,api,url,button,form,tab,show}=window.ReviewUI;
 tab('evidence','Evidence map',async p=>{const d=await api(url('evidence'));p.append(node('h2','Claims and evidence'),node('p','Link a claim to exact source text. Record missing evidence separately.'));
 const f=form([['claim','Claim'],['relation','Relationship: supports, contradicts, missing, resolved'],['document_id','Source document ID'],['quote','Exact source passage','textarea']],async data=>{await api(url('evidence'),data);await show('evidence');});f.elements.document_id.required=false;f.elements.quote.required=false;p.append(f);
 const grid=node('div','');grid.className='review-grid';for(const item of d.items){const row=node('article','');row.append(node('h3',item.claim),node('p',item.relation),node('blockquote',item.quote));if(item.document_id)row.append(button('Open source',()=>window.reviewSource(item.document_id)));grid.append(row);}p.append(grid,node('h3','Available sources'));
 for(const doc of d.documents)p.append(button(doc.title+' · '+doc.id,()=>window.reviewSource(doc.id)));
 p.append(node('h3','Extracted facts'));for(const fact of d.facts){const row=node('article','');row.append(node('p',fact.text),button('View source',()=>window.reviewSource(fact.document_id)));p.append(row);}
 });})();
(() => {const {$,node,api,url,button,form,tab,show}=window.ReviewUI;
 tab('citations','Citation explorer',async p=>{const d=await api(url('citations'));p.append(node('h2','Citation explorer'));const f=form([['source_id','Imported legal source ID'],['draft_id','Draft ID (optional)'],['quote','Exact quoted passage','textarea'],['rationale','How this supports the draft','textarea']],async data=>{await api(url('citations'),data);await show('citations');});f.elements.draft_id.required=false;p.append(f);
 for(const c of d.items){const row=node('article','');row.append(node('h3',c.source_title),node('blockquote',c.quote),node('p',c.rationale),node('p','Draft: '+(c.draft_id||'Unassigned')),button('Read legal source',async()=>{const s=await api(url('legal-sources/'+encodeURIComponent(c.source_id)));$('sourceTitle').textContent=s.title;$('sourceText').textContent=s.content;$('sourceDialog').showModal();}));p.append(row);}
 p.append(node('h3','Imported legal sources'));for(const s of d.sources)p.append(button(s.title+' · '+s.id,async()=>{f.elements.source_id.value=s.id;const doc=await api(url('legal-sources/'+encodeURIComponent(s.id)));$('sourceTitle').textContent=doc.title;$('sourceText').textContent=doc.content;$('sourceDialog').showModal();}));if(!d.sources.length)p.append(node('p','Import legal sources in Settings to add citations.'));p.append(node('h3','Matter drafts'));for(const draft of d.drafts)p.append(node('p',draft.title+' · '+draft.id));
 });})();
