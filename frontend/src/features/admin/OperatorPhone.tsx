import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Sheet } from "@/shared/ui/Sheet";
import { useToast } from "@/shared/ui/Toast";
import { adminApi } from "./adminApi";
import { BUTTON_PRIMARY } from "@/shared/ui/buttons";
import styles from "./admin.module.css";
import { Panel } from "./panels/Panel";
import { ADMIN_KEY } from "./queries";

const KEY = [...ADMIN_KEY, "operator"];

/** 경고를 받을 휴대폰. 링크는 10분 동안 한 번만 쓸 수 있다. */
export function OperatorPhone() {
  const qc = useQueryClient();
  const toast = useToast();
  const failed = () => toast("처리하지 못했어요", { failed: true });
  const phone = useQuery({ queryKey: KEY, queryFn: adminApi.operator, refetchInterval: 10_000 });
  const link = useMutation({ mutationFn: adminApi.operatorLink, onError: failed });
  const unlink = useMutation({
    mutationFn: adminApi.operatorUnlink,
    onSuccess: () => qc.invalidateQueries({ queryKey: KEY }),
    onError: failed,
  });
  const devices = phone.data?.devices;
  const [asking, setAsking] = useState(false);
  return (
    <Panel title="경고 받을 휴대폰" aside={devices === undefined ? "—" : devices ? `${devices}대` : "없음"} size="full">
      {link.data && !devices && (
        <p className={styles.url}>
          <a href={link.data.url} target="_blank" rel="noreferrer">
            {link.data.url}
          </a>
        </p>
      )}
      {devices ? (
        <button type="button" className={styles.button} disabled={unlink.isPending} onClick={() => setAsking(true)}>
          연결 끊기
        </button>
      ) : (
        <button type="button" className={styles.button} disabled={devices === undefined || link.isPending} onClick={() => link.mutate()}>
          {link.data ? "링크 새로 만들기" : "연결 링크 만들기"}
        </button>
      )}
      <Sheet
        open={asking}
        onClose={() => setAsking(false)}
        title="연결을 끊을까요?"
        footer={
          <button
            type="button"
            className={`${BUTTON_PRIMARY} w-full`}
            onClick={() => {
              setAsking(false);
              unlink.mutate();
            }}
          >
            {devices}대 모두 끊기
          </button>
        }
      >
        {null}
      </Sheet>
    </Panel>
  );
}
