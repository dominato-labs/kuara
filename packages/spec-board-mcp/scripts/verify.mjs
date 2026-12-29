import { execFileSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const pkgRoot = path.resolve(__dirname, "..");

const tscBin = path.join(pkgRoot, "node_modules", "typescript", "bin", "tsc");
if (!fs.existsSync(tscBin)) {
  throw new Error(`TypeScript compiler nao encontrado em ${tscBin}`);
}

const steps = [
  {
    label: "typecheck (tsc --noEmit)",
    args: [tscBin, "-p", path.join(pkgRoot, "tsconfig.json"), "--noEmit"],
  },
  {
    label: "build (scripts/build.mjs)",
    args: [path.join(pkgRoot, "scripts", "build.mjs")],
  },
  {
    label: "unit & security tests (node --test)",
    args: [
      "--test",
      path.join(pkgRoot, "test", "workspace.test.mjs"),
      path.join(pkgRoot, "test", "security.test.mjs"),
      path.join(pkgRoot, "test", "ui.test.mjs"),
    ],
  },
  {
    label: "smoke test (test/smoke.mjs)",
    args: [path.join(pkgRoot, "test", "smoke.mjs")],
  },
];

for (const step of steps) {
  console.log(`[spec-board-mcp] ${step.label}`);
  execFileSync(process.execPath, step.args, {
    cwd: pkgRoot,
    shell: false,
    stdio: "inherit",
  });
}

console.log("[spec-board-mcp] ALL CHECKS PASSED");
