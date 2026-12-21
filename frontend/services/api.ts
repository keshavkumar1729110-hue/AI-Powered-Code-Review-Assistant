export const API_BASE_URL = (
  process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000/api/v1"
).replace(/\/+$/, "");

export type OrgRole = "owner" | "admin" | "reviewer" | "member" | "viewer";

export interface UserSummary {
  id: string;
  email: string;
  full_name: string;
  avatar_url?: string | null;
  is_active: boolean;
  created_at: string;
}

export interface OrganizationSummary {
  id: string;
  name: string;
  slug: string;
  plan_tier: string;
  role: OrgRole;
}

export interface AuthPayload {
  access_token: string;
  refresh_token: string;
  token_type: string;
  user: UserSummary;
  organizations: OrganizationSummary[];
}

export interface HealthPayload {
  status: "ok" | "degraded";
  service: string;
  environment: string;
  database: string;
  redis: string;
}

export interface RepositoryItem {
  id: string;
  organization_id: string;
  provider: string;
  full_name: string;
  default_branch: string;
  primary_language: string;
  is_active: boolean;
  last_review_score: number | null;
  last_review_status: string | null;
  open_high_risk_count: number;
  created_at: string;
}

export interface ReviewItem {
  id: string;
  repository_id: string;
  repository_name: string;
  source_type: string;
  status: string;
  quality_score: number | null;
  latency_ms: number | null;
  findings_count: number;
  started_at: string;
  completed_at: string | null;
}

export interface EvidenceItem {
  id: string;
  source: string;
  summary: string;
  code_snippet: string | null;
  metadata?: Record<string, unknown> | null;
}

export interface SuggestedFixItem {
  id: string;
  diff_patch: string;
  explanation: string;
  generated_test_code?: string | null;
  verification_status: "pending" | "passed" | "failed" | "skipped";
  is_approved: boolean;
  approved_at: string | null;
}

export interface TestRunItem {
  id: string;
  run_type: "reproduction" | "patch_verification" | "regression";
  runner_image: string;
  exit_code: number;
  passed_count: number;
  failed_count: number;
  duration_ms: number;
  stdout_excerpt?: string | null;
  stderr_excerpt?: string | null;
  created_at: string;
}

export interface FixWithContext extends SuggestedFixItem {
  finding_id: string;
  approved_by_user_id: string | null;
  created_at: string;
  finding?: {
    id: string;
    review_id: string;
    code: string;
    title: string;
    severity: string;
    confidence: number;
    verification_status: string;
    file: string;
    start_line: number;
    status: string;
  };
  test_runs?: TestRunItem[];
}

export interface FindingItem {
  id: string;
  review_id: string;
  repository_id: string;
  code: string;
  engine: string;
  category: string;
  title: string;
  severity: "critical" | "high" | "medium" | "low" | "info";
  confidence: number;
  verification_status: "detected" | "evidence_supported" | "reproduced" | "fix_verified";
  file: string;
  start_line: number;
  end_line: number;
  description: string;
  impact: string;
  cwe_id: string | null;
  owasp_category: string | null;
  fingerprint_hash: string;
  status: string;
  created_at: string;
  evidence: EvidenceItem[];
  suggested_fixes?: SuggestedFixItem[];
}

export interface ChangedFileItem {
  id: string;
  file_path: string;
  language: string;
  additions: number;
  patch_hash: string;
}

export interface ReviewDetail {
  id: string;
  repository_id: string;
  repository_name: string;
  source_type: string;
  status: string;
  quality_score: number | null;
  latency_ms: number | null;
  token_usage?: {
    mode?: string;
    total_tokens?: number;
    rejected_ungrounded_count?: number;
    quality_metrics?: Record<string, number>;
  } | null;
  ai_report?: {
    executive_summary?: string;
    priority_actions?: string[];
  } | null;
  architecture_impact?: {
    modules_count: number;
    edges_count: number;
    circular_dependencies: string[][];
    high_fan_in_modules: Array<{ file: string; dependents: number }>;
    summary: string;
  } | null;
  test_gaps?: Array<{
    file_path: string;
    function_name: string;
    start_line: number;
    end_line: number;
    reason: string;
    priority: string;
  }>;
  agents_executed?: string[];
  started_at: string;
  completed_at: string | null;
  changed_files: ChangedFileItem[];
  findings: FindingItem[];
}

export interface ReviewSubmitPayload {
  review_id: string;
  repository_id: string;
  repository_name: string;
  status: string;
  execution_mode: string;
  poll_url: string;
}

export interface AnalyticsOverview {
  window_days: number;
  total_repositories: number;
  total_reviews: number;
  completed_reviews: number;
  failed_reviews: number;
  total_findings: number;
  open_high_risk_issues: number;
  security_issues_count: number;
  open_security_issues: number;
  verified_fixes: number;
  fix_acceptance_rate: number;
  fix_verification_rate: number;
  avg_processing_ms: number | null;
  avg_quality_score: number | null;
  findings_by_severity: Record<string, number>;
  findings_by_category: Record<string, number>;
  findings_by_verification_status: Record<string, number>;
  top_cwe_categories: Array<{ cwe_id: string; count: number }>;
  fix_metrics: {
    total_fixes: number;
    approved_fixes: number;
    rejected_fixes: number;
    passed_fixes: number;
    failed_fixes: number;
    pending_fixes: number;
    acceptance_rate: number;
    verification_rate: number;
  };
  latency_metrics: {
    avg_ms: number | null;
    min_ms: number | null;
    max_ms: number | null;
    p50_ms: number | null;
    p95_ms: number | null;
  };
  trends: Array<{
    date: string;
    reviews_count: number;
    findings_count: number;
    avg_quality_score: number | null;
    avg_latency_ms: number | null;
  }>;
  review_history: ReviewItem[];
}

export interface OrgMemberItem {
  membership_id: string;
  user_id: string;
  email: string;
  full_name: string;
  role: OrgRole;
  created_at: string;
}

export interface AssistantCitation {
  file: string;
  start_line: number;
  end_line: number;
  symbol?: string | null;
  reason: string;
}

export interface AssistantChatResponse {
  review_id: string;
  repository_name: string;
  mode: string;
  answer: string;
  citations: AssistantCitation[];
  truncated: boolean;
  truncated_files: string[];
  symbols_count: number;
}

export interface VisualizerPayload {
  review_id: string;
  repository_name: string;
  selected_target: { file_path: string; function_name: string } | null;
  dependency_graph: {
    nodes: Array<{ id: string; label: string; findings_count: number; max_severity: string | null }>;
    edges: Array<{ source: string; target: string }>;
    circular_dependencies: string[][];
  };
  call_graph: {
    nodes: Array<{
      id: string;
      file_path: string;
      name: string;
      start_line: number;
      end_line: number;
      is_async: boolean;
      findings_count: number;
      max_severity: string | null;
    }>;
    edges: Array<{ source: string; target: string; callee_name: string; line: number; resolved: boolean }>;
  };
  functions: Array<{
    id: string;
    file_path: string;
    name: string;
    start_line: number;
    end_line: number;
    findings_count: number;
    max_severity: string | null;
  }>;
  cfg: {
    function_name: string;
    nodes: Array<{
      id: string;
      kind: string;
      label: string;
      start_line: number;
      end_line: number;
      findings: Array<{ id: string; code: string; title: string; severity: string }>;
    }>;
    edges: Array<{ source: string; target: string; kind: string; label: string }>;
    failure_path_node_ids: string[];
    verified_path_node_ids: string[];
    note: string;
  } | null;
  data_flow: {
    supported: boolean;
    scope?: string;
    defined_variables: string[];
    edges: Array<{
      variable: string;
      target_variable: string;
      from_line: number;
      to_line: number;
      kind: string;
    }>;
  };
}

export interface ReviewFilePayload {
  review_id: string;
  file_path: string;
  line_count: number;
  content: string;
}

export interface ReviewRuleItem {
  id: string;
  repository_id: string | null;
  name: string;
  description: string;
  rule_type: "semgrep_yaml" | "ast_policy" | "natural_language_guideline" | "quality_gate";
  rule_payload: Record<string, unknown>;
  severity_override: string | null;
  is_enabled: boolean;
  created_at: string;
}

export interface LearningItem {
  id: string;
  repository_id: string | null;
  pattern_summary: string;
  rule_guidance: string;
  scope: string;
  is_active: boolean;
  created_at: string;
}

export interface PublishGitHubResult {
  repository: string;
  pr_number: number;
  summary_posted: boolean;
  inline_published: number;
  skipped_duplicates: number;
}

export interface AuditLogItem {
  id: string;
  actor_user_id: string | null;
  action: string;
  resource_type: string;
  resource_id: string;
  ip_address: string | null;
  details: Record<string, unknown> | null;
  created_at: string;
}

interface Envelope<T> {
  data: T | null;
  meta: { request_id: string; timestamp: string; pagination?: { page: number; limit: number; total: number } | null };
  error: { code: string; message: string; details?: unknown } | null;
}

export class ApiClientError extends Error {
  code: string;
  status: number;

  constructor(message: string, code = "api_error", status = 400) {
    super(message);
    this.code = code;
    this.status = status;
  }
}

const STORAGE_KEYS = {
  accessToken: "sentinel_access_token",
  refreshToken: "sentinel_refresh_token",
  activeOrgId: "sentinel_active_org_id",
  user: "sentinel_user",
  orgs: "sentinel_orgs",
} as const;

function getSessionStorageBackend(): Storage | null {
  if (typeof window === "undefined") return null;
  if (window.localStorage.getItem(STORAGE_KEYS.accessToken)) {
    return window.localStorage;
  }
  if (window.sessionStorage.getItem(STORAGE_KEYS.accessToken)) {
    return window.sessionStorage;
  }
  return window.localStorage;
}

function safeJsonParse<T>(raw: string | null, fallback: T): T {
  if (!raw) return fallback;
  try {
    return JSON.parse(raw) as T;
  } catch {
    return fallback;
  }
}

export function getStoredSession(): {
  accessToken: string | null;
  refreshToken: string | null;
  activeOrgId: string | null;
  user: UserSummary | null;
  organizations: OrganizationSummary[];
} {
  if (typeof window === "undefined") {
    return { accessToken: null, refreshToken: null, activeOrgId: null, user: null, organizations: [] };
  }
  const storage = getSessionStorageBackend() ?? window.localStorage;
  const userRaw = storage.getItem(STORAGE_KEYS.user);
  const orgsRaw = storage.getItem(STORAGE_KEYS.orgs);
  return {
    accessToken: storage.getItem(STORAGE_KEYS.accessToken),
    refreshToken: storage.getItem(STORAGE_KEYS.refreshToken),
    activeOrgId: storage.getItem(STORAGE_KEYS.activeOrgId),
    user: safeJsonParse<UserSummary | null>(userRaw, null),
    organizations: safeJsonParse<OrganizationSummary[]>(orgsRaw, []),
  };
}

export function saveAuthSession(payload: AuthPayload, options?: { remember?: boolean }): void {
  if (typeof window === "undefined") return;
  const remember =
    options?.remember ??
    (window.sessionStorage.getItem(STORAGE_KEYS.accessToken) ? false : true);
  const target = remember ? window.localStorage : window.sessionStorage;
  const other = remember ? window.sessionStorage : window.localStorage;
  const currentOrg = target.getItem(STORAGE_KEYS.activeOrgId) || other.getItem(STORAGE_KEYS.activeOrgId);

  Object.values(STORAGE_KEYS).forEach((k) => other.removeItem(k));

  target.setItem(STORAGE_KEYS.accessToken, payload.access_token);
  target.setItem(STORAGE_KEYS.refreshToken, payload.refresh_token);
  target.setItem(STORAGE_KEYS.user, JSON.stringify(payload.user));
  target.setItem(STORAGE_KEYS.orgs, JSON.stringify(payload.organizations));
  const validCurrent = payload.organizations.some((o) => o.id === currentOrg);
  if (validCurrent && currentOrg) {
    target.setItem(STORAGE_KEYS.activeOrgId, currentOrg);
  } else if (payload.organizations.length > 0) {
    target.setItem(STORAGE_KEYS.activeOrgId, payload.organizations[0].id);
  }
}

export function setActiveOrganizationId(orgId: string): void {
  if (typeof window === "undefined") return;
  const storage = getSessionStorageBackend() ?? window.localStorage;
  storage.setItem(STORAGE_KEYS.activeOrgId, orgId);
}

export function clearAuthSession(): void {
  if (typeof window === "undefined") return;
  Object.values(STORAGE_KEYS).forEach((k) => {
    window.localStorage.removeItem(k);
    window.sessionStorage.removeItem(k);
  });
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  retryOnUnauthorized = true
): Promise<{ data: T; pagination?: { page: number; limit: number; total: number } | null }> {
  const session = getStoredSession();
  const headers = new Headers(options.headers || {});
  const isFormData = typeof FormData !== "undefined" && options.body instanceof FormData;
  if (!headers.has("Content-Type") && options.body && !isFormData) {
    headers.set("Content-Type", "application/json");
  }
  if (session.accessToken && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${session.accessToken}`);
  }
  if (session.activeOrgId && !headers.has("X-Organization-ID")) {
    headers.set("X-Organization-ID", session.activeOrgId);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
    cache: "no-store",
  });

  if (response.status === 401 && retryOnUnauthorized && session.refreshToken) {
    const refreshResp = await fetch(`${API_BASE_URL}/auth/refresh`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ refresh_token: session.refreshToken }),
    });
    if (refreshResp.ok) {
      const refreshedJson = (await refreshResp.json()) as Envelope<AuthPayload>;
      if (refreshedJson.data) {
        saveAuthSession(refreshedJson.data);
        return request<T>(path, options, false);
      }
    }
    clearAuthSession();
  }

  const json = (await response.json()) as Envelope<T>;
  if (!response.ok || json.error) {
    throw new ApiClientError(
      json.error?.message || `Request failed with status ${response.status}`,
      json.error?.code || "request_failed",
      response.status
    );
  }
  if (json.data === null) {
    throw new ApiClientError("Empty response payload from server.", "empty_response", response.status);
  }
  return { data: json.data, pagination: json.meta?.pagination };
}

export const sentinelApi = {
  async getHealth(): Promise<HealthPayload> {
    const res = await request<HealthPayload>("/health", {}, false);
    return res.data;
  },

  async register(body: {
    email: string;
    full_name: string;
    password: string;
    organization_name?: string;
  }): Promise<AuthPayload> {
    const res = await request<AuthPayload>(
      "/auth/register",
      { method: "POST", body: JSON.stringify(body) },
      false
    );
    saveAuthSession(res.data);
    return res.data;
  },

  async login(
    body: { email: string; password: string },
    options?: { remember?: boolean }
  ): Promise<AuthPayload> {
    const res = await request<AuthPayload>(
      "/auth/login",
      { method: "POST", body: JSON.stringify(body) },
      false
    );
    saveAuthSession(res.data, { remember: options?.remember ?? true });
    return res.data;
  },

  async logout(): Promise<void> {
    const session = getStoredSession();
    try {
      await request<{ logged_out: boolean }>(
        "/auth/logout",
        {
          method: "POST",
          body: session.refreshToken
            ? JSON.stringify({ refresh_token: session.refreshToken })
            : undefined,
        },
        false
      );
    } finally {
      clearAuthSession();
    }
  },

  async getMe(): Promise<{ user: UserSummary; organizations: OrganizationSummary[] }> {
    const res = await request<{ user: UserSummary; organizations: OrganizationSummary[] }>("/auth/me");
    if (typeof window !== "undefined") {
      const storage = getSessionStorageBackend() ?? window.localStorage;
      storage.setItem(STORAGE_KEYS.user, JSON.stringify(res.data.user));
      storage.setItem(STORAGE_KEYS.orgs, JSON.stringify(res.data.organizations));
    }
    return res.data;
  },

  async getAnalyticsOverview(windowDays = 30, repoId?: string): Promise<AnalyticsOverview> {
    const params = new URLSearchParams({ window_days: String(windowDays) });
    if (repoId) params.set("repo_id", repoId);
    const res = await request<AnalyticsOverview>(`/analytics/overview?${params.toString()}`);
    return res.data;
  },

  async listRepositories(search?: string): Promise<RepositoryItem[]> {
    const query = search ? `?search=${encodeURIComponent(search)}` : "";
    const res = await request<RepositoryItem[]>(`/repositories${query}`);
    return res.data;
  },

  async connectRepository(body: {
    provider: string;
    full_name: string;
    default_branch?: string;
    primary_language?: string;
  }): Promise<RepositoryItem> {
    const res = await request<RepositoryItem>("/repositories/connect", {
      method: "POST",
      body: JSON.stringify(body),
    });
    return res.data;
  },

  async listReviews(): Promise<ReviewItem[]> {
    const res = await request<ReviewItem[]>("/reviews");
    return res.data;
  },

  async submitPythonReview(
    files: File[],
    options?: { repositoryId?: string; projectName?: string }
  ): Promise<ReviewSubmitPayload> {
    const formData = new FormData();
    files.forEach((f) => formData.append("files", f));
    if (options?.repositoryId) {
      formData.append("repository_id", options.repositoryId);
    }
    if (options?.projectName) {
      formData.append("project_name", options.projectName);
    }
    const res = await request<ReviewSubmitPayload>("/reviews", {
      method: "POST",
      body: formData,
    });
    return res.data;
  },

  async getReview(
    reviewId: string,
    filters?: { severity?: string; category?: string; verification_status?: string }
  ): Promise<ReviewDetail> {
    const params = new URLSearchParams();
    if (filters?.severity) params.set("severity", filters.severity);
    if (filters?.category) params.set("category", filters.category);
    if (filters?.verification_status) {
      params.set("verification_status", filters.verification_status);
    }
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await request<ReviewDetail>(`/reviews/${reviewId}${qs}`);
    return res.data;
  },

  async exportReviewMarkdown(reviewId: string): Promise<string> {
    const session = getStoredSession();
    const headers = new Headers();
    if (session.accessToken) headers.set("Authorization", `Bearer ${session.accessToken}`);
    if (session.activeOrgId) headers.set("X-Organization-ID", session.activeOrgId);
    const resp = await fetch(`${API_BASE_URL}/reviews/${reviewId}/export?format=markdown`, {
      headers,
      cache: "no-store",
    });
    if (!resp.ok) {
      throw new ApiClientError("Failed to export Markdown report.", "export_failed", resp.status);
    }
    return resp.text();
  },

  async exportReviewJson(reviewId: string): Promise<ReviewDetail> {
    const res = await request<ReviewDetail>(`/reviews/${reviewId}/export?format=json`);
    return res.data;
  },

  async listFindings(filters?: { category?: string; severity?: string }): Promise<FindingItem[]> {
    const params = new URLSearchParams();
    if (filters?.category) params.set("category", filters.category);
    if (filters?.severity) params.set("severity", filters.severity);
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await request<FindingItem[]>(`/findings${qs}`);
    return res.data;
  },

  async listFixes(filters?: { reviewId?: string; verificationStatus?: string }): Promise<FixWithContext[]> {
    const params = new URLSearchParams();
    if (filters?.reviewId) params.set("review_id", filters.reviewId);
    if (filters?.verificationStatus) params.set("verification_status", filters.verificationStatus);
    const qs = params.toString() ? `?${params.toString()}` : "";
    const res = await request<FixWithContext[]>(`/fixes${qs}`);
    return res.data;
  },

  async generateMissingFixes(reviewId?: string): Promise<{
    created_count: number;
    skipped_count: number;
    fixes: FixWithContext[];
  }> {
    const res = await request<{
      created_count: number;
      skipped_count: number;
      fixes: FixWithContext[];
    }>("/fixes/generate", {
      method: "POST",
      body: JSON.stringify(reviewId ? { review_id: reviewId } : {}),
    });
    return res.data;
  },

  async generateFixForFinding(findingId: string): Promise<FixWithContext> {
    const res = await request<FixWithContext>(`/findings/${findingId}/fixes`, {
      method: "POST",
    });
    return res.data;
  },

  async approveFix(fixId: string): Promise<FixWithContext> {
    const res = await request<FixWithContext>(`/fixes/${fixId}/approve`, { method: "POST" });
    return res.data;
  },

  async rejectFix(fixId: string, reason?: string): Promise<FixWithContext> {
    const res = await request<FixWithContext>(`/fixes/${fixId}/reject`, {
      method: "POST",
      body: JSON.stringify({ reason }),
    });
    return res.data;
  },

  async verifyFix(
    fixId: string,
    runRegressionSuite = true
  ): Promise<{
    actually_verified: boolean;
    queued?: boolean;
    execution_mode?: string;
    task_id?: string | null;
    fix: FixWithContext;
  }> {
    const res = await request<{
      actually_verified: boolean;
      queued?: boolean;
      execution_mode?: string;
      task_id?: string | null;
      fix: FixWithContext;
    }>(`/fixes/${fixId}/verify`, {
      method: "POST",
      body: JSON.stringify({ run_regression_suite: runRegressionSuite }),
    });
    return res.data;
  },

  async getFixVerificationStatus(
    fixId: string,
    taskId?: string | null
  ): Promise<{
    state: "queued" | "running" | "completed" | "failed";
    celery_state?: string | null;
    actually_verified: boolean;
    fix: FixWithContext;
  }> {
    const qs = taskId ? `?task_id=${encodeURIComponent(taskId)}` : "";
    const res = await request<{
      state: "queued" | "running" | "completed" | "failed";
      celery_state?: string | null;
      actually_verified: boolean;
      fix: FixWithContext;
    }>(`/fixes/${fixId}/verification-status${qs}`);
    return res.data;
  },

  async assistantChat(body: {
    review_id?: string;
    repository_id?: string;
    finding_id?: string;
    message: string;
    history?: Array<{ role: "user" | "assistant"; content: string }>;
  }): Promise<AssistantChatResponse> {
    const res = await request<AssistantChatResponse>("/assistant/chat", {
      method: "POST",
      body: JSON.stringify(body),
    });
    return res.data;
  },

  async getReviewVisualizer(
    reviewId: string,
    params?: { file_path?: string; function_name?: string; finding_id?: string }
  ): Promise<VisualizerPayload> {
    const qs = new URLSearchParams();
    if (params?.file_path) qs.set("file_path", params.file_path);
    if (params?.function_name) qs.set("function_name", params.function_name);
    if (params?.finding_id) qs.set("finding_id", params.finding_id);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    const res = await request<VisualizerPayload>(`/reviews/${reviewId}/visualizer${suffix}`);
    return res.data;
  },

  async getReviewFile(reviewId: string, path: string): Promise<ReviewFilePayload> {
    const res = await request<ReviewFilePayload>(
      `/reviews/${reviewId}/files?path=${encodeURIComponent(path)}`
    );
    return res.data;
  },

  async publishReviewToGitHub(reviewId: string): Promise<PublishGitHubResult> {
    const res = await request<PublishGitHubResult>(`/reviews/${reviewId}/publish-github`, {
      method: "POST",
      body: JSON.stringify({ approved_by_reviewer: true }),
    });
    return res.data;
  },

  async submitFindingFeedback(
    findingId: string,
    body: { action: "helpful" | "false_positive" | "wont_fix"; comment?: string; create_learning?: boolean }
  ): Promise<{ feedback_id: string; finding_status: string }> {
    const res = await request<{ feedback_id: string; finding_status: string }>(
      `/findings/${findingId}/feedback`,
      {
        method: "POST",
        body: JSON.stringify(body),
      }
    );
    return res.data;
  },

  async listRules(): Promise<ReviewRuleItem[]> {
    const res = await request<ReviewRuleItem[]>("/rules");
    return res.data;
  },

  async createRule(body: {
    name: string;
    description: string;
    rule_type: string;
    rule_payload?: Record<string, unknown>;
  }): Promise<ReviewRuleItem> {
    const res = await request<ReviewRuleItem>("/rules", {
      method: "POST",
      body: JSON.stringify(body),
    });
    return res.data;
  },

  async toggleRule(ruleId: string, isEnabled: boolean): Promise<{ id: string; is_enabled: boolean }> {
    const res = await request<{ id: string; is_enabled: boolean }>(`/rules/${ruleId}`, {
      method: "PATCH",
      body: JSON.stringify({ is_enabled: isEnabled }),
    });
    return res.data;
  },

  async listLearnings(): Promise<LearningItem[]> {
    const res = await request<LearningItem[]>("/learnings");
    return res.data;
  },

  async toggleLearning(learningId: string, isActive: boolean): Promise<{ id: string; is_active: boolean }> {
    const res = await request<{ id: string; is_active: boolean }>(`/learnings/${learningId}`, {
      method: "PATCH",
      body: JSON.stringify({ is_active: isActive }),
    });
    return res.data;
  },

  async createOrganization(body: { name: string; plan_tier?: string }): Promise<OrganizationSummary> {
    const res = await request<OrganizationSummary>("/organizations", {
      method: "POST",
      body: JSON.stringify(body),
    });
    return res.data;
  },

  async listMembers(): Promise<OrgMemberItem[]> {
    const res = await request<OrgMemberItem[]>("/organizations/current/members");
    return res.data;
  },

  async addMember(body: { email: string; role: OrgRole }): Promise<OrgMemberItem> {
    const res = await request<OrgMemberItem>("/organizations/current/members", {
      method: "POST",
      body: JSON.stringify(body),
    });
    return res.data;
  },

  async listAuditLogs(): Promise<AuditLogItem[]> {
    const res = await request<AuditLogItem[]>("/organizations/current/audit-logs");
    return res.data;
  },
};
