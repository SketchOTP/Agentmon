import PixelEmptyState from "@/components/pixel/PixelEmptyState";

type EmptyStateProps = {
  title?: string;
  message: string;
};

export default function EmptyState(props: EmptyStateProps) {
  return <PixelEmptyState {...props} />;
}
