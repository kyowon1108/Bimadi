import type { Metadata } from "next";
import { PrivacyContent } from "@/features/privacy/PrivacyContent";

export const metadata: Metadata = {
  title: "개인정보 처리방침 | 비마디",
  description: "비마디가 모으는 정보와 지우는 방법",
};

export default function PrivacyPage() {
  return <PrivacyContent />;
}
