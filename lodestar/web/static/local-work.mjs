import { artifactOpenLink } from './actions.mjs';
import { escape as esc } from './markdown.mjs';

const statusNames={pending:'等待确认',approved:'已批准',running:'执行中',completed:'已完成',error:'失败',rejected:'已拒绝',cancelled:'已停止',expired:'确认已过期',interrupted:'已中断',timeout:'已超时',output_limit:'输出超限',applied:'已保存',reverted:'已撤销',uncertain:'需核对文件',ready:'可下载'};
const name=s=>statusNames[s]||s;
const button=(text,attrs='',primary=false)=>`<button type="button" class="${primary?'primary':'subtle'}" ${attrs}>${text}</button>`;
const idAttr=(key,id)=>`data-${key}="${esc(id)}"`;
export function artifactCard(a){
  if(a.status && a.status!=='ready')return `<div class="local-row"><span>${esc(a.name)}</span><small>${esc(name(a.status))}</small></div>`;
  const url='/api/local-artifact?id='+encodeURIComponent(a.id);
  return `<div class="local-row local-artifact"><span class="local-format">${esc((a.kind||a.format||'file').toUpperCase())}</span><div><strong>${esc(a.name)}</strong>${a.path&&a.path!==a.name?`<small>${esc(a.path)}</small>`:''}</div>${artifactOpenLink(a)}${button('在此预览',idAttr('local-artifact',a.id))}<a class="local-download" href="${url}" download>下载</a></div>`;
}
export function diffHTML(text) {
  return text.split('\n').map((line,i)=>{
    const kind=i<2?'file':line.startsWith('@@')?'range':line.startsWith('+')?'add':line.startsWith('-')?'del':'same';
    return `<span class="diff-${kind}">${esc(line)}</span>`;
  }).join('\n');
}

export function reviewHTML(review) {
  if(!review)return '';
  const {path,root,reason,quote,diff,syntax,check,command,id}=review;
  return `<section class="code-review" aria-label="审阅代码差异">
    <header><strong>审阅改动</strong><code>${esc(path)}</code><button type="button" class="subtle" data-review-expand>放大差异</button></header>
    <small>${esc(root)}</small>
    <p>${esc(reason)}</p>
    ${quote?`<blockquote>参考文本 · ${esc(quote)}</blockquote>`:'<small>未附逐字引用，请核对方法的适用条件。</small>'}
    <pre class="diff-view" tabindex="0" aria-label="文件差异">${diffHTML(diff)}</pre>
    <p><b>验证标准</b>　${esc(check)}</p>
    ${syntax?`<small>${esc(syntax)} · 尚未实测</small>`:''}
    ${command?`<p>修改前后各请求一次命令许可。基线未通过时保留原文件。</p><pre>${esc(command)}</pre>`:'<p>本次未提供对照命令，应用后仍需验证。</p>'}
    <footer>${button('拒绝',idAttr('review-reject',id))}${button(command?'同意改动，先测基线':'应用改动',idAttr('review-approve',id),true)}</footer>
  </section>`;
}

export function initializeLocalWork({api,getContext,notify}){
  const trigger=document.querySelector('#local-work');
  const approval=document.createElement('section');approval.id='local-command-requests';approval.hidden=true;approval.setAttribute('aria-label','待确认命令');
  document.querySelector('#composer').before(approval);
  const expanded=document.createElement('dialog');
  expanded.className='local-dialog expanded-review';
  expanded.setAttribute('aria-label','代码差异');
  document.body.append(expanded);
  approval.addEventListener('click',event=>{
    if(!event.target.closest('[data-review-expand]')||!data?.review)return;
    const review=data.review;
    expanded.innerHTML=`<header><strong>${esc(review.path)}</strong><form method="dialog"><button class="subtle" autofocus>返回审阅</button></form></header>
      <pre class="diff-view" tabindex="0">${diffHTML(review.diff)}</pre>`;
    expanded.showModal();
  });
  const dialog=document.createElement('dialog');dialog.className='local-dialog';dialog.id='local-dialog';
  dialog.innerHTML=`<header><div><h2>文件与工作目录</h2></div>${button('关闭','data-local-close aria-label="关闭本地工作"')}</header><nav aria-label="本地工作视图">${[['artifacts','生成文件'],['files','工作目录'],['changes','文件改动'],['commands','命令记录']].map(([key,label])=>button(label,`data-local-tab="${key}"`)).join('')}</nav><p class="local-error" role="alert" hidden></p><div class="local-panel"></div>`;
  document.body.append(dialog);
  let data=null,currentItem='',tab='artifacts',folder='',selection=null,poll=null,loading=false,disposed=0;
  const panel=dialog.querySelector('.local-panel'),error=dialog.querySelector('.local-error');
  const item=()=>getContext().itemId;
  const query=extra=>'item='+encodeURIComponent(currentItem)+(extra?'&'+extra:'');
  const fail=e=>{error.textContent=e.message;error.hidden=false;notify(e.message);};
  const clear=()=>{error.hidden=true;};
  function nav(){dialog.querySelectorAll('[data-local-tab]').forEach(el=>{el.classList.toggle('active',el.dataset.localTab===tab);el.setAttribute('aria-current',el.dataset.localTab===tab?'page':'false');});}
  function commandsHTML(rows){return rows.length?rows.map(c=>`<article class="local-command"><div class="local-row"><strong>${esc(c.purpose)}</strong><small>${esc(name(c.status))}${c.exit_code!==null&&c.exit_code!==undefined?' · 退出码 '+esc(c.exit_code):''}</small></div><pre>${esc(c.command)}</pre><small>目录：${esc(c.root||'')}${c.cwd?' / '+esc(c.cwd):''} · 最长 ${esc(c.timeout||60)} 秒</small><div class="local-command-actions">${c.status==='pending'?button('批准并运行',idAttr('local-approve',c.id),true)+button('拒绝',idAttr('local-reject',c.id)):''}${['running','approved'].includes(c.status)?button('停止命令',idAttr('local-cancel-command',c.id)):''}${button('查看输出',idAttr('local-command',c.id))}</div></article>`).join(''):'<p class="local-empty">命令需要你逐次确认后才会运行。</p>';}
  function renderApproval(){
    const rows=(data?.commands||[]).filter(c=>['pending','approved','running'].includes(c.status));
    if(data?.review && approval.dataset.review===data.review.id)return;
    if(expanded.open)expanded.close();
    approval.dataset.review=data?.review?.id||'';
    const markup=data?.review?reviewHTML(data.review):rows.length?`<details open><summary>${rows.some(c=>c.status==='pending')?'lolo 想运行一条命令':'命令执行中'}</summary><p class="local-command-notice">批准后会在你的电脑上执行，可访问目录外的文件和网络。请核对下面的完整命令。</p>${commandsHTML(rows)}</details>`:'';
    // Leave focused controls intact during polling.
    if(approval.dataset.markup!==markup){approval.innerHTML=markup;approval.dataset.markup=markup;approval.scrollTop=0;}
    approval.hidden=!markup;
    approval.classList.toggle('has-review',!!data?.review);
  }
  function heading(){
    const work=data?.workspace;
    return `<section class="local-connection"><div class="local-row"><div><strong>${work?esc(work.root):'选择一个工作目录'}</strong><small>${work?(work.mode==='write'?'允许读取和修改':'只读'):'连接后，lolo 可以按需查看代码和文件。'}</small></div>${button(work?'更换或断开':'连接目录','data-local-connect',!work)}</div></section>`;
  }
  function render(){
    nav();if(selection)return;
    if(!data){panel.innerHTML='<p class="local-empty">正在读取…</p>';return;}
    if(tab==='files'){
      panel.innerHTML=heading()+(data.workspace?`<div class="local-file-toolbar">${button('根目录','data-local-folder=""')}<span>${esc(folder||'/')}</span>${folder?button('上一级',idAttr('local-folder',folder.split('/').slice(0,-1).join('/'))):''}${button('刷新','data-local-refresh')}<form id="local-search-form"><label class="sr-only" for="local-search">搜索文件内容</label><input id="local-search" placeholder="搜索文件内容" maxlength="200" required><button type="submit" class="subtle">搜索</button></form></div><div id="local-file-list" aria-live="polite">正在读取…</div>`:'<p class="local-empty">尚未连接工作目录。</p>');
      if(data.workspace)loadFiles();
    }else if(tab==='changes'){
      panel.innerHTML='<p class="local-caption">文件改动可撤销；命令改动需在项目中检查。</p>'+(data.changes.length?data.changes.map(c=>`<div class="local-row"><div><strong>${esc(c.path)}</strong><small>${esc(({create:'新建',modify:'修改',remove:'移除'})[c.operation]||c.operation)} · ${esc(name(c.status))}</small></div>${button('查看差异',idAttr('local-change',c.id))}</div>`).join(''):'<p class="local-empty">还没有文件改动。</p>');
    }else if(tab==='artifacts'){
      panel.innerHTML=data.artifacts.length?data.artifacts.map(artifactCard).join(''):'<p class="local-empty">暂无生成文件。</p>';
    }else panel.innerHTML='<p class="local-caption">只执行你批准的命令。重启服务后，未完成命令不会自动重放。</p>'+commandsHTML(data.commands);
  }
  async function loadFiles(){
    const mine=currentItem,dir=folder;
    try{
      const result=await api('/api/local-files?'+query('depth=1&path='+encodeURIComponent(folder)));
      if(mine!==currentItem||dir!==folder||selection||tab!=='files')return;
      const list=panel.querySelector('#local-file-list');if(!list)return;
      list.innerHTML=result.entries.map(f=>`<button type="button" class="local-file" ${idAttr(f.kind==='directory'?'local-folder':'local-file',f.path)}><span aria-hidden="true">${f.kind==='directory'?'▱':'▤'}</span><span>${esc(f.path.split('/').at(-1))}</span>${f.size!==null?`<small>${Math.ceil(f.size/1024)} KB</small>`:''}</button>`).join('')+(result.truncated?'<p class="local-caption">列表已截断，请进入子目录查看。</p>':'')||'<p class="local-empty">目录为空，或只有已排除的文件。</p>';
    }catch(e){fail(e);}
  }
  let refreshId=0;
  async function refresh({force=false}={}){
    if(loading&&!force)return;loading=true;const mine=currentItem,epoch=disposed,ticket=++refreshId;
    try{
      const next=await api('/api/local-work?item='+encodeURIComponent(mine));
      if(mine!==currentItem||epoch!==disposed||ticket!==refreshId)return;
      const changed=dialog.open && JSON.stringify(next)!==JSON.stringify(data);data=next;
      const mode=data.workspace?.mode==='write'?'可修改':'只读';
      trigger.title=data.workspace?mode+' · '+data.workspace.root:'工作目录与产物';
      trigger.querySelector('span').textContent=data.workspace?'文件 · '+mode:'文件';
      trigger.setAttribute('aria-label',data.workspace?'工作目录与产物 · '+mode:'工作目录与产物');
      trigger.classList.toggle('is-connected',!!data.workspace);
      renderApproval();
      if(dialog.open&&changed&&!selection&&tab!=='files')render();
    }catch(e){if(ticket===refreshId&&dialog.open)fail(e);}finally{if(ticket===refreshId)loading=false;}
  }
  async function open(view='artifacts'){
    tab=view;selection=null;clear();if(!dialog.open)dialog.showModal();nav();
    panel.innerHTML='<p class="local-empty">正在读取…</p>';await refresh({force:true});render();schedule();
  }
  function schedule(){
    if(poll!==null)return;
    poll=setTimeout(async()=>{
      poll=null;
      const context=getContext();if(context.itemId!==currentItem)update();
      await refresh();if(dialog.open||context.active||data?.commands.some(c=>['pending','approved','running'].includes(c.status)))schedule();
    },1500);
  }
  function update(){
    const context=getContext();
    if(currentItem!==context.itemId){disposed++;currentItem=context.itemId;data=null;folder='';selection=null;approval.hidden=true;approval.innerHTML='';approval.dataset.markup='';approval.dataset.review='';if(dialog.open)dialog.close();if(expanded.open)expanded.close();refresh({force:true});}
    if(context.active||dialog.open)schedule();
  }
  function connect(){
    selection='connect';const work=data?.workspace;
    panel.innerHTML=`<form id="local-connect-form"><label for="local-root">本地目录的完整路径</label><input id="local-root" value="${esc(work?.root||'')}" placeholder="例如 D:\\Projects\\my-project" maxlength="1000" required autocomplete="off"><label for="local-mode">允许 lolo</label><select id="local-mode"><option value="read" ${work?.mode==='read'?'selected':''}>读取文件</option><option value="write" ${work?.mode==='write'?'selected':''}>读取和修改文件</option></select><p class="local-caption">授权仅用于当前对话。lolo 按需读取的内容会发送给当前模型；请避开含敏感资料的目录。命令仍需逐次确认。</p><p class="local-caption">排除凭据文件、依赖目录和符号链接。生成的产物保存在工作目录的 artifacts 文件夹；未允许修改时使用默认产物目录。</p><div class="local-footer"><button type="submit" class="primary">保存目录授权</button>${button('返回','data-local-back')}${work?button('断开目录','data-local-disconnect'):''}</div></form>`;
    panel.querySelector('input').focus();
  }
  async function file(path){
    const result=await api('/api/local-file?'+query('path='+encodeURIComponent(path)+'&lines=1000'));
    selection={type:'file',...result};
    panel.innerHTML=`<div class="local-row"><h3>${esc(path)}</h3>${button('返回','data-local-back')}</div>${result.truncated?'<p class="local-caption">显示部分内容，请让 lolo 按行读取后精确修改。</p>':''}<pre class="local-file-content">${esc(result.content)}</pre>${result.editable&&!result.truncated&&data.workspace?.mode==='write'?button('编辑文件','data-local-edit'):''}`;
  }
  async function change(id){
    const c=await api('/api/local-change?'+query('id='+encodeURIComponent(id)));selection={type:'change',...c};
    panel.innerHTML=`<div class="local-row"><h3>${esc(c.path)}</h3>${button('返回','data-local-back')}</div><p class="local-caption">${esc(name(c.status))}${c.error?' · '+esc(c.error):''}</p><pre class="local-diff diff-view">${diffHTML(c.diff||'该操作没有文本差异。')}</pre>${c.status==='applied'?button('撤销这次改动',idAttr('local-undo',id)):''}`;
  }
  async function artifact(id){
    selection={type:'artifact',id};const a=data.artifacts.find(a=>a.id===id)||await api('/api/local-artifact-info?'+query('id='+encodeURIComponent(id)));if(!a||a.status!=='ready')throw new Error('产物不存在或已撤销');
    const review=await api('/api/artifact-review?'+query('id='+encodeURIComponent(id)));
    if(!dialog.open||selection?.id!==id)return;
    const checks=`<details class="artifact-review"><summary>${review.status==='attention'?'文件检查有待处理项':'文件检查'}${review.warnings.length?' · '+review.warnings.length+' 项':''}</summary><ul>${review.checks.map(check=>`<li>${esc(check.label)} · ${check.status==='passed'?'通过':'需核对'}</li>`).join('')}${review.warnings.map(warning=>`<li>${esc(warning.message)}</li>`).join('')}</ul><p>未验收：${review.unverified.map(esc).join('、')}</p></details>`;
    panel.innerHTML=`<div class="local-row"><h3>${esc(a.name)}</h3>${artifactOpenLink(a)}<a class="local-download" href="/api/local-artifact?id=${encodeURIComponent(id)}" download>下载</a>${button('返回','data-local-back')}</div>${a.kind==='docx'?'<p class="local-caption">此处预览文字，完整排版请下载 Word 查看。</p>':''}${checks}<iframe class="local-preview" title="${esc(a.name)}预览" sandbox="allow-scripts" referrerpolicy="no-referrer" src="/local-preview?id=${encodeURIComponent(id)}"></iframe>`;
  }
  async function command(id){
    const c=await api('/api/local-command?'+query('id='+encodeURIComponent(id)));selection={type:'command',...c};
    panel.innerHTML=`<div class="local-row"><h3>${esc(name(c.status))}${c.exit_code!==null?' · 退出码 '+esc(c.exit_code):''}</h3>${button('返回','data-local-back')}</div><pre>${esc(c.command)}</pre><small>目录：${esc(c.root)}${c.cwd?' / '+esc(c.cwd):''}</small>${c.error?`<p class="local-error">${esc(c.error)}</p>`:''}<pre class="local-output">${esc(c.output||(['pending','approved'].includes(c.status)?'命令尚未执行。':'暂无输出。'))}</pre>${c.truncated?'<p class="local-caption">输出已截断。</p>':''}${button('刷新输出',idAttr('local-command',id))}${['pending','approved','running'].includes(c.status)?button('停止命令',idAttr('local-cancel-command',id)):''}`;
  }
  async function mutation(path,body){const result=await api(path,{item:currentItem,...body});await refresh({force:true});return result;}
  document.addEventListener('click',async event=>{
    const el=event.target.closest('button,a');if(!el)return;
    if(el.dataset.reviewApprove||el.dataset.reviewReject){
      const id=el.dataset.reviewApprove||el.dataset.reviewReject;
      if(item()!==currentItem||data?.review?.id!==id)return;
      const controls=approval.querySelectorAll('button');
      controls.forEach(b=>b.disabled=true);
      try{
        await mutation('/api/local-review',{id,approve:!!el.dataset.reviewApprove});
        notify(el.dataset.reviewApprove?'已确认，正在核对文件版本':'已拒绝，文件未改动');
      }catch(e){notify(e.message);await refresh({force:true});}
      finally{controls.forEach(b=>b.disabled=false);}
      return;
    }
    if(!el.matches('[data-local-change],[data-local-artifact],[data-local-command],[data-local-approve],[data-local-reject],[data-local-cancel-command],[data-local-close],[data-local-tab],[data-local-connect],[data-local-folder],[data-local-file],[data-local-refresh],[data-local-back],[data-local-disconnect],[data-local-edit],[data-local-save],[data-local-undo]'))return;
    event.preventDefault();clear();
    try{
      if(el.hasAttribute('data-local-close')){dialog.close();return;}
      if(el.dataset.localTab){tab=el.dataset.localTab;selection=null;render();return;}
      if(el.hasAttribute('data-local-connect')){connect();return;}
      if(el.hasAttribute('data-local-back')){selection=null;render();return;}
      if(el.hasAttribute('data-local-folder')){folder=el.dataset.localFolder;selection=null;render();return;}
      if(el.hasAttribute('data-local-refresh')){await refresh({force:true});render();return;}
      if(el.hasAttribute('data-local-file')){await file(el.dataset.localFile);return;}
      if(el.dataset.localChange){if(!dialog.open)await open('changes');await change(el.dataset.localChange);return;}
      if(el.dataset.localArtifact){if(!dialog.open)await open('artifacts');await artifact(el.dataset.localArtifact);return;}
      if(el.dataset.localCommand){if(!dialog.open)await open('commands');await command(el.dataset.localCommand);return;}
      if(el.hasAttribute('data-local-edit')){
        const c=selection;panel.innerHTML=`<div class="local-row"><h3>${esc(c.path)}</h3>${button('取消','data-local-back')}</div><label class="sr-only" for="local-editor">文件内容</label><textarea id="local-editor" spellcheck="false"></textarea><div class="local-footer">${button('保存修改','data-local-save',true)}</div>`;panel.querySelector('textarea').value=c.content;return;
      }
      el.disabled=true;
      if(el.hasAttribute('data-local-save')){await mutation('/api/local-file',{path:selection.path,content:panel.querySelector('textarea').value,base_digest:selection.digest});notify('文件已保存');selection=null;tab='changes';render();}
      else if(el.dataset.localUndo){await mutation('/api/local-undo',{id:el.dataset.localUndo});notify('已撤销');await change(el.dataset.localUndo);}
      else if(el.hasAttribute('data-local-disconnect')){await mutation('/api/local-workspace',{action:'disconnect',revision:data.workspace?.revision});selection=null;render();}
      else if(el.dataset.localApprove||el.dataset.localReject){await mutation('/api/local-command-decision',{id:el.dataset.localApprove||el.dataset.localReject,approve:!!el.dataset.localApprove});notify(el.dataset.localApprove?'已批准，lolo 会接着完成':'已拒绝命令');if(dialog.open&&!selection)render();}
      else if(el.dataset.localCancelCommand){await mutation('/api/local-command-cancel',{id:el.dataset.localCancelCommand});notify('正在停止命令');if(selection?.type==='command')await command(el.dataset.localCancelCommand);else if(dialog.open)render();}
    }catch(e){fail(e);}finally{if(el.isConnected)el.disabled=false;}
  });
  dialog.addEventListener('submit',async event=>{
    event.preventDefault();clear();const form=event.target,submit=form.querySelector('[type=submit]');if(submit)submit.disabled=true;
    try{
      if(form.id==='local-connect-form'){
        await mutation('/api/local-workspace',{path:panel.querySelector('#local-root').value.trim(),mode:panel.querySelector('#local-mode').value,revision:data.workspace?.revision});selection=null;folder='';render();notify('工作目录已连接');
      }else if(form.id==='local-search-form'){
        const result=await api('/api/local-search?'+query('query='+encodeURIComponent(panel.querySelector('#local-search').value)+'&path='+encodeURIComponent(folder)));
        const list=panel.querySelector('#local-file-list');list.innerHTML=result.matches.map(m=>`<button type="button" class="local-search-match" ${idAttr('local-file',m.path)}><strong>${esc(m.path)}:${m.line}</strong><code>${esc(m.text)}</code></button>`).join('')||'<p class="local-empty">没有匹配结果。</p>';if(result.truncated)list.insertAdjacentHTML('beforeend','<p class="local-caption">搜索结果已截断。</p>');
      }
    }catch(e){fail(e);}finally{if(submit?.isConnected)submit.disabled=false;}
  });
  dialog.addEventListener('close',()=>{selection=null;trigger.focus();});
  trigger.addEventListener('click',()=>open().catch(fail));
  update();return {update,open,refresh};
}
