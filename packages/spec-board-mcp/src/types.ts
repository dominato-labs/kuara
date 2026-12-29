import { z } from "zod";

z.config({ jitless: true });

export const SpecPhaseSchema = z.enum([
  "NotStarted",
  "Specify",
  "Design",
  "Tasks",
  "Implement",
  "Review",
  "Done",
]);

export const GateSensorStateSchema = z.enum(["pass", "fail", "pending"]);
export const GateHumanStateSchema = z.enum(["approved", "waiting", "pending"]);
export const TaskStatusSchema = z.enum(["done", "in_progress", "todo"]);
export const TaskExecutorSchema = z.enum(["agent", "human"]);

export const ValidationErrorItemSchema = z.object({
  file: z.string(),
  line: z.number().int().nullable(),
  message: z.string(),
});

export const SpecFileMetaSchema = z.object({
  filename: z.string(),
  exists: z.boolean(),
  uri: z.string(),
});

export const SpecGateSchema = z.object({
  id: z.number().int().min(1).max(4),
  phase: z.string(),
  sensor: GateSensorStateSchema,
  human: GateHumanStateSchema,
  label: z.string(),
});

export const SpecCriterionSchema = z.object({
  id: z.string(),
  keyword: z.string(),
  text: z.string(),
  coveredByTasks: z.array(z.string()),
});

export const SpecRequirementSchema = z.object({
  id: z.string(),
  number: z.number().int().nullable(),
  title: z.string(),
  story: z.string(),
  criteria: z.array(SpecCriterionSchema),
});

export const SpecDecisionSchema = z.object({
  id: z.string(),
  summary: z.string(),
  date: z.string(),
  rationale: z.string(),
  rejectedAlternative: z.string(),
});

export const SpecThreatItemSchema = z.object({
  owaspId: z.string(),
  vector: z.string(),
  control: z.string(),
  verification: z.string(),
});

export const SpecThreatsSchema = z.object({
  items: z.array(SpecThreatItemSchema),
  uncoveredNote: z.string(),
});

export const SpecTaskSchema = z.object({
  id: z.string(),
  sliceId: z.string(),
  sliceTitle: z.string(),
  title: z.string(),
  status: TaskStatusSchema,
  optional: z.boolean(),
  executor: TaskExecutorSchema.default("agent"),
  requirements: z.array(z.string()),
  dependsOn: z.array(z.string()),
  demo: z.string().nullable(),
});

export const SpecProgressSchema = z.object({
  lastUpdated: z.string(),
  coreState: z.object({
    correlationId: z.string(),
    syncMode: z.string(),
    wave: z.string(),
    handoffOrigin: z.string().default("n/a"),
    peerSpec: z.string().default("n/a"),
    completed: z.array(z.string()),
    inProgress: z.string().nullable(),
    nextStep: z.string(),
  }),
  gates: z.array(
    z.object({
      id: z.number().int().min(1).max(4),
      checked: z.boolean(),
      sensor: GateSensorStateSchema,
      human: GateHumanStateSchema,
    }),
  ),
  antiLoop: z.object({
    count: z.number().int().min(0),
    blockerNote: z.string().nullable(),
  }),
  recall: z.array(
    z.object({
      date: z.string(),
      summary: z.string(),
    }),
  ),
});

export const WaitingHumanSchema = z.object({
  active: z.boolean(),
  pendingTaskIds: z.array(z.string()),
  blockingWave: z.string().nullable(),
});

export const RiskPreconditionSchema = z.object({
  id: z.string(),
  passed: z.boolean(),
  detail: z.string(),
});

export const RiskTierSchema = z.object({
  tier: z.enum(["TIER_1_HOTL", "TIER_2_HITL"]),
  preconditions: z.array(RiskPreconditionSchema),
  collapsedGates: z.array(z.number().int().min(1).max(4)),
});

export const CrossRepoMetaSchema = z.object({
  schema_version: z.string().nullable(),
  correlation_id: z.string().nullable(),
  role: z.string().nullable(),
  interaction_class: z.string().nullable(),
  topology_mode: z.string().nullable(),
  touched_edges: z.array(z.string()),
  target_contract_digest: z.string().nullable(),
  base_contract_digest: z.string().nullable(),
  security_threat_delta: z.string().nullable(),
  wave_stage: z.string().nullable(),
  canary_digest: z.string().nullable(),
  conformance_profile: z.string().nullable(),
  rollback_order: z.array(z.string()),
  valid: z.boolean(),
  error: z.string().nullable(),
});

export const CrossRepoLockEdgeSchema = z.object({
  edge: z.string(),
  owner_repo: z.string().nullable(),
  interaction_class: z.string().nullable(),
  sealed_stage: z.string().nullable(),
  contract_digest: z.string().nullable(),
  anchor_ref: z.string().nullable(),
  updated_at: z.string().nullable(),
});

export const CrossRepoLockSchema = z.object({
  schema_version: z.string().nullable(),
  edges: z.array(CrossRepoLockEdgeSchema),
  valid: z.boolean(),
  error: z.string().nullable(),
});

export const CrossRepoHandoffSchema = z.object({
  filename: z.string(),
  uri: z.string(),
  estimatedTokens: z.number().int().min(0),
  withinBudget: z.boolean(),
  digests: z.array(z.string()),
  digestMatches: z.boolean().nullable(),
});

export const CrossRepoSchema = z.object({
  meta: CrossRepoMetaSchema.nullable(),
  lock: CrossRepoLockSchema.nullable(),
  handoffs: z.array(CrossRepoHandoffSchema),
});

export const SpecFinalChecksSchema = z.object({
  mandatoryTasksTotal: z.number().int().min(0),
  mandatoryTasksDone: z.number().int().min(0),
  hasIndependentVerdictPass: z.boolean(),
});

export const WorkspaceGitInfoSchema = z.object({
  branch: z.string().nullable(),
  commit: z
    .string()
    .regex(/^[0-9a-f]{7,12}$/)
    .nullable(),
  detached: z.boolean(),
});

export const WorktreeDivergenceItemSchema = z.object({
  workspaceRoot: z.string().min(1),
  branch: z.string().nullable(),
  detached: z.boolean().default(false),
  commit: z
    .string()
    .regex(/^[0-9a-f]{7,12}$/)
    .nullable()
    .optional(),
  differingFiles: z.array(z.string().min(1)),
});

export const SpecStateV1Schema = z.object({
  schemaVersion: z.literal(1),
  workspaceRoot: z.string().optional(),
  workspaceGit: WorkspaceGitInfoSchema.nullable().optional(),
  worktreeDivergence: z.array(WorktreeDivergenceItemSchema).optional(),
  feature: z.string().min(1),
  availableFeatures: z.array(z.string()),
  phase: SpecPhaseSchema,
  validatorPassed: z.boolean(),
  validationErrors: z.array(ValidationErrorItemSchema),
  files: z.object({
    req: SpecFileMetaSchema,
    des: SpecFileMetaSchema,
    tsk: SpecFileMetaSchema,
    prog: SpecFileMetaSchema,
  }),
  gates: z.array(SpecGateSchema),
  requirements: z.array(SpecRequirementSchema),
  outOfScope: z.array(z.string()),
  decisions: z.array(SpecDecisionSchema),
  threats: SpecThreatsSchema,
  tasks: z.array(SpecTaskSchema),
  progress: SpecProgressSchema,
  waitingHuman: WaitingHumanSchema.default({
    active: false,
    pendingTaskIds: [],
    blockingWave: null,
  }),
  riskTier: RiskTierSchema.nullable().default(null),
  crossRepo: CrossRepoSchema.nullable().default(null),
  sync: z.record(z.string(), z.unknown()).nullable(),
  finalChecks: SpecFinalChecksSchema,
});

export type SpecStateV1 = z.infer<typeof SpecStateV1Schema>;
export type SpecPhase = z.infer<typeof SpecPhaseSchema>;
export type SpecGate = z.infer<typeof SpecGateSchema>;
export type SpecTask = z.infer<typeof SpecTaskSchema>;
export type TaskExecutor = z.infer<typeof TaskExecutorSchema>;
export type WaitingHuman = z.infer<typeof WaitingHumanSchema>;
export type RiskPrecondition = z.infer<typeof RiskPreconditionSchema>;
export type RiskTier = z.infer<typeof RiskTierSchema>;
export type CrossRepoMeta = z.infer<typeof CrossRepoMetaSchema>;
export type CrossRepoLockEdge = z.infer<typeof CrossRepoLockEdgeSchema>;
export type CrossRepoLock = z.infer<typeof CrossRepoLockSchema>;
export type CrossRepoHandoff = z.infer<typeof CrossRepoHandoffSchema>;
export type CrossRepo = z.infer<typeof CrossRepoSchema>;
export type WorkspaceGitInfo = z.infer<typeof WorkspaceGitInfoSchema>;
export type WorktreeDivergenceItem = z.infer<typeof WorktreeDivergenceItemSchema>;
