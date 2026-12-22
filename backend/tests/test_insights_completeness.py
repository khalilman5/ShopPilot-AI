"""Completeness contract of the AI explanations (real Gemini answer omitted a channel).

Required subjects come from the engine only: the selected product (and the presented
product when it differs), the executed channel and the channels the channel engine rates
"Prioritaire" or "Recommandé". Other subjects are optional. Mocked answers only.
"""

import unittest

from strategy import insights as ins
from strategy.channels import select_channels
from tests.test_insights_reliability import outcome, realistic
from tests.test_strategy_insights import run_for


def required(run):
    return ins.build_insights_input(run)["required_explanations"]


class ContractTests(unittest.TestCase):

    def setUp(self):
        self.run = run_for()  # no store, no contact list: some channels are not recommended
        self.facts = ins.build_insights_input(self.run)
        self.required = self.facts["required_explanations"]
        self.optional = [c["channel_id"] for c in self.facts["channels"]
                         if c["channel_id"] not in self.required["channels"]]
        self.assertTrue(self.optional, "fixture must have a non-recommended channel")

    def test_required_subjects_come_from_the_engine(self):
        levels = {r.channel_id: r.level for r in self.run.channels.recommendations}
        self.assertEqual(self.required["channels"],
                         [r.channel_id for r in self.run.plan.channel_roles
                          if r.role == "executed" or levels[r.channel_id] in ("prioritaire", "recommande")])
        self.assertIn("instagram", self.required["channels"])
        self.assertEqual(self.required["products"], [self.run.diagnosis.selected_product_id])
        flags = {c["channel_id"]: c["explanation_required"] for c in self.facts["channels"]}
        self.assertEqual({k for k, v in flags.items() if v}, set(self.required["channels"]))
        # The channel engine itself is untouched.
        self.assertEqual(self.run.channels, select_channels(self.run.request.profile))

    def test_prompt_lists_exactly_the_required_subjects(self):
        prompt = ins.build_insights_prompt(self.facts)
        section = prompt.split("SUJETS À EXPLIQUER OBLIGATOIREMENT", 1)[1].split("<donnees_strategie>")[0]
        for cid in self.required["channels"]:
            self.assertIn(f"channel_id {cid} (", section)
        for cid in self.optional:
            self.assertNotIn(f"channel_id {cid} (", section)
        self.assertIn(f"product_id {self.required['products'][0]}", section)
        self.assertIn("N'omets aucun sujet obligatoire", prompt)

    def only(self, channels=None, products=None, **changes):
        draft = realistic(self.run, **changes)
        if channels is not None:
            draft["channels"] = [c for c in draft["channels"] if c["channel_id"] in channels]
        if products is not None:
            draft["products"] = [p for p in draft["products"] if p["product_id"] in products]
        return draft

    def status(self, draft):
        return outcome(self.run, draft)[0]

    def test_all_required_channels_explained_is_accepted(self):
        result = self.status(self.only(channels=self.required["channels"]))
        self.assertEqual(result.status, "generated", result.issues)
        self.assertEqual([c.channel_id for c in result.insights.channels], self.required["channels"])
        levels = {r.channel_id: r.level_label for r in self.run.channels.recommendations}
        self.assertTrue(all(c.level == levels[c.channel_id] for c in result.insights.channels))

    def test_optional_channel_omitted_is_accepted(self):
        result = self.status(self.only(channels=self.required["channels"] + self.optional[1:]))
        self.assertEqual(result.status, "generated", result.issues)

    def test_explaining_optional_channels_is_still_allowed(self):
        self.assertEqual(self.status(self.only()).status, "generated")

    def test_required_channel_omitted_is_rejected_and_named(self):
        missing = self.required["channels"][-1]
        kept = [c for c in self.required["channels"] if c != missing]
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            result = self.status(self.only(channels=kept))
        self.assertEqual(result.status, "rejected")
        issue = next(i for i in result.issues if i.code == "missing_subject")
        name = next(c["name"] for c in self.facts["channels"] if c["channel_id"] == missing)
        self.assertIn(name, issue.message)

    def test_unknown_channel_is_rejected(self):
        draft = self.only()
        draft["channels"].append({"channel_id": "snapchat", "explanation": "Snapchat.",
                                  "evidence_ids": ["channel.instagram"]})
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            result = self.status(draft)
        self.assertIn("unknown_subject", {i.code for i in result.issues})

    def test_required_product_omitted_is_rejected_optional_product_accepted(self):
        selected = self.required["products"][0]
        others = [p["product_id"] for p in self.facts["products"] if p["product_id"] != selected]
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            result = self.status(self.only(products=others))
        self.assertIn("missing_subject", {i.code for i in result.issues})
        self.assertEqual(self.status(self.only(products=[selected])).status, "generated")

    def test_invalid_evidence_and_invented_numbers_still_rejected(self):
        draft = self.only(channels=self.required["channels"])
        draft["channels"][0]["evidence_ids"] = ["channel.inexistant"]
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            self.assertIn("unknown_evidence", {i.code for i in self.status(draft).issues})
        draft = self.only(channels=self.required["channels"],
                          first_priority="Visez 137 messages INFO cette semaine.")
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            self.assertIn("unsupported_number", {i.code for i in self.status(draft).issues})

    def test_existing_french_explanation_is_accepted(self):
        result = self.status(realistic(self.run))
        self.assertEqual((result.status, result.insights.language), ("generated", "fr"))


class FollowUpTests(unittest.TestCase):

    def test_presented_product_is_required_when_nothing_is_eligible(self):
        run = run_for(stock_a=0, stock_b=0)
        req = required(run)
        self.assertEqual(req["products"], [run.presented_product_id])
        draft = realistic(run)
        draft["products"] = [p for p in draft["products"] if p["product_id"] != run.presented_product_id]
        with self.assertLogs("shoppilot.strategy.insights", "WARNING"):
            self.assertIn("missing_subject", {i.code for i in outcome(run, draft)[0].issues})


if __name__ == "__main__":
    unittest.main()
