import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  allowedDevOrigins: ["127.0.0.1"], // dev scripts load whether the app is opened as localhost or 127.0.0.1
  // The browser calls /api/*; Next forwards it to the FastAPI server, so no CORS is needed.
  async rewrites() {
    return [{ source: "/api/:path*", destination: `${process.env.OPSPILOT_API_URL ?? "http://127.0.0.1:8000"}/:path*` }];
  },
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
