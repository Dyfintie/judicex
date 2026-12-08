(() => {
  const {node,api,url,button,tab,picker,form,show}=window.ReviewUI;
  tab('reader','Evidence reader',async panel=>{
    panel.append(node('h2','Draft and evidence'),node('p','Read a draft alongside its documents or linked legal citations.'));
    const [drafts, timeline, citations]=await Promise.all([api(url('revisions')),api(url('timeline')),api(url('citations'))]);
    const columns=node('div','');columns.className='reader-columns';
    const left=node('section',''),right=node('section','');columns.append(left,right);panel.append(columns);
    const draftLabel=node('label','Draft'),draftSelect=document.createElement('select');draftLabel.append(draftSelect);left.append(draftLabel);
    const text=node('pre','Select a draft to begin.');left.append(text);
    draftSelect.add(new Option('Choose draft',''));
    for(const d of drafts.drafts)draftSelect.add(new Option(d.title,d.id));
    const sourceLabel=node('label','Source document'),sourceSelect=document.createElement('select');sourceLabel.append(sourceSelect);right.append(sourceLabel);
    sourceSelect.add(new Option('Choose document',''));for(const d of timeline.documents)sourceSelect.add(new Option(d.title,d.id));
    const sourceTitle=node('h3','Source'),passage=node('pre','Choose a document or click a linked citation.');right.append(sourceTitle,passage);
    let sourceVersion=0,draftVersion=0;
    async function openSource(path,quote=''){
      const version=++sourceVersion;const d=await api(url(path));if(version!==sourceVersion)return;
      sourceTitle.textContent=d.title;passage.replaceChildren();const index=quote?d.content.indexOf(quote):-1;
      if(index<0)passage.textContent=d.content;
      else {passage.append(document.createTextNode(d.content.slice(0,index)),node('mark',quote),document.createTextNode(d.content.slice(index+quote.length)));passage.querySelector('mark').scrollIntoView({block:'nearest'});}
    }
    sourceSelect.onchange=()=>{if(sourceSelect.value)openSource('sources/'+encodeURIComponent(sourceSelect.value)).catch(e=>window.ReviewUI.$('status').textContent=e.message);};
    const links=node('div','');left.append(links);
    draftSelect.onchange=async()=>{
      const version=++draftVersion;links.replaceChildren();text.textContent='';if(!draftSelect.value)return;
      try{const d=await api(url('drafts/'+encodeURIComponent(draftSelect.value)));if(version!==draftVersion)return;text.textContent=d.content;
        for(const c of citations.items.filter(c=>c.draft_id===d.id))links.append(button('Citation · '+c.source_title,()=>openSource('legal-sources/'+encodeURIComponent(c.source_id),c.quote)));
        if(!links.childElementCount)links.append(node('p','No legal citations linked to this draft yet.'));
      }catch(e){window.ReviewUI.$('status').textContent=e.message;}
    };
  });
})();
