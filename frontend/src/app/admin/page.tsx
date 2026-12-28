import type { Metadata } from "next";
import { AdminScreen } from "@/features/admin/AdminScreen";

export const metadata: Metadata = {
  title: "관리 | 비마디",
  robots: { index: false, follow: false },
};

export default function AdminPage() {
  return <AdminScreen />;
}
