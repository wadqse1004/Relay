type ComingSoonPageProps = {
  title: string;
  description: string;
};

export default function ComingSoonPage({
  title,
  description,
}: ComingSoonPageProps) {
  return (
    <div className="coming-soon-card">
      <span className="coming-soon-badge">준비 중 · Backlog</span>
      <h1>{title}</h1>
      <p>{description}</p>
    </div>
  );
}
