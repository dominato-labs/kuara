import {
  App,
  applyDocumentTheme,
  applyHostFonts,
  applyHostStyleVariables,
} from "@modelcontextprotocol/ext-apps";
import { createSpecBoardController, type SpecBoardBridge } from "./shell.ts";

const POLL_INTERVAL_MS = 2000;

function applyContextStyles(ctx: ReturnType<App["getHostContext"]>): void {
  if (!ctx) return;
  if (ctx.theme) {
    applyDocumentTheme(ctx.theme);
    document.documentElement.setAttribute("data-theme", ctx.theme);
  }
  if (ctx.styles?.variables) {
    applyHostStyleVariables(ctx.styles.variables);
  }
  if (ctx.styles?.css?.fonts) {
    applyHostFonts(ctx.styles.css.fonts);
  }
}

function bootstrap(): void {
  const root = document.getElementById("app-root") ?? document.getElementById("root");
  if (!root) return;

  const app = new App(
    { name: "Spec Board", version: "0.4.0" },
    {},
    { allowUnsafeEval: false },
  );

  const bridge: SpecBoardBridge = {
    getHostCapabilities: () => app.getHostCapabilities(),
    callServerTool: (params) => app.callServerTool(params),
    updateModelContext: (params) => app.updateModelContext(params),
    sendMessage: (params) => app.sendMessage(params),
    request: (req, schema) => app.request(req, schema),
  };

  let savedScrollY = 0;

  const controller = createSpecBoardController<Node, Element>({
    doc: document,
    root,
    bridge,
    clipboard: typeof navigator !== "undefined" ? navigator.clipboard : undefined,
    isVisible: () => document.visibilityState === "visible",
    onScheduleRender: (preserveScroll) => {
      savedScrollY = preserveScroll ? window.scrollY : 0;
    },
    onAfterRender: (preserveScroll) => {
      if (preserveScroll && savedScrollY > 0) {
        window.scrollTo(0, savedScrollY);
      }
      savedScrollY = 0;
    },
  });

  app.ontoolresult = (result) => {
    controller.setResult(result);
  };

  app.onhostcontextchanged = (ctx) => {
    applyContextStyles(ctx);
  };

  const onKeydown = (ev: KeyboardEvent): void => {
    controller.handleKeydown({
      key: ev.key,
      ctrlKey: ev.ctrlKey,
      metaKey: ev.metaKey,
      altKey: ev.altKey,
      target: ev.target && typeof ev.target === "object" && "tagName" in ev.target
        ? { tagName: String((ev.target as { tagName?: unknown }).tagName ?? "") }
        : null,
    });
  };
  window.addEventListener("keydown", onKeydown);

  const pollTimer = window.setInterval(() => {
    void controller.pollTick();
  }, POLL_INTERVAL_MS);

  const cleanup = (): void => {
    window.clearInterval(pollTimer);
    window.removeEventListener("keydown", onKeydown);
    controller.destroy();
  };
  window.addEventListener("pagehide", cleanup, { once: true });

  void (async () => {
    try {
      await app.connect();
      applyContextStyles(app.getHostContext());
      if (controller.getState() === null && app.getHostCapabilities()?.serverTools) {
        await controller.refresh();
      }
    } catch {
      // Fallback silencioso se aberto fora de um host MCP App.
    }
  })();
}

bootstrap();
