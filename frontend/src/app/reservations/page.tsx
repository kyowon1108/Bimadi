import type { Metadata } from "next";
import { MealsRedirect } from "@/features/meals/MealsRedirect";

export const metadata: Metadata = {
  title: "학식 | 비마디",
};

export default function ReservationsPage() {
  return <MealsRedirect />;
}
