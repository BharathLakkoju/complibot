import path from "node:path";
import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  output: "standalone",
  outputFileTracingRoot: path.join(__dirname, "../.."),
  // Temporary Cloudflare quick tunnels (Option A) share the public hostname as Origin;
  // without this, next dev rejects /_next/hmr and cloudflared logs "Unauthorized".
  allowedDevOrigins: ["*.trycloudflare.com"],
};

export default nextConfig;
