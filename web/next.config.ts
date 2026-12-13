import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  env: {
    nextapikey:
      process.env.nextapikey ||
      process.env.NEXTAPIKEY ||
      "http://127.0.0.1:8000",
  },
};

export default nextConfig;
