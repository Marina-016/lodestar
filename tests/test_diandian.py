import os
import unittest
from unittest.mock import MagicMock, Mock, patch

from lodestar.config import Config
from lodestar.llm import LLMClient, LLMError
from lodestar.providers.diandian import DiandianClient


class DianDianTests(unittest.TestCase):
    def config(self):
        return Config(llm_provider='diandian', model='dots3-note-prev',
                      judge_model='dots3-note-prev',
                      llm_base_url='https://note3-prev-api.askdiandian.com/v1')

    def test_completion_uses_documented_endpoint_and_header(self):
        response = Mock(ok=True)
        response.json.return_value = {
            'model': 'dots3-note-prev',
            'choices': [{'finish_reason': 'stop', 'message': {'content': 'OK'}}],
            'usage': {'total_tokens': 12},
        }
        with patch.dict(os.environ, {'DIANDIAN_API_KEY': 'test-not-real'}), \
                patch('lodestar.providers.diandian.requests.post', return_value=response) as call:
            client = LLMClient(self.config())
            self.addCleanup(client.close)
            self.assertEqual(client.complete('test', 'system', 'user', max_tokens=20), 'OK')
        self.assertEqual(call.call_args.args[0], 'https://note3-prev-api.askdiandian.com/v1/chat/completions')
        self.assertEqual(call.call_args.kwargs['headers'], {'api-key': 'test-not-real'})
        self.assertNotIn('enable_thinking', call.call_args.kwargs['json'])
        self.assertEqual(call.call_args.kwargs['json']['chat_template_kwargs'], {'enable_thinking':False})
        self.assertEqual(client._diandian.usage[0]['total_tokens'], 12)

    def test_stream_read_uses_dialogue_budget_and_preserves_shorter_deadlines(self):
        response = MagicMock()
        response.__enter__.return_value = response
        with patch.dict(os.environ, {'DIANDIAN_API_KEY': 'test-not-real'}), patch(
                'lodestar.providers.diandian.requests.post', return_value=response) as post:
            for budget in (360, 30):
                cfg = self.config()
                cfg.conversation_timeout_s = budget
                cfg.llm_thinking = True
                client = LLMClient(cfg)
                self.addCleanup(client.close)
                response.iter_lines.return_value = iter([
                    'data: {"choices":[{"delta":{"content":"ok"},"finish_reason":"stop"}]}',
                    'data: [DONE]'])
                result = client.dialogue_step('system', [{'role':'user','content':'ok'}], [])
                self.assertEqual(result['content'][0]['text'], 'ok')
                self.assertEqual(post.call_args.kwargs['timeout'], (15, budget))
            self.assertEqual(post.call_count, 2)

    def test_server_error_identifies_upstream_and_keeps_specific_diagnostics(self):
        from lodestar.response_copy import error_message
        message = error_message({'code':'http_error', 'http_status':500})
        self.assertIn('服务端', message)
        self.assertIn('HTTP 500', message)
        self.assertNotIn('密钥', message)
        self.assertIn('额度', error_message({'code':'quota_exhausted', 'http_status':503}))

    def test_dialogue_read_timeout_never_replays_request(self):
        from requests.exceptions import ReadTimeout
        from lodestar.llm import error_details
        with patch.dict(os.environ, {'DIANDIAN_API_KEY': 'test-not-real'}), patch(
                'lodestar.providers.diandian.requests.post', side_effect=ReadTimeout()) as post:
            client = LLMClient(self.config())
            self.addCleanup(client.close)
            with self.assertRaises(LLMError) as caught:
                client.dialogue_step('system', [{'role':'user','content':'ok'}], [])
            self.assertEqual(error_details(caught.exception)['code'], 'timeout')
            post.assert_called_once()

    def test_explicit_thinking_uses_only_documented_field(self):
        cfg = self.config()
        cfg.llm_thinking = True
        adapter = None
        with patch.dict(os.environ, {'DIANDIAN_API_KEY': 'test-not-real'}):
            adapter = DiandianClient(cfg)
        self.assertEqual(adapter.openai_options(), {'chat_template_kwargs': {'enable_thinking': True}})

    def test_default_off_and_on_remain_distinct(self):
        from lodestar.providers.capabilities import apply_reasoning,reasoning_choices
        from lodestar.providers.reasoning import diandian_options
        cfg=self.config()
        default=apply_reasoning(cfg,'default')
        off=apply_reasoning(default,'off')
        self.assertEqual(diandian_options(default),{})
        self.assertEqual(diandian_options(off),{'chat_template_kwargs':{'enable_thinking':False}})
        self.assertEqual(reasoning_choices(off)['value'],'off')
        self.assertEqual(diandian_options(apply_reasoning(off,'on')),{'chat_template_kwargs':{'enable_thinking':True}})

    def test_rejects_non_documented_endpoint_and_catalog_guessing(self):
        cfg = self.config()
        cfg.llm_base_url = 'https://example.test/v1'
        with patch.dict(os.environ, {'DIANDIAN_API_KEY': 'test-not-real'}):
            with self.assertRaises(LLMError):
                LLMClient(cfg)
        with patch.dict(os.environ, {'DIANDIAN_API_KEY': 'test-not-real'}):
            client = LLMClient(self.config())
            self.addCleanup(client.close)
            with self.assertRaisesRegex(LLMError, 'catalog'):
                client.list_models()

    def test_kill_switch_prevents_client_creation(self):
        cfg = self.config()
        cfg.model_calls_disabled = True
        with patch.dict(os.environ, {'DIANDIAN_API_KEY': 'test-not-real'}):
            with self.assertRaisesRegex(LLMError, 'disabled'):
                LLMClient(cfg)


if __name__ == '__main__':
    unittest.main()
