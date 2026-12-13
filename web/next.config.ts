import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  reactStrictMode: true,
  env: {
    NEXT_API_KEY: process.env.NEXT_API_KEY || "http://127.0.0.1:8000",
  },
};

export default nextConfig;
