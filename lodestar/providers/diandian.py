"""DianDian's documented OpenAI-compatible chat adapter.

The service uses an ``api-key`` header rather than a Bearer authorization
header.  Keeping that distinction in this small adapter prevents a gateway
credential from leaking into Anthropic or DashScope request paths.
"""
from __future__ import annotations

from urllib.parse import urlsplit

import requests

from lodestar.providers.openai_chat import OpenAIChat
from lodestar.providers.reasoning import diandian_options


class DiandianClient(OpenAIChat):
    """Minimal, documented OpenAI-compatible transport for ``dots3-note-prev``."""

    provider_name = 'DianDian'
    json_response_format = False  # This provider uses the prompt contract for JSON output.

    def __init__(self, config, *, http=None):
        super().__init__(config, http=requests if http is None else http, key_name='DIANDIAN_API_KEY')
        parts = urlsplit(self.base_url)
        if (parts.scheme != "https" or parts.hostname != "note3-prev-api.askdiandian.com"
                or parts.username or parts.password or parts.query or parts.fragment
                or parts.path.rstrip("/") != "/v1"):
            raise ValueError("DianDian requires its documented HTTPS /v1 endpoint")

    @property
    def headers(self):
        return {"api-key": self.key}

    def openai_options(self, *, structured=False):
        return diandian_options(self.config, structured=structured)

    def list_models(self):
        # The supplied service documentation only guarantees the configured
        # model endpoint.  Do not invent an undocumented catalog request.
        raise ValueError("DianDian does not expose a documented model catalog")

    @staticmethod
    def completion_text(data):
        try:
            choice = data["choices"][0]
            message = choice["message"]
        except (KeyError, IndexError, TypeError) as error:
            raise ValueError("DianDian returned an invalid completion") from error
        text = message.get("content") if isinstance(message, dict) else None
        if isinstance(text, list):
            text = "".join(part.get("text", "") for part in text if isinstance(part, dict))
        return choice, text
