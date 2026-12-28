import {escape as esc} from './markdown.mjs';

export function arxivURL(value) {
  const input = value.trim();
  const id = /^(?:arxiv:\s*)?(\d{4}\.\d{4,5}(?:v[1-9]\d*)?)$/i.exec(input)
    || /^https?:\/\/arxiv\.org\/(?:abs|pdf|html)\/(\d{4}\.\d{4,5}(?:v[1-9]\d*)?)(?:\.pdf)?\/?(?:[?#]\S*)?$/i.exec(input);
  return id ? 'https://arxiv.org/abs/' + id[1].toLowerCase() : '';
}

export function studyDraft(value, url) {
  url = arxivURL(url);
  if(!url) return value;
  const command = '精读 ' + url;
  if(!value.trim() || arxivURL(value) === url) return command;
  return value.split(/\s+/).includes(url) ? value : value + '\n' + command;
}

export function resultHTML(paper, index) {
  const url = arxivURL(paper.url);
  if(!url) return '';
  const byline = [paper.date, (paper.authors || []).join(', '), paper.cached ? '缓存' : ''].filter(Boolean);
  return '<article class="arxiv-result"><div class="paper-byline">' + esc(byline.join('  ·  ')) +
    '</div><h3><a href="' + url + '" target="_blank" rel="noopener noreferrer">' + esc(paper.title) + ' ↗</a></h3>' +
    '<p lang="en">' + esc(paper.abstract || '暂无摘要') + '</p><footer>' +
    (paper.abstract ? '<button type="button" class="subtle" data-expand aria-expanded="false">展开摘要</button>' : '') +
    '<button type="button" data-reader="' + index + '">保存并精读</button>' +
    '<button type="button" class="study-button" data-study="' + index + '">加入对话精读 →</button></footer></article>';
}

export function initializeArxiv({api, choose, current}) {
  const dialog = document.createElement('dialog');
  dialog.className = 'arxiv-picker';
  dialog.setAttribute('aria-labelledby', 'arxiv-title');
  dialog.innerHTML = '<header><h2 id="arxiv-title">在 arXiv 找论文</h2><button type="button" aria-label="关闭论文检索" class="icon-button">×</button></header>' +
    '<form><input type="search" aria-label="检索 arXiv" placeholder="标题、关键词、au:作者、链接或编号" maxlength="240" required autocomplete="off" autofocus>' +
    '<button class="primary" type="submit">查找</button></form>' +
    '<label><input type="checkbox" data-fallback> arXiv 无结果或不可用时，将关键词发往 Hugging Face 查找</label>' +
    '<div class="arxiv-feedback" role="status"></div><div class="arxiv-results"></div>';
  document.body.append(dialog);
  const form = dialog.querySelector('form'), input = form.querySelector('input');
  const button = form.querySelector('button'), status = dialog.querySelector('[role=status]');
  const results = dialog.querySelector('.arxiv-results');
  let papers = [], revision = 0, owner;
  function reset() {
    revision++;
    button.disabled = false;
    button.textContent = '查找';
    results.replaceChildren();
    papers = [];
    status.textContent = '试试 Attention Is All You Need 或 1706.03762';
  }
  dialog.querySelector('header button').onclick = () => dialog.close();
  input.oninput = reset;
  dialog.onclose = () => { revision++; if(!dialog.open && button.disabled) reset(); };
  form.addEventListener('submit', async event => {
    event.preventDefault();
    if(button.disabled || !input.value.trim()) {input.focus(); return;}
    reset();
    const version = revision;
    status.textContent = '正在查询 arXiv…';
    button.disabled = true;
    button.textContent = '查询中';
    try {
      const data = await api('/api/arxiv-papers', {query:arxivURL(input.value) || input.value.trim(),
        allow_fallback:dialog.querySelector('[data-fallback]').checked});
      if(version !== revision || !dialog.open) return;
      papers = data.papers;
      const fallbackLabel = data.fallback?.status === 'ok' ?
        (data.fallback.primary === 'no_matches' ? 'Hugging Face 索引 · ' : 'arXiv 暂未返回 · Hugging Face 索引 · ') : '';
      const label = data.mock ? '离线演示 · 示例数据 · ' : fallbackLabel;
      status.textContent = label + (papers.length ? '显示 ' + papers.length + ' 篇  ·  选中后在对话中确认发送' : '没有匹配的论文，试试英文关键词或检查编号。');
      results.innerHTML = papers.map(resultHTML).join('');
      results.scrollTop = 0;
      for(const article of results.children) {
        const text = article.querySelector('p');
        const toggle = article.querySelector('[data-expand]');
        if(toggle) toggle.hidden = text.scrollHeight <= text.clientHeight;
      }
    } catch(error) {
      if(version === revision) status.textContent = error.data?.error || '未能完成检索，请稍后重试。';
    } finally {
      if(version === revision) {button.disabled = false; button.textContent = '查找';}
    }
  });
  results.onclick = async event => {
    const reader=event.target.closest('[data-reader]');
    if(reader){
      const url=arxivURL(papers[Number(reader.dataset.reader)]?.url || '');
      if(!url || owner!==current())return;
      const token=++revision;
      reader.disabled=true;
      status.textContent='正在从 arXiv 提取正文，关闭窗口后仍会保存到论文库…';
      try{
        const result=await api('/api/study-reader',{action:'fetch',url});
        if(token===revision && dialog.open && owner===current())
          location.assign('/papers?'+new URLSearchParams({item:owner,paper:result.paper_id,reader:1}));
      }catch(e){if(token===revision)status.textContent=e.data?.error||'未能提取论文';}
      finally{reader.disabled=false;}
      return;
    }
    const toggle = event.target.closest('[data-expand]');
    if(toggle) {
      const open = toggle.closest('article').classList.toggle('expanded');
      toggle.textContent = open ? '收起摘要' : '展开摘要';
      toggle.setAttribute('aria-expanded', String(open));
    }
    const item = event.target.closest('[data-study]');
    if(!item) return;
    if(current() !== owner) {dialog.close(); return;}
    const url = arxivURL(papers[Number(item.dataset.study)]?.url || '');
    if(!url) return;
    dialog.close();
    choose(url);
  };
  document.querySelectorAll('[data-arxiv]').forEach(trigger => {
    trigger.onclick = () => {
      if(owner === undefined || owner !== current()) {input.value = ''; reset();}
      owner = current();
      dialog.showModal();
      input.select();
    };
  });
}
