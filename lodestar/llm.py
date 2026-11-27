"""LLM 客户端：live（Anthropic Messages API）+ mock（离线夹具）。

设计说明（对应 PRD 缺口 A1/A2）：
- 所有 LLM 调用走 `complete` / `complete_json`，按 role 标记，便于 mock 匹配与 Trace。
- live 模式缺 ANTHROPIC_API_KEY 时给出明确报错，绝不静默。
- mock 模式不烧 token、确定性输出，冒烟测试与回归用。
"""
from __future__ import annotations

import importlib
import json
import os
import re
import threading
import requests
from typing import Any, Dict

SYSTEM_ROLE_MARKER = "# ROLE: {role}"


class LLMError(Exception):
    def __init__(self, message, *, code='model_error', role=None):
        super().__init__(message)
        self.code, self.role = code, role


def _anthropic_sdk():
    """Only Anthropic inference loads its SDK and optional system trust store."""
    try:
        return importlib.import_module('anthropic')
    except ImportError as error:
        raise LLMError('anthropic SDK 未安装，无法使用 live 模式。', code='configuration') from error


def error_details(error):
    """Persist diagnostics without provider bodies, credentials or prompt excerpts."""
    cause = error.__cause__
    status = getattr(cause, 'status_code', None)
    if status is None and getattr(cause, 'response', None) is not None:
        status = cause.response.status_code
    cause_type = type(cause).__name__ if cause else None
    from lodestar.providers.errors import from_exception
    code = from_exception(cause) or error.code
    if code in ('quota_exhausted', 'model_unavailable', 'request_rejected'):
        pass
    elif status in (401, 403):
        code = 'authentication'
    elif status == 429:
        code = 'rate_limit'
    elif status is not None:
        code = 'http_error'
    elif cause_type and 'timeout' in cause_type.lower():
        code = 'timeout'
    elif cause_type and 'connection' in cause_type.lower():
        code = 'connection'
    return {'code': code, 'role': error.role, 'http_status': status, 'cause_type': cause_type}


def _extract_json(text: str) -> Any:
    """从 LLM 文本里稳健抽取第一个 JSON 对象/数组。"""
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\n?", "", text)
        text = re.sub(r"\n?```$", "", text).strip()
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        pass
    decoder = json.JSONDecoder()
    for start, character in enumerate(text):
        if character not in '{[':
            continue
        try:
            data, _ = decoder.raw_decode(text[start:])
            return data
        except json.JSONDecodeError:
            continue
    raise LLMError('模型未返回有效 JSON', code='invalid_json')


class LLMClient:
    def __init__(self, config, judge: bool = False):
        self.config = config
        self.judge = judge
        self.mode = config.llm_mode
        self.model = config.judge_model if judge else config.model
        if self.mode == "live" and config.model_calls_disabled:
            raise LLMError("Model calls are disabled by LODESTAR_MODEL_CALLS_DISABLED")
        self._client = None
        self._dashscope = None
        self._diandian = None
        self.last_dialogue_observation = None
        self.cancel_signal = None
        self._transport_lock = threading.Lock()
        self._active_transports = 0
        self._close_requested = False
        self._resources_closed = False
        if self.mode == "live" and config.llm_provider == "dashscope":
            from lodestar.providers.dashscope import DashScopeClient
            try:
                self._dashscope = DashScopeClient(config)
            except ValueError as error:
                raise LLMError(str(error)) from error
        elif self.mode == "live" and config.llm_provider == "diandian":
            from lodestar.providers.diandian import DiandianClient
            try:
                self._diandian = DiandianClient(config)
            except ValueError as error:
                raise LLMError(str(error)) from error
        elif self.mode == "live" and config.llm_provider == "anthropic":
            if not (os.getenv('ANTHROPIC_API_KEY') or os.getenv('ANTHROPIC_AUTH_TOKEN')):
                raise LLMError('Missing ANTHROPIC_API_KEY or ANTHROPIC_AUTH_TOKEN; live mode cannot use mock credentials.')
            anthropic = _anthropic_sdk()
            self._client = anthropic.Anthropic(timeout=config.llm_timeout_s, max_retries=0,
                **({'base_url': config.llm_base_url} if config.llm_base_url else {}))
        elif self.mode == "live":
            raise LLMError('Unsupported LLM provider: ' + str(config.llm_provider), code='configuration')

    # ---------- 对外接口 ----------
    def close(self):
        with self._transport_lock:
            self._close_requested = True
            if self._active_transports or self._resources_closed:
                return
            self._resources_closed = True
        self._close_resources()

    def _close_resources(self):
        if self._client is not None:
            self._client.close()
        if self._dashscope is not None:
            self._dashscope.close()
        if self._diandian is not None:
            self._diandian.close()

    def list_models(self):
        """Optional read-only catalog. A listed ID is not an inference guarantee."""
        if self.mode == 'mock':
            return [self.model]
        if self._dashscope is not None:
            try:
                return self._dashscope.list_models()
            except Exception as error:
                raise LLMError('Model catalog request failed') from error
        if self._diandian is not None:
            try:
                return self._diandian.list_models()
            except Exception as error:
                raise LLMError('Model catalog is unavailable on this provider', code='configuration') from error
        if self._client is None:
            raise LLMError('Model catalog is unavailable on this provider', code='configuration')
        try:
            page = self._client.with_options(max_retries=0).models.list(
                limit=100, timeout=min(10, self.config.llm_timeout_s))
            return [item.id for item in page.data if isinstance(item.id, str)][:100]
        except Exception as error:
            raise LLMError('Model catalog request failed') from error

    def dialogue_step(self, system, messages, tools, on_text=None, *, tool_choice=None):
        """One native assistant turn, preserving tool calls and result identifiers."""
        self.last_dialogue_observation = None
        if self.mode == 'mock':
            text = '这是离线对话夹具；实时检索和自主工具调用请使用 live 模式。'
            if on_text:
                on_text(text)
            return {'role': 'assistant', 'content': [{'type': 'text', 'text': text}]}
        from lodestar.providers.dialogue import step
        choice_options = {'tool_choice': tool_choice} if tool_choice is not None else {}
        if self.cancel_signal is None:
            return step(self, system, messages, tools, on_text, **choice_options)
        from lodestar.cancellation import interruptible
        def check_cancel():
            if self.cancel_signal.is_set():
                raise LLMError('Run cancelled by user', code='cancelled', role='conversation')
        def finished():
            with self._transport_lock:
                self._active_transports -= 1
                close = self._close_requested and not self._resources_closed and not self._active_transports
                if close:
                    self._resources_closed = True
            if close:
                self._close_resources()
        check_cancel()
        with self._transport_lock:
            self._active_transports += 1
        return interruptible(lambda emit: step(self, system, messages, tools, emit, **choice_options),
            check_cancel=check_cancel, on_text=on_text, timeout_s=self.config.conversation_timeout_s,
            on_finished=finished)

    def complete(self, role: str, system: str, user: str, max_tokens: int | None = None) -> str:
        if self.mode == "mock":
            return MockLLM.complete(role, system, user)
        try:
            return self._complete_live(role, system, user, max_tokens)
        except LLMError as error:
            error.role = role
            raise

    def complete_json(self, role: str, system: str, user: str, max_tokens: int | None = None, *, allow_list: bool = False) -> Dict | list:
        for attempt in range(2):
            try:
                if self.mode == 'mock':
                    text = MockLLM.complete(role, system, user)
                else:
                    if not allow_list and 'json' not in system.lower():
                        system += '\nReturn a JSON object.'
                    text = self._complete_live(role, system, user, max_tokens, json_mode=not allow_list)
                data = _extract_json(text)
                if isinstance(data, dict) or (allow_list and isinstance(data, list)):
                    return data
                raise LLMError('模型返回的 JSON 类型不符合要求', code='invalid_json')
            except LLMError as error:
                error.role = role
                if error.code != 'invalid_json' or attempt or self.mode == 'mock':
                    raise
                system += '\nThe previous response did not satisfy the requested JSON schema. Return a valid object with all required fields, with no prose or Markdown fences.'

    # ---------- 内部 ----------

    def _complete_live(self, role: str, system: str, user: str, max_tokens: int | None, *, json_mode=False) -> str:
        """Plain answers honor reasoning; forced JSON extraction uses non-thinking.

        Never silently turn off an explicitly requested reasoning mode on failure.
        """
        mt = max_tokens or (self.config.judge_max_tokens if self.judge else self.config.max_tokens)
        if self._dashscope is not None:
            try:
                return self._dashscope.complete(role, self.model, system, user, mt, json_mode=json_mode)
            except (ValueError, KeyError, IndexError, requests.RequestException) as error:
                raise LLMError(f"DashScope request failed: {type(error).__name__}") from error
        if self._diandian is not None:
            try:
                return self._diandian.complete(role, self.model, system, user, mt, json_mode=json_mode)
            except (ValueError, KeyError, IndexError, requests.RequestException) as error:
                raise LLMError(f"DianDian request failed: {type(error).__name__}") from error
        anthropic = _anthropic_sdk()
        from lodestar.providers.reasoning import anthropic_options
        kw = anthropic_options(self.config, structured=json_mode, max_tokens=mt)
        if json_mode:
            # The Anthropic-compatible path previously ignored json_mode entirely.
            # Use a provider tool argument object, not prose that happens to contain JSON.
            schema = {'type': 'object', 'additionalProperties': True}
            kw.update(tools=[{'name': 'submit_result', 'description': 'Return the requested structured result.',
                              'input_schema': schema}],
                      tool_choice={'type': 'tool', 'name': 'submit_result'},
                      thinking={'type': 'disabled'})
        try:
            resp = self._client.messages.create(
                model=self.model, max_tokens=mt,
                system=system, messages=[{"role": "user", "content": user}], **kw,
            )
            if json_mode:
                blocks = [b for b in resp.content if getattr(b, 'type', '') == 'tool_use'
                          and getattr(b, 'name', '') == 'submit_result']
                if len(blocks) == 1 and isinstance(blocks[0].input, dict):
                    return json.dumps(blocks[0].input, ensure_ascii=False)
                # Compatible gateways can return text despite forced tool_choice;
                # complete_json owns the single, explicit invalid-JSON repair.
            text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
            if text.strip():
                return text
            raise LLMError('LLM returned no answer text', code='empty_response')
        except LLMError:
            raise
        except anthropic.AuthenticationError as error:
            raise LLMError('LLM authentication failed', code='authentication') from error
        except anthropic.APIStatusError as error:
            raise LLMError(f'LLM request failed (HTTP {error.status_code})', code='http_error') from error
        except anthropic.APIError as error:
            raise LLMError(f'LLM request failed: {type(error).__name__}') from error
        except Exception as error:
            raise LLMError(f'LLM call failed: {type(error).__name__}') from error


# =====================================================================
# Mock 夹具：确定性返回，匹配 system prompt 中的 "# ROLE: <role>"。
# 输出用研究意图的占位内容，仅验证管道正确性，不代表真实研究质量。
# =====================================================================
class MockLLM:
    @staticmethod
    def complete(role: str, system: str, user: str) -> str:
        if role == "applicability":
            context = json.loads(user)
            document, paper = context['documents'][0], context['papers'][0]
            return json.dumps({'decision':'uncertain', 'paper_method':'离线夹具，不作真实方法判断',
                'project_fit':'离线夹具，仅验证证据与状态流转', 'transfer_hypothesis':'未验证的夹具假设',
                'project_refs':[{'path':document['path'],'quote':document['content'][:100]}],
                'paper_refs':[{'url':paper['url'],'quote':paper['content'][:100]}],
                'limitations':['需要真实模型输出和人工语义核对']}, ensure_ascii=False)
        if role == "technical_plan":
            context = json.loads(user)
            document, paper = context['documents'][0], context['papers'][0]
            return json.dumps({
                'problem':{'description':'离线流程夹具：保存与核对来源证据，不判断实际项目问题',
                    'project_refs':[{'path':document['path'],'quote':document['content'][:100]}]},
                'method':{'description':'离线夹具，论文方法和项目迁移均未作语义判断',
                    'paper_refs':[{'url':paper['url'],'quote':paper['content'][:100]}]},
                'changes':[{'path':document['path'],'description':'离线夹具：保留来源定位元数据，不执行代码'}],
                'experiment':{'hypothesis':'未验证的流程夹具假设','baseline':'现有流程占位',
                    'candidate':'候选流程占位','metrics':['来源元数据保留诊断'],
                    'constraints':['离线夹具，不能证明语义适用或实验收益']},
                'risks':['未评估真实语义适用性'],'missing_evidence':['真实模型评估与实际实验尚缺']},ensure_ascii=False)
        if role == "conversation":
            return "离线会话夹具：复用已保存证据；不代表真实模型推理结果。"
        if role == "learning_exposure":
            return json.dumps({"items": []})  # Fixtures do not fabricate paper/explanation matches.
        fn = getattr(MockLLM, f"_role_{role}", None)
        if fn is None:
            raise LLMError(f"mock 模式未实现 role={role!r}，请检查 prompts 与 mock 同步。")
        return fn(system, user)

    # --- 主题感知：从目标推断主题，返回对应主题的 LLM 夹具 ---
    _TOPIC_LLM = {
        "self_evolving": {
            "questions": [
                "核心技术路径是什么（Experience→Reflection→Candidate→Eval→Promotion）",
                "与 Skill / Memory / Eval 是什么关系",
                "近期有哪些值得关注的工作",
            ],
            "strategy": [
                "arXiv: self-improving / self-evolving agents",
                "web: self-evolving skill, automatic skill discovery",
                "对比各工作改进的是哪一层（Prompt/Skill/Memory/Policy）",
            ],
            "queries": [
                {"text": "self-evolving agents self-improving agents arxiv", "purpose": "论文检索：agent 自改进"},
                {"text": "self-evolving skill automatic skill discovery", "purpose": "网页检索：skill 自动演进"},
                {"text": "agent self-improvement memory reflection evaluation", "purpose": "综合：与 Memory/Eval 的关系"},
            ],
            "synthesis": (
                "## 共同观点\n"
                "Self-Evolving Agent 的核心是把运行反馈转化为结构化改进信号，再经评估把关后推广（Promotion）。\n\n"
                "## 主要技术路线\n"
                "1. 经验收集（Experience/Trace Collection）→ 失败或反馈（Failure/Feedback）→ 反思（Reflection）"
                " → 候选改进（Candidate）→ 评估（Evaluation）→ 推广（Promotion）。\n\n"
                "## 方法差异\n"
                "不同工作改进的层次不同：Prompt / Skill / Memory / Policy / Tool 策略。\n\n"
                "## 相互冲突\n"
                "自改进能否收敛、评估信号噪声两大争议点（mock 占位，需真实阅读补充）。\n\n"
                "## 研究空白\n"
                "缺乏统一的评估基准，跨工作难以直接比较。\n\n"
                "## 当前趋势\n"
                "从 Prompt 级自优化走向 Skill/Memory 级结构化自演进（self-improving agents 是当前主流表述），"
                "并与 Eval/Regression 流程结合。"
            ),
            "claims": [
                {
                    "claim": "Self-Evolving Agent 通过 Evaluation-driven Promotion 把候选改进推广为正式能力",
                    "concept": "Self-Evolving Agent", "novelty": "high", "is_repackaging_of": None,
                    "reason": "相对已知的 Skill+Eval 组合，把 Eval 作为 Promotion 关卡是结构化增量（mock 判定）",
                },
                {
                    "claim": "Evolving 的载体可以是 Skill / Memory / Policy 等不同层",
                    "concept": "Self-Evolving Skill", "novelty": "medium", "is_repackaging_of": "Skill",
                    "reason": "Skill 可演进是已有认知，区分各层改进是新增视角（mock 判定）",
                },
            ],
        },
        "agent_memory": {
            "questions": [
                "为什么真实且相关的记忆仍可能伤害当前推理",
                "多个 Agent 共享上游来源时如何避免虚假多数",
                "召回结果进入上下文前需要哪些可信度判断",
            ],
            "strategy": [
                "arXiv: memory cognitive traps and adaptive memory",
                "arXiv: provenance-aware multi-agent memory arbitration",
            ],
            "queries": [
                {"text": "MemTrapBench cognitive traps LLM memory", "purpose": "识别相关记忆造成的推理风险"},
                {"text": "multi-agent memory correlation bias provenance arbitration", "purpose": "检查来源相关性与虚假多数"},
                {"text": "memory trust gate relevance conflict recency", "purpose": "形成可验证的召回闸门"},
            ],
            "synthesis": (
                "## 共同观点\n"
                "Agent Memory 的最新问题不是存得更多，而是判断召回出的记忆是否应该进入当前上下文。\n\n"
                "## 两类核心风险\n"
                "1. Cognitive trap：真实且相关的记忆仍可能造成 reasoning fixation 或 belief distortion；"
                "2. Correlation bias：多条记忆可能继承同一个上游来源，被错误计作独立多数。\n\n"
                "## 产品机制\n"
                "在 retrieval 和 context injection 之间增加 Memory Trust Gate，联合判断 relevance、"
                "source independence、conflict risk 与 recency，并把 admitted/rejected/escalated 决策写入 Trace。\n\n"
                "## 研究空白\n"
                "可信闸门可能误拒真正有用的记忆，因此必须同时测安全收益、任务正确率和 Token 成本。\n\n"
                "## 当前趋势\n"
                "研究重点正从 memory retrieval 转向 memory governance 与可审计仲裁。"
            ),
            "claims": [
                {
                    "claim": "相关记忆仍可能伤害推理，召回后需要可信度闸门再决定是否注入上下文",
                    "concept": "Memory Trust Gate", "novelty": "high", "is_repackaging_of": None,
                    "reason": "相对只按语义相关性召回，增加来源独立性、冲突与时效判断是结构化增量（mock 判定）",
                },
                {
                    "claim": "多条同源记忆不能被重复计作独立证据",
                    "concept": "Memory Provenance", "novelty": "medium", "is_repackaging_of": "Agent Memory",
                    "reason": "Memory provenance 已部分掌握，来源相关性仲裁是新的应用边界（mock 判定）",
                },
            ],
        },
        "context_engineering": {
            "questions": [
                "Context Engineering 的主要技术路径（压缩/检索/预算）",
                "context window 管理的最佳实践",
                "与 Memory、Harness 的职责划分",
            ],
            "strategy": [
                "arXiv: context engineering, context compression, retrieval augmentation",
                "web: context window budget best practices",
            ],
            "queries": [
                {"text": "context engineering compression retrieval window arxiv", "purpose": "技术路径"},
                {"text": "context window budget prompt structure", "purpose": "预算与 prompt 结构"},
                {"text": "context engineering memory harness", "purpose": "与 Memory/Harness 关系"},
            ],
            "synthesis": (
                "## 共同观点\n"
                "Context Engineering 把上下文当作一等公民：在有限的 context window 里决定放什么、不放什么。\n\n"
                "## 主要技术路线\n"
                "1. 压缩：summarization 与 token 级 compression；2. 检索增强：把 memory/文档检索进上下文；"
                "3. 预算管理：prompt 结构与 window 分配；4. 与 harness 联动：运行时上下文分层。\n\n"
                "## 方法差异\n"
                "差异在压缩粒度、检索触发时机、以及是否重写历史而非只追加。\n\n"
                "## 相互冲突\n"
                "压缩的保真度 vs 成本；检索的召回 vs 噪声。\n\n"
                "## 研究空白\n"
                "缺少跨方法统一评价指标。\n\n"
                "## 当前趋势\n"
                "Context Engineering 与 Memory、Harness 分层职责逐渐清晰。"
            ),
            "claims": [
                {
                    "claim": "把上下文作为一等公民、按预算/压缩/检索分层管理是新增量",
                    "concept": "Context Engineering", "novelty": "high", "is_repackaging_of": None,
                    "reason": "从 Prompt 工程上升为 context 全生命周期管理是结构化增量（mock 判定）",
                },
                {
                    "claim": "压缩与检索增强的取舍",
                    "concept": "Context Compression", "novelty": "medium", "is_repackaging_of": "Prompt Optimization",
                    "reason": "压缩是 Prompt 优化的延伸（mock 判定）",
                },
            ],
        },
        "agent_eval": {
            "questions": [
                "Agent Eval 从 final-answer 到 trajectory 级的转变",
                "LLM-as-Judge 的可靠性与校准",
                "Eval/Regression 在 agent 开发循环中的位置",
            ],
            "strategy": [
                "arXiv: agent evaluation benchmark trajectory",
                "web: llm-as-judge reliability, regression-driven development",
            ],
            "queries": [
                {"text": "agent evaluation trajectory benchmark arxiv", "purpose": "评测方法"},
                {"text": "llm as judge calibration reliability", "purpose": "Judge 可靠性"},
                {"text": "agent eval regression trace development loop", "purpose": "开发循环集成"},
            ],
            "synthesis": (
                "## 共同观点\n"
                "Agent Eval 的重心从「最终答案」转向 trajectory 级评测：过程与结果同样重要。\n\n"
                "## 主要技术路线\n"
                "1. benchmark：专门 agent 任务集；2. LLM-as-Judge：可解释、可校准但需防偏；"
                "3. trajectory 评测：结合 trace 检查工具使用与中间步骤；4. regression：把 eval 接入 agent 开发循环防退化。\n\n"
                "## 方法差异\n"
                "分歧在 judge 的可靠性（self-bias、长度偏好）、评测任务是否真实反映 agent 能力。\n\n"
                "## 相互冲突\n"
                "人工评测昂贵但可信 vs LLM judge 便宜但有偏。\n\n"
                "## 研究空白\n"
                "跨 benchmark 的通用评测协议缺失。\n\n"
                "## 当前趋势\n"
                "Eval 成为 agent 开发的一等环节，与 trace/regression 深度绑定。"
            ),
            "claims": [
                {
                    "claim": "从 final-answer 转向 trajectory 级评测（结合 trace）是新增量",
                    "concept": "Agent Eval", "novelty": "high", "is_repackaging_of": None,
                    "reason": "把评测单元从输出扩展到执行轨迹是结构化增量（mock 判定）",
                },
                {
                    "claim": "LLM-as-Judge 需要校准以控制偏差",
                    "concept": "LLM Judge Calibration", "novelty": "medium", "is_repackaging_of": "Agent Eval",
                    "reason": "Judge 可靠性是 Agent Eval 的延伸视角（mock 判定）",
                },
            ],
        },
        "mcp": {
            "questions": [
                "MCP（Model Context Protocol）的协议设计与 client-server 结构",
                "工具/资源/权限模型",
                "与 Agent Harness、Tool Calling 的关系",
            ],
            "strategy": [
                "arXiv: mcp protocol model context",
                "web: mcp servers clients ecosystem",
            ],
            "queries": [
                {"text": "MCP model context protocol tool server client arxiv", "purpose": "协议设计"},
                {"text": "mcp tool protocol permissions audit", "purpose": "权限与安全模型"},
                {"text": "mcp agent harness integration", "purpose": "与 harness 集成"},
            ],
            "synthesis": (
                "## 共同观点\n"
                "MCP（Model Context Protocol）统一了模型与工具/资源的连接协议，client-server 结构解耦。\n\n"
                "## 主要技术路线\n"
                "1. 协议：JSON-RPC 之上的工具/资源/提示定义；2. server：封装工具与数据；"
                "3. client：接入 agent/harness；4. 权限：工具调用的授权与审计。\n\n"
                "## 方法差异\n"
                "差异在 server 的粒度、认证方式、以及工具 schema 的规范化程度。\n\n"
                "## 相互冲突\n"
                "协议统一 vs 各家自定义；MCP 是否足够表达复杂工具依赖。\n\n"
                "## 研究空白\n"
                "跨 server 的可组合性与安全模型研究不足。\n\n"
                "## 当前趋势\n"
                "MCP 成为 agent harness 连接外部能力的标准接口。"
            ),
            "claims": [
                {
                    "claim": "MCP 用标准 client-server 协议统一工具/资源/权限模型是新增量",
                    "concept": "MCP", "novelty": "high", "is_repackaging_of": None,
                    "reason": "把工具连接协议化为可组合标准是结构化增量（mock 判定）",
                },
                {
                    "claim": "MCP 是 Tool Calling 的协议化延伸",
                    "concept": "Tool Protocol", "novelty": "medium", "is_repackaging_of": "Tool Calling",
                    "reason": "Tool Calling 已知，协议化是延伸视角（mock 判定）",
                },
            ],
        },
    }

    # --- planner ---
    @staticmethod
    def _extract_goal(user: str) -> str:
        m = re.search(r"## 研究目标\s*\n(.+)", user)
        return m.group(1).strip() if m else (user.strip().splitlines()[0] if user.strip() else "")

    @staticmethod
    def _topic(user: str) -> str:
        from lodestar.fixtures import topic_from_text
        return topic_from_text(MockLLM._extract_goal(user))

    @staticmethod
    def _role_planner(system: str, user: str) -> str:
        goal = MockLLM._extract_goal(user)
        t = MockLLM._TOPIC_LLM[MockLLM._topic(user)]
        return json.dumps(
            {
                "goal": goal,
                "research_questions": t["questions"],
                "search_strategy": t["strategy"],
                "expected_output": ["核心路径综述", "Top 来源列表", "Novelty 判定", "与已有知识的关系"],
            },
            ensure_ascii=False,
        )

    # --- query expansion ---
    @staticmethod
    def _role_queries(system: str, user: str) -> str:
        t = MockLLM._TOPIC_LLM[MockLLM._topic(user)]
        return json.dumps({"original": MockLLM._extract_goal(user), "queries": t["queries"]}, ensure_ascii=False)

    # --- rerank：解析 user 里编号的来源行，原序返回 Top N ---
    @staticmethod
    def _role_rerank(system: str, user: str) -> str:
        indexes = [int(m) for m in re.findall(r"^\s*(\d+)[.)]\s+", user, flags=re.M)]
        ranked = [{"index": i, "score": 10 - idx, "reason": "mock rerank（离线夹具）"} for idx, i in enumerate(indexes[:8])]
        return json.dumps({"ranked": ranked}, ensure_ascii=False)

    # --- assess ---
    @staticmethod
    def _role_assess(system: str, user: str) -> str:
        return json.dumps(
            {"sufficient": True, "gaps": [], "decision": "synthesize", "reason": "mock assess（离线夹具）"},
            ensure_ascii=False,
        )

    # --- synthesis（markdown 文本，非 JSON）---
    @staticmethod
    def _role_synthesis(system: str, user: str) -> str:
        return MockLLM._TOPIC_LLM[MockLLM._topic(user)]["synthesis"]

    # --- novelty ---
    @staticmethod
    def _role_novelty(system: str, user: str) -> str:
        t = MockLLM._TOPIC_LLM[MockLLM._topic(user)]
        return json.dumps({"claims": t["claims"], "overall_novelty": "medium"}, ensure_ascii=False)

    # --- project_relevance：研究机会 × 用户项目 ---
    @staticmethod
    def _role_project_relevance(system: str, user: str) -> str:
        names = re.findall(r"^- ([A-Za-z0-9_.\-/]+)（", user, flags=re.M)
        first = names[0] if names else "（无项目）"
        return json.dumps({"mappings": [{"opportunity_index": 0,
                                         "applicable": [first],
                                         "reason": f"mock 判定：该方向与项目 {first} 的技术栈/领域相关。"}]},
                          ensure_ascii=False)

    # --- quiz：知识评估 ---
    @staticmethod
    def _role_quiz_question(system: str, user: str) -> str:
        m = re.search(r"## 概念\s*\n(.+)", user)
        concept = m.group(1).strip() if m else "该概念"
        return json.dumps({"question": f"请解释「{concept}」的核心原理：它解决什么问题、核心技术路径是什么，"
                                      "并给出一个实际应用或反例。"}, ensure_ascii=False)

    @staticmethod
    def _role_quiz_eval(system: str, user: str) -> str:
        return json.dumps({"status": "partial", "confidence": "medium",
                           "feedback": "mock 评估：回答有一定基础但细节不足，建议补充原理与边界。",
                           "next_question": None}, ensure_ascii=False)

    # --- frontier：Weekly AI Frontier Research 策展 ---
    @staticmethod
    def _role_frontier(system: str, user: str) -> str:
        proj = re.findall(r"^- ([A-Za-z0-9_.\-/]+)（", user, flags=re.M)
        return json.dumps(
            {"suggestions": [
                {"topic": "可信记忆：相关记忆何时会伤害推理", "why": "你的 Knowledge State 已覆盖确认和重审，"
                 "但召回后还没有判断来源独立性、冲突风险和时效性的 Trust Gate。",
                  "priority": "high", "related_projects": proj[:1]},
                {"topic": "Skill Memory 的跨任务迁移边界", "why": "最新结果显示完整任务级 Skill 可能负迁移，"
                 "Lodestar 可以用已有 Research Trace 验证子任务级文本 Skill。",
                  "priority": "medium", "related_projects": proj[:1]},
                {"topic": "预算约束下的 Skill 集合选择", "why": "逐条 Top-K 会忽略冗余与总 Token 成本，"
                 "可直接映射到现有 Tool Registry 和 Harness。",
                 "priority": "medium", "related_projects": proj[:1]},
            ]}, ensure_ascii=False)

    # --- gap_queries：assess 缺口 → 检索 Query ---
    @staticmethod
    def _role_gap_queries(system: str, user: str) -> str:
        # 简单提取缺口中的关键词作为 mock query
        return "supplemental search mock gap query"
    @staticmethod
    def _role_judge_task_success(system: str, user: str) -> str:
        return json.dumps({"score": 4, "rationale": "mock judge：管道完整性通过（离线夹具，非内容质量判定）"}, ensure_ascii=False)

    @staticmethod
    def _role_judge_faithfulness(system: str, user: str) -> str:
        return json.dumps({"score": 4, "rationale": "mock judge（离线夹具）"}, ensure_ascii=False)

    @staticmethod
    def _role_judge_planning(system: str, user: str) -> str:
        return json.dumps({"score": 4, "rationale": "mock judge（离线夹具）"}, ensure_ascii=False)

    @staticmethod
    def _role_judge_novelty(system: str, user: str) -> str:
        return json.dumps({"score": 4, "rationale": "mock judge（离线夹具）"}, ensure_ascii=False)
