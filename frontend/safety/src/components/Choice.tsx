interface Props<T extends string> {
  name: string;
  options: Record<T, string>;
  value: T;
  onChange: (value: T) => void;
}

/** A few buttons in a row, of which one is chosen. */
export function Choice<T extends string>({ name, options, value, onChange }: Props<T>) {
  return (
    <div className="filter" role="group" aria-label={name}>
      <span>{name}</span>
      <div>
        {(Object.keys(options) as T[]).map((o) => (
          <button key={o} type="button" aria-pressed={value === o} onClick={() => onChange(o)}>
            {options[o]}
          </button>
        ))}
      </div>
    </div>
  );
}
