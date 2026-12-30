import { z } from "zod";
import { SpecStateV1Schema, type SpecStateV1 } from "../types.ts";
import type {
  NormalizedSyncLedger,
  NormalizedSyncParticipant,
  SpecBoardUiState,
  SpecValidationResult,
} from "./types.ts";

z.config({ jitless: true });

export function validateSpecState(payload: unknown): SpecValidationResult {
  if (!payload || typeof payload !== "object") {
    return { ok: false, error: "Payload spec-state.v1 inválido." };
  }
  const parsed = SpecStateV1Schema.safeParse(payload);
  if (!parsed.success) {
    return { ok: false, error: "Payload spec-state.v1 inválido." };
  }
  return { ok: true, state: parsed.data };
}

export function parseToolResultState(result: unknown): SpecValidationResult {
  if (!result || typeof result !== "object") {
    return { ok: false, error: "Payload spec-state.v1 inválido." };
  }
  const obj = result as {
    isError?: unknown;
    structuredContent?: unknown;
    content?: Array<{ type?: unknown; text?: unknown }>;
  };
  if (obj.isError === true && Array.isArray(obj.content)) {
    const errText = obj.content
      .filter((b) => b && b.type === "text" && typeof b.text === "string" && b.text.trim().length > 0)
      .map((b) => String(b.text).trim())
      .join("\n");
    if (errText) {
      return { ok: false, error: errText };
    }
  }
  if (obj.structuredContent !== undefined) {
    return validateSpecState(obj.structuredContent);
  }
  if (Array.isArray(obj.content)) {
    for (const block of obj.content) {
      if (block && block.type === "text" && typeof block.text === "string") {
        try {
          const parsedJson: unknown = JSON.parse(block.text);
          const validated = validateSpecState(parsedJson);
          if (validated.ok) return validated;
        } catch {
          // Ignore non-JSON summary text blocks.
        }
      }
    }
  }
  return { ok: false, error: "Payload spec-state.v1 inválido." };
}

export function snapshotSignature(state: SpecStateV1): string {
  const { pollCount: _p, serverTimeIso: _t, ...rest } = state as SpecStateV1 & {
    pollCount?: unknown;
    serverTimeIso?: unknown;
  };
  return JSON.stringify(rest);
}

function asOptionalString(value: unknown): string | null {
  return typeof value === "string" && value.length > 0 ? value : null;
}

function asString(value: unknown, fallback: string): string {
  return typeof value === "string" && value.length > 0 ? value : fallback;
}

function asStringArray(value: unknown): string[] {
  if (!Array.isArray(value)) return [];
  return value.filter((item): item is string => typeof item === "string");
}

export function normalizeParticipant(
  key: string,
  raw: Record<string, unknown>,
): NormalizedSyncParticipant {
  return {
    key: asString(raw.key, key),
    repo: asString(raw.repo, key),
    branch: asString(raw.branch, "n/a"),
    role: asString(raw.role, "consumer"),
    status: asString(raw.status, "PENDING"),
    verifyPassed: Boolean(raw.verify_passed ?? raw.verifyPassed ?? false),
    reviewVerdict: asString(raw.review_verdict ?? raw.reviewVerdict, "N/A"),
    targetContractDigest: asOptionalString(
      raw.target_contract_digest ?? raw.targetContractDigest,
    ),
    touchedEdges: asStringArray(raw.touched_edges ?? raw.touchedEdges),
  };
}

export function normalizeSyncLedger(sync: Record<string, unknown> | null): NormalizedSyncLedger {
  if (!sync || typeof sync !== "object") {
    return {
      active: false,
      isStructuredLedger: false,
      mode: "none",
      globalStatus: "n/a",
      parityValid: true,
      expectedContractDigest: null,
      participants: [],
      rawJson: null,
    };
  }

  const rawParticipants = sync.participants;
  const hasLedgerMarkers =
    rawParticipants !== undefined ||
    "correlation_id" in sync ||
    "global_status" in sync ||
    "globalStatus" in sync ||
    "expected_contract_digest" in sync ||
    "expectedContractDigest" in sync;

  if (!hasLedgerMarkers) {
    return {
      active: true,
      isStructuredLedger: false,
      mode: asString(sync.mode ?? sync.provider, "custom"),
      globalStatus: asString(sync.status, "active"),
      parityValid: true,
      expectedContractDigest: null,
      participants: [],
      rawJson: JSON.stringify(sync),
    };
  }

  const participants: NormalizedSyncParticipant[] = [];
  if (Array.isArray(rawParticipants)) {
    rawParticipants.forEach((entry, idx) => {
      if (entry && typeof entry === "object") {
        const rec = entry as Record<string, unknown>;
        const key = asString(rec.key ?? rec.repo, `p-${idx + 1}`);
        participants.push(normalizeParticipant(key, rec));
      }
    });
  } else if (rawParticipants && typeof rawParticipants === "object") {
    for (const [k, v] of Object.entries(rawParticipants as Record<string, unknown>)) {
      if (v && typeof v === "object") {
        participants.push(normalizeParticipant(k, v as Record<string, unknown>));
      }
    }
  }

  return {
    active: true,
    isStructuredLedger: true,
    mode: asString(sync.mode, "cross-repo"),
    globalStatus: asString(sync.global_status ?? sync.globalStatus, "ACTIVE"),
    parityValid: Boolean(sync.parity_valid ?? sync.parityValid ?? true),
    expectedContractDigest: asOptionalString(
      sync.expected_contract_digest ?? sync.expectedContractDigest,
    ),
    participants,
    rawJson: JSON.stringify(sync),
  };
}

export function createDefaultUiState(partial: Partial<SpecBoardUiState> = {}): SpecBoardUiState {
  return {
    activeTab: partial.activeTab ?? "overview",
    activeSubTab: partial.activeSubTab ?? "requirements",
    taskFilter: partial.taskFilter ?? "all",
    mobileTaskView: partial.mobileTaskView ?? "list",
    selectedTaskId: partial.selectedTaskId ?? null,
    expandedReqKey: partial.expandedReqKey ?? null,
    pollCount: partial.pollCount ?? 0,
    autoPollEnabled: partial.autoPollEnabled ?? true,
    pollInFlight: partial.pollInFlight ?? false,
    lastSignature: partial.lastSignature ?? "",
    copiedTaskId: partial.copiedTaskId ?? null,
    statusMessage: partial.statusMessage ?? "",
    diagLogs: partial.diagLogs ? [...partial.diagLogs] : [],
  };
}
