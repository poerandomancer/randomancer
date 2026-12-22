import { familyName } from './06-equipment.js';

const freshDrawFlips = new WeakMap();
const text = (value) => typeof value === 'string' ? value.trim() : '';
const name = (value) => text(value) || text(value?.name);

function trackAction(event, snapshot) {
  try {
    const params = {};
    if (snapshot) {
      const ascendancy = name(snapshot.ascendancy) || name(snapshot.ascendancyName);
      const weaponFamily = familyName(name(snapshot.weaponFamily) || name(snapshot.weapon));
      const offense = name(snapshot.offense)
        || (Array.isArray(snapshot.offenseList) ? snapshot.offenseList.map(name).filter(Boolean).join(' & ') : '')
        || (Array.isArray(snapshot.offenseSet) ? snapshot.offenseSet.map((entry) => name(entry) || text(entry?.id)).filter(Boolean).join(' & ') : '');
      if (ascendancy) params.ascendancy = ascendancy;
      if (weaponFamily) params.weapon_family = weaponFamily;
      if (offense) params.offense = offense;

      if (event === 'build_draw') freshDrawFlips.set(snapshot, false);
      if (event === 'build_flip' && freshDrawFlips.has(snapshot)) {
        params.first_flip = freshDrawFlips.get(snapshot) ? 'no' : 'yes';
        freshDrawFlips.set(snapshot, true);
      }
    }
    if (typeof globalThis.gtag === 'function') globalThis.gtag('event', event, params);
  } catch {
    // Analytics is optional and must never interfere with the action.
  }
}

export { trackAction };
