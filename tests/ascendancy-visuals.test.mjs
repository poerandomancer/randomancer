import assert from 'node:assert/strict';
import { access, readFile } from 'node:fs/promises';
import test from 'node:test';

import {
  ASCENDANCY_BACKGROUND_PATHS,
  ASCENDANCY_BASE_CLASSES,
  canonicalSlug,
  getAscendancyBackgroundPath,
  getClassIconPath
} from '../js/ascendancy-visuals.js';

test('every playable ascendancy has a pre-blurred ambiance asset', async () => {
  const { Classes } = JSON.parse(await readFile(new URL('../data/core-data.json', import.meta.url), 'utf8'));
  const playableBaseClasses = Object.fromEntries(
    Object.entries(Classes).flatMap(([className, { ascendancies }]) =>
      ascendancies.map((ascendancy) => [canonicalSlug(ascendancy), canonicalSlug(className)])
    )
  );

  assert.deepEqual(ASCENDANCY_BASE_CLASSES, playableBaseClasses);
  assert.deepEqual(Object.keys(ASCENDANCY_BACKGROUND_PATHS).sort(), Object.keys(playableBaseClasses).sort());
  await Promise.all(Object.values(ASCENDANCY_BACKGROUND_PATHS).map((path) => access(new URL(`..${path}`, import.meta.url))));
  assert.equal(getAscendancyBackgroundPath('Smith of Kitava'), '/images/ascendancies/smith-of-kitava-blur.webp');
  assert.equal(getAscendancyBackgroundPath('Unknown Ascendancy'), '');
});

test('class icon lookup uses explicit class metadata and ascendancy fallback', async () => {
  assert.equal(getClassIconPath('Huntress', 'Amazon'), '/images/classes/huntress.webp');
  assert.equal(getClassIconPath('', 'Acolyte of Chayula'), '/images/classes/monk.webp');
  assert.equal(getClassIconPath('', 'Unknown Ascendancy'), '');
  await access(new URL(`..${getClassIconPath('Druid', 'Oracle')}`, import.meta.url));
});

test('Duelist and Shadow ascendancies resolve their backgrounds and class icons', async () => {
  const cases = [
    ['Master at Arms', 'master-at-arms', 'Duelist'],
    ['Knight', 'knight', 'Duelist'],
    ['Assassin', 'assassin', 'Shadow'],
    ['Infiltrator', 'infiltrator', 'Shadow']
  ];

  for (const [ascendancy, slug, className] of cases) {
    const iconPath = `/images/classes/${className.toLowerCase()}.webp`;
    assert.equal(getAscendancyBackgroundPath(ascendancy), `/images/ascendancies/${slug}-blur.webp`);
    assert.equal(getClassIconPath(className), iconPath);
    assert.equal(getClassIconPath('', ascendancy), iconPath);
    await access(new URL(`..${iconPath}`, import.meta.url));
    await access(new URL(`../images/ascendancies/${slug}.webp`, import.meta.url));
  }
});
