import json
import unittest
from unittest.mock import patch

from tests.test_dialogue import DialogueTests, answer
from lodestar.agent.conversation import ConversationAgent
from lodestar.agent.paper_recommendations import discovery_request, match_named_paper, named_paper_lookup
from lodestar.memory import repo


class PaperRecommendationTests(unittest.TestCase):
    def test_followup_is_bound_to_last_offer_not_the_first_citation(self):
        old = {'title':'Alpha','url':'https://arxiv.org/abs/2111.11111','source_type':'paper'}
        offered = {'title':'Beta','url':'https://arxiv.org/abs/2111.22222','source_type':'paper'}
        agent = ConversationAgent(self.ws,self.llm)
        cid = agent.start()
        repo.add_message(self.ws.conn,cid,'assistant',
            'Alpha 可以做检测。\n\n刚找到的 [论文]('+offered['url']+') 用对抗训练。\n\n要不要展开讲讲这篇？',
            metadata={'paper_focus':old,'referenced_papers':[old,offered],'candidates':[old,offered]})
        self.llm.dialogue_step.return_value = answer('Beta 的仿真环境使用生成器。Alpha 是比较对象。')
        result = agent.turn(cid,'可以 你展开讲一下',track_exposure=False)
        self.assertEqual(result['paper_activity']['target']['url'],offered['url'])
        self.assertEqual(result['paper_focus']['url'],offered['url'])
        result = agent.turn(cid,'1. 什么是仿真环境\n2. 看下这篇论文之后的跟进工作？',track_exposure=False)
        self.assertEqual(result['paper_activity']['target']['url'],offered['url'])

    def test_followup_excludes_unrelated_dialogue_and_ambiguous_sources(self):
        from lodestar.agent.paper_recommendations import study_followup, notebook_declined
        paper = {'title':'Alpha','url':'https://arxiv.org/abs/2111.11111','source_type':'paper'}
        previous = dict(role='assistant',kind='answer',content='Alpha 根据动作序列进行 rollout。',
                        metadata=json.dumps({'referenced_papers':[paper]}))
        for msg in ('1. 动作序列有什么用？\n2. rollout 怎么判断长度？','所以这个可以当裁判？','展开讲一下'):
            self.assertEqual(study_followup(msg,previous,paper),paper)
        for msg in ('你好','好','下周天气怎么样？','推荐一篇论文','帮我搜一下其他工作','我不想读了',
                    '动作序列是什么？别记笔记','换一篇','讲个笑话'):
            self.assertIsNone(study_followup(msg,previous,paper),msg)
        self.assertTrue(notebook_declined('精读这篇，不用做笔记'))
        previous.update(content='Alpha 和 Beta 都有实验。要不要展开讲？',
            metadata=json.dumps({'referenced_papers':[paper,dict(paper,title='Beta',url='https://arxiv.org/abs/2111.22222')]}))
        self.assertIsNone(study_followup('可以，讲讲吧',previous,paper))

    setUp = DialogueTests.setUp
    tearDown = DialogueTests.tearDown

    def test_named_lookup_does_not_accept_a_paper_with_a_similar_name(self):
        self.assertEqual(named_paper_lookup('查找 fixture topic 的论文'),'')
        self.assertEqual(named_paper_lookup('找一下 Spider 2.0 的论文'),'Spider 2.0')
        variant = {'url':'https://arxiv.org/abs/2607.06229','title':'Spider 2.0-AIFunc: An Extension'}
        original = {'url':'https://arxiv.org/abs/2411.07763','title':'Spider 2.0: Enterprise Workflows'}
        self.assertIsNone(match_named_paper('Spider 2.0',[variant]))
        self.assertEqual(match_named_paper('Spider 2.0',[variant,original]),original)
        agent = ConversationAgent(self.ws,self.llm)
        self.llm.dialogue_step.return_value = answer('找到了一个相关基准。')
        with patch('lodestar.tools.registry.call_tool', return_value={'sources':[variant]}) as tool:
            result = agent.turn(agent.start(),'Spider 2.0 找一下关于他的论文',track_exposure=False)
        self.assertEqual(tool.call_args_list[0].args[1],'search_papers')
        self.assertEqual(tool.call_args_list[1].args[1],'search_web')
        self.assertEqual(result['request_intent'],'paper_lookup')
        self.assertEqual(result['paper_delivery']['status'],'not_found')

    def test_decline_targets_previous_paper_without_granting_study_to_candidate(self):
        old = {'url':'https://arxiv.org/abs/2612.07941','title':'Denoising Predictive Coding','source_type':'paper'}
        new = {'url':'https://arxiv.org/abs/2612.07926','title':'UnderPar','source_type':'paper'}
        agent = ConversationAgent(self.ws,self.llm)
        session = agent.start()
        repo.add_message(self.ws.conn,session,'assistant',old['title'],metadata={'paper_focus':old})
        self.llm.dialogue_step.return_value = answer('换成 [UnderPar]('+new['url']+')')
        result = agent.turn(session,'不想读这篇，你换一篇吧',track_exposure=False)
        self.assertEqual(result['request_intent'],'paper_declined')
        self.assertEqual(result['paper_activity']['target'],old)

    def test_link_corrections_keep_the_actual_paper_and_do_not_call_the_model(self):
        agent = ConversationAgent(self.ws, self.llm)
        session = agent.start()
        cue = {'url': 'https://arxiv.org/abs/2609.12354v1', 'title': 'CueMem: Memory', 'source_type': 'paper'}
        opd = {'url': 'https://arxiv.org/abs/2611.08453v1',
               'title': 'Unpacking the Compute Efficiency of Strong-to-Weak OPD against GRPO', 'source_type': 'paper'}
        other = {'url': 'https://arxiv.org/abs/2610.22732', 'title': 'TokenEconomizer: Coding Agents', 'source_type': 'paper'}
        repo.add_message(self.ws.conn, session, 'user', '介绍 CueMem')
        repo.add_message(self.ws.conn, session, 'assistant', cue['title'], metadata={'source_details': [cue]})
        repo.add_message(self.ws.conn, session, 'user', '再介绍一篇论文')
        repo.add_message(self.ws.conn, session, 'assistant', opd['title'] + '\n对比 CueMem。',
                         metadata={'source_details': [cue, opd]})
        repo.add_message(self.ws.conn, session, 'user', '论文链接')
        repo.add_message(self.ws.conn, session, 'assistant', other['title'], metadata={'source_details': [other]})
        for question in ('论文链接', '我说给我上一篇论文的链接'):
            result = agent.turn(session, question, track_exposure=False)
            self.assertIn(opd['url'], result['answer'])
            self.assertNotIn(cue['url'], result['answer'])
            self.assertEqual(result['route_reason'], 'resolved paper link')
            self.assertEqual(result['referenced_papers'][0]['url'], opd['url'])
        self.llm.dialogue_step.assert_not_called()

    def test_link_without_a_known_paper_asks_for_a_title_instead_of_inventing_one(self):
        agent = ConversationAgent(self.ws, self.llm)
        result = agent.turn(agent.start(), '论文链接', track_exposure=False)
        self.assertEqual(result['source_details'], [])
        self.assertIn('哪篇论文', result['answer'])
        self.llm.dialogue_step.assert_not_called()

    def test_compound_link_request_does_not_discard_the_second_instruction(self):
        agent = ConversationAgent(self.ws, self.llm)
        session = agent.start()
        paper = {'url': 'https://arxiv.org/abs/2609.12354', 'title': 'CueMem: Memory'}
        repo.add_message(self.ws.conn, session, 'assistant', paper['title'], metadata={'source_details': [paper]})
        self.llm.dialogue_step.return_value = answer(f"[原文]({paper['url']})\n摘要给出了记忆检索方案。")
        result = agent.turn(session, '给我这篇论文的链接，顺便概括主要结论', track_exposure=False)
        self.assertIn('记忆检索方案', result['answer'])
        self.llm.dialogue_step.assert_called_once()

    def test_multiple_referenced_papers_require_a_title_for_a_bare_link_request(self):
        agent = ConversationAgent(self.ws, self.llm)
        session = agent.start()
        first = {'url': 'https://arxiv.org/abs/2609.12354', 'title': 'CueMem: Memory'}
        second = {'url': 'https://arxiv.org/abs/2611.08453', 'title': 'TokenEconomizer: Efficiency'}
        repo.add_message(self.ws.conn, session, 'assistant', first['title'], metadata={'paper_focus': first})
        repo.add_message(self.ws.conn, session, 'user', '比较两篇论文的方法')
        repo.add_message(self.ws.conn, session, 'assistant', first['title'] + '\n' + second['title'],
                         metadata={'paper_focus': None, 'referenced_papers': [first, second]})
        result = agent.turn(session, '论文链接', track_exposure=False)
        self.assertIn('哪篇论文', result['answer'])
        self.llm.dialogue_step.assert_not_called()

    def test_new_recommendation_searches_and_filters_versions_of_introduced_papers(self):
        old = {'url': 'https://arxiv.org/abs/2609.12354v1', 'title': 'CueMem: Memory',
               'source_type': 'paper', 'content': 'OLD_BODY_CANARY'}
        new = {'url': 'https://arxiv.org/abs/2611.00001', 'title': 'A Different Paper', 'abstract': 'New method'}
        agent = ConversationAgent(self.ws, self.llm)
        session = agent.start()
        with self.ws.conn:
            self.ws.conn.execute('UPDATE agent_sessions SET evidence=? WHERE conversation_id=?',
                                 (json.dumps([old]), session))
        self.llm.dialogue_step.return_value = answer('CueMem: Memory is the paper we discussed.')
        agent.turn(session, '解释 CueMem', track_exposure=False)
        self.llm.dialogue_step.return_value = answer('A Different Paper [原文](https://arxiv.org/abs/2611.00001)')
        with patch('lodestar.tools.registry.call_tool', return_value={'sources': [
                {**old, 'url': 'https://arxiv.org/abs/2609.12354v2'}, new]}) as tool:
            result = agent.turn(session, '给我介绍一篇论文吧', track_exposure=False)
        self.assertEqual(tool.call_count, 1)
        self.assertEqual(tool.call_args.args[1], 'discover_papers')
        event = result['dialogue_events'][0]
        self.assertEqual(event['result']['excluded_previously_introduced'], 1)
        self.assertEqual([s['url'] for s in result['candidates']], [new['url']])
        packet = next(m['content'] for m in self.llm.dialogue_step.call_args.args[1]
                      if isinstance(m['content'], str) and m['content'].startswith('Current source context'))
        self.assertNotIn('OLD_BODY_CANARY', packet)
        self.assertIn('A Different Paper', packet)

    def test_explicit_old_paper_and_followups_preserve_existing_evidence(self):
        old = {'url': 'https://arxiv.org/abs/2609.12354', 'title': 'CueMem: Memory'}
        for question in ('继续讲那篇论文', '介绍 CueMem 论文', '复习之前的论文', '不用搜，介绍一篇论文'):
            self.assertFalse(discovery_request(question, known=[old]))
        self.assertFalse(discovery_request('介绍一篇论文', reference_text='用户指定的资料'))
        agent = ConversationAgent(self.ws, self.llm)
        session = agent.start()
        with self.ws.conn:
            self.ws.conn.execute('UPDATE agent_sessions SET evidence=? WHERE conversation_id=?',
                                 (json.dumps([old]), session))
        with patch('lodestar.tools.registry.call_tool') as tool:
            result = agent.turn(session, '继续讲那篇论文', track_exposure=False)
        tool.assert_not_called()
        self.assertEqual(result['evidence_reused'], 1)
