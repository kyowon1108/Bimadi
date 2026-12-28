import type { Metadata } from "next";
import { ScheduleContent } from "@/features/schedule/ScheduleContent";

export const metadata: Metadata = {
  title: "일정 | 비마디",
};

export default function SchedulePage() {
  return <ScheduleContent />;
}
