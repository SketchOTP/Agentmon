type ErrorStateProps = {
  message: string;
  onRetry?: () => void;
};

export default function ErrorState({ message, onRetry }: ErrorStateProps) {
  return (
    <div className="page-state page-state-error pixel-error" role="alert">
      <strong className="page-state-title">Could not load data</strong>
      <p className="page-state-message">{message}</p>
      {onRetry ? (
        <button type="button" className="page-state-retry" onClick={onRetry}>
          Retry
        </button>
      ) : null}
    </div>
  );
}
