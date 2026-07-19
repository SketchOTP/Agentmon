type Props = { title?: string; message: string; testId?: string };

export default function PixelEmptyState({
  title = "Nothing here yet",
  message,
  testId,
}: Props) {
  return (
    <div
      className="page-state page-state-empty pixel-empty"
      role="status"
      data-testid={testId}
    >
      <strong className="page-state-title">{title}</strong>
      <p className="page-state-message">{message}</p>
    </div>
  );
}
