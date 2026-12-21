import type { NextConfig } from "next";

// NEXT_PUBLIC_DEMO=1 builds a fully static site (GitHub Pages) that runs the simulation in
// the browser; NEXT_PUBLIC_BASE_PATH is the Pages sub-path, e.g. /commissionlens.
const demo = process.env.NEXT_PUBLIC_DEMO === "1";

const nextConfig: NextConfig = demo
  ? {
      output: "export",
      basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
      trailingSlash: true,
      images: { unoptimized: true },
      reactStrictMode: true,
    }
  : { output: "standalone", reactStrictMode: true };

export default nextConfig;
