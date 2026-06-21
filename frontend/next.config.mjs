/** @type {import('next').NextConfig} */
// When building for the Tauri desktop shell (TAURI=1), emit a static export to `out/`.
const isTauri = process.env.TAURI === "1";

const nextConfig = {
  reactStrictMode: true,
  ...(isTauri ? { output: "export", images: { unoptimized: true }, trailingSlash: true } : {}),
};

export default nextConfig;
