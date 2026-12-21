import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "data" / "helperScripts"))

from generate_challenge_pools import generate_pools  # noqa: E402


class ChallengeAvailabilityTests(unittest.TestCase):
    def test_filters_retired_crafting_and_either_end_of_a_grant(self):
        skills = [
            {"id": "old-skill", "name": "Old Skill", "type": "active", "crafting": {"types_raw": ["Old School"]}},
            {"id": "live-skill", "name": "Live Skill", "type": "active", "crafting": {"types_raw": ["Sword"]}},
        ]
        grants = [
            ("Old Item", "old-item", "Live Skill"),
            ("Current Item", "current-item", "Live Skill"),
            ("Stale Grant", "stale-grant", "Old Skill"),
        ]
        items = {key: {"name": name, "key": key, "granted_skills": [{"name": skill}]}
                 for name, key, skill in grants}
        overrides = {"strictUniqueGrantedSkills": [{"uniqueName": name, "skillName": skill}
                                                  for name, _, skill in grants]}
        catalog = {"_meta": {"availability": {"patch": "1.0.0c"}}, "entities": [
            {"id": "skill:old-skill", "availability": {"status": "removed"}},
            {"id": "unique:old-item", "availability": {"status": "legacy"}},
        ]}

        pools = generate_pools(skills, {"items": items}, overrides, catalog)
        self.assertEqual(pools["meta"]["availabilityPatch"], "1.0.0c")
        self.assertEqual([row["label"] for row in pools["craftingTypes"]], ["Sword"])
        self.assertEqual([row["uniqueName"] for row in pools["strictUniqueGrantedSkills"]], ["Current Item"])
