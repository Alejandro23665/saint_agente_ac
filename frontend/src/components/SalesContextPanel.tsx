import { useEffect, useId, useRef, type ReactNode } from "react";

import { Icon, type IconName } from "./Icon";

export function ContextSplit({ children, context, className = "" }: {
  children: ReactNode;
  context?: ReactNode;
  className?: string;
}) {
  return (
    <div className={`sales-split${context ? " has-context" : ""} ${className}`}>
      <div className="context-main">{children}</div>
      {context}
    </div>
  );
}

export function SalesContextPanel({ title, icon, children, onClose, focusOnOpen = false }: {
  title: string;
  icon: IconName;
  children: ReactNode;
  onClose?: () => void;
  focusOnOpen?: boolean;
}) {
  const headingId = useId();
  const heading = useRef<HTMLHeadingElement>(null);
  const trigger = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (focusOnOpen) {
      trigger.current = document.activeElement instanceof HTMLElement ? document.activeElement : null;
      heading.current?.focus();
    }
  }, [focusOnOpen]);

  return (
    <aside className="sales-context" aria-labelledby={headingId}>
      <header className="sales-context-head">
        <span className="sales-context-icon"><Icon name={icon} size={20} /></span>
        {onClose && (
          <button type="button" className="sales-context-close" aria-label="Cerrar detalle" onClick={() => {
            onClose();
            if (trigger.current?.isConnected) trigger.current.focus();
          }}>
            <Icon name="close" size={18} />
          </button>
        )}
        <h2 id={headingId} ref={heading} tabIndex={-1}>{title}</h2>
      </header>
      {children}
    </aside>
  );
}
