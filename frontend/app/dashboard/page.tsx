import { Section } from "@/components/section";
import { PerformanceChart } from "./performance-chart";

export default function DashboardPage() {
  return (
    <Section slug="dashboard">
      <PerformanceChart data={[]} />
    </Section>
  );
}
