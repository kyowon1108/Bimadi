// 마감 알림을 받아 띄운다. 화면이나 자료는 저장하지 않는다.
self.addEventListener("install", () => self.skipWaiting());
self.addEventListener("activate", (event) => event.waitUntil(self.clients.claim()));

function read(event) {
  try {
    return event.data.json();
  } catch {
    return { title: "비마디", body: "마감이 가까운 공지가 있어요", url: "/saved/", tag: "bimadi" };
  }
}

self.addEventListener("push", (event) => {
  const { title, body, url, tag } = read(event);
  event.waitUntil(
    self.registration.showNotification(title, {
      body,
      tag,
      icon: "/brand/mark-192.png",
      lang: "ko",
      data: { url },
    }),
  );
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const wanted = new URL(event.notification.data?.url || "/", self.location.origin);
  const url = wanted.origin === self.location.origin ? wanted.href : self.location.origin;
  event.waitUntil(
    (async () => {
      const [open] = await self.clients.matchAll({ type: "window", includeUncontrolled: true });
      if (!open) return self.clients.openWindow(url);
      try {
        await open.focus();
        return await open.navigate(url);
      } catch {
        return self.clients.openWindow(url);
      }
    })(),
  );
});
