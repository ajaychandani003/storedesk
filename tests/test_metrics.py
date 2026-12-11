import unittest

from app.metrics import (
    ConversationMetrics,
    calculate_cost_usd,
    normalize_model_id,
)


class TestMetrics(unittest.TestCase):
    def test_normalize_cross_region_prefix(self):
        self.assertEqual(
            normalize_model_id("apac.amazon.nova-pro-v1:0"),
            "amazon.nova-pro-v1:0",
        )
        self.assertEqual(
            normalize_model_id("au.anthropic.claude-sonnet-4-6"),
            "anthropic.claude-sonnet-4-6",
        )

    def test_nova_pro_and_lite_cost_conversion(self):
        # Nova Pro: $0.80/1M input, $3.20/1M output, $0.80/1M cache_write, $0.20/1M cache_read
        pro_cost = calculate_cost_usd(
            model_id="apac.amazon.nova-pro-v1:0",
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            cache_read_tokens=1_000_000,
            cache_write_tokens=1_000_000,
        )
        self.assertAlmostEqual(pro_cost, 0.80 + 3.20 + 0.20 + 0.80, places=6)

        # Nova Lite: $0.06/1M input, $0.24/1M output, $0.06/1M cache_write, $0.015/1M cache_read
        lite_cost = calculate_cost_usd(
            model_id="apac.amazon.nova-lite-v1:0",
            input_tokens=1_000_000,
            output_tokens=1_000_000,
            cache_read_tokens=1_000_000,
            cache_write_tokens=1_000_000,
        )
        self.assertAlmostEqual(lite_cost, 0.06 + 0.24 + 0.015 + 0.06, places=6)

    def test_conversation_metrics_aggregation(self):
        conv = ConversationMetrics(conversation_id="T01")
        conv.record_agent(
            agent="orders_specialist",
            model_id="apac.amazon.nova-lite-v1:0",
            model_calls=2,
            input_tokens=100,
            output_tokens=150,
            cache_read_tokens=3000,
            cache_write_tokens=0,
        )
        conv.record_agent(
            agent="router",
            model_id="apac.amazon.nova-pro-v1:0",
            model_calls=2,
            input_tokens=200,
            output_tokens=180,
            cache_read_tokens=3500,
            cache_write_tokens=0,
        )
        conv.ttft_seconds = 1.45

        self.assertEqual(conv.model_calls, 4)
        self.assertEqual(conv.input_tokens, 300)
        self.assertEqual(conv.output_tokens, 330)
        self.assertEqual(conv.cache_read_tokens, 6500)
        self.assertEqual(conv.cache_write_tokens, 0)
        self.assertEqual(conv.total_tokens, 7130)
        self.assertGreater(conv.cost_usd, 0.0)
        self.assertIn("cache_read=6500", conv.format_summary())
        self.assertIn("cost=$", conv.format_summary())
        self.assertIn("ttft=1.45s", conv.format_summary())


if __name__ == "__main__":
    unittest.main()
