import Link from "next/link";
import type { ReactNode } from "react";

type Props = {
  children: ReactNode;
  onClick?: () => void;
  href?: string;
  disabled?: boolean;
  testId?: string;
  variant?: "primary" | "danger" | "ghost";
};

export default function PixelButton({
  children,
  onClick,
  href,
  disabled,
  testId,
  variant = "primary",
}: Props) {
  const className = `pixel-btn pixel-btn-${variant}`;
  if (href && !disabled) {
    return (
      <Link href={href} className={className} data-testid={testId}>
        {children}
      </Link>
    );
  }
  return (
    <button
      type="button"
      className={className}
      onClick={onClick}
      disabled={disabled}
      data-testid={testId}
    >
      {children}
    </button>
  );
}
