import { Suspense } from "react";
import { Section } from "@/components/section";
import { CalendarView } from "./calendar-view";

export default function CalendarPage() {
  return (
    <Section slug="calendar">
      <Suspense>
        <CalendarView />
      </Suspense>
    </Section>
  );
}
