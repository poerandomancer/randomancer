import test from 'node:test';
import assert from 'node:assert/strict';
import { generateRecommendationAudit } from '../scripts/recommendation-audit-lib.mjs';

test('recommendation audit is deterministic and covers the complete rollable matrix twice', async () => {
  const first = await generateRecommendationAudit();
  const second = await generateRecommendationAudit();
  assert.deepEqual(second, first);
  assert.equal(first.summary.totalCases, 468);
  assert.equal(Object.keys(first.summary.countByWeapon).length, 13);
  assert.equal(Object.keys(first.summary.countByOffense).length, 18);
  assert.equal(Object.keys(first.summary.countByAscendancy).length, 27);
  assert.ok(Object.values(first.summary.countByWeapon).every((count) => count === 36));
  assert.ok(Object.values(first.summary.countByOffense).every((count) => count === 26));
  assert.ok(Object.values(first.summary.countByAscendancy).every((count) => count >= 16));
  assert.equal(first.schemaVersion, 2);
  assert.equal(Object.values(first.summary.solutionClass).reduce((sum, count) => sum + count, 0), 468);
  assert.ok(first.cases.every((item) => item.recommendations.packageProfile));
  assert.ok(first.summary.packagesUsingRequiredSecondarySkill > 0);
  assert.ok(first.cases.every((item) => {
    const identities = item.recommendations.uniques.map((entry) => entry.id);
    return new Set(identities).size === identities.length;
  }));
  assert.ok(first.cases.every((item) => !item.recommendations.bridgePath.some((edge) =>
    (edge.provider === 'The Pandemonius' && edge.to === 'chill')
    || (edge.provider === 'Coat of Red' && edge.to === 'bleed'))));
  assert.ok(first.cases.filter((item) => item.recommendations.requiredUnique).every((item) =>
    item.recommendations.coreSolverPieces.filter((piece) => piece.role === 'unique_bridge').every((piece) =>
      item.recommendations.uniques.filter((entry) => entry.name === piece.name).length === 1)));
});
