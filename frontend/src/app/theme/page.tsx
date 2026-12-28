import type { Metadata } from "next";
import { ThemeContent } from "@/features/themes/ThemeContent";

export const metadata: Metadata = {
  title: "가이드 | 비마디",
};

export default function ThemePage() {
  return <ThemeContent />;
}
