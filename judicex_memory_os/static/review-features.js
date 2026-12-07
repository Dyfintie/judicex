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
