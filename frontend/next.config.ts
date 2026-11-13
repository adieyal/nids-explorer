import type { NextConfig } from "next";
const backend = process.env.NIDS_BACKEND_URL ?? "http://127.0.0.1:8767";
const config: NextConfig = {
  turbopack: { root: process.cwd() },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/:path*` }];
  },
};
export default config;
