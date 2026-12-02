export function initializePaperExcerpts({api,notify}){
  const dialog=document.querySelector('#excerpt-dialog');
  const search=dialog.querySelector('#excerpt-search'), choices=dialog.querySelector('.excerpt-choices');
  const feedback=dialog.querySelector('.excerpt-feedback'), close=dialog.querySelector('[data-close]');
  let request=null, defaults=[], pending=false, searchTimer, generation=0;

  function status(text){feedback.textContent=text;feedback.hidden=!text;}
  function render(papers){
    choices.replaceChildren(...papers.map(paper=>{
      const button=document.createElement('button');button.type='button';button.textContent=paper.title;
      button.onclick=()=>void save(paper);
      return button;
    }));
    status(papers.length?'':search.value.trim()?'没有找到匹配的论文':'还没有可选的论文。请先添加一篇论文。');
  }
  async function save(paper){
    if(!request||pending)return;
    pending=true;
    choices.inert=true;
    search.disabled=close.disabled=true;
    if(dialog.open)status('正在保存…');
    try{
      const destination=paper ? (paper.paper_id ? {paper_id:paper.paper_id} : {url:paper.url}) : {};
      const result=await api('/api/paper-excerpt',{...request,...destination});
      if(result.paper_id){
        request=null;
        if(dialog.open)dialog.close();
        notify(result.status==='ready'?'LOLO 已整理成笔记':result.status==='pending'?'已交给 LOLO 整理':
          result.message||'摘录已保留，可以重新整理',{
          href:'/papers?paper='+Number(result.paper_id)+'&clip='+Number(result.id),label:'查看笔记'});
        return;
      }
      defaults=result.choices;
      search.value='';
      dialog.querySelector('.excerpt-preview').textContent=request.selection;
      render(defaults);
      if(!dialog.open)dialog.showModal();
    }catch(error){
      if(dialog.open)status(error.message);
      else{request=null;notify(error.message);}
    }finally{
      pending=false;
      choices.inert=false;
      search.disabled=close.disabled=false;
      if(dialog.open&&!paper)search.focus();
    }
  }
  search.oninput=()=>{
    clearTimeout(searchTimer);
    const query=search.value.trim(), version=++generation;
    if(!query){render(defaults);return;}
    choices.replaceChildren();status('正在查找…');
    searchTimer=setTimeout(async()=>{
      try{
        const result=await api('/api/paper-excerpt-targets?'+new URLSearchParams({query}));
        if(dialog.open&&!pending&&version===generation)render(result.choices);
      }catch{if(dialog.open&&!pending&&version===generation)status('暂时无法搜索，请再试一次。');}
    },180);
  };
  dialog.addEventListener('cancel',event=>{if(pending)event.preventDefault();});
  dialog.addEventListener('close',()=>{
    generation++;clearTimeout(searchTimer);request=null;
  });
  return value=>{
    if(pending||dialog.open)return;
    request=value;
    void save();
  };
}
