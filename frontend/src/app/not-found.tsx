import Link from "next/link";
import { STATE_BUTTON, StateMessage } from "@/features/notices/StateMessage";
import { AppShell } from "@/shared/ui/AppShell";
import { PAGE, PAGE_X } from "@/shared/ui/page";

export default function NotFoundPage() {
  return (
    <AppShell title="비마디">
      <div className={`${PAGE} ${PAGE_X} py-6`}>
        <h1 className="sr-only">비마디</h1>
        <StateMessage
          kind="empty"
          title="페이지를 찾을 수 없어요"
          action={
            <Link href="/" className={`${STATE_BUTTON} pressable`}>
              홈
            </Link>
          }
        />
      </div>
    </AppShell>
  );
}
