import type { NextConfig } from "next";

// The browser only ever talks to this app; /api/* is proxied to the FastAPI service inside the
// compose network. API_URL is read at build time (rewrites are compiled into the standalone build).
const apiUrl = process.env.API_URL ?? "http://localhost:8000";

const config: NextConfig = {
  output: "standalone",
  poweredByHeader: false,
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${apiUrl}/api/:path*` }];
  },
};

export default config;
