const availabilityIndexes = new WeakMap();

export function isUnavailable(availability) {
  return availability?.status === 'legacy' || availability?.status === 'removed';
}

export function availabilityById(catalog) {
  if (!catalog) return new Map();
  if (!availabilityIndexes.has(catalog)) {
    availabilityIndexes.set(catalog, new Map((catalog.entities || [])
      .filter((entity) => entity.availability)
      .map((entity) => [entity.id, entity.availability])));
  }
  return availabilityIndexes.get(catalog);
}
