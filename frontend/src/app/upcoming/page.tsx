import type { Metadata } from "next";
import { UpcomingRedirect } from "./UpcomingRedirect";

export const metadata: Metadata = {
  title: "예정 공지 | 비마디",
};

export default function UpcomingPage() {
  return <UpcomingRedirect />;
}
