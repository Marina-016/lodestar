"""QF-1 离线工具脚本；不读取人工参考答案，不进入真实模型路径。"""
import json

from lodestar.llm import LLMClient
from scripts.quality_fixtures import candidates


class OfflineQualityModel(LLMClient):
    """仅用于离线 HTTP 验收的固定工具调用脚本，不代表模型决策。"""
    observed = []

    def __init__(self, config):
        super().__init__(config)
        self.steps = 0

    def dialogue_step(self, system, messages, tools, on_text=None):
        self.observed.append(json.dumps({'system': system, 'messages': messages}, ensure_ascii=False))
        request = next((m['content'] for m in reversed(messages)
                        if m['role'] == 'user' and isinstance(m['content'], str)), '')
        request = request.rsplit('User request:\n', 1)[-1]
        actions = []
        if self.steps == 0:
            if '推荐近 7 天' in request:
                actions = [('search_papers', {'query': 'Agent memory', 'days': 7})]
            elif '比较刚才两篇' in request:
                actions = [('read_paper', {'url': s['url'], 'full_text': True})
                           for s in candidates() if s['fixture_key'] in ('A', 'B')]
            elif '哪篇更权威' in request:
                actions = [('verify_paper', {'url': s['url']})
                           for s in candidates() if s['fixture_key'] in ('A', 'B')]
        self.steps += 1
        if actions:
            return {'role': 'assistant', 'content': [
                {'type': 'tool_use', 'id': f'fixture-call-{i}', 'name': name, 'input': args}
                for i, (name, args) in enumerate(actions)]}
        answer = '这是离线脚本回答，语义正确性尚未经人工评审。'
        if on_text:
            on_text(answer)
        return {'role': 'assistant', 'content': [{'type': 'text', 'text': answer}]}

