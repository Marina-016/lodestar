import {learningDate, paperAssessment, paperMastery, readingStates} from './paper-study.mjs';
import { escape as esc, safeUrl } from './markdown.mjs';
export {paperDetail} from './paper-detail.mjs';
export const scopes = {personal:'个人',project:'项目',task:'任务'};
export const projectStatuses = {active:'进行中',paused:'已暂停',archived:'已归档',idea:'构想中'};
const memoryTiers = {session:'短期',durable:'长期'};
const memoryPriorities = {P0:'P0 核心',P1:'P1 参考',P2:'P2 临时'};
const memoryKinds = {preference:'偏好',fact:'事实',claim:'主张',reference:'参考',note:'备注'};
const memoryStatuses = {active:'已启用',stale:'待核实',disabled:'已停用',archived:'已归档'};
export function stamp(value) {
  if (!value) return '';
  const iso = value.includes('T') ? value : value.replace(' ','T')+'Z';
  const date = new Date(iso);
  return esc(Number.isNaN(date.getTime()) ? value : new Intl.DateTimeFormat('zh-CN',{
    year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',hour12:false,
  }).format(date));
}
function age(value) {
  if (!value) return '';
  const start = new Date(`${value.slice(0,10)}T00:00:00Z`);
  if (Number.isNaN(start.getTime())) return '';
  return Math.max(0, Math.floor((Date.now() - start.getTime()) / 86400000));
}
function dateLabel(n) {
  if (n.reference_date) return `资料 ${n.reference_date} · ${age(n.reference_date)} 天前`;
  return n.created_at ? `记录 ${stamp(n.created_at)}` : '';
}
export function noteRow(n, selected) {
  return `<button class="library-row ${selected === n.id ? 'selected' : ''}" data-entry="${esc(n.id)}" aria-pressed="${selected === n.id}"><span class="row-text">${esc(n.content)}</span><span class="row-meta"><span>${scopes[n.scope] || '未知范围'}${n.project_name || n.task_name ? ' · '+esc(n.project_name || n.task_name) : ''}</span><span>${esc(memoryPriorities[n.priority] || 'P1 参考')} · ${esc(memoryTiers[n.tier] || '长期')} · ${esc(memoryStatuses[n.status] || n.status)}</span>${dateLabel(n) ? `<span>${dateLabel(n)}</span>` : ''}</span></button>`;
}
export function projectRow(p, selected) {
  return `<button class="library-row ${selected === p.id ? 'selected' : ''}" data-project="${Number(p.id)}" aria-pressed="${selected === p.id}"><strong>${esc(p.name)}</strong><span class="row-text secondary-copy">${esc(p.description || '还没有项目说明')}</span><span class="row-meta"><span>${projectStatuses[p.status] || '未知状态'} · ${Number(p.memory_count)} 条项目记忆</span><span>${p.local_vault ? (p.local_vault.kind==='obsidian'?'Obsidian Vault':'本地笔记') : p.has_workspace ? 'Git 工作区' : p.repository ? '待建立工作区' : '手动项目'}</span></span></button>`;
}
export function paperRow(p, selected, {links=false}={}) {
  const status = p.study?.status;
  const rating = paperMastery(p);
  const question=p.questioned_topic;
  const keywords = (p.keywords || []).slice(0,3).join(' · ');
  const active = selected === p.id;
  const rowClass = `library-row paper-row${active ? ' selected' : ''}`;
  const day = learningDate(p.studied_at);
  const studied = day ? `<time datetime="${esc(p.studied_at)}">${esc(day)}</time>` : '—';
  const published = p.publication;
  const publicationLabel = published?.kind==='preprint' ? 'arXiv 首投' : published?.kind==='year' ? '仅年份' : '';
  const content = `<span class="paper-list-main"><strong>${esc(p.title)}</strong>${keywords ? `<span class="paper-list-keywords" title="${esc(keywords)}">${esc(keywords)}</span>` : ''}${question?`<span class="paper-list-question">待厘清 · ${esc(question.topic)}</span>`:''}</span>
    <span class="paper-list-date paper-list-studied"><span class="paper-list-date-label sr-only">最近学习</span>${studied}</span>
    <span class="paper-list-date paper-list-release"><span class="paper-list-date-label sr-only">发表日期</span>${published ? `<time datetime="${esc(published.date)}">${esc(published.date)}</time>` : '—'}${publicationLabel ? `<small>${publicationLabel}</small>` : ''}</span>
    ${p.study ? `<span class="paper-list-tag paper-list-reading" data-progress="${esc(status || '')}"><span class="sr-only">学习状态：</span>${esc(readingStates[status] || '待整理')}</span>
    <span class="paper-list-tag paper-list-mastery" data-rated="${rating.rated}" title="${esc(paperAssessment(p))}"><span class="sr-only">掌握程度：</span>${esc(rating.label)}</span>` : ''}`;
  return links
    ? `<a class="${rowClass}" href="/papers?paper=${Number(p.id)}${question?`&amp;topic=${Number(question.id)}&amp;review=1`:''}">${content}</a>`
    : `<button type="button" class="${rowClass}" data-paper="${Number(p.id)}"${question?` data-topic="${Number(question.id)}"`: ''} aria-pressed="${active}">${content}</button>`;
}
export function paperList(papers, selected, options) {
  return `<div class="paper-list"><div class="paper-list-head" aria-hidden="true"><span>论文标题</span><span>最近学习</span><span>发表日期</span><span>学习状态</span><span>掌握程度</span></div>
    <ul class="paper-list-rows" role="list" aria-label="论文列表">${papers.map(p=>`<li>${paperRow(p,selected,options)}</li>`).join('')}</ul></div>`;
}
export function noteDetail(n, history) {
  const origin = n.source === 'conversation' ? '来自对话' : n.source === 'legacy' ? '旧记录保留' : '手动保存';
  const sources = history.sources || (history.source ? [history.source] : []);
  const sourceLinks = sources.length ? `<section class="detail-section"><h3>可回溯来源</h3><p class="fineprint">记忆是检索线索，不替代原始对话证据。打开来源会定位到相应消息。</p>${sources.map(s=>`<a class="related-task" href="/?item=${encodeURIComponent(s.item_id)}&amp;message=${Number(s.message_id)}">${s.relation === 'primary' ? '主锚点' : '补充'} · ${esc(s.item_name || s.item_id)} · ${esc(s.role === 'user' ? '用户' : '助手')}消息 #${Number(s.message_id)} ↗</a>`).join('')}${history.source_context?.messages?.length ? `<details class="revision-entry"><summary>查看有界原文上下文 · ${history.source_context.messages.length} 条</summary>${history.source_context.messages.map(m=>`<p class="memory-body"><strong>${esc(m.role === 'user' ? '用户' : '助手')} · #${Number(m.id)}</strong>\n${esc(m.content)}${m.truncated ? '\n[该消息已截断]' : ''}</p>`).join('')}</details>` : ''}</section>` : '<p class="fineprint">这条手动记忆尚未关联对话来源。</p>';
  const schedules = [n.expires_at ? `短期到期：${stamp(n.expires_at)}` : '', n.stale_after ? `待核实：${stamp(n.stale_after)}` : '', n.archive_after ? `归档：${stamp(n.archive_after)}` : ''].filter(Boolean);
  const dates = [n.created_at ? `记录于：${stamp(n.created_at)}` : '', n.reference_date ? `资料日期：${esc(n.reference_date)}（${age(n.reference_date)} 天前）` : ''].filter(Boolean);
  const cueRule = n.kind === 'reference' ? '<p class="fineprint">该资料在对话中仅作检索线索；遇到架构或事实细节，系统会优先回到对话锚点或链接核验，不会把这段摘要当作证据。</p>' : '';
  return `<div class="detail-heading"><span class="eyebrow">${scopes[n.scope]} · ${origin}</span><h2>这条记忆</h2></div><p class="memory-body">${esc(n.content)}</p><div class="memory-tags"><i>${esc(memoryTiers[n.tier] || n.tier)}</i><i>${esc(memoryPriorities[n.priority] || n.priority)}</i><i>${esc(memoryKinds[n.kind] || n.kind)}</i><i>${esc(memoryStatuses[n.status] || n.status)}</i></div><div class="row-meta">${n.revision > 1 ? `<span>已修改 ${Number(n.revision)-1} 次</span>` : ''}<span>最近更新：${stamp(n.updated_at)}</span>${n.last_accessed_at ? `<span>最近带入：${stamp(n.last_accessed_at)}</span>` : ''}</div>${dates.length ? `<p class="fineprint">${dates.join(' · ')}</p>` : ''}${schedules.length ? `<p class="fineprint">${esc(schedules.join(' · '))}</p>` : ''}${cueRule}${sourceLinks}<div class="library-actions detail-actions"><button class="secondary" data-action="edit-note">编辑</button><button class="secondary" data-action="toggle-note">${n.status === 'active' ? '停用' : '恢复'}</button><button class="subtle danger-action" data-action="forget-note">遗忘</button></div><section class="detail-section"><h3>内容修订</h3><p class="fineprint">保留内容修改的来历；停用不删除，遗忘会清除该条修订正文。旧版修订没有完整的范围或状态快照。</p>${history.revisions.map(r=>`<details class="revision-entry"><summary>修订 ${Number(r.revision)} <span>${stamp(r.created_at)}</span></summary><p class="memory-body">${esc(r.content || '正文已清除')}</p></details>`).join('')}${history.truncated ? '<p class="fineprint">仅显示最近 40 次内容修订。</p>' : ''}</section>`;
}
export function projectDetail(p, itemName) {
  const r = p.repository, w = p.workspace;
  const remote = r && safeUrl(r.repository);
  const experiments=p.experiments||[],changes=p.changes||[];
  const activity=`<section data-project-view="experiments" hidden><h3>最近实验</h3>
    ${experiments.map(e=>`<a class="related-task" href="/research?project=${p.id}&amp;paper=${e.recommendation}">${esc(e.title||e.paper_key)} · ${stamp(e.created_at)} ↗</a>`).join('')||'<p class="fineprint">还没有已记录的论文实验。</p>'}
    <a class="text-link" href="/research?project=${p.id}">查看候选论文与验证记录 ↗</a></section>
    <section data-project-view="changes" hidden><h3>当前关联任务的最近文件变更</h3>
    ${changes.map(c=>`<a class="related-task" href="/?item=${encodeURIComponent(c.item_id)}">${esc(c.path)} · ${esc(c.status)} · ${stamp(c.created_at)} ↗</a>`).join('')||'<p class="fineprint">关联任务还没有文件变更。</p>'}
    ${w?.commits?.length?'<h3>本地 Git 提交</h3>'+w.commits.map(c=>`<div class="commit-row"><code>${esc(c.sha.slice(0,8))}</code><span>${esc(c.subject)}</span></div>`).join(''):''}</section>`;
  const sections=`<div class="project-sections">
    <button data-project-panel="overview" aria-pressed="true">概览</button>
    <button data-project-panel="profile" aria-pressed="false">项目档案</button>
    <button data-project-panel="suggestions" aria-pressed="false">改进建议</button>
    <a href="/papers?project=${p.id}">关联论文</a>
    <button data-project-panel="experiments" aria-pressed="false">实验</button>
    <button data-project-panel="changes" aria-pressed="false">变更记录</button>
  </div>`;
  return `<div class="detail-heading"><span class="eyebrow">${projectStatuses[p.status]}</span><h2>${esc(p.name)}</h2></div>${sections}${activity}<section data-project-view="profile" hidden></section><section data-project-view="suggestions" hidden></section><div data-project-view="overview"><p class="memory-body">${esc(p.description || '写下目标与约束，让后续研究有所依托。')}</p><p class="fineprint">项目说明：${p.allow_model_description ? '已允许在绑定项目的对话中按需使用' : '未授权给模型，仅本地管理'}</p><div class="library-actions detail-actions"><button class="secondary" data-action="edit-project">编辑项目</button><button class="secondary" data-action="bind-project">绑定到${esc(itemName)}</button><a class="text-link" href="/research?project=${p.id}">发现与订阅 ↗</a><a class="text-link" href="/memory?project=${p.id}">项目记忆 ${p.memory_count} ↗</a></div>${p.local_vault ? `<section class="detail-section"><h3>${p.local_vault.kind==='obsidian'?'Obsidian Vault':'本地笔记'}</h3><p class="workspace-path mono">${esc(p.local_vault.root)}</p><div class="library-actions"><button type="button" class="primary" data-action="vault-notes">打开笔记</button><button type="button" class="secondary" data-action="project-files">文件读取许可</button></div></section>` : ''}${r ? `<section class="detail-section"><h3>Git 工作区</h3>${remote ? `<a class="text-link repository-link" href="${esc(remote)}" target="_blank" rel="noopener noreferrer">${esc(r.repository)} ↗</a>` : ''}${w?.path ? `<p class="workspace-path mono">${esc(w.path)}</p><div class="row-meta"><span class="mono">${esc(w.branch || '分离 HEAD')} · ${esc(w.commit_sha.slice(0,10))}</span><span>${w.dirty ? '有未提交改动 · '+w.changed_entries+' 项' : '工作区干净'}</span></div><button class="subtle" data-action="copy-path">复制工作区路径</button><button class="secondary" data-action="project-files">文件读取许可</button>` : `<p class="fineprint">${esc(w?.error || '项目资料已导入，还没有成功建立本地工作区。')}</p>`}<div class="library-actions detail-actions"><button class="secondary" data-action="sync-project">${p.has_workspace ? '安全拉取并同步资料' : '建立本地工作区'}</button><button class="subtle" data-action="refresh-project">刷新本地状态</button></div><p class="fineprint">有未提交改动、分支不符或历史分叉时不自动覆盖。同步不会推送本地提交。</p>${w?.commits?.length ? `<details class="revision-entry"><summary>最近本地提交</summary>${w.commits.map(c=>`<div class="commit-row"><code>${esc(c.sha.slice(0,8))}</code><span>${esc(c.subject)}</span><small>${esc(c.date)}</small></div>`).join('')}</details>` : ''}</section><section class="detail-section"><h3>仓库资料 · README</h3><p class="row-meta mono">${esc(r.branch)} · ${esc(r.commit_sha.slice(0,10))}</p><p class="fineprint">${r.allow_model_readme ? '当前快照已获授权，模型可按需读取有界片段。' : '仅本地保存；编辑项目可单独授权当前快照给模型。'}${r.truncated ? ' 保存内容已截断至 12000 字符。' : ''} 与本地未推送提交可能不同。</p>${p.readme ? `<details class="revision-entry"><summary>查看已保存的 README</summary><pre class="readme-preview">${esc(p.readme)}</pre></details>` : '<p class="fineprint">该版本未找到 README。</p>'}<details class="revision-entry"><summary>资料同步版本 · 最近 ${p.versions.length} 次</summary>${p.versions.map(v=>`<div class="commit-row"><code>${esc(v.commit_sha.slice(0,8))}</code><span>${esc(v.branch)}</span><small>${stamp(v.synced_at)}</small></div>`).join('')}</details></section>` : p.local_vault ? '' : '<section class="detail-section"><h3>仓库</h3><p class="fineprint">尚未连接 Git 工作区。</p></section>'}<section class="detail-section"><h3>关联任务</h3>${p.tasks.length ? p.tasks.map(t=>`<a class="related-task" href="/?item=${encodeURIComponent(t.id)}">${esc(t.name)} ↗</a>`).join('') : '<p class="fineprint">绑定现有对话，或新建任务时选择此项目。</p>'}</section></div>`;
}
