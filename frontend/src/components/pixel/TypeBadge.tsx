type Props = { label: string; tone?: "neutral" | "ok" | "danger" | "accent" };

export default function TypeBadge({ label, tone = "neutral" }: Props) {
  return <span className={`type-badge type-badge-${tone}`}>{label}</span>;
}
