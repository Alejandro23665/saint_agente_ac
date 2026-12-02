/**
 * El logo de Saint: el wordmark ("saint") con "artificial intelligence" debajo, como en la
 * landing. El wordmark es la imagen; el subtítulo va en SVG para que escale nítido.
 */
export function Logo({ width = 140 }: { width?: number }) {
  return (
    <div role="img" aria-label="Saint artificial intelligence" className="logo" style={{ width }}>
      <img src="/logo-saint.png" alt="" />
      <svg aria-hidden="true" viewBox="0 0 640 50">
        <text x="0" y="40" textLength="640" lengthAdjust="spacing">
          artificial intelligence
        </text>
      </svg>
    </div>
  );
}
