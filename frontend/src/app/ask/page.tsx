import type { Metadata } from "next";
import { AskContent } from "@/features/questions/AskContent";

export const metadata: Metadata = {
  title: "가이드 | 비마디",
};

export default function AskPage() {
  return <AskContent />;
}
