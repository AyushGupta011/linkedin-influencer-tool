export const API_BASE =
  process.env.NEXT_PUBLIC_API_URL?.replace(/\/$/, "") || "http://127.0.0.1:8000";

export type DataLabel = "REAL" | "TEST";
export type AccessMethod = "search_api" | "manual_url" | "manual_csv" | "test_data";
export type DateSource = "search_api" | "manual" | "unknown";
export type RunStatus =
  | "created"
  | "posts_confirmed"
  | "commenters_imported"
  | "analyzing"
  | "completed"
  | "failed";

export interface RunRecord {
  id: string;
  phrase: string;
  status: RunStatus;
  data_label: DataLabel;
  created_at: string;
  updated_at: string;
  error_message: string | null;
  meta: Record<string, unknown>;
}

export interface PostRecord {
  id: number;
  run_id: string;
  url: string;
  author: string | null;
  snippet: string | null;
  post_date: string | null;
  date_source: DateSource;
  access_method: AccessMethod;
  retrieved_at: string;
  expected_comment_count: number | null;
  confirmed: boolean;
  data_label: DataLabel;
}

export interface RunDetailResponse {
  run: RunRecord;
  posts: PostRecord[];
  commenter_count: number;
  analysis_count: number;
  meta: Record<string, unknown>;
}

export interface PostCommentEvidence {
  post_id: number | null;
  post_url: string;
  post_author: string | null;
  post_date: string | null;
  comment_snippet: string;
}

export interface CommenterRecord {
  id: number | null;
  run_id: string;
  name: string;
  profile_url: string;
  canonical_profile_url: string;
  current_role: string | null;
  organisation: string | null;
  location: string | null;
  access_method: AccessMethod;
  retrieved_at: string;
  data_label: DataLabel;
  posts: PostCommentEvidence[];
}

export interface RejectedImportRow {
  row_number: number;
  reason: string;
  raw_identifier: string | null;
}

export interface PostCoverage {
  post_url: string;
  post_author: string | null;
  expected_comment_count: number | null;
  imported_comment_count: number;
  coverage_ratio: number | null;
  has_gap: boolean;
  note: string;
}

export interface CoverageReport {
  total_rows_read: number;
  accepted_rows: number;
  unique_commenters: number;
  rejected_rows: RejectedImportRow[];
  per_post: PostCoverage[];
}

export interface CommenterImportResponse {
  commenters: CommenterRecord[];
  coverage: CoverageReport;
}

export interface IndicatorEvidence {
  indicator: string;
  evidence_quote: string;
}

export interface ScoreBreakdown {
  embedding_similarity: number;
  llm_classification_score: number;
  engagement_context_score: number;
  weights: Record<string, number>;
  posts_commented_count: number;
  substantive_comment_count: number;
  shows_school_expertise: boolean;
  final_score: number;
  keyword_baseline_score: number;
}

export interface AnalyzedCommenter {
  rank: number;
  commenter_id: number;
  run_id: string;
  name: string;
  profile_url: string;
  current_role: string | null;
  organisation: string | null;
  location: string | null;
  indicators: IndicatorEvidence[];
  relevance_score: number;
  score_breakdown: ScoreBreakdown;
  explanation: string;
  confidence: number;
  data_sufficiency: "sufficient" | "thin" | "insufficient";
  posts: PostCommentEvidence[];
  access_method: AccessMethod;
  retrieved_at: string;
  data_label: DataLabel;
  model_name: string;
  provider_name: string;
  model_version: string;
}

export class ApiError extends Error {
  status: number;
  detail: string;

  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

export async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = `Request failed with HTTP ${res.status}`;
    try {
      const data = await res.json();
      if (data && typeof data.detail === "string") {
        detail = data.detail;
      }
    } catch {
      const text = await res.text();
      if (text) detail = text;
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}
