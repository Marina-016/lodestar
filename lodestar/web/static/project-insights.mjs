import {escape as esc} from './markdown.mjs';

const labels={goal:'项目目标',architecture:'系统架构',flow:'数据流',metrics:'性能指标与基线',issues:'已知问题',constraints:'技术与资源约束',decisions:'设计决策'};
const states={pending:'待评估',adopted:'已采纳',deferred:'已延后',ignored:'已忽略'};
const button=(key,label,cls='secondary')=>`<button type="button" class="${cls}" data-insight-action="${key}">${label}</button>`;
const list=items=>items.map(esc).join(' · ');
const endpoint='/api/project-insights';

export function evidenceCard(s,profile){
  const url=s.source==='PDF'?'https://arxiv.org/pdf/'+encodeURIComponent(s.ident)+'#page='+Number(s.page):
    'https://arxiv.org/html/'+encodeURIComponent(s.ident)+'#'+encodeURIComponent(s.anchor||'');
  const fields=profile.fields;
  const plan=s.similar?'代码已出现相关术语，先核对现有实现与论文方法的差异。':'当前片段涉及检索，可在候选集上单独试验这一步。';
  return `<article class="insight-card" data-evidence="${esc(s.key)}">
    <div class="insight-line"><h3>${s.similar?'对照':'试验'}${esc(s.topic)}${s.similar?'实现':''}</h3><span>${states[s.state]}</span></div>
    <p class="insight-meta">${s.issue?'匹配已知问题 · ':''}预估成本 ${esc(s.cost)} · ${esc(s.metric)}</p>
    <p>${plan}保持数据和其他条件相同，比较修改前后的${esc(s.metric)}。</p>
    ${['issues','metrics','constraints'].filter(k=>fields[k]).map(k=>`<p class="insight-note"><b>${labels[k]}</b> ${esc(fields[k])}</p>`).join('')}
    <div class="insight-pair">
      <section><b>代码 · 第 ${Number(s.line)} 行</b><p>${esc(s.path)}</p><code>${esc(s.code)}</code>
        <small>${s.commit==='local'?'本地':'Git '+esc(s.commit.slice(0,9))} · ${esc(s.digest)}</small></section>
      <section><b>论文 · ${esc(s.section)}</b><p>${esc(s.title)}</p><q>${esc(s.quote)}</q>
        <small><a target="_blank" rel="noopener noreferrer" href="${esc(url)}">${esc(s.ident)} ${s.page?'· 第 '+Number(s.page)+' 页':''} ↗</a></small></section>
    </div>
    <div class="insight-actions">${Object.entries(states).filter(([key])=>key!==s.state).map(([k])=>button(k,({pending:'返回待评估',adopted:'采纳',deferred:'延后',ignored:'忽略'})[k],k==='adopted'?'primary':'secondary')).join('')}
    ${button('assess','交给 lolo 评估')}<a href="/papers?paper=${Number(s.paper_id)}&reader=1">查看精读 →</a></div></article>`;
}

function profileHTML(v,project){
  const fields=v.brief.fields;
  const languages=[...new Set(v.modules.map(m=>m.language).filter(Boolean))];
  const dependencies=[...new Set(v.modules.flatMap(m=>m.imports))];
  const tests=v.modules.filter(m=>m.tests);
  return `<div class="insight-line"><h3>项目档案</h3>${button('edit','编辑档案')}</div>
    <p class="insight-meta">仅保存在本地 · ${v.brief.revision?'修订 '+v.brief.revision:'可补充项目目标、约束和决策'}</p>
    <dl>${Object.entries(labels).map(([key,label])=>{
      const value=fields[key]||(key==='goal'?v.project.description:'');
      return value?`<dt>${label}</dt><dd>${esc(value)}</dd>`:'';
    }).join('')}</dl>
    <form hidden>${Object.entries(labels).map(([key,label])=>`<label>${label}<textarea name="${key}" maxlength="1200" rows="2" placeholder="${key==='goal'?'留空沿用项目说明':'可留空'}">${esc(fields[key]||'')}</textarea></label>`).join('')}
      <div class="insight-actions"><button class="primary" type="submit">保存档案</button>${button('cancel','取消')}</div></form>
    <div class="insight-line"><h3>代码与依赖</h3>${button('refresh','重新核对')}</div>
    <p class="insight-meta">已核验 ${v.modules.length} 个授权片段 · 重新分析 ${v.updated} 个 · 复用 ${v.modules.length-v.updated} 个</p>
    ${v.invalid.length?`<p class="insight-note">版本变化或不可读，已排除 ${list(v.invalid)}</p>`:''}
    ${v.modules.length?`<dl><dt>技术栈</dt><dd>${list(languages)||'暂未识别'}</dd>
      <dt>导入依赖</dt><dd>${list(dependencies.slice(0,40))||'暂无导入线索'}</dd>
      <dt>测试文件</dt><dd>${list(tests.map(m=>m.path))||'授权片段中未发现测试文件'}</dd></dl>
      ${v.modules.map(m=>`<details><summary>${esc(m.path)} <small>${esc(m.language||'资料')}${m.truncated?' · 仅前 4000 字':''}</small></summary>
        <p>${list(m.symbols.map(x=>x.name+' · L'+x.line))||'未识别出声明'}</p>
        ${m.imports.length?`<p>导入 ${list(m.imports)}</p>`:''}${m.links.length?`<p>可能调用 ${list(m.links)}</p>`:''}
        <small>${esc(m.commit.slice(0,10))} · ${esc(m.digest.slice(0,12))}</small></details>`).join('')}`:
        '<p>在文件读取许可中选择入口、核心模块和测试文件。这里仅分析已授权的当前版本，不执行代码。</p>'}
    ${project.workspace?.path||project.local_vault||project.has_workspace?button('files','文件读取许可'):'<p class="insight-meta">关联 Git 工作区后可添加代码证据。</p>'}
    <div class="insight-line"><h3>实验记录</h3>${button('experiments','查看全部')}</div>
    ${project.experiments.slice(0,4).map(e=>`<p>${esc(e.title||e.paper_key)} · ${esc(e.created_at.slice(0,10))}</p>`).join('')||'<p class="insight-meta">还没有已保存的实验。</p>'}`;
}

export function assessmentDraft(s,projectId,item,fields={}){
  const context=Object.entries(fields).filter(([key,v])=>labels[key]&&v).map(([key,v])=>labels[key]+' · '+v);
  return {projectId,item,
    reference:[s.title,'https://arxiv.org/abs/'+s.ident,s.section+(s.page?' · p.'+s.page:''),s.quote,
      ...(context.length?['用户选入的项目档案，作为背景，未经实验验证',...context]:[])].join('\n'),
    prompt:'请评估这篇论文的'+s.topic+'方法是否适用于当前项目。请用 project_context 查询已授权的相关实现，核对当前代码与论文的差异、约束和实验成本，设计小规模对照并检查'+s.metric+'。缺少证据就说明，不修改代码。'};
}

function prepare(root,project,item,s,fields){
  const tasks=project.tasks.filter(t=>t.status!=='archived');
  const dialog=document.createElement('dialog');
  dialog.className='reader-dialog insight-draft';
  dialog.innerHTML=`<div class="insight-line"><h3>交给 lolo 评估</h3>${button('close','关闭')}</div>
    <p>引用论文原句。对话中按当前授权读取代码，发送前可编辑。</p>
    ${tasks.length?`<label>关联对话<select>${tasks.map(t=>`<option value="${esc(t.id)}" ${t.id===item?'selected':''}>${esc(t.name)}</option>`).join('')}</select></label>
    <blockquote>${esc(s.quote)}</blockquote>
    ${Object.keys(labels).filter(k=>fields[k]).map(k=>`<label><input type="checkbox" value="${k}">带入${labels[k]}<small>${esc(fields[k])}</small></label>`).join('')}
    ${button('draft','加入对话草稿','primary')}`:'<p>请先从项目概览将项目绑定到对话。</p>'}
    <div role="status"></div>`;
  root.append(dialog);
  dialog.onclose=()=>dialog.remove();
  dialog.onclick=e=>{
    e.stopPropagation();
    if(e.target.dataset.insightAction==='close')return dialog.close();
    if(e.target.dataset.insightAction!=='draft')return;
    try{
      const selected=Object.fromEntries([...dialog.querySelectorAll('input:checked')].map(el=>[el.value,fields[el.value]]));
      const task=dialog.querySelector('select').value;
      const key=crypto.randomUUID();
      const data=assessmentDraft(s,project.id,task,selected);
      sessionStorage.setItem('lodestar-reading',JSON.stringify({...data,key,created:Date.now()}));
      location.assign('/?'+new URLSearchParams({item:task,reading:key}));
    }catch{dialog.querySelector('[role=status]').textContent='草稿未写入，请检查浏览器存储设置。';}
  };
  dialog.showModal();
}

export function mountInsights(root,api,project,item){
  const panel=key=>root.querySelector('[data-project-view="'+key+'"]');
  const call=(action,extra={})=>api(endpoint,{project_id:project.id,action,...extra});
  let active='pending';
  for(const key of ['profile','suggestions']){
    const target=panel(key);
    target.dataset.insight=key;
    target.innerHTML='<div class="insight-body"></div><div role="status"></div>';
    const body=target.firstElementChild;
    const status=text=>target.lastElementChild.textContent=text;
    let value,busy=false;
    function render(){
      if(key==='profile'){body.innerHTML=profileHTML(value,project);return;}
      const all=value.suggestions;
      const filtered=all.filter(s=>s.state===active);
      body.innerHTML=`<div class="insight-line"><h3>改进建议</h3>${button('refresh','重新核对')}</div>
       <p class="insight-meta">${value.modules.length} 个授权片段 · ${value.papers} 篇正文${value.limited?' · 仅对照最近 30 篇':''} · 按术语匹配，采纳仅标记意向</p>
       ${value.invalid.length?`<p class="insight-note">有 ${value.invalid.length} 个授权已失效，请在项目档案中核对。</p>`:''}
       <div class="insight-actions"><select aria-label="选择已精读的论文"><option value="">从已提取的论文中选择</option></select>${button('link','关联并分析')}</div>
       <div class="insight-filters">${Object.entries(states).map(([id,label])=>`<button aria-pressed="${id===active}" data-filter="${id}">${label} ${all.filter(s=>s.state===id).length}</button>`).join('')}</div>
       ${filtered.map(s=>evidenceCard(s,value.brief)).join('')||`<p>${all.length?'此状态下没有建议。':!value.modules.length?'还没有可核验的代码。请在项目档案中授权当前版本的文件。':!value.papers?'先在论文中提取正文，再关联到这个项目。':'没有找到同时包含技术线索的代码和论文片段。可补充相关模块或另一篇论文。'}</p>
       <div class="insight-actions">${button('profile','项目档案')}<a href="/papers?project=${project.id}&item=${encodeURIComponent(item)}">查看关联论文 →</a></div>`}`;
      const select=body.querySelector('select');
      for(const paper of value.shelf||[]){
        const linked=value.linked.includes(paper.paper_id);
        const opt=new Option(paper.title+' · v'+paper.version+(linked?' · 已关联':''),paper.paper_id);
        opt.disabled=linked;select.add(opt);
      }
    }
    async function load(action='inspect',args={}){
      if(busy)return;
      if(action==='inspect')body.replaceChildren();
      busy=true;
      status('正在核对版本与授权…');
      try{
        const result=await call(action,args);
        if(action==='save')value.brief=result;
        if(action==='inspect'){
          value=result;
          if(key==='suggestions')value.shelf=(await api('/api/study-reader',{action:'shelf'})).items;
        }
        render();status(action==='save'?'已保存':'');
      }catch(error){
        if(action==='inspect')body.innerHTML=button('refresh','重新核对');
        status(error.message);
      }
      finally{busy=false;}
    }
    new MutationObserver(()=>{if(!target.hidden&&!target.querySelector('form:not([hidden])'))load();}).observe(target,{attributes:true,attributeFilter:['hidden']});
    target.onsubmit=e=>{
      e.preventDefault();
      load('save',{fields:Object.fromEntries(new FormData(e.target)),revision:value.brief.revision});
    };
    target.onclick=async e=>{
      const b=e.target.closest('button');if(!b||busy)return;
      const action=b.dataset.insightAction;
      if(b.dataset.filter){active=b.dataset.filter;render();return;}
      if(action==='refresh')return load();
      if(action==='edit'||action==='cancel'){
        const edit=action==='edit';
        body.querySelector('form').hidden=!edit;
        body.querySelector('dl').hidden=edit;
        body.querySelector('[data-insight-action="refresh"]').disabled=edit;
        if(edit)body.querySelector('textarea').focus();else render();
        return;
      }
      if(action==='files')return root.querySelector('[data-action="project-files"]')?.click();
      if(['experiments','profile'].includes(action))return root.querySelector('[data-project-panel="'+action+'"]').click();
      if(!action)return;
      const s=value.suggestions.find(x=>x.key===b.closest('[data-evidence]')?.dataset.evidence);
      if(action==='assess'&&s)return prepare(target,project,item,s,value.brief.fields);
      const paper_id=Number(body.querySelector('select')?.value);
      if(!s&&!paper_id)return status('请先选择一篇论文。');
      busy=true;b.disabled=true;
      try{
        await call(s?'review':'link',s?{paper_id:s.paper_id,key:s.key,state:action,previous:s.state}:{paper_id});
        active=s?action:'pending';
        busy=false;await load();
      }catch(error){status(error.message);}
      finally{busy=false;b.disabled=false;}
    };
  }
}

export async function readerMatch(root,api,paper_id,version,item){
  try{
    const data=await api(endpoint,{action:'inspect',paper_id,version,item});
    if(!data.project||!root.isConnected)return;
    const s=data.suggestions[0];
    const url='/projects?'+new URLSearchParams({project:data.project.id,item,panel:'suggestions'});
    root.innerHTML=`<div class="insight-line"><strong>${esc(data.project.name)}</strong><a href="${esc(url)}">项目建议 →</a></div>
      ${s?`<details><summary>${esc(s.topic)} · ${esc(s.path)} 第 ${s.line} 行</summary><code>${esc(s.code)}</code><p>${esc(s.quote)}</p><small>${esc(s.section)} · ${esc(s.metric)}</small></details>`:
      '<small>当前版本尚未找到同时有论文和代码依据的建议。</small>'}
      ${data.linked.includes(paper_id)?'':button('link','关联到此项目')}`;
    const link=root.querySelector('button');
    if(link)link.onclick=async()=>{
      link.disabled=true;
      try{await api(endpoint,{action:'link',paper_id,version,project_id:data.project.id});link.textContent='已关联';}
      catch(err){link.disabled=false;link.textContent=err.message;}
    };
  }catch(error){root.textContent=error.message;}
}
