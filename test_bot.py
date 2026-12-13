import os, tempfile, unittest
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "t.db")
import bot

class T(unittest.TestCase):
    def setUp(self):
        self.faq = bot.load_faq(os.path.join(os.path.dirname(__file__), "faq.json"))
    def test_exact(self):
        a, s = bot.faq_answer("What are your opening hours?", self.faq)
        self.assertIn("9:00", a)
    def test_persian_alias(self):
        a, _ = bot.faq_answer("ساعت کاری شما چیه؟", self.faq)
        self.assertIn("9:00", a)
    def test_unknown(self):
        a, _ = bot.faq_answer("Do you sell bicycles in Berlin?", self.faq)
        self.assertIsNone(a)
    def test_history_and_handoff(self):
        c = bot.db()
        bot.save(c, 1, "user", "hi"); bot.save(c, 1, "assistant", "hello")
        self.assertEqual([m["role"] for m in bot.history(c, 1)], ["user", "assistant"])
        bot.set_handoff(c, 1, True); self.assertTrue(bot.in_handoff(c, 1))
        bot.set_handoff(c, 1, False); self.assertFalse(bot.in_handoff(c, 1))
    def test_llm_disabled(self):
        self.assertIsNone(bot.llm_answer("x", [], self.faq))

if __name__ == "__main__":
    unittest.main()
