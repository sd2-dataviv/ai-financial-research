import type { NextConfig } from "next";

// The browser talks to /api on the same origin; Next proxies it to the FastAPI service.
const API = process.env.API_INTERNAL_URL || "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  // LLM-backed calls (research planner, connection test) can take minutes on a local 20B model.
  experimental: { proxyTimeout: 600_000 },
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${API}/api/:path*` }];
  },
};

export default config;
