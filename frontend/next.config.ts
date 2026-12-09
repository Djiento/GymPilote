import type { NextConfig } from "next";

const backendOrigin = process.env.BACKEND_ORIGIN ?? "http://127.0.0.1:8000";

const nextConfig: NextConfig = {
  // Next 16.5's CLI path executes TypeScript's extensionless bin wrapper with
  // Node and receives no --showConfig JSON. Use the installed compiler API.
  experimental: { useTypeScriptCli: false },
  // Django REST routes use trailing slashes; keep /api URLs intact so Next's
  // slash normalization cannot loop with Django's APPEND_SLASH redirect.
  skipTrailingSlashRedirect: true,
  turbopack: {
    rules: {
      "*.css": { loaders: ["@tailwindcss/turbopack"] },
    },
  },
  async rewrites() {
    return [{ source: "/api/:path*/", destination: `${backendOrigin}/api/:path*/` }];
  },
};

export default nextConfig;
