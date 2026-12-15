/** @type {import('next').NextConfig} */
// Voice uses NEXT_PUBLIC_API_URL directly. Do not forward dashboard cookies
// through a catch-all rewrite to the public API.
module.exports =
  process.env.WORKFLO_PREVIEW === "1"
    ? {
        output: "export",
        trailingSlash: true,
        pageExtensions: ["preview.tsx"],
      }
    : {};
