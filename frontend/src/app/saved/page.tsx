import type { Metadata } from "next";
import { SavedContent } from "@/features/saved/SavedContent";

export const metadata: Metadata = {
  title: "찜한 공지 | 비마디",
};

export default function SavedPage() {
  return <SavedContent />;
}
