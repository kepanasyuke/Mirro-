# -*- coding: utf-8 -*-
"""ReAct-цикл: мысль → инструмент → наблюдение (algos/react.py)."""
import os
import sys
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from algos import react
from core import mirro_core as mc


class TestReactRun(unittest.TestCase):
    def test_default_tools_present(self):
        self.assertEqual(set(react._default_tools().keys()),
                         {"search_base", "graph_lookup", "compare", "calculator",
                          "units", "two_hop"})

    def test_units_chain(self):
        res = react.run("5 миль в километрах", tools={
            "two_hop": lambda q: None,
        })
        self.assertEqual(res["sources"], ["units"])
        self.assertEqual(res["steps"][0]["action"], "units")
        self.assertIn("8.0467", res["answer"])

    def test_plan_includes_two_hop_for_causal_question(self):
        plan = react._plan_actions("почему солнце светит?",
                                   react._default_tools())
        self.assertIn("two_hop", plan)
        self.assertIn("graph_lookup", plan)

    def test_plan_has_units_first_for_conversion(self):
        plan = react._plan_actions("5 км в метрах", react._default_tools())
        self.assertEqual(plan[0], "units")

    def test_two_hop_tool_filters_noise_and_weak_chains(self):
        from algos import graph_infer
        old_infer = graph_infer.infer_two_hop
        old_weight = react._neighbor_weight
        graph_infer.infer_two_hop = lambda topic, kg, limit=3: [
            "вода связано с энергия через жизнь",
            "вода связано с градусов через 100 градусов",
            "вода связано с решишь через почему",
        ]
        react._neighbor_weight = lambda kg, a, b: 2.0
        try:
            ans = react._two_hop_tool("почему вода важна")
        finally:
            graph_infer.infer_two_hop = old_infer
            react._neighbor_weight = old_weight
        self.assertEqual(ans, "вода связано с энергия через жизнь")

    def test_two_hop_tool_rejects_weak_chain(self):
        from algos import graph_infer
        old_infer = graph_infer.infer_two_hop
        old_weight = react._neighbor_weight
        graph_infer.infer_two_hop = lambda topic, kg, limit=3: [
            "вода связано с энергия через жизнь",
        ]
        react._neighbor_weight = lambda kg, a, b: 0.3
        try:
            ans = react._two_hop_tool("почему вода важна")
        finally:
            graph_infer.infer_two_hop = old_infer
            react._neighbor_weight = old_weight
        self.assertIsNone(ans)

    def test_invented_numbers_observation_rejected(self):
        res = react.run("что такое вода?", tools={
            "graph_lookup": lambda q: None,
            "search_base": lambda q: "Вода кипит при +373 градусах.",
            "two_hop": lambda q: None,
        })
        self.assertEqual(res["answer"], "")
        self.assertEqual(res["sources"], [])
        self.assertEqual(res["steps"][1]["observation"], "")

    def test_answer_looks_bad_observation_rejected(self):
        old = mc.answer_looks_bad
        mc.answer_looks_bad = lambda q, a: True
        try:
            res = react.run("что такое вода?", tools={
                "graph_lookup": lambda q: None,
                "search_base": lambda q: "Вода — прозрачная жидкость.",
                "two_hop": lambda q: None,
            })
        finally:
            mc.answer_looks_bad = old
        self.assertEqual(res["answer"], "")
        self.assertEqual(res["sources"], [])

    def test_calculator_chain(self):
        calls = []
        res = react.run("сколько будет 2 + 2?", tools={
            "calculator": lambda q: (calls.append("calc"), "2 + 2 = 4")[1],
            "search_base": lambda q: "лишнее",
        })
        self.assertEqual(res["answer"], "2 + 2 = 4")
        self.assertEqual(res["sources"], ["calculator"])
        self.assertEqual(res["steps"][0]["action"], "calculator")
        self.assertTrue(res["steps"][0]["thought"])
        self.assertEqual(calls, ["calc"])

    def test_loop_collects_steps_until_answer(self):
        res = react.run("что такое вода?", tools={
            "graph_lookup": lambda q: None,
            "search_base": lambda q: "Вода — прозрачная жидкость.",
        })
        actions = [s["action"] for s in res["steps"]]
        self.assertEqual(actions, ["graph_lookup", "search_base"])
        self.assertEqual(res["steps"][0]["observation"], "")
        self.assertIn("Вода", res["steps"][1]["observation"])
        self.assertEqual(res["answer"], "Вода — прозрачная жидкость.")
        self.assertEqual(res["sources"], ["search_base"])

    def test_no_answer_returns_empty(self):
        res = react.run("абракадабра", tools={
            "search_base": lambda q: None,
            "graph_lookup": lambda q: "",
        })
        self.assertEqual(res["answer"], "")
        self.assertEqual(res["sources"], [])
        self.assertLessEqual(len(res["steps"]), 5)

    def test_max_steps_limits_steps(self):
        res = react.run("абракадабра", tools={
            "search_base": lambda q: None,
            "graph_lookup": lambda q: None,
        }, max_steps=1)
        self.assertEqual(len(res["steps"]), 1)

    def test_tool_exception_is_observation(self):
        def boom(q):
            raise RuntimeError("сломан")
        res = react.run("сколько будет 2 + 2?", tools={
            "calculator": boom,
            "search_base": lambda q: None,
            "graph_lookup": lambda q: None,
        })
        self.assertEqual(res["answer"], "")
        self.assertEqual(res["steps"][0]["action"], "calculator")


class TestTryReactInChain(unittest.TestCase):
    def test_fallback_chain_uses_react_strategy(self):
        saved = (mc._web_answer, mc._graph_infer_unknown, mc.try_react)
        mc._web_answer = lambda prompt: None
        mc._graph_infer_unknown = lambda prompt: None
        mc.try_react = lambda prompt: "ответ из ReAct"
        try:
            res = mc._fallback_chain("вопрос")
        finally:
            mc._web_answer, mc._graph_infer_unknown, mc.try_react = saved
        self.assertEqual(res["strategy"], "react")
        self.assertEqual(res["content"], "ответ из ReAct")
        self.assertEqual(res["confidence"], 0.5)

    def test_try_react_none_on_exception(self):
        old = react.run
        react.run = lambda prompt, tools=None, max_steps=5: (_ for _ in ()).throw(RuntimeError("x"))
        try:
            self.assertIsNone(mc.try_react("вопрос"))
        finally:
            react.run = old

    def test_try_react_guards_ungrounded_numbers(self):
        old = react.run
        react.run = lambda prompt, tools=None, max_steps=5: {
            "steps": [], "answer": "Вода кипит при +373 градусах.",
            "sources": ["search_base"]}
        try:
            self.assertIsNone(mc.try_react("что такое вода?"))
        finally:
            react.run = old

    def test_try_react_allows_exact_calculator_numbers(self):
        old = react.run
        react.run = lambda prompt, tools=None, max_steps=5: {
            "steps": [], "answer": "2 + 2 = 4", "sources": ["calculator"]}
        try:
            self.assertEqual(mc.try_react("сколько будет 2 + 2?"), "2 + 2 = 4")
        finally:
            react.run = old


class TestSearchBaseToolRelevance(unittest.TestCase):
    def test_topic_words_drop_conversational(self):
        self.assertEqual(react._topic_words("а можешь перКформулировать?"),
                         ["перкформулировать"])

    def test_irrelevant_candidate_rejected(self):
        old = mc.try_tfidf
        vue = ("Конечно! Вот несколько книг, которые можете рассмотреть: "
               "Vue.js: Up and Running от Callum Macrae")
        mc.try_tfidf = lambda q, c: [((("i", vue, "code")), 3.0)]
        try:
            self.assertIsNone(react._search_base_tool(
                "а можешь перКформулировать?"))
        finally:
            mc.try_tfidf = old

    def test_relevant_candidate_accepted(self):
        old = mc.try_tfidf
        ans = ("Вода — прозрачная жидкость без вкуса и запаха, "
               "без которой не живёт ни одно существо.")
        mc.try_tfidf = lambda q, c: [((("i", ans, "ru")), 3.0)]
        try:
            self.assertEqual(react._search_base_tool("что такое вода?"), ans)
        finally:
            mc.try_tfidf = old


if __name__ == "__main__":
    unittest.main()
