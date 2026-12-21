import importlib.util
import json
import sys
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "data/helperScripts"))
SPEC = importlib.util.spec_from_file_location(
    "enrich_passives", ROOT / "data/helperScripts/enrich_passives.py"
)
MODULE = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(MODULE)
CATALOG_SPEC = importlib.util.spec_from_file_location(
    "generate_recommendation_catalog_v3", ROOT / "data/helperScripts/generate_recommendation_catalog_v3.py"
)
CATALOG_MODULE = importlib.util.module_from_spec(CATALOG_SPEC)
CATALOG_SPEC.loader.exec_module(CATALOG_MODULE)


class PassiveLocalityTest(unittest.TestCase):
    def test_live_classes_have_valid_starts(self):
        core = json.loads((ROOT / "data/core-data.json").read_text())
        classes = {
            "Witch": (1, "int"), "Ranger": (2, "dex"), "Duelist": (3, "str_dex"),
            "Shadow": (4, "dex_int"), "Warrior": (6, "str"), "Sorceress": (7, "int"),
            "Huntress": (8, "dex"), "Mercenary": (9, "str_dex"), "Monk": (10, "dex_int"),
            "Druid": (11, "str_int"),
        }
        self.assertEqual({
            name: (row["passiveTreeCharacterId"], row["passiveTreeStart"])
            for name, row in core["Classes"].items()
        }, classes)
        self.assertEqual(MODULE.PASSIVE_TREE_CLASS_NAMES, {
            character_id: name for name, (character_id, _) in classes.items()
        })
        self.assertEqual(MODULE.PASSIVE_TREE_STARTS, {
            "str": 47175, "dex": 50459, "int": 54447,
            "str_dex": 50986, "dex_int": 44683, "str_int": 61525,
        })
        tree = json.loads((ROOT / "data/datamined/Default.json").read_text())
        self.assertEqual(set(tree["roots"]), set(MODULE.PASSIVE_TREE_STARTS.values()))

    def test_connections_are_undirected_and_invalid_nodes_do_not_route(self):
        rows = [
            {"PassiveSkillGraphId": 1, "SkillType": 0, "Ascendancy": None},
            {"PassiveSkillGraphId": 2, "SkillType": 0, "Ascendancy": None},
            {"PassiveSkillGraphId": 3, "SkillType": 0, "Ascendancy": None, "IsAnointmentOnly": True},
            {"PassiveSkillGraphId": 4, "SkillType": 0, "Ascendancy": None},
            {"PassiveSkillGraphId": 5, "SkillType": 0, "Ascendancy": None, "MasteryGroup": 7},
            {"PassiveSkillGraphId": 6, "SkillType": 0, "Ascendancy": None, "MasteryGroup": 7, "IsNotable": True},
            {"PassiveSkillGraphId": 7, "SkillType": 1, "Ascendancy": None, "IsNotable": True},
        ]
        tree = {"groups": [{"passives": [
            {"hash": 1, "connections": [2]},
            {"hash": 2, "connections": [3, 6, 7]},
            {"hash": 3, "connections": [4]},
        ]}]}
        graph = MODULE.build_passive_tree_adjacency(tree, rows)
        self.assertIn(1, graph[2])
        self.assertNotIn(3, graph)
        self.assertNotIn(5, graph)
        self.assertNotIn(7, graph)
        self.assertNotIn(4, MODULE.shortest_path_distances(graph, 1))
        self.assertEqual(MODULE.shortest_path_distances(graph, 1)[6], 2)

    def test_third_distance_cutoff_preserves_ties(self):
        distances = {
            "dex": {9: 12}, "dex_int": {9: 13}, "str_dex": {9: 15},
            "int": {9: 15}, "str": {9: 21}, "str_int": {9: 24},
        }
        self.assertEqual(
            MODULE.closest_passive_tree_starts(distances, 9),
            ["dex", "dex_int", "int", "str_dex"],
        )

    def test_owned_nodes_get_position_without_becoming_travel_shortcuts(self):
        rows = [
            {"_rid": 1, "PassiveSkillGraphId": 1, "SkillType": 0, "Ascendancy": None},
            {"_rid": 2, "PassiveSkillGraphId": 2, "SkillType": 0, "Ascendancy": None},
            {"_rid": 3, "PassiveSkillGraphId": 3, "SkillType": 0, "Ascendancy": 28},
            {"_rid": 4, "PassiveSkillGraphId": 4, "SkillType": 0, "Ascendancy": 28},
        ]
        tree = {"groups": [{"passives": [
            {"hash": 1, "connections": [3]},
            {"hash": 3, "connections": [4]},
            {"hash": 4, "connections": [2]},
        ]}]}
        ordinary = MODULE.build_passive_tree_adjacency(tree, rows)
        ordinary_distances = {"str": MODULE.shortest_path_distances(ordinary, 1)}
        self.assertNotIn(2, ordinary_distances["str"])
        self.assertNotIn(3, ordinary)
        owned = MODULE.ascendancy_owned_distances(tree, rows, ordinary, ordinary_distances)
        self.assertEqual(owned["str"][3], 1)
        self.assertEqual(owned["str"][4], 2)

    def test_indirect_oracle_ownership_is_resolved_from_datamined_references(self):
        rows = json.loads((ROOT / "data/datamined/passiveskills.json").read_text())
        ascendancies = MODULE.build_ascendancy_map_from_file(
            json.loads((ROOT / "data/datamined/ascendancy.json").read_text())
        )
        owner_by_id, owner_by_graph = MODULE.resolve_passive_ascendancy_owners(rows, ascendancies)
        first_sting = next(row for row in rows if row["Id"] == "oracle_poison5")
        self.assertEqual(owner_by_id["oracle_poison5"], "Oracle")
        self.assertIn(first_sting["PassiveSkillGraphId"], owner_by_graph)

    def test_generated_ordinary_notables_have_locality_or_are_reported(self):
        enriched = json.loads((ROOT / "data/enriched/passives_enriched.json").read_text())
        report = json.loads((ROOT / "data/enriched/passive_scrape_report.json").read_text())
        reported = {row["id"] for row in report["ordinaryNotablesMissingFromGraph"]}
        for node in enriched["nodes"]:
            if node["type"] == "notable":
                self.assertTrue(node.get("passiveTreeStarts") or node["id"] in reported, node["name"])
                self.assertLessEqual(len(node.get("passiveTreeStarts", [])), 6)

    def test_real_class_overrides_resolve_and_inherit_physical_locality(self):
        enriched = json.loads((ROOT / "data/enriched/passives_enriched.json").read_text())["nodes"]
        by_name = {row["name"]: row for row in enriched}
        for original_name, replacement_name, character_id, class_name in [
            ("Honed Instincts", "Primal Instinct", 8, "Huntress"),
            ("Relentless Vindicator", "Guardian of the Wilds", 11, "Druid"),
        ]:
            original, replacement = by_name[original_name], by_name[replacement_name]
            self.assertIn(character_id, original["overriddenForClassIds"])
            self.assertEqual(replacement["classOverride"]["className"], class_name)
            self.assertEqual(replacement["passiveTreeStarts"], original["passiveTreeStarts"])
        # This real Witch mapping proves a non-notable physical slot can emit a
        # notable replacement, based on the replacement's status.
        self.assertEqual(by_name["Minion Life"]["classOverride"]["characterId"], 1)
        self.assertEqual(by_name["Minion Life"]["type"], "notable")

        by_id = {row["id"]: row for row in enriched}
        for original_id, replacement_id, character_id, sibling_id, start in [
            ("armour_and_evasion28", "duelist_class_start9", 3, 9, "str_dex"),
            ("evasion_and_energy_shield35_", "shadow_class_start29", 4, 10, "dex_int"),
        ]:
            original, replacement = by_id[original_id], by_id[replacement_id]
            self.assertEqual(original["overriddenForClassIds"], [character_id, sibling_id])
            self.assertEqual(replacement["classOverride"]["characterId"], character_id)
            self.assertTrue(replacement["classOverride"]["localityResolved"])
            self.assertEqual(replacement["passiveTreeStarts"], original["passiveTreeStarts"])
            self.assertIn(start, replacement["passiveTreeStarts"])

    def test_override_reference_validation_and_notable_status_changes(self):
        passives = json.loads((ROOT / "data/datamined/passiveskills.json").read_text())
        overrides = json.loads((ROOT / "data/datamined/classpassiveskilloverrides.json").read_text())
        tree = json.loads((ROOT / "data/datamined/Default.json").read_text())
        graph = MODULE.build_passive_tree_adjacency(tree, passives)
        distances = {start: MODULE.shortest_path_distances(graph, root)
                     for start, root in MODULE.PASSIVE_TREE_STARTS.items()}
        defaults, replacements, diagnostics = MODULE.resolve_class_passive_overrides(
            passives, overrides, distances, tree
        )
        self.assertEqual(len(overrides), 255)
        self.assertEqual(sum(map(len, defaults.values())), len(overrides))
        self.assertEqual(sum(map(len, replacements.values())), len(overrides))
        self.assertFalse([row for row in diagnostics if row["reason"].startswith("unresolved_")])
        for character_id, count in ((3, 30), (4, 35)):
            rows = [row for entries in replacements.values() for row in entries
                    if row["characterId"] == character_id]
            self.assertEqual(len(rows), count)
            self.assertTrue(all(row["issue"] is None for row in rows))
        by_rid = {row["_rid"]: row for row in passives}
        changes = [(bool(by_rid[row["SkillToOverride"]].get("IsNotable")),
                    bool(by_rid[row["Override"]].get("IsNotable"))) for row in overrides]
        self.assertIn((True, False), changes)
        self.assertIn((False, True), changes)

    def test_passive_fact_direction_rejects_defense_and_recovery_mentions(self):
        from lib.recommendation_semantics import parse_evidence

        def roles(stat_id):
            return {
                CATALOG_MODULE.passive_fact_offense_role(fact)
                for fact in parse_evidence("stat_id", stat_id, "passive")
            } - {None}

        for offensive in (
            "chaos_damage_+%", "enemies_chaos_resistance_%_while_cursed",
            "chance_to_poison_on_hit", "poison_damage_+%",
        ):
            self.assertTrue(roles(offensive), offensive)
        for non_offensive in (
            "base_chaos_damage_resistance_%", "chaos_damage_taken_-%",
            "recover_life_after_taking_chaos_damage", "poison_damage_taken_-%",
            "bleeding_damage_taken_-%", "ignite_damage_taken_-%",
        ):
            self.assertFalse(roles(non_offensive), non_offensive)


if __name__ == "__main__":
    unittest.main()
