"""Alibaba OpenAI-compatible adapter with bounded requests and usage records."""
import requests
from urllib.parse import urlsplit
from lodestar.providers.reasoning import dashscope_options
from lodestar.providers.openai_chat import OpenAIChat

class DashScopeClient(OpenAIChat):
    """Own an injected requests-compatible transport; never close shared requests.

    An injected transport (including one assigned to ``http`` after construction)
    belongs to this adapter. Use a separate transport for each active client.
    """
    provider_name = 'DashScope'
    json_response_format = True

    def __init__(self, config, *, http=None):
        super().__init__(config, http=requests if http is None else http, key_name='DASHSCOPE_API_KEY')
        parts = urlsplit(self.base_url)
        if parts.scheme != 'https' or not parts.hostname or not (parts.hostname == 'dashscope.aliyuncs.com' or parts.hostname.endswith('.maas.aliyuncs.com')) or parts.username or parts.password or parts.query:
            raise ValueError('DashScope requires an official HTTPS endpoint')

    @property
    def headers(self):
        return {'Authorization': 'Bearer ' + self.key}

    def openai_options(self, *, structured=False):
        return dashscope_options(self.config, structured=structured)

    def list_models(self):
        """Read the official catalog, without inference or search charges."""
        parts = urlsplit(self.base_url)
        url = parts.scheme + '://' + parts.netloc + '/api/v1/models'
        models = []
        for page in (1, 2, 3):
            response = self.http.get(url, headers=self.headers,
                params={'capabilities': 'TG', 'page_size': 100, 'page_no': page},
                timeout=min(10, self.config.llm_timeout_s))
            if not response.ok:
                response.raise_for_status()
            data = response.json()
            if data.get('success') is False or not isinstance(data.get('output'), dict):
                raise ValueError('Invalid model catalog response')
            output = data['output']
            batch = output.get('models', [])
            models.extend(m['model'] for m in batch if isinstance(m, dict) and isinstance(m.get('model'), str))
            if not batch or page * 100 >= output.get('total', page * 100):
                break
        if not models:
            raise ValueError('Model catalog returned no valid model IDs')
        return list(dict.fromkeys(models))

    @staticmethod
    def completion_text(data):
        choice = data['choices'][0]
        return choice, choice.get('message', {}).get('content')
