import { useState } from 'react';
import { areaOf, BUILDINGS, isAt, OUTDOORS } from '../lib/places';

interface Props {
  title: string;
  /** The text of the field below. It can always be typed instead. */
  value: string;
  onPick: (place: string) => void;
}

/** Quick buttons for a place on the campus: outdoors, or a building and its floor. They fill the field below. */
export function PlacePicker({ title, value, onPick }: Props) {
  const [open, setOpen] = useState(() => areaOf(value));
  const building = BUILDINGS.find((b) => b.name === open.building);
  const places = open.area === 'out' ? OUTDOORS : (building?.floors ?? []);

  // Another area or building: a place from the other buttons would be wrong now. A typed place stays.
  const show = (area: 'out' | 'in', name: string | null = null) => {
    const now = areaOf(value);
    if (now.area && (now.area !== area || (name && now.building !== name))) onPick('');
    setOpen({ area, building: name });
  };
  const button = (name: string, pressed: boolean, onClick: () => void) => (
    <button key={name} type="button" aria-pressed={pressed} onClick={onClick}>
      {name}
    </button>
  );

  return (
    <div className="place-picker" role="group" aria-label={title}>
      <b>{title}</b>
      <div className="place-areas">
        {button('Outdoors', open.area === 'out', () => open.area !== 'out' && show('out'))}
        {button('Indoors', open.area === 'in', () => open.area !== 'in' && show('in'))}
      </div>
      {open.area === 'in' && (
        <div className="place-areas">{BUILDINGS.map((b) => button(b.name, b === building, () => b !== building && show('in', b.name)))}</div>
      )}
      {places.length > 0 && <div className="place-spots">{places.map((p) => button(p.name, isAt(value, p.place), () => onPick(p.place)))}</div>}
    </div>
  );
}
