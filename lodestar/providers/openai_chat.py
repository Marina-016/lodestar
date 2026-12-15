"""Shared non-streaming chat transport for OpenAI-compatible providers."""
import os

import requests

from lodestar.providers.errors import raise_for_status


class OpenAIChat:
    def __init__(self, config, *, http, key_name):
        self.config = config
        self.http = http
        self._closed = False
        self.key = os.getenv(key_name)
        if not self.key:
            raise ValueError(f'Missing {key_name}')
        self.base_url = config.llm_base_url.rstrip('/')
        self.usage = []

    def close(self):
        if not self._closed:
            self._closed = True
            close = getattr(self.http, 'close', None) if self.http is not requests else None
            if close is not None:
                close()

    def complete(self, role, model, system, user, max_tokens, *, json_mode=False):
        payload = {
            'model': model, 'max_tokens': max_tokens, 'temperature': self.config.temperature,
            'messages': [{'role': 'system', 'content': system}, {'role': 'user', 'content': user}],
            **self.openai_options(structured=json_mode),
        }
        if json_mode and self.json_response_format:
            payload['response_format'] = {'type': 'json_object'}
        response = self.http.post(self.base_url + '/chat/completions', headers=self.headers,
                                  json=payload, timeout=self.config.llm_timeout_s)
        if not response.ok:
            raise_for_status(response)
        data = response.json()
        choice, text = self.completion_text(data)
        self.usage.append({'role': role, 'model': data.get('model', model),
                           'finish_reason': choice.get('finish_reason'), **(data.get('usage') or {})})
        if choice.get('finish_reason') == 'length':
            raise ValueError(f'{self.provider_name} output truncated; increase the explicit output budget')
        if not isinstance(text, str) or not text.strip():
            raise ValueError(f'{self.provider_name} returned empty text')
        return text
