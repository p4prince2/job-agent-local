"""Tests for Web & Social Media Ingestion Tools (per SPEC.md §7)."""

import unittest
from tools.web_tools import WebTools
from agents.supervisor import SupervisorAgent
from llm.mock_provider import MockProvider


class TestWebTools(unittest.TestCase):
    def setUp(self):
        self.tools = WebTools(timeout=5)

    def test_extract_urls(self):
        text = "Check this post: https://x.com/satyanadella/status/2109631106404487523?s=20 and https://github.com/p4prince2"
        urls = self.tools.extract_urls(text)
        self.assertEqual(len(urls), 2)
        self.assertIn("https://x.com/satyanadella/status/2109631106404487523?s=20", urls)
        self.assertIn("https://github.com/p4prince2", urls)

    def test_clean_tweet_html(self):
        html_snippet = '<blockquote class="twitter-tweet"><p lang="en">Today we announce our biggest bet on silicon.<br><br>Scaling Maia family to multi-gigawatt deployments.</p>&mdash; Satya Nadella (@satyanadella) <a href="...">October 12, 2026</a></blockquote>'
        cleaned = self.tools._clean_tweet_html(html_snippet)
        self.assertIn("Today we announce our biggest bet on silicon.", cleaned)
        self.assertIn("Scaling Maia family to multi-gigawatt deployments.", cleaned)
        self.assertNotIn("<blockquote", cleaned)
        self.assertNotIn("<p>", cleaned)
        self.assertNotIn("&mdash;", cleaned)

    def test_supervisor_url_routing(self):
        supervisor = SupervisorAgent(llm=MockProvider())
        url_prompt = "https://x.com/satyanadella/status/2109631106404487523?s=20"
        route = supervisor.route_task(url_prompt)
        self.assertIn("ContentAgent", route)

    def test_x_host_matching_and_oembed_encoding(self):
        from unittest.mock import MagicMock, patch

        # Unrelated domain containing 'x.com' must go to generic web fetcher
        mock_generic = MagicMock(status_code=200, text="<html><title>Generic</title></html>")
        with patch("tools.web_tools.requests.get", return_value=mock_generic) as mock_get:
            res = self.tools.fetch_url_content("https://example.com/firefox.com/status/123")
            self.assertEqual(res["platform"], "web")
            self.assertEqual(mock_get.call_args[0][0], "https://example.com/firefox.com/status/123")

        # X oEmbed URL must percent-encode query parameters
        mock_oembed = MagicMock(status_code=200)
        mock_oembed.json.return_value = {"html": "<p>Hello</p>", "author_name": "Test"}
        target_url = "https://x.com/user/status/123?s=20&t=abc"
        with patch("tools.web_tools.requests.get", return_value=mock_oembed) as mock_get:
            res = self.tools._fetch_x_oembed(target_url)
            self.assertTrue(res["success"])
            called_url = mock_get.call_args[0][0]
            self.assertIn("url=https%3A%2F%2Fx.com%2Fuser%2Fstatus%2F123%3Fs%3D20%26t%3Dabc", called_url)
            self.assertNotIn("&t=abc", called_url)


if __name__ == "__main__":
    unittest.main()
