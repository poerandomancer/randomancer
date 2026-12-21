#!/usr/bin/env python3
"""
scrape_poe2db_uniques_min.py

Scrape PoE2DB uniques into a minimal, app-focused dataset.

Fields per unique:
- Name
- Base + Slot (Item class)
- Requirements (level/str/dex/int)
- Implicit Mods
- Explicit Mods
- Flavour Text
- Granted skills
- Tags from mod keywords in rendered cards or bracket tags in legacy item JSON

Output: poe2db_uniques_min.json

Usage:
  pip install requests beautifulsoup4
  python3 scrape_poe2db_uniques_min.py --lang us --out data/enriched/poe2db_uniques_min.json --resume --verbose

Notes:
- Run this as a dev/build step. Commit the JSON; do NOT fetch PoE2DB at runtime.
- Rendered listings refresh modifiers on resume and reuse cached flavour text.
- Legacy item-page scraping resumes by skipping cached page IDs.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import urljoin

from lib.tag_normalization import canonicalize_tag, is_noise_tag

import requests
from bs4 import BeautifulSoup  # pip install beautifulsoup4

POE2DB_HOST = "https://poe2db.tw"
HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parents[1]


def resolve_repo_path(path_str: str) -> Path:
    path = Path(path_str)
    return path if path.is_absolute() else REPO_ROOT / path

LISTING_PATH = "Unique_item"

# Embedded JSON starts like {"realm":"poe2", ...}
JSON_START_PAT = re.compile(r'\{\s*"realm"\s*:\s*"poe2"\s*,', re.I)

# Bracket tokens inside many lines: [Label|Tag]
BRACKET_PAT = re.compile(r"\[([^\]|]+)\|([^\]]+)\]")

# Slot extraction: ignore common property names (weapon stats etc.)
COMMON_PROPERTY_NAMES = {
    "Quality",
    "Armour",
    "Evasion Rating",
    "Energy Shield",
    "Ward",
    "Physical Damage",
    "Elemental Damage",
    "Chaos Damage",
    "Critical Strike Chance",
    "Attacks per Second",
    "Weapon Range",
    "Block Chance",
    "Chance to Block",
    "Requires",
    "Sockets",
}

def fetch_html(url: str, timeout: float = 25.0) -> str:
    r = requests.get(
        url,
        timeout=timeout,
        headers={"User-Agent": "Randomancer/poe2db-uniques-min (https://therandomancer.com)"},
    )
    r.raise_for_status()
    return r.text

def norm_ws(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())

def strip_square_brackets_chars(s: str) -> str:
    """Remove literal '[' and ']' characters (defensive cleanup)."""
    return (s or "").replace("[", "").replace("]", "")

SCRAPER_TAG_ALIAS_EXTRA = {
    "aggravating_any_bleeding": "bleed",
    "aggravates_all_ignites": "ignite",
}


def normalize_tag(tag: Any) -> Optional[str]:
    base = canonicalize_tag(tag)
    if not base:
        return None
    if base == "shrine" or base.endswith("_shrine"):
        return None

    mapped = SCRAPER_TAG_ALIAS_EXTRA.get(base, base)
    canonical = canonicalize_tag(mapped)
    if not canonical:
        return None
    if is_noise_tag(canonical):
        return None
    return canonical

def safe_int(x: Any) -> Optional[int]:
    try:
        if x is None:
            return None
        if isinstance(x, (int, float)):
            return int(x)
        s = str(x).strip()
        if not s:
            return None
        m = re.match(r"^(-?\d+)", s)
        return int(m.group(1)) if m else None
    except Exception:
        return None

def extract_embedded_item_json(html: str) -> Optional[dict]:
    """Extract a balanced JSON object starting at {"realm":"poe2", ...}."""
    m = JSON_START_PAT.search(html)
    if not m:
        return None
    start = m.start()

    depth = 0
    in_str = False
    esc = False
    end = None

    for idx in range(start, len(html)):
        ch = html[idx]
        if in_str:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                in_str = False
            continue
        else:
            if ch == '"':
                in_str = True
                continue
            if ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    end = idx + 1
                    break

    if end is None:
        return None

    blob = html[start:end]
    try:
        return json.loads(blob)
    except Exception:
        return None

def values_to_text(values: Any) -> Optional[str]:
    # PoE style: [["12", 0]]
    if values is None:
        return None
    if isinstance(values, str):
        return norm_ws(values)
    if isinstance(values, list) and values:
        first = values[0]
        if isinstance(first, list) and first:
            return norm_ws(str(first[0]))
        return norm_ws(str(first))
    return None

def extract_bracket_tags(s: str) -> List[str]:
    tags = []
    for _label, tag in BRACKET_PAT.findall(s or ""):
        t = normalize_tag(tag)
        if t:
            tags.append(t)
    # de-dupe preserve order
    seen = set()
    out = []
    for t in tags:
        if t in seen:
            continue
        seen.add(t)
        out.append(t)
    return out

def strip_brackets_for_display(s: str) -> str:
    # [Label|Tag] -> Label
    return BRACKET_PAT.sub(lambda m: m.group(1), s or "")

def normalize_mod_lines(arr: Any) -> List[str]:
    if not isinstance(arr, list):
        return []
    out: List[str] = []
    for x in arr:
        s = norm_ws(str(x))
        if s:
            out.append(s)
    return out

def parse_requirements_from_display(text_lines: List[str]) -> Optional[Dict[str, Optional[int]]]:
    """Parse visible 'Requires:' line (preferred)."""
    for ln in text_lines[:250]:
        s = norm_ws(ln)
        if not s.lower().startswith("requires:"):
            continue

        s2 = strip_square_brackets_chars(strip_brackets_for_display(s))

        lvl_m = re.search(r"\bLevel\s*(\d+)", s2, re.I)
        str_m = re.search(r"\b(\d+)\s*(?:Str|Strength)\b", s2, re.I)
        dex_m = re.search(r"\b(\d+)\s*(?:Dex|Dexterity)\b", s2, re.I)
        int_m = re.search(r"\b(\d+)\s*(?:Int|Intelligence)\b", s2, re.I)

        lvl = safe_int(lvl_m.group(1)) if lvl_m else None
        st = safe_int(str_m.group(1)) if str_m else None
        dx = safe_int(dex_m.group(1)) if dex_m else None
        it = safe_int(int_m.group(1)) if int_m else None

        if any(v is not None for v in (lvl, st, dx, it)):
            return {"level": lvl, "str": st, "dex": dx, "int": it}

    return None

def parse_requirements_from_item_json(item_json: dict) -> Dict[str, Optional[int]]:
    """
    Parse requirements[] where name may be bracketed like:
      "[Dexterity|Dex]", "[Strength|Str]", "[Intelligence|Int]".
    """
    reqs = item_json.get("requirements")
    if not isinstance(reqs, list):
        return {"level": None, "str": None, "dex": None, "int": None}

    out = {"level": None, "str": None, "dex": None, "int": None}
    for e in reqs:
        if not isinstance(e, dict):
            continue
        nm = norm_ws(str(e.get("name") or ""))
        val = safe_int(values_to_text(e.get("values")))
        if val is None or not nm:
            continue

        nml = nm.lower()

        if nml == "level" or ("|level" in nml):
            out["level"] = val
            continue

        if ("|str" in nml) or ("strength" in nml):
            out["str"] = val
        elif ("|dex" in nml) or ("dexterity" in nml):
            out["dex"] = val
        elif ("|int" in nml) or ("intelligence" in nml):
            out["int"] = val

    return out

def parse_slot_from_item_json_properties(item_json: dict) -> Optional[str]:
    """
    Prefer properties[].name where values is empty and name isn't a common stat property.
    Many PoE2DB embedded JSON blobs include the item class here.
    """
    props = item_json.get("properties")
    if not isinstance(props, list):
        return None

    for p in props:
        if not isinstance(p, dict):
            continue
        nm = norm_ws(str(p.get("name") or ""))
        if not nm or nm in COMMON_PROPERTY_NAMES:
            continue
        vals = p.get("values")
        if vals is None or (isinstance(vals, list) and len(vals) == 0):
            return strip_square_brackets_chars(strip_brackets_for_display(nm)).strip()

    return None

def parse_slot_from_page_text(text_lines: List[str]) -> Optional[str]:
    for ln in text_lines[:350]:
        s = norm_ws(ln)
        if s.lower().startswith("item class:"):
            return strip_square_brackets_chars(strip_brackets_for_display(norm_ws(s.split(":", 1)[1]))).strip()
    return None

def normalize_granted_skills(gs: Any) -> List[dict]:
    """
    Normalize item_json.grantedSkills entries.

    PoE2DB commonly encodes:
      {"name":"Grants Skill","values":[["Level 15 Power Siphon", 25]], "icon": ...}

    Output:
      [{"name":"Power Siphon","level":15,"icon":...,"raw":"Level 15 Power Siphon"}]
    """
    if not isinstance(gs, list):
        return []
    out: List[dict] = []
    lvl_name_pat = re.compile(r"^Level\s+(\d+)\s+(.+)$", re.I)

    for e in gs:
        if not isinstance(e, dict):
            continue

        raw_name = norm_ws(str(e.get("name") or ""))
        raw_val = None

        vals = e.get("values")
        if isinstance(vals, list) and vals:
            first = vals[0]
            if isinstance(first, list) and first:
                raw_val = norm_ws(str(first[0]))

        icon = e.get("icon")
        icon = icon.strip() if isinstance(icon, str) else None

        parsed_name = ""
        parsed_level: Optional[int] = None

        if raw_val:
            v = strip_square_brackets_chars(strip_brackets_for_display(raw_val)).strip()
            m = lvl_name_pat.match(v)
            if m:
                parsed_level = safe_int(m.group(1))
                parsed_name = norm_ws(m.group(2))
            else:
                parsed_name = norm_ws(v)

        if not parsed_name:
            parsed_name = strip_square_brackets_chars(strip_brackets_for_display(raw_name)).strip()

        if parsed_name.lower() in {"grants skill", "grants"} and not raw_val:
            continue

        rec: Dict[str, Any] = {"name": parsed_name}
        if parsed_level is not None:
            rec["level"] = parsed_level
        if raw_val:
            rec["raw"] = raw_val
        if icon:
            rec["icon"] = icon

        out.append(rec)

    return out

@dataclass(frozen=True)
class UniqueRef:
    label: str
    href: str

@dataclass(frozen=True)
class UniqueRef:
    label: str
    href: str

def href_slug_to_label(href: str) -> str:
    slug = (href or "").rstrip("/").rsplit("/", 1)[-1]
    slug = slug.replace("_", " ")
    return norm_ws(slug)

def discover_unique_refs(listing_html: str, lang: str) -> List[UniqueRef]:
    """
    Discover candidate unique item pages from the Unique_item listing.

    More flexible than the old image-art heuristic:
    - accepts any in-site /{lang}/... link from the listing
    - prefers visible text labels
    - falls back to img alt/title or slug-derived label
    - final item validation happens after fetch
    """
    soup = BeautifulSoup(listing_html, "html.parser")
    refs: List[UniqueRef] = []
    seen = set()

    href_pat = re.compile(rf"^/{re.escape(lang)}/[^#?]+$")

    for a in soup.find_all("a", href=href_pat):
        href = (a.get("href") or "").strip()
        if not href:
            continue

        href_norm = href.rstrip("/")
        if href_norm.lower() == f"/{lang}/unique_item":
            continue

        # Best-effort label extraction
        label = norm_ws(a.get_text(" ", strip=True))

        if not label:
            img = a.find("img")
            if img:
                label = norm_ws(
                    str(img.get("alt") or img.get("title") or "")
                )

        if not label:
            label = href_slug_to_label(href)

        if not label:
            continue

        if href_norm in seen:
            continue
        seen.add(href_norm)

        refs.append(UniqueRef(label=label, href=href_norm))

    return refs

def looks_like_item_page(item_json: dict, text_lines: List[str]) -> bool:
    if isinstance(item_json, dict):
        if norm_ws(str(item_json.get("name") or "")):
            return True
        if norm_ws(str(item_json.get("typeLine") or "")):
            return True
        if parse_slot_from_item_json_properties(item_json):
            return True

    if parse_slot_from_page_text(text_lines):
        return True

    return False

def parse_unique_listing(html: str, lang: str, cached: dict) -> dict:
    """Read the item cards rendered in the current PoE2DB listing."""
    soup = BeautifulSoup(html, "html.parser")
    records = {}
    slots = {"Amulets": "Amulet", "Rings": "Ring", "Bucklers": "Buckler", "Foci": "Focus"}
    for name_element in soup.select("a.UniqueItem > .uniqueName"):
        link = name_element.parent
        href = link.get("href", "")
        if not re.fullmatch(rf"/{re.escape(lang)}/[^#?]+", href) or href in records:
            continue
        card = link.find_parent(class_="flex-grow-1")
        base_element = link.select_one(".uniqueTypeLine")
        slot_element = link.parent.find_next_sibling("div")
        if not card or not base_element or not slot_element:
            continue
        name = norm_ws(name_element.get_text())
        base = norm_ws(base_element.get_text())
        slot = norm_ws(slot_element.get_text())
        if not name or not base or not slot:
            continue

        tags = set()
        granted = []
        modifiers = {"implicitMod": [], "explicitMod": []}
        for mod in card.select("div.implicitMod, div.explicitMod"):
            for detail in mod.select(".secondary"):
                detail.decompose()
            for line_break in mod.select("br"):
                line_break.replace_with(" ")
            text = norm_ws(mod.get_text())
            if not text:
                continue
            for keyword in mod.select(".KeywordPopups"):
                tag = normalize_tag(keyword.get("data-keyword") or keyword.get_text())
                if tag:
                    tags.add(tag)
            kind = "implicitMod" if "implicitMod" in mod.get("class", []) else "explicitMod"
            modifiers[kind].append(text)
            if text.startswith("Grants Skill:"):
                icon = mod.select_one("img.grantsSkill")
                granted.append({
                    "name": "Grants Skill",
                    "values": [[text.split(":", 1)[1].strip()]],
                    "icon": icon.get("src") if icon else None,
                })

        previous = cached.get(href) or {}
        same_item = (previous.get("name"), previous.get("base")) == (name, base)
        requirements = parse_requirements_from_display(
            [node.get_text() for node in card.select(".requirements")]
        ) or parse_requirements_from_item_json({})
        records[href] = {
            "key": f"{name}||{base}",
            "name": name,
            "base": base,
            "slot": slots.get(slot, slot),
            "requirements": requirements,
            "implicit_mods": modifiers["implicitMod"],
            "explicit_mods": modifiers["explicitMod"],
            "flavour_text": previous.get("flavour_text", []) if same_item else [],
            "granted_skills": normalize_granted_skills(granted),
            "tags": sorted(tags),
            "source": {"id": href, "url": urljoin(POE2DB_HOST, href), "label": f"{name} {base}"},
        }
    return records


def write_unique_items(path: Path, lang: str, listing_url: str, items: dict, by_key: dict) -> None:
    payload = {
        "_meta": {
            "schema": "poe2db_uniques_min_v4",
            "locale": lang,
            "listing_url": listing_url,
            "count": len(items),
            "generated_epoch": int(time.time()),
        },
        "by_key": by_key,
        "items": items,
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", default="us")
    ap.add_argument("--out", default="data/enriched/poe2db_uniques_min.json")
    ap.add_argument("--timeout", type=float, default=25.0)
    ap.add_argument("--sleep", type=float, default=0.25)
    ap.add_argument("--resume", action="store_true")
    ap.add_argument("--verbose", action="store_true")
    args = ap.parse_args()

    out_path = resolve_repo_path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)

    existing = {}
    if args.resume and out_path.exists():
        try:
            existing = json.loads(out_path.read_text(encoding="utf-8"))
        except Exception:
            existing = {}

    items: Dict[str, Any] = existing.get("items", {}) if isinstance(existing.get("items"), dict) else {}
    by_key: Dict[str, str] = existing.get("by_key", {}) if isinstance(existing.get("by_key"), dict) else {}

    listing_url = f"{POE2DB_HOST}/{args.lang}/{LISTING_PATH}"
    if args.verbose:
        print(f"[info] listing: {listing_url}")

    listing_html = fetch_html(listing_url, timeout=args.timeout)
    current_items = parse_unique_listing(listing_html, args.lang, items)
    if current_items:
        # Read current modifiers even for cached items. Retain cached
        # flavour text and records absent from the listing on resume.
        items.update(current_items)
        by_key = {item["key"]: href for href, item in items.items() if item.get("key")}
        write_unique_items(out_path, args.lang, listing_url, items, by_key)
        print(f"[done] refreshed {len(current_items)} listing records; {len(items)} total")
        return 0

    refs = discover_unique_refs(listing_html, args.lang)

    if args.verbose:
        print(f"[info] discovered {len(refs)} unique pages")

    for idx, ref in enumerate(refs, start=1):
        page_id = ref.href  # stable id like "/us/Lifesprig"
        if page_id in items:
            if args.verbose:
                print(f"[skip] {idx}/{len(refs)} {ref.label}")
            continue

        url = urljoin(POE2DB_HOST, ref.href)
        if args.verbose:
            print(f"[fetch] {idx}/{len(refs)} {ref.label} -> {url}")

        try:
            html = fetch_html(url, timeout=args.timeout)
            soup = BeautifulSoup(html, "html.parser")
            text_lines = soup.get_text("\n").splitlines()

            item_json = extract_embedded_item_json(html) or {}
            
            if not looks_like_item_page(item_json, text_lines):
            	if args.verbose:
            		print(f"[skip-nonitem] {ref.label} -> {url}")
            	continue

            name = norm_ws(str(item_json.get("name") or "")) or ref.label.split(" ")[0]
            base = norm_ws(str(item_json.get("typeLine") or ""))
            name = strip_square_brackets_chars(strip_brackets_for_display(name)).strip()
            base = strip_square_brackets_chars(strip_brackets_for_display(base)).strip()

            # Slot (item class)
            slot = parse_slot_from_item_json_properties(item_json) or parse_slot_from_page_text(text_lines) or None
            slot = strip_square_brackets_chars(strip_brackets_for_display(slot)).strip() if slot else None

            # Requirements
            req = parse_requirements_from_display(text_lines) or parse_requirements_from_item_json(item_json)

            # Mods (collect bracket tags and strip to display labels)
            bracket_tags = set()

            implicit_mods_raw = normalize_mod_lines(item_json.get("implicitMods"))
            explicit_mods_raw = normalize_mod_lines(item_json.get("explicitMods"))

            implicit_mods: List[str] = []
            explicit_mods: List[str] = []

            for ln in implicit_mods_raw:
                for t in extract_bracket_tags(ln):
                    bracket_tags.add(strip_square_brackets_chars(t))
                implicit_mods.append(norm_ws(strip_square_brackets_chars(strip_brackets_for_display(ln))))

            for ln in explicit_mods_raw:
                for t in extract_bracket_tags(ln):
                    bracket_tags.add(strip_square_brackets_chars(t))
                explicit_mods.append(norm_ws(strip_square_brackets_chars(strip_brackets_for_display(ln))))

            # Flavour text
            flavour_text = [
                norm_ws(strip_square_brackets_chars(strip_brackets_for_display(x)))
                for x in normalize_mod_lines(item_json.get("flavourText"))
            ]

            # Granted skills (minimized, parsed from values)
            granted_skills = normalize_granted_skills(item_json.get("grantedSkills"))

						# Tags: bracket-derived only
            normalized_tags = sorted({
                nt
                for t in bracket_tags
                for nt in [normalize_tag(t)]
                if nt
            })

            key = f"{strip_square_brackets_chars(name)}||{strip_square_brackets_chars(base)}" if base else strip_square_brackets_chars(name)

            rec = {
                "key": key,
                "name": name,
                "base": base,
                "slot": slot,
                "requirements": req,
                "implicit_mods": implicit_mods,
                "explicit_mods": explicit_mods,
                "flavour_text": flavour_text,
                "granted_skills": granted_skills,
                "tags": sorted(normalized_tags),
                "source": {"id": page_id, "url": url, "label": ref.label},
            }

            items[page_id] = rec
            by_key[key] = page_id

        except Exception as e:
            items[page_id] = {"source": {"id": page_id, "url": url, "label": ref.label}, "error": str(e)}
            if args.verbose:
                print(f"[err] {ref.label}: {e}", file=sys.stderr)

        write_unique_items(out_path, args.lang, listing_url, items, by_key)

        time.sleep(max(0.0, args.sleep))

    if args.verbose:
        print(f"[done] wrote {len(items)} records -> {out_path}")

    return 0

if __name__ == "__main__":
    raise SystemExit(main())
