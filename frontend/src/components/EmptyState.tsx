type EmptyStateProps = {
  title?: string;
  message: string;
};

export default function EmptyState({ title = "Nothing here yet", message }: EmptyStateProps) {
  return (
    <div className="page-state page-state-empty" role="status">
      <strong className="page-state-title">{title}</strong>
      <p className="page-state-message">{message}</p>
    </div>
  );
}
