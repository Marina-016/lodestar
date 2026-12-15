import { escape as esc } from './markdown.mjs';

const phases={
  optimize_code:['核对实现与改动范围','检查代码版本、替换位置与可用的语法检查'],
  await_code_review:['请审阅代码差异','确认后才会修改文件，验证命令会单独请求许可'],
  await_command_approval:['这一步需要你确认','核对输入框上方的完整命令，批准后 lolo 会接着做'],
  run_local_command:['正在执行你批准的命令','完成后会展示实际输出'],
  read_file:['看看文件里怎么写的','正在读取授权目录中的文件'],
  edit_file:['把这处代码改好','正在保存修改与备份'],
  write_file:['正在保存文件','完成后可以查看改动'],
  create_artifact:['把内容整理成文件','正在生成可下载的产物'],
  stopping:['收到，lolo 先停一下','正在收住这轮回复'],
  model_request:['正在思考','稍等一下'],
  search_papers:['去论文里找找线索','正在检索候选论文'],
  discover_papers:['看看最近的新研究','正在发现候选论文'],
  search_web:['去查查可靠的资料','正在搜索网页'],
  search_updates:['去看看最近有什么变化','正在查询近期信息'],
  read_paper:['找到原文，认真看看','正在读取相关段落'],
  read_webpage:['把资料看仔细一点','正在读取网页内容'],
  get_paper_impact:['看看这篇论文的影响','正在查询引用指标'],
  verify_paper:['再核对一下出处','正在查询发表记录'],
  read_memory:['翻翻我们记下的事','正在读取相关记忆'],
  project_context:['对照一下你的项目','正在读取已授权的项目资料'],
};
export function waitingCopy(phase='model_request', elapsed=0) {
  const [title,detail]=phases[phase] || ['把线索整理好','正在准备回答'];
  const thinking=phase==='model_request';
  return {title,detail:thinking && elapsed>300 ? '这次思考有点久，可以先停止，再重试。' :
    thinking && elapsed>=12 ? '还在思考，请稍等。' : detail};
}
export function waitingHTML() {
  const copy=waitingCopy();
  return `<div class="response-wait"><div class="wait-spark" aria-hidden="true"><span>✦</span><i>✧</i><b>·</b></div><div class="wait-copy"><strong data-wait-title role="status">${copy.title}</strong><span data-wait-detail>${copy.detail}</span><div class="wait-lines" aria-hidden="true"><i></i><i></i><i></i></div></div><span class="wait-elapsed" data-wait-elapsed aria-label="已等待">0 秒</span><pre class="wait-thinking" tabindex="0" aria-label="模型正在思考的内容" hidden></pre></div>`;
}
export function updateWaiting(root,phase,elapsed) {
  const card=root?.querySelector('.response-wait'); if(!card) return;
  const copy=waitingCopy(phase,elapsed);
  card.querySelector('[data-wait-title]').textContent=copy.title;
  card.querySelector('[data-wait-detail]').textContent=copy.detail;
  card.querySelector('[data-wait-elapsed]').textContent=Math.floor(elapsed)+' 秒';
}
const reasons={action_incomplete:'模型没有完成所说的操作，请核对执行记录后重试。',tool_protocol:'这一步没有做完。已完成的内容会保留，可以点「重新生成」再试。',timeout:'这次等得太久了。可以点「重新生成」再试。',
  authentication:'当前模型暂时无法使用。请打开模型设置检查连接，或选择其他模型。',
  rate_limit:'现在请求较多，请稍等一会儿再试。',
  request_rejected:'这次请求没能完成。可以重新生成，或换一种说法。',
  quota_exhausted:'当前模型的免费额度已用完。可以在模型设置里换一个。',
  model_unavailable:'当前模型不可用，请到模型设置换一个可用模型。',
  configuration:'请检查模型设置，再试一次。',
  connection:'暂时连不上。请检查网络后再试。',
  stream_interrupted:'回复的连接中途断开了，已收到的内容会保留。',
  truncated:'已到输出长度上限，回答还没写完。可以点「继续生成」，接着这一条写。'};
export function answerBody(message) {
  return ['error','cancelled'].includes(message?.kind) ? message.metadata?.partial_answer || '' : message?.content || '';
}
export function canContinue(message, historyAfter = 0) {
  return ['error','cancelled'].includes(message?.kind) && Boolean(answerBody(message).trim())
    && (!historyAfter || Number(message.id) > historyAfter);
}
export function responseNotice(kind,metadata={},retired=false) {
  const stopped=kind==='cancelled';
  const code=metadata.model_error?.code;
  let text=stopped ? (metadata.partial_answer ? '已保留写好的部分。' : '想继续时，可以重新提问。') : reasons[code] || '你的问题还在。可以点「重新生成」再试。';
  if(retired) text='已有内容会保留。想继续讨论，请重新提问。';
  else if(metadata.partial_answer && !/继续生成/.test(text)) text+=' 想接着写，可以点「继续生成」。';
  const title=stopped ? 'lolo 已停下' : metadata.partial_answer ? '这条还没写完' : '这次没接上';
  return `<aside class="response-notice ${stopped ? 'is-stopped' : 'is-error'}"><span class="notice-mark" aria-hidden="true">${stopped ? 'Ⅱ' : '✧'}</span><div><strong>${title}</strong><p>${esc(text)}</p></div></aside>`;
}
