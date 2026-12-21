"""Patch availability for stable catalog IDs in the local game snapshot."""

import json
from pathlib import Path


UNAVAILABLE = {"legacy", "removed"}
STATUSES = UNAVAILABLE | {"available", "unverified"}


def load_availability(data: Path):
    config = json.loads((data / "config" / "content_availability.json").read_text(encoding="utf-8"))
    records = {}
    for group in config["entries"]:
        record = {key: value for key, value in group.items() if key != "ids"}
        if record["status"] not in STATUSES or record["source"] not in config["sources"] or not record.get("reason"):
            raise ValueError(f"Invalid availability evidence: {record}")
        for entity_id in group["ids"]:
            if entity_id in records:
                raise ValueError(f"Duplicate availability override: {entity_id}")
            records[entity_id] = record
    return {key: config[key] for key in ("patch", "league", "sources")}, records, config.get("granted_skill_links", {})


def classify_availability(entity, skills_by_id, tree_ids, granted_access):
    entity_id = entity["id"]
    source_id = entity["source_id"]
    skill = skills_by_id.get(source_id) if entity_id.startswith("skill:") else None
    if skill:
        if (skill.get("crafting_level") or 0) > 0:
            return {"status": "available", "source": "client_gemcutting"}
        if any(source.get("availability", {}).get("status") not in UNAVAILABLE
               for source in granted_access.get(entity_id, {}).get("granted_sources", [])):
            return {"status": "available", "source": "granted_skill_link"}
        return {"status": "unverified", "source": "client_record_only"}
    if source_id in tree_ids or entity.get("class_override", {}).get("localityResolved"):
        return {"status": "available", "source": "passive_tree"}
    # A scrape can retain earlier item versions, and an absent tree ID can be a
    # playable choice node. Require explicit evidence before calling either legacy.
    return {"status": "unverified", "source": "cached_unique" if entity_id.startswith("unique:") else "client_record_only"}
