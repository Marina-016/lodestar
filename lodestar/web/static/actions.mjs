import { escape as esc } from "./markdown.mjs";
import { agendaHref } from "./agenda.mjs";

// Only artifact IDs become local URLs; never follow a model-supplied preview URL.
export function artifactOpenLink(artifact,label='新标签页打开') {
  if((artifact.kind||artifact.format)!=='html'||typeof artifact.id!=='string'||!artifact.id)return '';
  if(artifact.status&&artifact.status!=='ready')return '';
  return `<a class="local-open" href="/local-preview?id=${encodeURIComponent(artifact.id)}" target="_blank" rel="noopener noreferrer" aria-label="在新标签页打开 ${esc(artifact.name||'HTML 产物')}">${esc(label)} <span aria-hidden="true">↗</span></a>`;
}

// Only host receipts count; never infer actions from generated answer text.
export function actionHTML(receipts, { pending = false } = {}) {
  if (!Array.isArray(receipts)) return ""; // Legacy messages have no audited ledger.
  const covered=new Set(receipts.filter(r=>r.action==='optimization').flatMap(r=>[r.id,r.baseline_id,r.trial_id]).filter(Boolean));
  const rows = receipts.flatMap((r) => {
    if((r.action==='local_file'||r.action==='local_command')&&covered.has(r.id))return [];
    if (r.action === "create_task") {
      const label = r.status === "submitted" ? "已提交任务" : "任务已创建，未启动";
      return [`<li><button class="subtle" data-receipt-item="${esc(r.id)}">${label}：${esc(r.name)}</button>${r.external_retrieval === "blocked" ? "<span>不联网检索</span>" : ""}</li>`];
    }
    if (r.action === "manage_schedule") {
      const removed = r.status === 'cancelled';
      const href = agendaHref({day:r.starts_at?.slice(0,10),entry:removed?'':r.id});
      return [`<li><a class="text-link" href="${esc(href)}">${removed?'已移除':'已记录'}${r.recurrence?'周期':''}日程 · ${esc(r.title)}</a></li>`];
    }
    if (r.action === "paper_note" && r.status === "ready" && Number.isSafeInteger(r.paper_id) && r.paper_id > 0 && Number.isSafeInteger(r.id) && r.id > 0) {
      return [`<li><a class="text-link" href="/papers?paper=${r.paper_id}&amp;clip=${r.id}">已保存学习笔记 · ${esc(r.title)}</a></li>`];
    }
    if (r.action === "manage_memory") {
      if (r.change === "unchanged") return [];
      if (r.deleted) return ["<li>已遗忘记忆</li>"];
      const label = r.change === "updated" ? "已更新记忆" : "已新增记忆";
      return [`<li><button class="subtle" data-receipt-memory="${esc(r.id)}">${label} · 查看详情</button></li>`];
    }
    if (r.action === "optimization") {
      const label=r.status==='completed'?'前后命令均已通过':r.status==='unchecked'?'已应用 · 未实测':
        r.status==='changed'?'验证期间文件变化 · 无法比较':'验证未通过或未完成 · 请核对改动';
      const metrics=r.status==='completed'&&Array.isArray(r.metrics)?r.metrics.filter(m=>
        typeof m?.name==='string'&&Number.isFinite(m.before)&&Number.isFinite(m.after)):[];
      return [`<li class="optimization-result"><strong>${esc(r.path)} · ${label}</strong>
        ${metrics.length?`<table><thead><tr><th>命令输出</th><th>改动前</th><th>改动后</th></tr></thead>
          <tbody>${metrics.map(m=>`<tr><th>${esc(m.name)}</th><td>${m.before}</td><td>${m.after}</td></tr>`).join('')}</tbody></table>`:
          r.status==='completed'?'<span>无可对比的数值，无法判断收益。</span>':''}
        <div class="proof-links">
        ${r.baseline_id?`<button type="button" class="subtle" data-local-command="${esc(r.baseline_id)}">基线输出</button>`:''}
        ${r.trial_id?`<button type="button" class="subtle" data-local-command="${esc(r.trial_id)}">验证输出</button>`:''}
        <button type="button" class="subtle" data-local-change="${esc(r.id)}">核对差异与撤销</button></div></li>`];
    }
    if (r.action === "local_file") return [`<li><button type="button" class="subtle" data-local-change="${esc(r.id)}">${r.operation === 'remove' ? '已移除' : '已保存'} ${esc(r.path)} · 查看改动</button></li>`];
    if (r.action === "local_artifact") {
      if(r.status&&r.status!=='ready')return [`<li>已移除 ${esc(r.name||'文件')}</li>`];
      const open=artifactOpenLink(r,(r.name||'HTML 产物')+' · 新标签页打开');
      const preview=`<button type="button" class="subtle" data-local-artifact="${esc(r.id)}" aria-label="预览 ${esc(r.name)}">${open?'在此预览':esc(r.name)+' · 在此预览'}</button>`;
      return [`<li>${open}${preview}<a class="local-download" href="/api/local-artifact?id=${encodeURIComponent(r.id)}" download>下载</a></li>`];
    }
    if (r.action === "local_command") return [`<li><button type="button" class="subtle" data-local-command="${esc(r.id)}">命令${r.status === 'completed' && r.exit_code === 0 ? '已完成' : '已结束'}${r.exit_code !== null && r.exit_code !== undefined ? ' · 退出码 '+esc(r.exit_code) : ''} · 查看输出</button></li>`];
    if (r.action === "record_learning") return ["<li>已记录学习反馈 · 不代表掌握</li>"];
    return [];
  });
  if (!rows.length) return "";
  return `<details class="action-receipts" aria-label="实际执行记录"${pending||rows.length<=2?" open":""}><summary>执行记录 · ${rows.length}${pending ? " · 本轮仍在运行" : ""}</summary><ul>${rows.join("")}</ul></details>`;
}
