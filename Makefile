PYTHON ?= python3

.PHONY: normalize-tags-check normalize-tags-strict normalize-tags-audit recommendation-data recommendation-data-check recommendation-selector-check recommendation-critical-profiles recommendation-audit recommendation-provenance recommendation-v3 recommendation-v3-check

normalize-tags-check:
	$(PYTHON) data/helperScripts/generate_tag_rules_js.py
	$(PYTHON) data/helperScripts/validate_tag_normalization.py

normalize-tags-strict:
	$(PYTHON) data/helperScripts/generate_tag_rules_js.py
	$(PYTHON) data/helperScripts/validate_tag_normalization.py --strict

normalize-tags-audit:
	$(PYTHON) data/helperScripts/audit_tag_vocab.py --json-out data/enriched/tag_vocab_audit.json

recommendation-data:
	$(PYTHON) data/helperScripts/generate_recommendation_catalog_v3.py
	$(PYTHON) data/helperScripts/validate_recommendation_catalog_v3.py
	node data/helperScripts/generate_recommendation_unique_semantics_v3.mjs

recommendation-data-check:
	$(PYTHON) data/helperScripts/validate_recommendation_catalog_v3.py

recommendation-selector-check:
	node --test tests/recommendation-v3-selector.test.mjs

recommendation-critical-profiles:
	$(PYTHON) data/helperScripts/scrape_skill_critical_profiles_v3.py --patch 1.0.0c

recommendation-provenance:
	$(PYTHON) data/helperScripts/generate_recommendation_catalog_v3.py --provenance-out data/enriched/debug/recommendation_catalog_v3_provenance.json
	$(PYTHON) data/helperScripts/validate_recommendation_catalog_v3.py

recommendation-v3:
	PYTHON="$(PYTHON)" ./scripts/generate-recommendation-v3.sh

recommendation-v3-check:
	PYTHON="$(PYTHON)" ./scripts/generate-recommendation-v3.sh --check

recommendation-audit:
	node scripts/recommendation-audit.mjs
