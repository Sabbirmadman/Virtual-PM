/** @type {import('next').NextConfig} */
const nextConfig = {
  reactStrictMode: true,
  // Standalone output keeps the production Docker image small (only needed files are copied).
  output: "standalone",
  // This is a scaffold UI: don't let lint/type setup block the Docker build (Next would otherwise
  // try to configure ESLint interactively, which hangs in a non-interactive build).
  eslint: { ignoreDuringBuilds: true },
  typescript: { ignoreBuildErrors: true },
};

export default nextConfig;
