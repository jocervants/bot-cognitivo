import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  async rewrites() {
    // El navegador nunca habla con Ollama: todo pasa por este proxy.
    const backend = process.env.BACKEND_URL ?? "http://localhost:8000";
    return [{ source: "/be/:path*", destination: `${backend}/:path*` }];
  },
};
export default nextConfig;
