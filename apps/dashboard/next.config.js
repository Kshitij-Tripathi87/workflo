/** @type {import('next').NextConfig} */
const nextConfig = {
  async rewrites() {
    return [
      {
        source: "/v1/:path*",
        destination: `${process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"}/v1/:path*`,
      },
    ];
  },
};

module.exports =
  process.env.WORKFLO_PREVIEW === "1"
    ? { output: "export", trailingSlash: true }
    : nextConfig;
