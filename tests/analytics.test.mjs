import assert from 'node:assert/strict';
import test from 'node:test';
import { trackAction } from '../js/analytics.js';

test('analytics sends only the requested parameters and tracks first flips by fresh snapshot', (t) => {
  const calls = [];
  globalThis.gtag = (...args) => calls.push(args);
  t.after(() => { delete globalThis.gtag; });
  const draw = {
    ascendancy: 'Knight', weapon: { name: 'Two-handed Sword' },
    offenseList: ['Bleed'], buildName: 'Local name', snapshotVersion: 2
  };
  const params = { ascendancy: 'Knight', weapon_family: 'Sword', offense: 'Bleed' };
  trackAction('build_draw', draw);
  trackAction('build_flip', draw);
  trackAction('build_flip', draw);
  trackAction('build_flip', { ...draw });
  const redraw = { ...draw };
  trackAction('build_draw', redraw);
  trackAction('build_flip', redraw);
  trackAction('build_favorite', { weaponFamily: 'Bow', offenseSet: [{ id: 'poison', name: 'Poison' }] });
  trackAction('archive_open');

  assert.deepEqual(calls, [
    ['event', 'build_draw', params],
    ['event', 'build_flip', { ...params, first_flip: 'yes' }],
    ['event', 'build_flip', { ...params, first_flip: 'no' }],
    ['event', 'build_flip', params],
    ['event', 'build_draw', params],
    ['event', 'build_flip', { ...params, first_flip: 'yes' }],
    ['event', 'build_favorite', { weapon_family: 'Bow', offense: 'Poison' }],
    ['event', 'archive_open', {}]
  ]);
});

test('an absent or throwing gtag does not interrupt the action or reset a flip', (t) => {
  t.after(() => { delete globalThis.gtag; });
  const draw = { ascendancy: 'Assassin' };
  assert.doesNotThrow(() => trackAction('build_draw', draw));
  globalThis.gtag = () => { throw new Error('unavailable'); };
  assert.doesNotThrow(() => trackAction('build_flip', draw));
  const calls = [];
  globalThis.gtag = (...args) => calls.push(args);
  trackAction('build_flip', draw);
  assert.deepEqual(calls, [['event', 'build_flip', { ascendancy: 'Assassin', first_flip: 'no' }]]);
});
