import "./panel-skeleton.css";

/**
 * Placeholder shown while a lazily loaded panel is being fetched.
 * Without it the dialog area is simply blank for a moment, which reads as a bug.
 */
export default function PanelSkeleton({ label = "正在载入面板…" }: { label?: string }) {
  return (
    <div className="modal-backdrop">
      <div className="panel-skeleton" role="status" aria-live="polite">
        <span className="skeleton-line" />
        <span className="skeleton-line short" />
        <span className="skeleton-line" />
        <small>{label}</small>
      </div>
    </div>
  );
}