/** The places of the campus, for the quick buttons. Change them here when the campus changes. */
const floors = (building: string, names: string[]) => names.map((name) => ({ name, place: `${building}, ${name}` }));

export const OUTDOORS = ['1st building garden', '2nd building garden', 'Link area', 'Playground / field', 'Garage'].map((name) => ({
  name,
  place: name,
}));
export const BUILDINGS = [
  { name: '1st building', floors: floors('1st building', ['B floor', 'G floor', 'F floor', 'S floor', 'R floor']) },
  { name: '2nd building', floors: floors('2nd building', ['B floor', 'G floor', '1st floor', '2nd floor']) },
];

/** The place, or the place with something typed after it: "1st building, G floor, room 12" */
export const isAt = (text: string, place: string) => text.trim() === place || text.trim().startsWith(`${place},`);

/** Which buttons belong to this text. An unknown place belongs to none. */
export function areaOf(text: string): { area: 'out' | 'in' | null; building: string | null } {
  if (OUTDOORS.some((o) => isAt(text, o.place))) return { area: 'out', building: null };
  const building = BUILDINGS.find((b) => b.floors.some((f) => isAt(text, f.place)));
  return building ? { area: 'in', building: building.name } : { area: null, building: null };
}
