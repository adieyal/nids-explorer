import type { NextConfig } from "next";
const backend = process.env.NIDS_BACKEND_URL ?? "http://127.0.0.1:8767";
const config: NextConfig = {
  turbopack: { root: process.cwd() },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${backend}/:path*` }];
  },
  // The saved cohorts moved to /cohorts in phase 4 (docs/design/phase4.md §8.3).
  async redirects() {
    return [{ source: "/saved-cohorts", destination: "/cohorts", permanent: false }];
  },
};
export default config;
