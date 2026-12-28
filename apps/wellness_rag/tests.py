import json
from urllib.parse import urlparse
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings

from .knowledge_base import knowledge_count, search_knowledge
from .llm_client import chat_completion
from .models import Recommendation
from .public_chat import get_guest_reply


class FakeResponse:
    def __init__(self, status_code=200, payload=None):
        self.status_code = status_code
        self._payload = payload or {}

    def json(self):
        return self._payload


def ai_payload(text):
    return {"choices": [{"message": {"content": text}}]}


class KnowledgeBaseTests(TestCase):
    def test_knowledge_base_is_expanded_and_has_valid_urls(self):
        self.assertGreaterEqual(knowledge_count(), 600)
        expected = {
            "https://www.who.int/publications/i/item/9789241549912",
            "https://www.unicef.org/nepal/health",
            "https://www.who.int/news-room/fact-sheets/detail/infant-and-young-child-feeding",
        }
        urls = set()
        for _ in range(1):
            pass
        hits = search_knowledge("antenatal checkups WHO recommendations", top_k=5)
        for hit in hits:
            self.assertTrue(hit["url"].startswith("http"))
            urls.add(hit["url"])
        self.assertTrue(urls)

    def test_food_avoid_query_returns_nhs_page(self):
        hits = search_knowledge("foods to avoid", top_k=3)
        self.assertTrue(hits)
        self.assertIn("nhs.uk", hits[0]["url"])
        self.assertIn("foods-to-avoid", hits[0]["url"])

    def test_sources_always_have_http_urls(self):
        reply = get_guest_reply("What should I eat this week?")
        self.assertTrue(reply["sources"])
        for source in reply["sources"]:
            parsed = urlparse(source["url"])
            self.assertIn(parsed.scheme, ("http", "https"))
            self.assertTrue(source["name"])


class GuestChatTests(TestCase):
    @override_settings(XAI_API_KEY="", GROQ_API_KEY="")
    def test_guide_mode_returns_trusted_source(self):
        result = get_guest_reply("What should I eat this week?")
        self.assertEqual(result["mode"], "guide")
        self.assertIn("eat", result["reply"].lower())
        self.assertTrue(result["sources"])
        self.assertIn("http", result["sources"][0]["url"])

    @override_settings(XAI_API_KEY="", GROQ_API_KEY="")
    def test_urgent_symptoms_get_urgent_reply(self):
        result = get_guest_reply("I have bleeding and severe belly pain")
        self.assertEqual(result["mode"], "urgent")
        self.assertIn("hospital", result["reply"].lower())

    @override_settings(XAI_API_KEY="", GROQ_API_KEY="")
    def test_warning_signs_list(self):
        result = get_guest_reply("When should I call my doctor?")
        self.assertEqual(result["mode"], "guide")
        self.assertIn("bleeding", result["reply"].lower())
        self.assertTrue(result["sources"])
        for source in result["sources"]:
            self.assertTrue(source["url"].startswith("https://"))

    @override_settings(XAI_API_KEY="xai-test-key", XAI_MODEL="grok-4.7", GROQ_API_KEY="")
    @patch("apps.wellness_rag.llm_client.requests.post")
    def test_grok_path_is_used_and_sources_are_real(self, mock_post):
        mock_post.return_value = FakeResponse(
            200, ai_payload("Eat simple meals:\n- fruit\n- dal\n\nThis is general information, not medical advice.")
        )
        result = get_guest_reply("What should I eat?")

        self.assertEqual(result["mode"], "ai")
        self.assertIn("Eat simple meals", result["reply"])
        self.assertTrue(result["sources"])

        args, kwargs = mock_post.call_args
        self.assertEqual(args[0], "https://api.x.ai/v1/chat/completions")
        self.assertEqual(kwargs["json"]["model"], "grok-4.7")
        self.assertEqual(kwargs["headers"]["Authorization"], "Bearer xai-test-key")
        self.assertNotIn("xai-test-key", json.dumps(result["sources"]))
        self.assertNotIn("xai-test-key", result["reply"])

    @override_settings(XAI_API_KEY="bad-xai", GROQ_API_KEY="groq-test-key", GROQ_MODEL="test-groq")
    @patch("apps.wellness_rag.llm_client.requests.post")
    def test_grok_failure_falls_back_to_groq_then_guide(self, mock_post):
        mock_post.side_effect = [
            FakeResponse(401, {"error": {"message": "bad key"}}),
            FakeResponse(200, ai_payload("Groq answer. This is general information, not medical advice.")),
        ]
        text = chat_completion([{"role": "user", "content": "hi"}])
        self.assertIn("Groq answer", text)
        first_url = mock_post.call_args_list[0][0][0]
        second_url = mock_post.call_args_list[1][0][0]
        self.assertTrue(first_url.startswith("https://api.x.ai"))
        self.assertTrue(second_url.startswith("https://api.groq.com"))

        mock_post.side_effect = [FakeResponse(401, {}), FakeResponse(500, {})]
        result = get_guest_reply("What should I drink?")
        self.assertEqual(result["mode"], "guide")
        self.assertTrue(result["sources"])

    def test_public_endpoint_rejects_empty_and_accepts_question(self):
        response = self.client.post(
            "/wellness/assistant/",
            data=json.dumps({"message": "  "}),
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)

        response = self.client.post(
            "/wellness/assistant/",
            data=json.dumps({"message": "How much water do I need?"}),
            content_type="application/json",
            HTTP_HOST="localhost",
        )
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertTrue(data["reply"])
        self.assertIn(data["mode"], ("ai", "guide"))
        self.assertIsInstance(data["sources"], list)


@override_settings(XAI_API_KEY="", GROQ_API_KEY="")
class LoggedInChatTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="testmother", password="SafeTestPass123!")

    def test_chat_saves_answer_with_sources_when_no_llm(self):
        self.client.force_login(self.user)
        response = self.client.post(
            "/wellness/",
            {"query": "What should I eat during pregnancy?"},
            HTTP_HOST="localhost",
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(Recommendation.objects.filter(user=self.user).count(), 1)
        rec = Recommendation.objects.get(user=self.user)
        self.assertTrue(rec.structured_response.get("sources_used"))

    def test_urgent_question_returns_urgent_answer(self):
        self.client.force_login(self.user)
        response = self.client.post(
            "/wellness/",
            {"query": "I have severe bleeding and chest pain"},
            HTTP_HOST="localhost",
        )
        self.assertEqual(response.status_code, 200)
        rec = Recommendation.objects.get(user=self.user)
        self.assertIn("hospital", rec.response_text.lower())
