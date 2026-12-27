// The Nexora wordmark (logo 17). The N is a pencil (education), the x is four petals (well-being)
// and the o is a camera lens (security). Its colours come from index.css: put data-module
// ("education", "wellbeing" or "security") on a parent and only that module's letter keeps its colour.
// With no data-module the whole logo is in colour. Add data-theme="dark" on the same parent on dark pages.

const PETAL = 'M0 -.09C-.27 -.36 -.34 -.62 -.27 -.84C-.2 -1.06 .2 -1.06 .27 -.84C.34 -.62 .27 -.36 0 -.09Z';

export function NexoraLogo({ height = 34 }: { height?: number }) {
  return (
    <svg
      className="nx-logo"
      xmlns="http://www.w3.org/2000/svg"
      viewBox="-2 -4 492 108"
      style={{ height, width: 'auto' }}
      role="img"
      aria-label="Nexora"
    >
      <path d="M0 0H19V100H0ZM89 0H108V100H89Z" className="nx-ink" />
      <path d="M10.1 0.0L37.8 0.0L42.5 7.1L18.5 23.3L5.1 3.4ZM79.4 61.8L86.4 98.1L55.4 78.0Z" className="nx-ink" />
      <path d="M45.9 12.0L76.1 56.8L52.0 73.0L21.8 28.3Z" className="nx-pen" />
      <path
        d="M153.5 101.6Q141.4 101.6 134.3 97.5Q127.1 93.4 124.1 85.1Q121 76.7 121 64.1Q121 50.5 124.9 41.9Q128.8 33.2 136.2 29.1Q143.7 24.9 154.7 24.9Q170.9 24.9 179.2 33.1Q187.5 41.3 187.5 59L186.6 69.8H140.6Q140.8 78 144 82.1Q147.2 86.2 155.1 86.2Q159.7 86.2 165.1 86Q170.5 85.8 175.8 85.5Q181.2 85.2 185 84.9L185.4 98.5Q181.8 99.1 176.2 99.9Q170.6 100.6 164.7 101.1Q158.8 101.6 153.5 101.6ZM140.6 57.4H168Q168 47.4 164.9 43.5Q161.7 39.5 154.7 39.5Q150 39.5 146.9 41.3Q143.8 43 142.2 47Q140.6 51 140.6 57.4Z"
        className="nx-ink"
      />
      {[45, 135, 225, 315].map((angle) => (
        <path key={angle} transform={`translate(233.2 63.3) rotate(${angle}) scale(47.77)`} d={PETAL} className="nx-petal" />
      ))}
      <circle cx="319.2" cy="63.3" r="32.1" fill="none" className="nx-ring" strokeWidth="12.2" />
      <circle cx="319.2" cy="63.3" r="17.6" className="nx-glass" />
      <circle cx="324.9" cy="57.1" r="5.0" className="nx-glint" />
      <circle cx="341.9" cy="40.5" r="4.0" className="nx-light" />
      <path
        d="M370.4 100V26.5H389.9V35.1Q392.4 33.2 396 31.1Q399.7 29 404 27.2Q408.3 25.3 412.3 24.7V43.6Q408.5 44.2 404.2 45.6Q400 47 396.3 48.6Q392.5 50.2 389.9 51.5V100Z"
        className="nx-ink"
      />
      <path
        d="M441.3 101.6Q429.9 101.6 424.1 95.8Q418.3 90 418.3 78.3Q418.3 70.1 421.2 65.5Q424.1 60.9 429.9 58.8Q435.7 56.7 444.1 56.2L461.9 54.6V50.2Q461.9 44.9 459.3 42.8Q456.6 40.7 451.5 40.7Q447.4 40.7 442.1 41Q436.7 41.3 431.5 41.7Q426.3 42.2 422.5 42.6L421.9 28.8Q425.8 28 431.1 27Q436.4 26.1 442.3 25.5Q448.2 24.9 453.1 24.9Q462.5 24.9 468.8 27.2Q475.1 29.6 478.3 34.9Q481.5 40.3 481.5 49.3V82.9Q481.8 84.9 483.7 86Q485.6 87.1 488.1 87.6L487.7 101Q485.3 101 483.1 101.1Q480.8 101.2 478.8 101.1Q476.7 101 475.1 100.7Q471.7 100.3 469.3 99Q466.9 97.7 465.4 96.2Q463.1 97.2 459.1 98.5Q455.2 99.9 450.6 100.7Q446 101.6 441.3 101.6ZM446 87.1Q448.7 87.1 451.8 86.5Q454.9 85.9 457.6 85.1Q460.3 84.3 461.9 83.6V66.8L447 68.1Q442.1 68.5 440 70.9Q437.9 73.4 437.9 77.7Q437.9 82.1 439.9 84.6Q441.9 87.1 446 87.1Z"
        className="nx-ink"
      />
    </svg>
  );
}
