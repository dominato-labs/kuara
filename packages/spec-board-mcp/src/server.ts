import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { McpServer } from "@modelcontextprotocol/sdk/server/mcp.js";
import { StdioServerTransport } from "@modelcontextprotocol/sdk/server/stdio.js";
import { RootsListChangedNotificationSchema } from "@modelcontextprotocol/sdk/types.js";
import { z } from "zod";
import type { SpecStateV1, WorkspaceGitInfo } from "./types.ts";
import { SpecBoardError, runValidateSpecJson } from "./validate.ts";
import {
  collectGitMetadata,
  createRootsCache,
  detectWorktreeDivergence,
  formatToolError,
  formatWorkspaceLine,
  resolveBaseWorkspaceRoot,
  resolveWorkspaceContext,
  type WorkspaceContext,
} from "./workspace.ts";

const APP_URI = "ui://spec-board/app.html";
const APP_MIME_TYPE = "text/html;profile=mcp-app";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const DEFAULT_HTML_PATH = path.resolve(__dirname, "app.html");

let cliWorkspaceRoot: string | undefined;

function parseWorkspaceArg(argv: readonly string[]): string | undefined {
  let workspaceArg: string | undefined;
  for (let i = 0; i < argv.length; i += 1) {
    const token = argv[i];
    if (token === "--workspace") {
      const next = argv[i + 1];
      if (next === undefined || next.trim().length === 0 || next.startsWith("--")) {
        throw new Error("Argumento --workspace exige um caminho de diretório não vazio.");
      }
      workspaceArg = next;
      i += 1;
    } else if (token.startsWith("--workspace=")) {
      const value = token.slice("--workspace=".length);
      if (value.trim().length === 0) {
        throw new Error("Argumento --workspace= exige um caminho de diretório não vazio.");
      }
      workspaceArg = value;
    }
  }
  return workspaceArg;
}

function readAppHtml(): string {
  const htmlPath = process.env.SPEC_BOARD_APP_HTML || DEFAULT_HTML_PATH;
  return fs.readFileSync(htmlPath, "utf8");
}

function formatSpecSummary(
  state: SpecStateV1,
  workspaceRoot: string,
  git?: WorkspaceGitInfo | null,
): string {
  const { mandatoryTasksDone, mandatoryTasksTotal, hasIndependentVerdictPass } = state.finalChecks;
  const gatesSummary = state.gates
    .map((g) => `G${g.id}(${g.phase}): sensor=${g.sensor}/human=${g.human}`)
    .join(", ");
  const validatorSummary = state.validatorPassed
    ? "SPEC VALID"
    : `SPEC INVALID (${state.validationErrors.length} erro(s))`;
  const available = state.availableFeatures.length > 0 ? state.availableFeatures.join(", ") : "nenhuma";
  const lines = [
    `Spec Board: "${state.feature}" | Fase: ${state.phase} | Validador: ${validatorSummary}`,
    formatWorkspaceLine(workspaceRoot, git),
    `Tarefas obrigatórias: ${mandatoryTasksDone}/${mandatoryTasksTotal} | VEREDITO: PASS: ${hasIndependentVerdictPass ? "sim" : "não"}`,
    `Gates: ${gatesSummary}`,
    `Specs disponíveis: ${available}`,
  ];
  if (state.worktreeDivergence && state.worktreeDivergence.length > 0) {
    const details = state.worktreeDivergence
      .map(
        (d) =>
          `${d.workspaceRoot} (${d.detached ? "HEAD destacado" : (d.branch ?? "sem branch")}; arquivos: ${d.differingFiles.join(", ")})`,
      )
      .join(" | ");
    lines.push(
      `Aviso de divergência entre worktrees: feature "${state.feature}" difere em ${state.worktreeDivergence.length} worktree(s): ${details}`,
    );
  }
  return lines.join("\n");
}

const server = new McpServer({
  name: "spec-board-mcp",
  version: "0.1.0",
});

const rootsCache = createRootsCache({
  getClientCapabilities: () => server.server.getClientCapabilities(),
  listRoots: (_params, options) => server.server.listRoots(undefined, options),
});

server.server.setNotificationHandler(RootsListChangedNotificationSchema, () => {
  rootsCache.invalidate();
});

async function loadSpecToolResponse(args: { feature?: string; workspace?: string }) {
  let ctx: WorkspaceContext | undefined;
  try {
    ctx = await resolveWorkspaceContext({
      requestedWorkspace: args.workspace,
      cliWorkspaceRoot,
      env: process.env,
      cwd: process.cwd(),
      rootsCache,
    });
    const baseState = await runValidateSpecJson(ctx.workspaceRoot, args.feature);
    const divergence = ctx.isGitRepo
      ? detectWorktreeDivergence({
          activeWorkspaceRoot: ctx.workspaceRoot,
          feature: baseState.feature,
          worktrees: ctx.worktrees,
        })
      : [];
    const state: SpecStateV1 = {
      ...baseState,
      workspaceRoot: ctx.workspaceRoot,
      ...(ctx.git !== null ? { workspaceGit: ctx.git } : {}),
      ...(divergence.length > 0 ? { worktreeDivergence: divergence } : {}),
    };
    return {
      content: [
        {
          type: "text" as const,
          text: formatSpecSummary(state, ctx.workspaceRoot, ctx.git),
        },
      ],
      structuredContent: state as unknown as Record<string, unknown>,
    };
  } catch (err: unknown) {
    let errRoot = ctx?.workspaceRoot;
    let errGit: WorkspaceGitInfo | null = ctx?.git ?? null;
    if (!errRoot) {
      try {
        errRoot = await resolveBaseWorkspaceRoot({
          cliWorkspaceRoot,
          env: process.env,
          cwd: process.cwd(),
          rootsCache,
        });
        const isGitTimeout = err instanceof SpecBoardError && /timed out/i.test(err.message);
        errGit = isGitTimeout ? null : await collectGitMetadata(errRoot);
      } catch {
        errRoot = path.resolve(cliWorkspaceRoot ?? process.cwd());
        errGit = null;
      }
    }
    return {
      isError: true,
      content: [{ type: "text" as const, text: formatToolError(err, errRoot, errGit) }],
    };
  }
}

const RESOURCE_META = {
  ui: {
    prefersBorder: false,
    csp: {
      connectDomains: [] as string[],
      resourceDomains: [] as string[],
    },
  },
};

server.registerResource(
  "spec-board-app",
  APP_URI,
  {
    title: "Spec Board",
    description: "Painel somente leitura de especificações spec-driven (spec-state.v1).",
    mimeType: APP_MIME_TYPE,
    _meta: RESOURCE_META,
  },
  async () => ({
    contents: [
      {
        uri: APP_URI,
        mimeType: APP_MIME_TYPE,
        text: readAppHtml(),
        _meta: RESOURCE_META,
      },
    ],
  }),
);

server.registerTool(
  "open_spec_board",
  {
    title: "Spec Board",
    description:
      "Abre o painel visual somente leitura do Spec Board sobre specs/<feature>/ usando validate_spec.py --json (spec-state.v1).",
    inputSchema: {
      feature: z
        .string()
        .optional()
        .describe("Nome kebab-case da feature em specs/<feature>/ (usa a primeira disponível se omitido)."),
      workspace: z
        .string()
        .optional()
        .describe("Caminho opcional de uma worktree autorizada do mesmo repositório Git."),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: false,
    },
    _meta: {
      ui: {
        resourceUri: APP_URI,
      },
      "ui/resourceUri": APP_URI,
      "com.google.antigravity/ui": {
        entrypoints: [
          { type: "aux_pane", title: "Spec Board" },
          { type: "global", title: "Spec Board" },
        ],
      },
    },
  },
  async (args) => loadSpecToolResponse(args),
);

server.registerTool(
  "get_spec_snapshot",
  {
    title: "Obter snapshot spec-state.v1 (app-only)",
    description:
      "Retorna o snapshot atualizado de uma spec (app-only, invisível ao modelo) para polling leve e troca de feature.",
    inputSchema: {
      feature: z
        .string()
        .optional()
        .describe("Nome kebab-case da feature em specs/<feature>/."),
      workspace: z
        .string()
        .optional()
        .describe("Caminho opcional de uma worktree autorizada do mesmo repositório Git."),
    },
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: false,
    },
    _meta: {
      ui: {
        visibility: ["app"],
      },
    },
  },
  async (args) => loadSpecToolResponse(args),
);

async function main(): Promise<void> {
  cliWorkspaceRoot = parseWorkspaceArg(process.argv.slice(2));
  const transport = new StdioServerTransport();
  await server.connect(transport);
  console.error("[spec-board-mcp] v0.1.0 servidor stdio somente leitura pronto");
}

main().catch((err: unknown) => {
  console.error("[spec-board-mcp] erro fatal:", err instanceof Error ? err.message : String(err));
  process.exit(1);
});
