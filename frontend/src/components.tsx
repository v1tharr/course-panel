import type { ReactNode } from "react";

export function Glass({ children, className = "", ...rest }: { children: ReactNode; className?: string } & React.HTMLAttributes<HTMLDivElement>) {
  return <div className={`glass ${className}`} {...rest}>{children}</div>;
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="center-col gap-12 py-40">
      <div className="spinner" aria-hidden />
      {label && <div className="muted">{label}</div>}
    </div>
  );
}

export function Empty({ icon, title, text }: { icon: ReactNode; title: string; text?: string }) {
  return (
    <div className="center-col gap-8 py-48 empty">
      <div className="empty-icon">{icon}</div>
      <div className="empty-title">{title}</div>
      {text && <div className="muted small center">{text}</div>}
    </div>
  );
}

export function ErrorBox({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <Glass className="error-box">
      <div className="row gap-10">
        <span className="error-dot" />
        <div className="grow small">{message}</div>
      </div>
      {onRetry && (
        <button className="btn btn-ghost small-btn" onClick={onRetry}>Повторить</button>
      )}
    </Glass>
  );
}

export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: ReactNode }) {
  if (!open) return null;
  return (
    <div className="sheet-backdrop" onClick={onClose} role="presentation">
      <div className="sheet glass-strong" onClick={(e) => e.stopPropagation()} role="dialog" aria-modal>
        <div className="sheet-handle" />
        <div className="sheet-title">{title}</div>
        {children}
      </div>
    </div>
  );
}
