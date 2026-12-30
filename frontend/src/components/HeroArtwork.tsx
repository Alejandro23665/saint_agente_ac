import "./hero-artwork.css";

export function HeroArtwork() {
  return (
    <svg className="lp-waves" viewBox="0 0 1440 600" preserveAspectRatio="none" aria-hidden="true">
      <defs>
        <linearGradient id="flow" x1="0" y1="0" x2="1" y2=".4">
          <stop stopColor="var(--cyan)" />
          <stop offset=".34" stopColor="var(--electric)" />
          <stop offset=".68" stopColor="var(--intense)" />
          <stop offset="1" stopColor="var(--violet)" />
        </linearGradient>
        <linearGradient id="shine" x1="0" y1=".5" x2="1" y2=".5">
          <stop stopColor="white" />
          <stop offset=".5" stopColor="white" stopOpacity=".2" />
          <stop offset="1" stopColor="white" />
        </linearGradient>
      </defs>
      <path fill="url(#flow)" opacity=".13" d="M-30 254 C260 286 285 690 808 538 S1210 270 1470 208 V625 H-30Z" />
      <path fill="url(#flow)" opacity=".16" d="M-30 345 C460 432 340 667 900 553 S1215 387 1470 272 V625 H-30Z" />
      <g fill="none" stroke="url(#flow)" strokeWidth="1" opacity=".33">
        {Array.from({ length: 32 }, (_, i) =>
          <path key={i} d={`M -15 ${198+i*9} C 310 ${308+i*4} 320 ${662-i*6} 778 ${570+i*2} S 1220 ${296+i*8} 1455 ${236+i*6}`} />
        )}
      </g>
      <g fill="none" stroke="url(#shine)" strokeWidth="1.5" opacity=".85">
        {Array.from({ length: 20 }, (_, i) =>
          <path key={i} d={`M -15 ${355+i*8} C 200 ${300+i*12} 440 650 790 ${554+i*4} S 1270 ${325+i*10} 1455 ${315+i*4}`} />
        )}
      </g>
    </svg>
  );
}
