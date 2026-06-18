import ProjectSwitcher from "@/components/ProjectSwitcher";

export default function HomePage() {
  return (
    <section>
      <h1 className="mb-1 text-2xl font-semibold">Projects</h1>
      <p className="mb-6 text-sm opacity-60">
        Pick a project to open its review queue.
      </p>
      <ProjectSwitcher />
    </section>
  );
}
