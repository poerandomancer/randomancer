import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import test from 'node:test';
import { resetRecentBuildNames, selectBuildName, weaponDisplayName } from '../js/build-name.js';

const manifest = JSON.parse(await readFile(new URL('../randomancer_build_names.json', import.meta.url)));
const core = JSON.parse(await readFile(new URL('../data/core-data.json', import.meta.url)));
const engineSource = await readFile(new URL('../js/10-roll-engine.js', import.meta.url), 'utf8');
const context = { className:'Sorceress', ascendancy:'Chronomancer', weapon:'Bow', offense:'Poison' };

function onlyFamily(family) {
  return { ...manifest, templateWeights: Object.fromEntries(Object.keys(manifest.templates).map(k => [k, k === family ? 1 : 0])), settings:{...manifest.settings,recentHistorySize:0} };
}

test('all four data-defined template families compose valid concise output', () => {
  for (const family of Object.keys(manifest.templates)) {
    resetRecentBuildNames();
    const name = selectBuildName(onlyFamily(family), context, { random:()=>0 });
    assert.match(name, /^The /); assert.doesNotMatch(name, /[{}]|undefined|\s{2,}/);
    assert.ok(name.length <= manifest.settings.maxCharacters);
    assert.ok(name.split(/\s+/).filter(word => !/^(?:the|a|an|of)$/i.test(word)).length <= manifest.settings.maxWords);
  }
});

test('three-input and two-input templates use exactly their declared dimensions', () => {
  const fixture={settings:{maxCharacters:80,maxWords:10,recentHistorySize:0},templateWeights:{ascendancy_weapon_offense:1},templates:{ascendancy_weapon_offense:[{pattern:'{ascendancy.adjective} {weapon.identity} {offense.noun}',weight:1}]},ascendancies:{A:{adjective:['ASC']}},weapons:{W:{identity:['WEAPON']}},offenseFamilies:{chaos:{noun:['OFFENSE']}}};
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'W',offense:'Chaos'},{random:()=>0}),'ASC WEAPON OFFENSE');
  fixture.templateWeights={ascendancy_weapon:1}; fixture.templates={ascendancy_weapon:[{pattern:'{ascendancy.adjective} {weapon.identity}',weight:1}]};
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'W',offense:'Chaos'},{random:()=>0}),'ASC WEAPON');
});

test('exact offense overrides inherit family vocabulary', () => {
  const fixture={...onlyFamily('ascendancy_offense'),templates:{ascendancy_offense:[{pattern:'The {offense.adjective} {ascendancy.identity}',weight:1}]}};
  resetRecentBuildNames();
  assert.match(selectBuildName(fixture,context,{random:()=>0}),/Venomous/);
  resetRecentBuildNames();
  const inherited = selectBuildName(fixture,context,{random:()=>.999});
  assert.ok(manifest.offenseFamilies.chaos.adjective.some((word) => inherited.includes(typeof word === 'string' ? word : word.text)));
});

test('missing slots make templates ineligible and malformed manifests safely fall back', () => {
  const bad={templateWeights:{x:1},templates:{x:[{pattern:'The {weapon.identity}',weight:1}]},fallback:{generic:'The Unwritten Fate'}};
  assert.equal(selectBuildName(bad,{}, {random:()=>0}),'The Unwritten Fate');
  assert.equal(selectBuildName(null,{}),'The Unwritten Fate');
});

test('limits and collision keys reject bad candidates without unbounded looping', () => {
  const base={settings:{maxCharacters:12,maxWords:2,maxAttempts:2},templateWeights:{x:1},templates:{x:[{pattern:'The {ascendancy.adjective} {offense.noun}',weight:1}]},ascendancies:{A:{adjective:[{text:'Stormwoven',collisionKeys:['storm']}]}},offenseFamilies:{lightning:{noun:[{text:'Storm',collisionKeys:['storm']}]}}};
  assert.equal(selectBuildName(base,{ascendancy:'A',offense:'Shock'},{random:()=>0}),'The Unwritten Pilgrim');
});

test('recent exact duplicates reroll and retry cap remains finite', () => {
  const fixture={settings:{maxCharacters:40,maxWords:5,maxAttempts:4,recentHistorySize:9},templateWeights:{x:1},templates:{x:[{pattern:'The {ascendancy.adjective} {weapon.identity}',weight:1}]},ascendancies:{A:{adjective:['First','Second']}},weapons:{Bow:{identity:['Archer']}}};
  resetRecentBuildNames(); let values=[0,0,0,0,0,0,.9,0]; const random=()=>values.shift()??0;
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'Bow'},{random}),'The First Archer');
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'Bow'},{random}),'The Second Archer');
});

function playfulFixture(entries, chance = 1) {
  return {
    settings:{maxCharacters:40,maxWords:6,maxAttempts:2,recentHistorySize:9},
    playfulNames:{settings:{chance},entries},
    templateWeights:{normal:1},
    templates:{normal:[{pattern:'The {ascendancy.identity} Standard',weight:1}]},
    ascendancies:{A:{identity:['Normal']}},
    fallback:{ascendancy:'The Normal Fallback'}
  };
}

test('eligible playful names respect matching context and configured probability', () => {
  const fixture=playfulFixture([{match:{ascendancy:'A',weapon:'Bow'},names:['Long Shot']}]);
  resetRecentBuildNames();
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'Bow',offense:'Fire'},{random:()=>0}),'Long Shot');
  resetRecentBuildNames();
  assert.equal(selectBuildName(fixture,{ascendancy:'B',weapon:'Bow',offense:'Fire'},{random:()=>0}),'The Normal Fallback');
  resetRecentBuildNames();
  assert.equal(selectBuildName({...fixture,playfulNames:{...fixture.playfulNames,settings:{chance:.15}}},{ascendancy:'A',weapon:'Bow',offense:'Fire'},{random:()=>.15}),'The Normal Standard');
});

test('three-input playful matches outrank broader entries and preserve authored display strings', () => {
  const fixture=playfulFixture([
    {match:{ascendancy:'A',weapon:'Bow'},names:['Broad Name']},
    {match:{ascendancy:'A',weapon:'Bow',offense:'Shock'},names:['Live Wire']}
  ]);
  resetRecentBuildNames();
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'Bow',offense:'Shock'},{random:()=>0}),'Live Wire');
});

test('exact offense and explicitly authored offense-family matches stay distinct', () => {
  const fixture=playfulFixture([
    {match:{ascendancy:'A',offense:'Freeze'},names:['Freeze Frame']},
    {match:{ascendancy:'A',offenseFamily:'cold'},names:['Cold Front']}
  ]);
  resetRecentBuildNames();
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'Bow',offense:'Freeze'},{random:()=>0}),'Freeze Frame');
  resetRecentBuildNames();
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'Bow',offense:'Chill'},{random:()=>0}),'Cold Front');
});

test('playful names share recent-name protection and malformed authored values fail safely', () => {
  const fixture=playfulFixture([{match:{ascendancy:'A',weapon:'Bow'},names:['First Pick','Second Pick']}]);
  resetRecentBuildNames();
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'Bow'},{random:()=>0}),'First Pick');
  assert.equal(selectBuildName(fixture,{ascendancy:'A',weapon:'Bow'},{random:()=>0}),'Second Pick');

  const malformed=playfulFixture([{match:{ascendancy:'A',weapon:'Bow'},names:[' ',null,'Bad {placeholder}','x'.repeat(80)]}]);
  resetRecentBuildNames();
  assert.equal(selectBuildName(malformed,{ascendancy:'A',weapon:'Bow'},{random:()=>0}),'The Normal Standard');
});

test('weapon normalization and live vocabulary coverage are complete', () => {
  assert.equal(weaponDisplayName(' Two-handed Mace '),'Mace');
  assert.equal(weaponDisplayName(' Two-handed Sword '),'Sword');
  for(const {ascendancies} of Object.values(core.Classes)) for(const name of ascendancies) assert.ok(manifest.ascendancies[name]?.adjective?.length && manifest.ascendancies[name]?.identity?.length, name);
  const weapons=new Set(Object.values(core.Weapons).flat().map(x=>x.name).filter(Boolean).map(weaponDisplayName));
  for(const weapon of weapons) assert.ok(manifest.weapons[weapon]?.adjective?.length && manifest.weapons[weapon]?.identity?.length,weapon);
});

test('authored vocabulary broadly supports poetic templates without synthetic-compound dependence', () => {
  const concepts = [
    ...Object.values(manifest.ascendancies),
    ...Object.values(manifest.weapons),
    ...Object.values(manifest.offenseFamilies)
  ];
  for (const concept of concepts) {
    assert.ok(concept.adjective?.length, 'missing adjective vocabulary');
    assert.ok(concept.identity?.length, 'missing identity vocabulary');
    assert.ok(concept.motif?.length, 'missing motif vocabulary');
    assert.ok(concept.possessiveMotif?.length, 'missing possessive motif vocabulary');
  }
  const vocabulary = concepts.flatMap((concept) => Object.values(concept).flat()).filter((value) => typeof value === 'string');
  assert.ok(vocabulary.filter((value) => value.includes('-')).length / vocabulary.length < 0.1);
});

test('multi-word motifs and curated possessive motifs remain atomic template values', () => {
  const ofFixture={...onlyFamily('ascendancy_weapon'),templates:{ascendancy_weapon:[{pattern:'The {weapon.identity} of {ascendancy.motif}',weight:1}]}};
  resetRecentBuildNames();
  assert.equal(selectBuildName(ofFixture,context,{random:()=>0}),'The Hunter of the Last Hour');
  const possessive={...onlyFamily('ascendancy_weapon'),templates:{ascendancy_weapon:[{pattern:"{ascendancy.possessiveMotif}'s {weapon.identity}",weight:1}]}};
  resetRecentBuildNames();
  assert.equal(selectBuildName(possessive,context,{random:()=>0}),"Tomorrow's Hunter");
});

test('draw construction stores the selected asset-generated name',()=>{
  assert.match(engineSource,/buildName:\s*selectBuildName\(buildNameManifest, presentationContext/);
});
