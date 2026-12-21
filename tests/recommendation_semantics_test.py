import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parents[1] / "data" / "helperScripts"))

from lib.recommendation_semantics import (  # noqa: E402
    fact_matches,
    parse_evidence,
    semantic_completeness_warnings,
)


class AilmentApplicationGrammarTests(unittest.TestCase):
    def assert_capability(self, text, mechanic, relation=None):
        facts = parse_evidence("skill_description", text, "skill")
        self.assertTrue(any(
            f.get("mechanic") == mechanic
            and f.get("relation") in ({relation} if relation else {"inflicts", "provides"})
            for f in facts
        ), facts)

    def test_generalized_positive_forms(self):
        cases = [
            ("Enemies Hit by this Skill are inflicted with Bleeding.", "bleed"),
            ("Inflicts Bleeding on Hit.", "bleed"),
            ("Poisons enemies.", "poison"),
            ("Poisons enemies as though Hitting them.", "poison"),
            ("The cloud Poisons enemies.", "poison"),
            ("Electrocuting enemies caught inside.", "electrocute"),
            ("Lightning Damage contributes to Electrocution Buildup.", "electrocute"),
            ("Causes Lightning Hits to contribute to Electrocution Buildup.", "electrocute"),
        ]
        for text, mechanic in cases:
            with self.subTest(text=text):
                self.assert_capability(text, mechanic)

    def test_affinity_and_context_are_not_capability(self):
        cases = [
            "50% increased Bleeding Magnitude.", "100% more Poison Duration.",
            "50% increased chance to Shock.", "Consumes Shock.",
            "Deals more damage to Poisoned enemies.", "Spreads Freeze from Frozen enemies.",
            "Maximum 6 Poison Clouds.", "Enemies have reduced Electrocution Threshold.",
            "Conjures spirits from Shocked enemies.",
        ]
        for text in cases:
            facts = parse_evidence("skill_description", text, "skill")
            self.assertFalse(any(f.get("relation") in {"inflicts", "provides"} and f.get("mechanic") in {
                "bleed", "poison", "shock", "freeze", "electrocute"
            } for f in facts), (text, facts))

    def test_unique_modifier_add_gain_and_context_stay_distinct(self):
        added = parse_evidence("unique_mod", "Adds 91 to 126 Fire Damage", "item")
        gained = parse_evidence("unique_mod", "Gain 8% of Damage as Extra Fire Damage", "item")
        context = parse_evidence("unique_mod", "Projectiles Pierce all Ignited enemies", "item")
        self.assertTrue(any(f.get("relation") == "provides" and f.get("mechanic") == "fire" for f in added))
        self.assertTrue(any(f.get("relation") == "provides" and f.get("mechanic") == "fire" for f in gained))
        self.assertFalse(any(f.get("relation") == "converts" for f in added + gained))
        self.assertTrue(any(f.get("relation") == "requires" and f.get("mechanic") == "ignite" for f in context))
        self.assertFalse(any(f.get("relation") == "inflicts" for f in context))

    def test_structured_application_stats(self):
        for stat, mechanic in [
            ("global_bleed_on_hit", "bleed"),
            ("display_skill_poisons_without_hit", "poison"),
            ("base_lightning_damage_can_electrocute", "electrocute"),
        ]:
            facts = parse_evidence("stat_id", stat, "skill")
            self.assertTrue(any(f.get("mechanic") == mechanic and f.get("relation") in {"inflicts", "provides"} for f in facts), facts)
        consumed = parse_evidence("stat_id", "base_consume_enemy_shock_on_hit", "skill")
        self.assertFalse(any(f.get("relation") == "inflicts" and f.get("mechanic") == "shock" for f in consumed), consumed)

    def test_setup_control_application_is_directional_and_conservative(self):
        structured = parse_evidence("stat_id", "global_maim_on_hit", "skill")
        described = parse_evidence("skill_description", "The explosion damages and Maims enemies.", "skill")
        for facts in (structured, described):
            matching = [fact for fact in facts if fact.get("relation") == "inflicts"
                        and fact.get("mechanic") == "maim"]
            self.assertTrue(matching, facts)
            self.assertTrue(all(fact.get("scope") == "outgoing" and fact.get("target") == "enemy"
                                for fact in matching), matching)

        for text in (
            "50% increased Damage against Maimed enemies.",
            "Consumes Maim on Hit.",
            "Supported Skills cannot Maim.",
            "50% increased Maim effect and duration.",
        ):
            facts = parse_evidence("skill_description", text, "skill")
            self.assertFalse(any(fact.get("relation") == "inflicts" and fact.get("mechanic") == "maim"
                                 for fact in facts), (text, facts))

    def test_consume_to_produce_preserves_conditional_causality(self):
        facts = parse_evidence(
            "stat_id", "consume_maim_on_hit_to_break_%_armour", "supported_skill"
        )
        self.assertTrue(any(fact.get("relation") == "consumes" and fact.get("mechanic") == "maim"
                            for fact in facts), facts)
        outputs = [fact for fact in facts if fact.get("relation") == "inflicts"
                   and fact.get("mechanic") == "armour_break"]
        self.assertEqual(1, len(outputs), facts)
        self.assertEqual(["maim"], outputs[0].get("requires_any_mechanics"))
        self.assertEqual("outgoing", outputs[0].get("scope"))
        self.assertEqual("enemy", outputs[0].get("target"))
        self.assertFalse(any(fact.get("relation") == "consumes" and fact.get("mechanic") == "armour"
                             for fact in facts), facts)

    def test_completeness_warning_is_conservative_and_deterministic(self):
        sources = [{"kind": "description", "component": "Poison Cloud", "value": "Poisons enemies."}]
        expected = semantic_completeness_warnings(entity_id="skill:test", sources=sources, facts=[])
        self.assertEqual(expected, semantic_completeness_warnings(entity_id="skill:test", sources=sources, facts=[]))
        self.assertEqual(expected[0]["category"], "COMPONENT_APPLICATION_NOT_PROMOTED")
        fact = parse_evidence("description", "Poisons enemies.", "skill")
        self.assertEqual([], semantic_completeness_warnings(entity_id="skill:test", sources=sources, facts=fact))
        for text in ("100% more Poison Duration.", "Deals more damage to Poisoned enemies.", "Cannot Poison enemies."):
            self.assertEqual([], semantic_completeness_warnings(
                entity_id="skill:test", sources=[{"kind": "description", "value": text}], facts=[]
            ))

    def test_conversion_direction_and_consumption_contract(self):
        incoming = parse_evidence("unique_mod", "50% of Physical Damage taken as Lightning Damage", "item")
        outgoing = parse_evidence("unique_mod", "100% of Elemental Damage Conversion to Chaos Damage", "item")
        self.assertTrue(any(f.get("relation") == "converts" and f.get("scope") == "incoming" for f in incoming))
        self.assertTrue(any(f.get("relation") == "converts" and f.get("scope") == "outgoing" for f in outgoing))
        optional = parse_evidence("description", "Can consume a Power Charge to gain an additional projectile", "skill")
        mandatory = parse_evidence("description", "Must consume a Power Charge", "skill")
        self.assertTrue(any(f.get("consumption") == "optional_payoff" for f in optional))
        self.assertTrue(any(f.get("consumption") == "required_input" for f in mandatory))

    def test_armour_break_transformations_preserve_typed_source_and_delivery(self):
        cases = [
            ("10% Armour Break equal to Physical Damage dealt on Critical Strike with Spells",
             "critical_hits", "spell"),
            ("50% Break Armour on Pin", "pin", None),
            ("50% Armour Break of Armour on Heavy Stunning", "heavy_stun", None),
        ]
        for text, source, delivery in cases:
            facts = parse_evidence("passive_line", text, "passive")
            matches = [fact for fact in facts if fact.get("relation") == "inflicts"
                       and fact.get("mechanic") == "armour_break"]
            self.assertTrue(matches, (text, facts))
            self.assertIn(source, matches[0].get("requires_any_mechanics") or [])
            self.assertEqual(delivery, matches[0].get("delivery"))

    def test_incoming_damage_conversion_never_emits_an_outgoing_anchor(self):
        for source in ("physical", "fire", "cold", "lightning", "chaos"):
            destination = "cold" if source == "fire" else "fire"
            facts = parse_evidence("stat_id", f"{source}_damage_taken_as_{destination}_damage", "passive")
            self.assertTrue(any(f.get("relation") == "converts" and f.get("from") == source
                                and f.get("scope") == "incoming" and f.get("target") == "self"
                                for f in facts), (source, facts))
            self.assertTrue(all(f.get("scope") == "incoming" for f in facts), (source, facts))
        outgoing = parse_evidence("stat_id", "physical_damage_conversion_to_fire_damage", "passive")
        self.assertTrue(any(f.get("relation") == "converts" and f.get("scope") == "outgoing"
                            for f in outgoing), outgoing)

    def test_unique_self_state_condition_is_distinct_from_enemy_state(self):
        self_state = parse_evidence("unique_mod", "23% increased CriticalDamageBonus while Shock", "item")
        self.assertTrue(any(f.get("condition") == "shock" and f.get("condition_target") == "self"
                            for f in self_state), self_state)
        enemy = parse_evidence("unique_mod", "Deal more Damage against Shocked enemies", "item")
        self.assertFalse(any(f.get("condition_target") == "self" for f in enemy), enemy)

    def test_ailment_application_preserves_target_and_delivery(self):
        enemy = parse_evidence("unique_mod", "Spell Hits Poison enemies", "item")
        self.assertTrue(any(f.get("relation") == "inflicts" and f.get("target") == "enemy"
                            and f.get("delivery") == "spell_hit" for f in enemy), enemy)
        conditioned = parse_evidence("unique_mod", "Deal more Damage against Poisoned enemies", "item")
        self.assertFalse(any(f.get("relation") == "inflicts" for f in conditioned), conditioned)



class GeneratedComponentPromotionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import sys
        helpers = Path(__file__).parents[1] / "data/helperScripts"
        sys.path.insert(0, str(helpers))
        from generate_recommendation_catalog_v3 import SourceContext, build_catalog, compact_catalog
        full, _, _, _ = build_catalog(SourceContext(Path(__file__).parents[1]))
        runtime = compact_catalog(full)
        cls.full = full
        cls.runtime = runtime
        cls.by_name = {entity.get("name"): entity for entity in full["entities"]}

    def capability(self, name, mechanic):
        return [fact for fact in self.by_name[name]["facts"] if fact.get("mechanic") == mechanic and fact.get("relation") in {"inflicts", "provides"}]

    def test_cloud_wall_and_structured_stat_promote_to_parent(self):
        gas = self.capability("Gas Arrow", "poison")
        barrier = self.capability("Voltaic Barrier", "electrocute")
        bleed = self.capability("Rake", "bleed")
        self.assertEqual(2, len(gas), gas)
        self.assertEqual(4, len(barrier), barrier)
        self.assertEqual(2, len(bleed), bleed)
        self.assertFalse(self.capability("Exsanguinate", "bleed"))
        self.assertTrue(any(e.get("component") == "Gas Arrow" for fact in gas for e in fact.get("evidence", [])))
        self.assertTrue(any(
            e.get("component", "").startswith("statset:")
            for fact in barrier for e in fact["evidence"]
        ))
        self.assertTrue(any(e.get("kind") == "stat_id" for e in bleed[0]["evidence"]))
        for fact in gas + barrier + bleed:
            self.assertTrue(all(e.get("parent_entity_id") for e in fact["evidence"]))
        semantic_keys = [(fact["relation"], fact.get("mechanic"), fact.get("subject"), fact.get("scope"), fact.get("target"), fact.get("delivery")) for fact in gas + barrier + bleed]
        self.assertEqual(len(semantic_keys), len(set(semantic_keys)))

    def test_runtime_projection_preserves_normalized_semantics(self):
        semantic = lambda catalog: [(entity["id"], [{k: v for k, v in fact.items() if k != "evidence"} for fact in entity.get("facts") or []]) for entity in catalog["entities"]]
        self.assertEqual(semantic(self.full), semantic(self.runtime))
        report_path = Path(__file__).parents[1] / "data/enriched/recommendation_catalog_v3_report.json"
        summary = json.loads(report_path.read_text())["summary"]
        self.assertEqual(summary["entity_count"], len(self.runtime["entities"]))
        self.assertEqual(summary["fact_count"], sum(len(entity.get("facts") or []) for entity in self.runtime["entities"]))
        for entity in self.runtime["entities"]:
            for fact in entity.get("facts") or []:
                self.assertTrue(all(set(proof) <= {"kind", "value"} for proof in fact.get("evidence", [])))

    def test_production_setup_provider_and_conditional_transformer_are_typed(self):
        spearfield = self.by_name["Spearfield"]
        maim = [fact for fact in spearfield["facts"] if fact.get("relation") == "inflicts"
                and fact.get("mechanic") == "maim"]
        self.assertTrue(maim, spearfield["facts"])
        self.assertTrue(all(fact.get("scope") == "outgoing" and fact.get("target") == "enemy"
                            and fact.get("confidence") in {"exact", "strong"} for fact in maim), maim)

        undermine = self.by_name["Undermine"]
        self.assertTrue(any(fact.get("relation") == "consumes" and fact.get("mechanic") == "maim"
                            for fact in undermine["facts"]), undermine["facts"])
        outputs = [fact for fact in undermine["facts"] if fact.get("relation") == "inflicts"
                   and fact.get("mechanic") == "armour_break"]
        self.assertTrue(outputs, undermine["facts"])
        self.assertTrue(all("maim" in (fact.get("requires_any_mechanics") or [])
                            for fact in outputs), outputs)

        accessible_maim_skills = [entity for entity in self.full["entities"]
            if entity.get("content_type") == "active_skill"
            and not any(term in (entity.get("name") or "").lower() for term in ("[dnt]", "prototype"))
            and any(fact.get("relation") == "inflicts" and fact.get("mechanic") == "maim"
                    and fact.get("scope") == "outgoing" and fact.get("confidence") in {"exact", "strong"}
                    for fact in entity.get("facts") or [])]
        self.assertTrue(accessible_maim_skills)

    def test_non_applicators_stay_excluded(self):
        self.assertFalse(self.capability("Shockchain Arrow", "shock"))
        self.assertFalse(self.capability("Primal Strikes", "shock"))
        self.assertFalse(self.capability("Acidic Concoction", "poison"))
        self.assertTrue(self.capability("Poisonburst Arrow", "poison"))
        self.assertTrue(self.capability("Electrocuting Arrow", "electrocute"))
        self.assertFalse(self.capability("Blackgleam", "ignite"))


class PassiveDirectionAndActorTests(unittest.TestCase):
    def test_defensive_facts_are_preserved_and_directional(self):
        for text, mechanic in [
            ("base_evasion_rating", "evasion"),
            ("base_block_chance", "block"),
            ("self_bleed_duration", "bleed"),
            ("ailment_threshold_from_evasion_rating", "evasion"),
        ]:
            facts = parse_evidence("stat_id", text, "passive")
            matching = [fact for fact in facts if fact.get("mechanic") == mechanic]
            self.assertTrue(matching, (text, facts))
            self.assertTrue(all(fact.get("scope") == "incoming" and fact.get("target") == "self"
                                for fact in matching), matching)

    def test_actor_scope_is_retained(self):
        for actor in ("companion", "minion", "totem"):
            facts = parse_evidence("passive_line", f"{actor}s have chance to Poison on Hit", "passive")
            poison = [fact for fact in facts if fact.get("mechanic") == "poison"]
            self.assertTrue(poison)
            self.assertTrue(all(fact.get("delivery") == actor for fact in poison), poison)

    def test_production_catalysis_retains_only_incoming_physical_evidence(self):
        catalog = json.loads((Path(__file__).parents[1] / "data/enriched/recommendation_catalog_v3.json").read_text())
        catalysis = next(entity for entity in catalog["entities"] if entity.get("name") == "Catalysis")
        self.assertTrue(any(fact.get("relation") == "converts" and fact.get("scope") == "incoming"
                            and fact.get("target") == "self" for fact in catalysis["facts"]))
        self.assertFalse(any(fact.get("offense_role") for fact in catalysis["facts"]))


if __name__ == "__main__":
    unittest.main()
