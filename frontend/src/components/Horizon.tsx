export type DayPart = "morning" | "afternoon" | "night";

export function Horizon({ period = "morning" }: { period?: DayPart }) {
  const night = period === "night";
  const sunset = period === "afternoon";
  return <svg className="horizon" aria-hidden="true" viewBox="0 0 500 290" preserveAspectRatio="xMaxYMax slice">
    <defs>
      <radialGradient id="sun"><stop stopColor={night ? "#fff" : "#fff4b5"}/><stop offset="1" stopColor={night ? "#dbe7ff" : sunset ? "#ff8866" : "#ffb857"}/></radialGradient>
      <linearGradient id="sky" x2=".8" y2="1"><stop stopColor={night ? "#6578cf" : sunset ? "#ffba99" : "#9cddff"}/><stop offset="1" stopColor={sunset ? "#9855be" : "#4468ef"}/></linearGradient>
    </defs>
    <circle cx="335" cy="144" r={night ? 63 : 95} fill="url(#sun)"/>
    {night && <g fill="#fff"><circle cx="225" cy="35" r="3"/><circle cx="366" cy="49" r="2"/><circle cx="458" cy="105" r="3"/><circle cx="164" cy="146" r="2"/></g>}
    <circle cx="335" cy="144" r="118" fill="none" stroke="#fff" opacity=".72"/>
    <path d="M0 290 Q80 98 265 177 T530 111 V300H0" fill="url(#sky)"/>
    <path d="M55 295 Q140 240 222 233 C355 226 380 91 510 131 V300" fill={night ? "#343d97" : sunset ? "#8955bf" : "#485ade"}/>
    <path d="M100 300 C195 192 337 326 505 186 V300" fill={night ? "#151c59" : "#202fa0"}/>
    <path d="M390 82q17 2 20 21 2-19 20-21-18-3-20-21-3 18-20 21M200 105q11 2 12 13 2-11 13-13-11-2-13-13-1 11-12 13" fill="white"/>
  </svg>;
}
