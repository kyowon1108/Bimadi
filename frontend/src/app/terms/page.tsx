import type { Metadata } from "next";
import { TermsContent } from "@/features/terms/TermsContent";

export const metadata: Metadata = {
  title: "이용약관 | 비마디",
  description: "비마디 이용약관",
};

export default function TermsPage() {
  return <TermsContent />;
}
