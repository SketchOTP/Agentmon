type PlaceholderPageProps = {
  title: string;
};

export default function PlaceholderPage({ title }: PlaceholderPageProps) {
  return (
    <section className="placeholder-page">
      <h1>{title}</h1>
      <p>
        Phase 0 shell — full Neo-Pixel Monster OS surface arrives in later phases.
      </p>
    </section>
  );
}
