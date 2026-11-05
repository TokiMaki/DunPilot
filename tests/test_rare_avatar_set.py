import unittest
from datetime import datetime
from unittest.mock import patch

from server.candidates import rare_avatar as module

REAL_FIND_BOX = module.find_rare_avatar_box

class RareAvatarSetTest(unittest.TestCase):
    def setUp(self):
        self.db = module.load_rare_avatar_db()
        self.enterContext(patch.object(module, "find_rare_avatar_box", return_value={
            "itemId": "box", "itemName": "[10월]클론 레어 아바타 풀세트 상자",
            "auction": {"minUnitPrice": 40000000},
        }))
        self.enterContext(patch.object(module, "search_items_by_name", side_effect=lambda name, **kwargs: [{
            "itemId": name, "itemName": name, "jobs": [{"jobId": "job"}],
        }]))
        self.enterContext(patch.object(module, "fetch_set_item_detail", side_effect=lambda set_id: {
            "setItemOption": [
                {"setEquipCount": 3, "status": [{"name": "지능", "value": 20}]},
                {"setEquipCount": 5, "status": []},
                {"setEquipCount": 8, "status": [{"name": "지능", "value": 20}]},
            ] if set_id == self.db["setItemId"] else [
                {"setEquipCount": 8, "status": [{"name": "지능", "value": 25}]},
            ],
        }))
        self.details = self.enterContext(patch.object(module, "fetch_item_details", return_value=[]))

    def build(self, rows, baseline=None, switching=None):
        return module.build_rare_avatar_set_candidate(
            {"jobId": "job", "avatar": rows}, "지능", "추천 스킬", baseline, switching,
            emblem_stat=lambda row, stat: 0,
            skill_bonuses=lambda *args: {}, skill_contributions=lambda *args: [],
        )

    def test_empty_avatar_uses_options_and_cumulative_three_eight_set_stats(self):
        result = self.build([])["recommendation"]
        self.assertEqual(result["effects"], {"int": 150})
        self.assertEqual(len(result["targetAvatarSlots"]), 8)
        self.assertEqual(result["addedRareTopBottomCount"], 2)
        self.assertTrue(all(not slot["emblems"] for slot in result["targetAvatarSlots"]))

    def test_complete_rare_set_does_not_query_price(self):
        rows = [{"slotId": slot["slotId"], "itemRarity": "레어"} for slot in self.db["slots"]]
        self.assertIsNone(self.build(rows))
        module.find_rare_avatar_box.assert_not_called()

    def test_existing_options_and_sets_are_removed_and_switching_scope_is_separate(self):
        rows = [{"slotId": slot["slotId"], "itemId": slot["slotId"], "itemRarity": "상급",
                 "optionAbility": "지능 45 증가" if slot["slotId"] in {"HAIR", "HEADGEAR"} else ""}
                for slot in self.db["slots"]]
        switching = [{"slotId": "JACKET", "itemId": "registered", "itemRarity": "레어"}]
        self.details.return_value = [{"itemId": row["itemId"], "setItemId": "event"} for row in rows] + [
            {"itemId": "registered", "setItemId": self.db["setItemId"]},
        ]
        result = self.build(rows, {"isBuffer": True}, switching)["recommendation"]
        self.assertEqual(result["effects"], {"int": 35})
        self.assertEqual(result["bufferSimulatorChanges"]["currentStatDelta"], 35)
        self.assertEqual(result["bufferSimulatorChanges"]["switchingStatDelta"], 60)

    def test_month_window_handles_january_and_excludes_older_months(self):
        names = module.get_monthly_rare_avatar_box_names(datetime(2027, 1, 1))
        self.assertEqual(len(names), 10)
        self.assertTrue(all(name.startswith(("[1월]", "[12월]")) for name in names[:8]))
        self.assertEqual(names[8:], [
            "클론 레어 아바타 풀세트 상자",
            "클론 레어 아바타(교환불가) 풀세트 상자",
        ])

    def test_registered_top_counts_toward_switching_set_when_worn_top_is_empty(self):
        rows = [{"slotId": slot, "itemId": slot, "itemRarity": "레어", "optionAbility": "지능 55 증가"} for slot in ["HAIR", "HEADGEAR"]]
        switching = [{"slotId": "JACKET", "itemId": "registered", "itemRarity": "레어"}]
        self.details.return_value = [{"itemId": row["itemId"], "setItemId": self.db["setItemId"]} for row in rows + switching]
        changes = self.build(rows, {"isBuffer": True}, switching)["recommendation"]["bufferSimulatorChanges"]
        self.assertEqual(changes["currentStatDelta"], 40)
        self.assertEqual(changes["switchingStatDelta"], 20)

    def test_set_stat_boundaries(self):
        for count, expected in [(0, 0), (2, 0), (3, 20), (5, 20), (7, 20), (8, 40)]:
            rows = [{"slotId": str(index), "itemId": str(index)} for index in range(count)]
            details = {row["itemId"]: {"setItemId": self.db["setItemId"]} for row in rows}
            self.assertEqual(module.get_avatar_body_stat(rows, details, "지능"), expected)

    def test_monthly_price_chooses_cheapest_live_box_and_excludes_preserved_price(self):
        now = datetime(2026, 10, 23)
        names = module.get_monthly_rare_avatar_box_names(now)
        prices = {
            names[0]: {"itemId": "expensive", "auction": {"minUnitPrice": 50000000}},
            names[4]: {"itemId": "cheapest", "auction": {"minUnitPrice": 40000000}},
            names[1]: {"itemId": "expired", "isLastKnownPrice": True, "auction": {"minUnitPrice": 1}},
        }
        with patch.object(module, "get_lowest_auction_item_by_exact_name", side_effect=lambda name: prices.get(name, {})):
            self.assertEqual(REAL_FIND_BOX(now)["itemId"], "cheapest")

    def test_missing_current_detail_does_not_estimate_set_bonus(self):
        self.assertIsNone(self.build([{"slotId": "HAIR", "itemId": "unknown"}]))

    def test_box_without_month_prefix_is_found(self):
        box = {
            "itemId": "unprefixed-box",
            "itemName": "클론 레어 아바타(교환불가) 풀세트 상자",
            "auction": {"minUnitPrice": 30290000},
        }
        with patch.object(module, "get_lowest_auction_item_by_exact_name", side_effect=lambda name: box if name == box["itemName"] else {}):
            self.assertEqual(REAL_FIND_BOX(datetime(2026, 11, 5)), box)


if __name__ == "__main__":
    unittest.main()
