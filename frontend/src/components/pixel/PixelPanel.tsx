import type { ReactNode } from "react";

type Props = {
  title?: string;
  children: ReactNode;
  className?: string;
  testId?: string;
};

export default function PixelPanel({ title, children, className, testId }: Props) {
  return (
    <article
      className={["pixel-panel", "summary-panel", className].filter(Boolean).join(" ")}
      data-testid={testId}
    >
      {title ? <h2 className="pixel-panel-title">{title}</h2> : null}
      {children}
    </article>
  );
}
