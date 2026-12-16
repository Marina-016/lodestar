"""Friendly conversation copy, with actionable and truthful failure reasons."""

STOPPED = '好，lolo 先停在这里。已经写下的内容给你留着～'
ERRORS = {
    'tool_protocol': '这次工具调用的格式没对上，lolo纠正一次后还是没接好，先停在这里。已完成的操作会保留，这段文字不会当作命令执行。',
    'action_incomplete': '这轮 lolo 只说明了要做什么，还没完成对应操作。可以点“重新生成”再试一次。',
    'artifact_unverified': '这轮没有保存出所说的文件，不能当作已完成。请重新生成文件。',
    'timeout': '模型回复超时了。若连续失败，建议稍后再试，或在对话设置里切换模型后重新生成。',
    'connection': '这次没连上模型服务。你的问题还在，检查网络或服务地址后再试试。',
    'stream_interrupted': '这轮对话中途断线了，已经收到的内容会保留。点“重新生成”，lolo 再来一次。',
    'upstream_stream_error': '模型服务在回复途中报错了，已生成的内容会保留。可以重新生成。',
    'authentication': '模型服务没有放行这次请求。先检查密钥、权限或服务配置，再叫 lolo 试一次。',
    'rate_limit': '模型服务现在有些忙，触发了限流。稍等一会儿再试，lolo 不会偷偷重复请求。',
    'request_rejected': '这次请求被模型服务拦住了。可以重新生成，或把问题换一种说法；这不一定是密钥失效。',
    'quota_exhausted': '这个模型的免费额度用完啦。请到模型设置换一个可用模型；不会自动转为付费调用。',
    'model_unavailable': '这个模型目前不可用。去模型设置选一个可用的，我们再继续。',
    'configuration': '模型与推理配置没有对上。请到模型设置检查一下，再重新生成。',
    'truncated': '这次写到输出长度上限了，回答还没完成。已收到的内容会保留，可以补充问题继续聊。',
    'invalid_json': '模型返回的数据格式没对上，自动修复也没成功。可以重新生成再试一次。',
    'tool_budget': '这轮可用的检索次数已经用完，结论还没整理好。可以缩小问题范围后再试。',
    'http_error': '模型服务返回了错误，这轮没能完成。可以检查模型配置，再重新生成。',
}


def error_message(diagnostic):
    text = ERRORS.get(diagnostic.get('code'), '这次没能顺利接上。你的问题还在，可以重新生成，让 lolo 再试一次。')
    status = diagnostic.get('http_status')
    if diagnostic.get('code') == 'http_error' and isinstance(status, int) and 500 <= status < 600:
        text = '模型服务端暂时出错。请稍后重试，或在对话设置里切换可用模型后重新生成。'
    if status is not None:
        text += f'（HTTP {status}）'
    return text
