import type { NextConfig } from "next";
import list from "./data/dashboards.json";

// A static site: every page is made at build time from data/demonstration.json, which
// `bva export-web` writes. There is no server, no agent online and no tracking.
// The site can stand on an address of its own or below a path of another site: then set
// NEXT_PUBLIC_BASE_PATH, for example to /budget-agent.
// A page named page.bi.tsx is part of the site only when a dashboard is published.
const config: NextConfig = {
  output: "export",
  basePath: process.env.NEXT_PUBLIC_BASE_PATH || undefined,
  trailingSlash: true,
  pageExtensions: list.dashboards.length > 0 ? ["tsx", "ts", "bi.tsx"] : ["tsx", "ts"],
  images: { unoptimized: true },
  poweredByHeader: false,
  reactStrictMode: true,
};

export default config;
