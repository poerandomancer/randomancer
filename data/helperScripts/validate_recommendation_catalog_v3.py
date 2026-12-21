#!/usr/bin/env python3
"""Validate the recommendation enrichment v3 contract and semantic fixtures."""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any, Iterable

from lib.recommendation_semantics import fact_matches, parse_evidence
from lib.content_availability import STATUSES, UNAVAILABLE, load_availability


HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]
DATA = REPO_ROOT / "data"


def load_json(path: Path) -> Any:
    with path.open("r", encoding="utf-8") as handle:
        return json.load(handle)


def iter_keys(value: Any) -> Iterable[str]:
    if isinstance(value, dict):
        for key, child in value.items():
            yield str(key)
            yield from iter_keys(child)
    elif isinstance(value, list):
        for child in value:
            yield from iter_keys(child)


def source_counts() -> dict[str, int]:
    skills = load_json(DATA / "enriched" / "skills_enriched.json")
    passives = load_json(DATA / "enriched" / "passives_enriched.json")
    uniques = load_json(DATA / "enriched" / "poe2db_uniques_min.json")
    unique_values = (uniques.get("items") or {}).values()
    counts = Counter("support_gem" if skill.get("type") == "support" else "active_skill" for skill in skills)
    counts.update(
        {
            "ascendancy_passive": sum(1 for node in passives.get("nodes") or [] if node.get("type") == "ascendancy"),
            "keystone": sum(1 for node in passives.get("nodes") or [] if node.get("type") == "keystone"),
            "passive": sum(1 for node in passives.get("nodes") or [] if node.get("type") == "notable"),
            "unique": sum(1 for item in unique_values if isinstance(item, dict) and not item.get("error") and item.get("name")),
        }
    )
    return dict(counts)


def validate_fixture_parsing(fixtures: dict[str, Any], errors: list[str]) -> None:
    for fixture in fixtures.get("fixtures") or []:
        fixture_id = fixture.get("id") or "unnamed"
        facts = parse_evidence(
            fixture.get("source_kind") or "fixture",
            fixture.get("value"),
            fixture.get("subject") or "player",
        )
        for expected in fixture.get("expected_facts") or []:
            if not any(fact_matches(actual, expected) for actual in facts):
                errors.append(
                    f"fixture {fixture_id!r} missing expected fact {expected}; parsed={facts}"
                )
        for forbidden in fixture.get("forbidden_facts") or []:
            if any(fact_matches(actual, forbidden) for actual in facts):
                errors.append(
                    f"fixture {fixture_id!r} produced forbidden fact {forbidden}; parsed={facts}"
                )


def validate_catalog_assertions(catalog: dict[str, Any], fixtures: dict[str, Any], errors: list[str]) -> None:
    by_name: dict[str, list[dict[str, Any]]] = {}
    for entity in catalog.get("entities") or []:
        by_name.setdefault(str(entity.get("name") or ""), []).append(entity)

    for fixture_key, expected_present in (
        ("catalog_assertions", True),
        ("catalog_forbidden_assertions", False),
    ):
        label = "catalog assertion" if expected_present else "catalog forbidden assertion"
        for assertion in fixtures.get(fixture_key) or []:
            name = assertion.get("entity_name")
            source_id = assertion.get("source_id")
            candidates = by_name.get(str(name), [])
            entity_label = repr(name)
            if source_id is not None:
                candidates = [entity for entity in candidates if entity.get("source_id") == source_id]
                entity_label = f"{name!r} ({source_id})"
            if not candidates:
                errors.append(f"{label} entity not found: {entity_label}")
                continue
            expected = {key: value for key, value in assertion.items() if key not in {"entity_name", "source_id"}}
            present = any(
                fact_matches(fact, expected)
                for entity in candidates
                for fact in entity.get("facts") or []
            )
            if present != expected_present:
                errors.append(f"{label} failed for {entity_label}: {expected}")


def validate_availability(catalog: dict[str, Any], errors: list[str]) -> None:
    metadata, overrides, patch_grants = load_availability(DATA)
    if catalog.get("_meta", {}).get("availability") != metadata:
        errors.append("catalog availability metadata does not match the patch configuration")
    entities = {entity["id"]: entity for entity in catalog["entities"]}
    for entity_id, entity in entities.items():
        record = entity.get("availability") or {}
        if record.get("status") not in STATUSES or not record.get("source"):
            errors.append(f"{entity_id}: missing availability status or evidence")
        if entity_id in overrides and record != overrides[entity_id]:
            errors.append(f"{entity_id}: catalog availability does not match its override")
        if replacement := record.get("replacement"):
            if entities.get(replacement, {}).get("availability", {}).get("status") != "available":
                errors.append(f"{entity_id}: availability replacement must be available: {replacement}")

    access = load_json(DATA / "enriched" / "recommendation_granted_skill_access_v3.json")["access_by_entity_id"]
    for skill_id, provider_id in patch_grants.items():
        kind, source_id = provider_id.split(":", 1)
        field = "unique_id" if kind == "unique" else "passive_id"
        sources = access.get(skill_id, {}).get("granted_sources", [])
        if [source.get(field) for source in sources] != [source_id] or provider_id not in entities:
            errors.append(f"{skill_id}: missing verified grant from {provider_id}")

    pools = load_json(DATA / "enriched" / "challenge_generated_pools.json")
    if pools.get("meta", {}).get("availabilityPatch") != metadata["patch"]:
        errors.append("Challenge pools are out of date for the availability patch")
    for row in pools.get("strictUniqueGrantedSkills", []):
        for entity_id in (f"unique:{row.get('uniqueSourceKey')}", f"skill:{row.get('skillId')}"):
            if entities.get(entity_id, {}).get("availability", {}).get("status") in UNAVAILABLE:
                errors.append(f"Challenge pool references unavailable content: {entity_id}")


def validate_entities(catalog: dict[str, Any], ontology: dict[str, Any], errors: list[str]) -> None:
    valid_relations = {entry.get("id") for entry in ontology.get("relations") or []}
    valid_confidence = {entry.get("id") for entry in ontology.get("confidence_levels") or []}
    valid_roles = {entry.get("id") for entry in ontology.get("candidate_roles") or []}
    valid_subjects = set(ontology.get("subjects") or [])
    entities = catalog.get("entities") or []

    ids = [entity.get("id") for entity in entities]
    duplicate_ids = sorted(entity_id for entity_id, count in Counter(ids).items() if count > 1)
    if duplicate_ids:
        errors.append(f"duplicate entity IDs: {duplicate_ids[:10]}")

    support_family_names: dict[str, str] = {}
    support_family_tiers: dict[str, set[int]] = {}

    for entity in entities:
        entity_id = entity.get("id") or "<missing-id>"
        if not entity.get("id") or not entity.get("content_type") or not entity.get("name"):
            errors.append(f"entity missing identity fields: {entity_id}")
        invalid_roles = sorted(set(entity.get("candidate_roles") or []) - valid_roles)
        if invalid_roles:
            errors.append(f"{entity_id}: invalid candidate roles {invalid_roles}")

        if entity.get("content_type") == "support_gem":
            family = entity.get("support_family") or {}
            family_id = str(family.get("id") or "")
            family_name = str(family.get("name") or "")
            tier = family.get("tier")
            if not family_id or not family_name:
                errors.append(f"{entity_id}: support family identity is missing")
            elif family_id in support_family_names and support_family_names[family_id] != family_name:
                errors.append(
                    f"{entity_id}: support family {family_id!r} has inconsistent names "
                    f"{support_family_names[family_id]!r} and {family_name!r}"
                )
            else:
                support_family_names[family_id] = family_name
            if tier is not None:
                if not isinstance(tier, int) or tier <= 0:
                    errors.append(f"{entity_id}: invalid support family tier {tier!r}")
                elif tier in support_family_tiers.setdefault(family_id, set()):
                    errors.append(f"{entity_id}: duplicate tier {tier} in support family {family_id!r}")
                else:
                    support_family_tiers.setdefault(family_id, set()).add(tier)

        for fact in entity.get("facts") or []:
            relation = fact.get("relation")
            if relation not in valid_relations:
                errors.append(f"{entity_id}: invalid fact relation {relation!r}")
            if fact.get("confidence") not in valid_confidence:
                errors.append(f"{entity_id}: invalid confidence {fact.get('confidence')!r}")
            if fact.get("subject") not in valid_subjects:
                errors.append(f"{entity_id}: invalid subject {fact.get('subject')!r}")
            if relation in {"converts", "replaces"}:
                if not fact.get("from") or not fact.get("to"):
                    errors.append(f"{entity_id}: {relation} fact requires from/to: {fact}")
            elif not fact.get("mechanic"):
                errors.append(f"{entity_id}: {relation} fact requires mechanic: {fact}")
            runtime_evidence = fact.get("evidence") or []
            if runtime_evidence:
                if entity.get("content_type") not in {"support_gem", "active_skill", "unique"}:
                    errors.append(f"{entity_id}: runtime evidence retained for an unused content type: {fact}")
                if len(runtime_evidence) != 1 or any(set(proof) - {"kind", "value"} for proof in runtime_evidence):
                    errors.append(f"{entity_id}: runtime evidence is not compact: {fact}")


def validate_source_parity(catalog: dict[str, Any], errors: list[str]) -> None:
    actual = Counter(entity.get("content_type") for entity in catalog.get("entities") or [])
    expected = source_counts()
    for content_type, expected_count in sorted(expected.items()):
        if actual.get(content_type, 0) != expected_count:
            errors.append(
                f"source parity mismatch for {content_type}: expected {expected_count}, got {actual.get(content_type, 0)}"
            )

    report = load_json(DATA / "enriched" / "recommendation_catalog_v3_report.json")
    summary = report.get("summary") or {}
    if summary.get("support_entities_with_allowed_types", 0) <= 0:
        errors.append("support allowed-skill-type relationships were not preserved")
    if summary.get("support_entities_with_excluded_types", 0) <= 0:
        errors.append("support excluded-skill-type relationships were not preserved")
    if summary.get("support_family_count", 0) <= 0:
        errors.append("support family identities were not generated")
    if summary.get("tiered_support_family_count", 0) <= 0:
        errors.append("tiered support families were not generated")
    if summary.get("tiered_support_entity_count", 0) <= 0:
        errors.append("tiered support entities were not generated")
    if summary.get("support_entities_with_bridge_facts", 0) <= 0:
        errors.append("support bridge facts were not preserved")
    if summary.get("support_entities_with_conflicts", 0) <= 0:
        errors.append("support conflict facts were not preserved")
    if summary.get("passives_with_more_than_two_source_stats", 0) <= 0:
        errors.append("full passive stat lists were not preserved")
    if summary.get("passives_with_granted_skill_links", 0) <= 0:
        errors.append("passive GrantedSkill relationships were not preserved")
    if summary.get("ordinary_notables_with_weapon_requirements", 0) <= 0:
        errors.append("ordinary notable weapon requirements were not preserved")
    if summary.get("unresolved_passive_weapon_requirements"):
        errors.append("ordinary notable weapon requirements could not be normalized: "
                      + ", ".join(summary["unresolved_passive_weapon_requirements"]))


def validate_granted_skill_access(catalog: dict[str, Any], errors: list[str]) -> None:
    path = DATA / "enriched" / "recommendation_granted_skill_access_v3.json"
    if not path.exists():
        errors.append("granted skill access sidecar is missing")
        return

    access_payload = load_json(path)
    if access_payload.get("schema_version") != "recommendation-granted-skill-access-v3.0.0":
        errors.append("unexpected or missing granted skill access schema version")
    if access_payload.get("catalog_schema_version") != "recommendation-catalog-v3.0.0":
        errors.append("granted skill access sidecar targets the wrong catalog schema")

    entity_ids = {
        entity.get("id")
        for entity in catalog.get("entities") or []
        if entity.get("content_type") == "active_skill"
    }
    access_by_entity_id = access_payload.get("access_by_entity_id") or {}
    if not isinstance(access_by_entity_id, dict) or not access_by_entity_id:
        errors.append("granted skill access sidecar has no entries")
        return

    unique_required_count = 0
    for entity_id, access in access_by_entity_id.items():
        if entity_id not in entity_ids:
            errors.append(f"granted skill access references unknown active skill: {entity_id}")
            continue
        if not access.get("requires_granted_source"):
            errors.append(f"{entity_id}: granted access entry does not require a granted source")
        sources = access.get("granted_sources") or []
        if not isinstance(sources, list) or not sources:
            errors.append(f"{entity_id}: granted access entry has no provider sources")
            continue
        if access.get("requires_unique_provider"):
            unique_required_count += 1
        for source in sources:
            kind = source.get("kind")
            if kind == "ascendancy_passive" and not source.get("ascendancy"):
                errors.append(f"{entity_id}: ascendancy provider is missing ascendancy")
            elif kind == "unique" and not source.get("unique_name"):
                errors.append(f"{entity_id}: unique provider is missing unique name")
            elif kind not in {"ascendancy_passive", "unique"}:
                errors.append(f"{entity_id}: unknown granted access provider kind {kind!r}")
    if unique_required_count <= 0:
        errors.append("granted skill access sidecar has no unique-provider requirements")


def validate_skill_crafting(catalog: dict[str, Any], errors: list[str]) -> None:
    path = DATA / "enriched" / "recommendation_skill_crafting_v3.json"
    if not path.exists():
        errors.append("skill crafting sidecar is missing")
        return

    crafting_payload = load_json(path)
    if crafting_payload.get("schema_version") != "recommendation-skill-crafting-v3.0.0":
        errors.append("unexpected or missing skill crafting schema version")
    if crafting_payload.get("catalog_schema_version") != "recommendation-catalog-v3.0.0":
        errors.append("skill crafting sidecar targets the wrong catalog schema")

    active_skill_ids = {
        entity.get("id")
        for entity in catalog.get("entities") or []
        if entity.get("content_type") == "active_skill"
    }
    crafting_by_entity_id = crafting_payload.get("crafting_by_entity_id") or {}
    if not isinstance(crafting_by_entity_id, dict) or not crafting_by_entity_id:
        errors.append("skill crafting sidecar has no entries")
        return

    missing = sorted(active_skill_ids - set(crafting_by_entity_id))
    unknown = sorted(set(crafting_by_entity_id) - active_skill_ids)
    if missing:
        errors.append(f"skill crafting sidecar is missing active skills: {missing[:10]}")
    if unknown:
        errors.append(f"skill crafting sidecar references unknown active skills: {unknown[:10]}")

    craftable_count = 0
    for entity_id, crafting in crafting_by_entity_id.items():
        if not isinstance(crafting, dict):
            errors.append(f"{entity_id}: crafting entry is not an object")
            continue
        for field in ("types_raw", "schools", "weapon_affinities"):
            if not isinstance(crafting.get(field), list):
                errors.append(f"{entity_id}: crafting field {field!r} is not a list")
        if crafting.get("types_raw"):
            craftable_count += 1
    if crafting_payload.get("active_skill_count") != len(active_skill_ids):
        errors.append("skill crafting sidecar active skill count does not match catalog")
    if crafting_payload.get("craftable_active_skill_count") != craftable_count:
        errors.append("skill crafting sidecar craftable count does not match entries")
    if craftable_count <= 0:
        errors.append("skill crafting sidecar has no craftable active skills")


def main() -> int:
    parser = argparse.ArgumentParser(description="Validate recommendation enrichment v3 artifacts.")
    parser.add_argument(
        "--catalog",
        default=str(DATA / "enriched" / "recommendation_catalog_v3.json"),
    )
    args = parser.parse_args()

    catalog_path = Path(args.catalog)
    if not catalog_path.is_absolute():
        catalog_path = REPO_ROOT / catalog_path

    catalog = load_json(catalog_path)
    ontology = load_json(DATA / "recommendation_ontology_v3.json")
    fixtures = load_json(DATA / "config" / "recommendation_semantic_fixtures_v3.json")
    errors: list[str] = []

    if (catalog.get("_meta") or {}).get("schema_version") != "recommendation-catalog-v3.0.0":
        errors.append("unexpected or missing recommendation catalog schema version")
    if (catalog.get("_meta") or {}).get("ontology_version") != ontology.get("schema_version"):
        errors.append("catalog ontology version does not match recommendation_ontology_v3.json")
    if any("cohesion" in key.lower() for key in iter_keys(catalog)):
        errors.append("recommendation catalog contains a cohesion key; cohesion belongs only to core Fate selection")

    validate_fixture_parsing(fixtures, errors)
    validate_availability(catalog, errors)
    validate_entities(catalog, ontology, errors)
    validate_catalog_assertions(catalog, fixtures, errors)
    validate_source_parity(catalog, errors)
    validate_granted_skill_access(catalog, errors)
    validate_skill_crafting(catalog, errors)

    if errors:
        print(f"Recommendation catalog v3 validation failed with {len(errors)} error(s):", file=sys.stderr)
        for error in errors[:50]:
            print(f"- {error}", file=sys.stderr)
        if len(errors) > 50:
            print(f"- ... {len(errors) - 50} more", file=sys.stderr)
        return 1

    meta = catalog.get("_meta") or {}
    print(
        "Recommendation catalog v3 validation passed: "
        f"{meta.get('entity_count')} entities, {meta.get('fact_count')} facts."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
