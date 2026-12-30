import { useLayoutEffect, useRef, type ReactNode } from "react";
import { HeroArtwork } from "../components/HeroArtwork";
import "./access.css";

export function AccessLayout({ register = false, children }: { register?: boolean; children: ReactNode }) {
  const main = useRef<HTMLElement>(null);
  useLayoutEffect(() => {
    main.current?.scrollIntoView?.({ block: "start", behavior: "instant" });
    const previous = document.title;
    document.title = register ? "Crea tu cuenta | Saint" : "Iniciar sesión | Saint";
    return () => { document.title = previous; };
  }, [register]);

  return (
    <main className="access saint-sky" ref={main}>
      <HeroArtwork />
      <div className="access-card">
        <div className="login-body">{children}</div>
      </div>
    </main>
  );
}
