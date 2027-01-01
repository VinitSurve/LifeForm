import { copyFileSync, existsSync, mkdirSync } from "node:fs";
import { dirname, join, resolve } from "node:path";

const distDir = resolve("dist");
const indexHtml = join(distDir, "index.html");

if (!existsSync(indexHtml)) {
  console.error("Missing dist/index.html; run vite build first.");
  process.exit(1);
}

const spaRoutes = [
  "404",
  "auth",
  "auth/callback",
  "records",
  "anatomy",
  "simulator",
  "profile",
];

for (const route of spaRoutes) {
  // Support extensionless rewrite (/route.html), directory index (/route/index.html), and /404.html fallback
  const htmlTarget = join(distDir, `${route}.html`);
  mkdirSync(dirname(htmlTarget), { recursive: true });
  copyFileSync(indexHtml, htmlTarget);

  if (route !== "404") {
    const dirIndexTarget = join(distDir, route, "index.html");
    mkdirSync(dirname(dirIndexTarget), { recursive: true });
    copyFileSync(indexHtml, dirIndexTarget);
  }
}

console.log(`Generated static SPA fallback entrypoints in ${distDir} for ${spaRoutes.length} routes.`);
