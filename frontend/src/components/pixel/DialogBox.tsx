type Props = { lines: string[]; testId?: string };

export default function DialogBox({ lines, testId }: Props) {
  return (
    <div className="dialog-box" data-testid={testId ?? "dialog-box"}>
      {lines.map((line, i) => (
        <p key={`${i}-${line.slice(0, 12)}`}>{line}</p>
      ))}
      <span className="dialog-advance" aria-hidden="true">
        ▼
      </span>
    </div>
  );
}
