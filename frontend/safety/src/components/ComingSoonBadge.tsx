export function ComingSoonBadge({
  theme = 'dark',
  label = 'Coming soon',
}: {
  theme?: 'dark' | 'light';
  label?: string;
}) {
  return (
    <span className={`coming-soon-badge ${theme === 'dark' ? 'coming-soon-dark' : 'coming-soon-light'}`}>
      {label}
    </span>
  );
}
