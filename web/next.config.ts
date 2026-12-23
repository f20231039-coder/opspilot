import type { NextConfig } from "next";

// A hosted build (Vercel sets VERCEL=1) has no API behind it, unless OPSPILOT_API_URL names one:
// it then replays the recorded runs only and never calls /api.
const apiUrl = process.env.OPSPILOT_API_URL ?? (process.env.VERCEL ? null : "http://127.0.0.1:8000");

const nextConfig: NextConfig = {
  allowedDevOrigins: ["127.0.0.1"], // dev scripts load whether the app is opened as localhost or 127.0.0.1
  env: { NEXT_PUBLIC_LIVE_API: apiUrl ? "on" : "off" },
  // The browser calls /api/*; Next forwards it to the FastAPI server, so no CORS is needed.
  async rewrites() {
    return apiUrl ? [{ source: "/api/:path*", destination: `${apiUrl}/:path*` }] : [];
  },
  // A live run can be silent for over 30 s while a model thinks; the default proxy timeout would cut its event stream.
  experimental: { proxyTimeout: 300_000 },
  cacheComponents: true,
  partialPrefetching: true,
  turbopack: {
    rules: {
      "*.css": {
        loaders: ["@tailwindcss/turbopack"],
        as: "*.css",
      },
    },
  },
};

export default nextConfig;
