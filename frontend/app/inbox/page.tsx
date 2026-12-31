import { Section } from "@/components/section";
import { DraftList } from "@/components/jobs";

export default function InboxPage() {
  return <Section slug="inbox"><DraftList replies /></Section>;
}
