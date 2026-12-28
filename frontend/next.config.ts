import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  output: "export",
  trailingSlash: true,
  images: {
    unoptimized: true,
  },
  // 이미지를 만들 때는 배포 관문이 이미 본 타입을 다시 보지 않는다
  typescript: {
    ignoreBuildErrors: process.env.TYPES_CHECKED === "1",
  },
};

export default nextConfig;
