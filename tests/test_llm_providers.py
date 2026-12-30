"""Tests for LLM providers (per SPEC.md §3)."""

import unittest
from llm.mock_provider import MockProvider
from llm.base import LLMProvider


class TestLLMProviders(unittest.TestCase):
    def test_mock_provider_status(self):
        provider = MockProvider()
        status = provider.check_status()
        self.assertTrue(status["online"])
        self.assertEqual(status["provider"], "mock")

    def test_mock_provider_original_post_generation(self):
        provider = MockProvider()
        text = provider.generate(
            messages=[{"role": "user", "content": "Write about multi-agent systems"}],
            system_prompt="You are executing the ORIGINAL POST PIPELINE"
        )
        self.assertIn("1. LinkedIn Post", text)
        self.assertIn("2. Expanded Medium Article", text)
        self.assertIn("3. Condensed X (Twitter) Post", text)
        self.assertIn("4. Cover Image Generation Prompt", text)

    def test_mock_provider_reply_generation(self):
        provider = MockProvider()
        text = provider.generate(
            messages=[{"role": "user", "content": "Reply to this post"}],
            system_prompt="REPLY & COMMENT PIPELINE"
        )
        self.assertIn("Option 1", text)

    def test_mock_provider_json_and_daily_work(self):
        import json
        provider = MockProvider()
        json_out = provider.generate(
            messages=[{"role": "user", "content": "Route task"}],
            system_prompt="Return a valid JSON object",
            json_mode=True
        )
        parsed = json.loads(json_out)
        self.assertIn("agents", parsed)

        daily_out = provider.generate(
            messages=[{"role": "user", "content": "Plan my GATE day"}],
            system_prompt="You are the DAILY WORK AGENT for Prince."
        )
        self.assertIn("- Title:", daily_out)

    def test_bare_string_prompt_support(self):
        """Verify LLM providers accept bare strings without crashing."""
        provider = MockProvider()
        res = provider.generate("Write about multi-agent systems", system_prompt="ORIGINAL POST PIPELINE")
        self.assertIn("1. LinkedIn Post", res)

        from llm.ollama_provider import OllamaProvider
        ollama = OllamaProvider(host="http://invalid-fake-host-99999", model="llama3.2")
        # Ensure offline error is returned instead of 400 Bad Request or unhandled exception
        out = ollama.generate("Test prompt string")
        self.assertTrue(out.startswith("[Offline Error]") or out.startswith("[Ollama"))

    def test_anthropic_provider_handles_empty_content(self):
        from unittest.mock import MagicMock, patch
        from llm.anthropic_provider import AnthropicProvider

        provider = AnthropicProvider(api_key="sk-ant-test")
        mock_resp = MagicMock(status_code=200)
        mock_resp.json.return_value = {"content": []}
        with patch("llm.anthropic_provider.requests.post", return_value=mock_resp):
            self.assertEqual(provider.generate("hello"), "")


if __name__ == "__main__":
    unittest.main()
