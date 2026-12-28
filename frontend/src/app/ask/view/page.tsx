import type { Metadata } from "next";
import { QuestionDetailView } from "@/features/questions/QuestionDetailView";

export const metadata: Metadata = {
  title: "가이드 | 비마디",
};

export default function AskViewPage() {
  return <QuestionDetailView />;
}
