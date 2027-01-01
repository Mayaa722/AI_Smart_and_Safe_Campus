/** The student's tree, from Manar's Well-being pages (GlimTree.tsx). A good day adds a leaf, any other day with a check-in adds water. It never wilts. */
// Where each new leaf or blossom goes: x, y, angle. Low ones come first.
const LEAVES: [number, number, number][] = [
  [146, 150, -160], [174, 146, -20], [128, 128, -175], [194, 122, -5], [142, 112, -135], [180, 104, -45],
  [112, 110, -165], [210, 100, -15], [130, 88, -130], [192, 80, -50], [150, 72, -110], [172, 62, -75],
];

function Leaf({ x, y, angle, light }: { x: number; y: number; angle: number; light: boolean }) {
  return (
    <g transform={`translate(${x} ${y}) rotate(${angle})`}>
      <path d="M0 0C8 -17 30 -18 42 0C30 18 8 17 0 0Z" fill={light ? '#9ccf7a' : '#74ad5c'} />
      <path d="M4 0H32" stroke={light ? '#74ad5c' : '#57904a'} strokeWidth="2" strokeLinecap="round" />
    </g>
  );
}

export function Tree({ leaves, drops }: { leaves: number; drops: number }) {
  const shown = Math.min(leaves, LEAVES.length);
  const branch = { fill: 'none', stroke: '#8a6a4a', strokeLinecap: 'round' as const };
  return (
    <svg viewBox="30 20 260 250" role="img" aria-label={`A potted tree with ${leaves} leaves${drops ? `, watered ${drops} times` : ''}`}>
      <ellipse cx="160" cy="258" rx="78" ry="7" fill="#2a2140" opacity=".08" />
      {/* the trunk and branches appear as the leaves need them */}
      <path d="M160 190C156 170 164 150 160 132" {...branch} strokeWidth="9" />
      {shown >= 3 && <path d="M160 152C150 140 140 132 126 128M160 146C172 136 182 126 196 122" {...branch} strokeWidth="6" />}
      {shown >= 5 && <path d="M160 134C158 116 164 100 160 82M160 126C150 118 134 112 112 110M160 118C176 110 190 102 210 100" {...branch} strokeWidth="5" />}
      {LEAVES.slice(0, shown).map(([x, y, angle], i) => (
        <Leaf key={i} x={x} y={y} angle={angle} light={i % 2 === 0} />
      ))}
      {shown < 3 && (
        <g transform="translate(160 132)">
          <Leaf x={0} y={0} angle={-150} light />
          <Leaf x={0} y={0} angle={-30} light={false} />
        </g>
      )}
      {leaves >= 8 &&
        [[136, 96], [186, 90], [160, 66]].map(([x, y]) => (
          <g key={x} transform={`translate(${x} ${y})`}>
            {[0, 72, 144, 216, 288].map((a) => (
              <ellipse key={a} cx="0" cy="-8" rx="6" ry="8" fill="#f7a9a0" transform={`rotate(${a})`} />
            ))}
            <circle r="5" fill="#ffc857" />
          </g>
        ))}
      {/* pot, with a band in the student's colour */}
      <path d="M112 196H208L198 244Q196 256 182 256H138Q124 256 122 244Z" fill="#e59a6b" />
      <path d="M116 214H204L201 228H119Z" style={{ fill: 'var(--hill)' }} />
      <rect x="104" y="184" width="112" height="18" rx="9" fill="#cf7d50" />
      <ellipse cx="160" cy="186" rx="44" ry="5" fill="#6b4a35" />
      {drops > 0 && (
        <g transform="translate(248 214)">
          <path d="M0 -24C11 -8 16 0 16 9A16 16 0 1 1 -16 9C-16 0 -11 -8 0 -24Z" fill="#6fb0e8" />
          <text y="15" textAnchor="middle" fontSize="16" fontWeight="700" fill="#12263f">{drops}</text>
        </g>
      )}
    </svg>
  );
}
