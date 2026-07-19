type LoadingStateProps = {
  message?: string;
};

export default function LoadingState({ message = "Loading…" }: LoadingStateProps) {
  return (
    <p
      className="page-state page-state-loading pixel-loading"
      role="status"
      aria-live="polite"
    >
      <span className="page-state-spinner" aria-hidden="true" />
      {message}
    </p>
  );
}
