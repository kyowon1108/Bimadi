import type { Metadata } from "next";
import { MealsContent } from "@/features/meals/MealsContent";

export const metadata: Metadata = {
  title: "학식 | 비마디",
};

export default function MealsPage() {
  return <MealsContent />;
}
