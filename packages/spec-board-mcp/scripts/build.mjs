import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import * as esbuild from "esbuild";

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const root = path.resolve(__dirname, "..");
const distDir = path.join(root, "dist");

export const MAX_APP_HTML_BYTES = 10 * 1024 * 1024;

export function escapeInlineStyle(css) {
  return String(css).replace(/<\/style(?=[\s/>])/gi, "<\\/style");
}

export function escapeInlineScript(js) {
  return String(js).replace(/<\/script(?=[\s/>])/gi, "<\\/script");
}

export async function build() {
  fs.mkdirSync(distDir, { recursive: true });

  await esbuild.build({
    entryPoints: [path.join(root, "src", "server.ts")],
    outfile: path.join(distDir, "server.mjs"),
    bundle: true,
    platform: "node",
    target: "node22",
    format: "esm",
    packages: "external",
  });

  const uiBuild = await esbuild.build({
    entryPoints: [path.join(root, "src", "ui", "app.ts")],
    bundle: true,
    write: false,
    platform: "browser",
    target: "es2022",
    format: "iife",
    minify: true,
  });

  const stylesPath = path.join(root, "src", "ui", "styles.css");
  const rawCss = fs.readFileSync(stylesPath, "utf8");
  const uiCss = escapeInlineStyle(rawCss);
  const uiJs = escapeInlineScript(uiBuild.outputFiles[0].text);

  const html = `<!DOCTYPE html>
<html lang="pt-BR">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src 'none'; frame-src 'none'; object-src 'none'; base-uri 'none'; form-action 'none'" />
  <title>Spec Board</title>
  <style>${uiCss}</style>
</head>
<body>
  <div id="app-root" class="app-root">Spec Board (carregando...)</div>
  <script>${uiJs}</script>
</body>
</html>
`;

  const bytes = Buffer.byteLength(html, "utf8");
  if (bytes >= MAX_APP_HTML_BYTES) {
    throw new Error(`app.html excedeu 10 MiB (${bytes} bytes)`);
  }

  const htmlOutPath = path.join(distDir, "app.html");
  fs.writeFileSync(htmlOutPath, html, "utf8");

  console.log(`Build OK: dist/server.mjs + dist/app.html (${(bytes / 1024).toFixed(1)} KiB)`);
  return { htmlOutPath, bytes };
}

const isCli =
  Boolean(process.argv[1]) &&
  fs.existsSync(process.argv[1]) &&
  fs.realpathSync(path.resolve(process.argv[1])) === fs.realpathSync(__filename);

if (isCli) {
  await build();
}
