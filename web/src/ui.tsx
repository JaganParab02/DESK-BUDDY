import {
  useEffect,
  useRef,
  type ReactNode,
  type ButtonHTMLAttributes,
  type InputHTMLAttributes,
} from "react";
import {
  Activity,
  AudioLines,
  ChevronDown,
  Check,
  AlertCircle,
} from "lucide-react";
export function Brand() {
  return (
    <span className="brand">
      <i>
        <AudioLines size={24} />
      </i>
      DeskBuddy
    </span>
  );
}
export function Button(p: ButtonHTMLAttributes<HTMLButtonElement>) {
  return <button {...p} className={"btn " + (p.className ?? "")} />;
}
export function Field({
  label,
  ...p
}: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  return (
    <label className="field">
      {label}
      <input required {...p} />
    </label>
  );
}
export function Card({
  children,
  className = "",
}: {
  children: ReactNode;
  className?: string;
}) {
  return <section className={"card " + className}>{children}</section>;
}
export function Status({ ok, children }: { ok: boolean; children: ReactNode }) {
  return (
    <span className={"status " + (ok ? "ok" : "")}>
      <Activity size={14} />
      {children}
    </span>
  );
}
export function Select({
  value,
  onChange,
}: {
  value: string;
  onChange: (v: string) => void;
}) {
  return (
    <label className="select">
      Appearance{" "}
      <select value={value} onChange={(e) => onChange(e.target.value)}>
        {["System", "Dark", "Light"].map((t) => (
          <option key={t}>{t}</option>
        ))}
      </select>
    </label>
  );
}
export function Menu({
  label,
  children,
}: {
  label: string;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDetailsElement>(null);
  return (
    <details
      ref={ref}
      className="menu"
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget))
          e.currentTarget.open = false;
      }}
      onKeyDown={(e) => {
        if (e.key === "Escape" && ref.current) {
          ref.current.open = false;
          ref.current.querySelector("summary")?.focus();
        }
      }}
    >
      <summary>
        {label}
        <ChevronDown size={14} />
      </summary>
      <div>{children}</div>
    </details>
  );
}
export function Dialog({
  title,
  onClose,
  children,
}: {
  title: string;
  onClose: () => void;
  children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    const el = ref.current;
    el?.showModal();
    return () => el?.close();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-label={title}
      onCancel={(e) => {
        e.preventDefault();
        onClose();
      }}
    >
      <h2>{title}</h2>
      {children}
    </dialog>
  );
}
export function Notice({
  children,
  error = false,
}: {
  children: ReactNode;
  error?: boolean;
}) {
  return (
    <div
      role={error ? "alert" : "status"}
      className={"notice " + (error ? "error" : "")}
    >
      {error ? <AlertCircle size={16} /> : <Check size={16} />} {children}
    </div>
  );
}
export function Skeleton({
  children = "Checking connection…",
}: {
  children?: ReactNode;
}) {
  return (
    <div className="skeleton" role="status">
      {children}
    </div>
  );
}
export function Toast({
  children,
  onDismiss,
}: {
  children: ReactNode;
  onDismiss: () => void;
}) {
  return (
    <div className="toast">
      <Notice>{children}</Notice>
      <Button
        className="ghost"
        onClick={onDismiss}
        aria-label="Dismiss notification"
      >
        ×
      </Button>
    </div>
  );
}
export function Empty({
  title,
  children,
}: {
  title: string;
  children: ReactNode;
}) {
  return (
    <Card>
      <h2>{title}</h2>
      <p>{children}</p>
    </Card>
  );
}
