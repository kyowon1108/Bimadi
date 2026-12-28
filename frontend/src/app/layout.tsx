import type { Metadata, Viewport } from "next";
import { FIRST_REQUESTS_SCRIPT } from "@/shared/api/firstRequests";
import { SAVED_HINT_SCRIPT } from "@/shared/lib/savedHint";
import "@/styles/globals.css";
import "@/styles/home.css";
import { Providers } from "./providers";

export const metadata: Metadata = {
  // 링크 미리보기 그림의 주소. 빌드할 때 PUBLIC_BASE_URL이 있으면 그 주소를 쓴다.
  metadataBase: new URL(process.env.PUBLIC_BASE_URL || "https://bimadi.app"),
  title: "비마디",
  description: "광운대학교 비공식 공지 모아보기 서비스",
  manifest: "/manifest.webmanifest",
  icons: { icon: "/brand/mark-64.png", apple: "/brand/mark-apple.png" },
  openGraph: {
    title: "비마디",
    description: "광운대학교 비공식 공지 모아보기 서비스",
    images: [{ url: "/og.png?v=2", width: 1200, height: 630, alt: "비마디" }],
    locale: "ko_KR",
    type: "website",
  },
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#F5F5F5" },
    { media: "(prefers-color-scheme: dark)", color: "#141414" },
  ],
};

const THEME_INIT_SCRIPT =
  'try{var t=localStorage.getItem("bimadi-theme");if(t==="dark"||t==="light")document.documentElement.setAttribute("data-theme",t)}catch(e){}';

/** 어느 화면이든 쓰는 글자 묶음. 늦게 오면 글자 폭이 바뀌어 줄이 밀린다. */
const COMMON_FONT_PARTS = [91, 90, 89, 88, 87, 85];
const FONT_BASE =
  "https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/packages/pretendard/dist/web/variable/woff2-dynamic-subset/PretendardVariable.subset.";

const SAFE_BOTTOM_SCRIPT =
  'try{var d=document.documentElement;function u(){var ios=/iPad|iPhone|iPod/.test(navigator.userAgent)||(navigator.platform==="MacIntel"&&navigator.maxTouchPoints>1);var standalone=(window.matchMedia&&window.matchMedia("(display-mode: standalone)").matches)||!!navigator.standalone;if(ios&&!standalone&&screen.height-window.innerHeight>130){d.style.setProperty("--safe-bottom","0px")}else{d.style.removeProperty("--safe-bottom")}}u();window.addEventListener("resize",u,{passive:true});window.addEventListener("orientationchange",u,{passive:true});window.addEventListener("keydown",function(e){if(e.key==="Tab"||e.key==="ArrowUp"||e.key==="ArrowDown"||e.key==="ArrowLeft"||e.key==="ArrowRight"||e.key==="Home"||e.key==="End")d.setAttribute("data-kbd","")},{capture:true,passive:true});window.addEventListener("pointerdown",function(){d.removeAttribute("data-kbd")},{capture:true,passive:true})}catch(e){}';

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="ko" suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
        <script dangerouslySetInnerHTML={{ __html: SAVED_HINT_SCRIPT }} />
        <script dangerouslySetInnerHTML={{ __html: FIRST_REQUESTS_SCRIPT }} />
        <script dangerouslySetInnerHTML={{ __html: SAFE_BOTTOM_SCRIPT }} />
        <link rel="preconnect" href="https://cdn.jsdelivr.net" crossOrigin="anonymous" />
        {COMMON_FONT_PARTS.map((part) => (
          <link
            key={part}
            rel="preload"
            as="font"
            type="font/woff2"
            crossOrigin="anonymous"
            href={`${FONT_BASE}${part}.woff2`}
          />
        ))}
      </head>
      <body className="min-h-[100dvh] bg-layer-basement text-fg-neutral antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
