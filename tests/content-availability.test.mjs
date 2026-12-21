import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { availabilityById, isUnavailable } from '../js/content-availability.js';
import {
  analyzeRecommendationCellV3, evaluateCompatibilityV3, isRecommendationContentAllowedV3,
  mergeRecommendationGrantedSkillAccessV3, selectRecommendationPackageV3
} from '../js/30-recommendation-v3-selector.js';
import { loadProductionRecommendationData } from '../scripts/recommendation-audit-lib.mjs';

const { catalog, offenseInventory, criticalProfiles } = await loadProductionRecommendationData();
const grantedAccess = JSON.parse(await readFile(new URL('../data/enriched/recommendation_granted_skill_access_v3.json', import.meta.url)));
const availability = availabilityById(catalog);
const entities = new Map(catalog.entities.map((entity) => [entity.id, entity]));
const options = { offenseInventory, criticalProfiles, selectionSeed: 'patch-availability' };
const supports = (result) => result.pieces.flatMap((piece) => piece.supports);

test('the retired support IDs are excluded before Sword Poison and Bow Bleed package selection', () => {
  const retiredSupports = ['SupportGemEnvenomTwo', 'SupportGemLacerateThree', 'SupportGemIncision'];
  for (const suffix of retiredSupports) {
    const entity = catalog.entities.find(({ source_id }) => source_id.endsWith(`/${suffix}`));
    assert.equal(entity.availability.status, 'legacy');
    assert.equal(isRecommendationContentAllowedV3(entity), false);
  }

  for (const [weapon, offense, previouslySelected] of [
    ['Sword', 'poison', 'Charged Slash'], ['Bow', 'bleed', 'Snipe']
  ]) {
    const snapshot = { weapon, offenseSet: [offense] };
    const analysis = analyzeRecommendationCellV3(catalog, snapshot, options);
    assert.ok(analysis.legal.some(({ entity }) => entity.name === previouslySelected));
    const result = selectRecommendationPackageV3(catalog, snapshot, options);
    assert.ok(supports(result).every((support) => !isUnavailable(availability.get(support.entityId))));
    if (weapon === 'Sword') assert.ok(result.coreProviders.every((provider) => provider.slot?.toLowerCase() !== 'quiver'));
    const [coverage] = result.diagnostics.offenseCoverage;
    if (coverage.providerEntityId) {
      assert.equal(coverage.relation, 'inflicts');
      assert.equal(availability.get(coverage.providerEntityId)?.status, 'available');
      if (coverage.providerKind === 'unique') {
        assert.equal(coverage.state, 'unique_assigned');
        assert.ok(result.coreProviders.some(({ entityId }) => entityId === coverage.providerEntityId));
      }
    } else {
      assert.ok(result.unresolved.some(({ obligationId }) => obligationId === `offense:${offense}`));
    }
  }
});

test('Elemental Penetration keeps the current stable ID and labels the three converted IDs legacy', () => {
  const prefix = 'skill:Metadata/Items/Gems/SupportGem';
  const current = `${prefix}ElementalPenetration`;
  assert.equal(catalog._meta.availability.patch, '1.0.0c');
  for (const element of ['Fire', 'Cold', 'Lightning']) {
    const old = entities.get(`${prefix}${element}Penetration`);
    assert.equal(old.name, 'Elemental Penetration');
    assert.equal(old.availability.status, 'legacy');
    assert.equal(old.availability.replacement, current);
    assert.equal(isRecommendationContentAllowedV3(old), false);
  }
  assert.equal(availability.get(current).status, 'available');
  assert.equal(isRecommendationContentAllowedV3(entities.get(current)), true);
  assert.equal(availability.get('skill:Metadata/Items/Gem/SupportGemAlignment').status, 'legacy');
  assert.equal(availability.get('skill:Metadata/Items/Gem/SupportGemFreezefork').status, 'available');
  assert.equal(availability.get('skill:Metadata/Items/Gems/SupportGemMartialTempoThree').status, 'unverified');
});

test('an obtainable Bow Poison package has real application and Vine Arrow cannot supply it', () => {
  const snapshot = { weapon: 'Bow', offenseSet: ['poison'] };
  const analysis = analyzeRecommendationCellV3(catalog, snapshot, options);
  assert.ok(analysis.direct.some(({ entity }) => entity.name === 'Poisonburst Arrow'));
  assert.ok(!analysis.direct.some(({ entity }) => entity.name === 'Vine Arrow'));
  const withoutUniques = { ...catalog, entities: catalog.entities.filter(({ content_type }) => content_type !== 'unique') };
  const result = selectRecommendationPackageV3(withoutUniques, snapshot, options);
  const [coverage] = result.diagnostics.offenseCoverage;
  assert.equal(coverage.state, 'active_direct');
  assert.equal(coverage.relation, 'inflicts');
  assert.equal(availability.get(coverage.providerEntityId).status, 'available');
  assert.ok(entities.get(coverage.providerEntityId).facts.some((fact) =>
    fact.relation === 'inflicts' && fact.mechanic === 'poison' && fact.target !== 'self'));
  assert.ok(supports(result).every((support) => support.availability !== 'lineage'));
});

test('confirmed unavailable providers cannot unlock granted skills', () => {
  const skillId = 'skill:Metadata/Items/Gem/SkillGemGuillotineDrop';
  const providerId = 'unique:Apron of Emiran||Hermit Garb';
  const current = entities.get(skillId);
  assert.equal(evaluateCompatibilityV3(current, {}).ok, false);
  const snapshot = { weapon: 'Sword', recommendedUniques: ['Apron of Emiran'] };
  assert.equal(evaluateCompatibilityV3(current, snapshot).ok, true);

  const held = { ...catalog, entities: catalog.entities.map((entity) => entity.id === providerId
    ? { ...entity, availability: { status: 'legacy' } } : entity) };
  const merged = mergeRecommendationGrantedSkillAccessV3(held, grantedAccess);
  const retired = merged.entities.find(({ id }) => id === skillId);
  assert.equal(evaluateCompatibilityV3(retired, snapshot).ok, false);
  assert.equal(retired.compatibility.access.requires_granted_source, true);
});
