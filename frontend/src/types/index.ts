/**
 * TypeScript mirrors of the backend Pydantic response schemas.
 * Field names and nullable-ness follow the API exactly.
 */

export type UserRole = "admin" | "manager" | "support_agent" | "employee";
export type TicketPriority = "low" | "medium" | "high" | "critical";
export type TicketStatus =
  | "open"
  | "in_progress"
  | "waiting_on_customer"
  | "resolved"
  | "closed";
export type SLAStatus = "on_track" | "at_risk" | "breached" | "met";
export type DocumentFileType = "pdf" | "docx" | "txt" | "csv";
export type IngestionStatus = "pending" | "processing" | "completed" | "failed";
export type AnswerOutcome = "answered" | "refused" | "guarded" | "error";
export type ConversationStatus = "active" | "archived";
export type ApprovalStatus = "pending" | "approved" | "rejected";

export interface UserRead {
  id: string;
  email: string;
  full_name: string;
  role: UserRole;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TokenResponse {
  access_token: string;
  token_type: string;
  expires_in: number;
  user: UserRead;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface TicketSLA {
  ticket_id: string;
  priority: TicketPriority;
  first_response_due_at: string | null;
  resolution_due_at: string | null;
  first_responded_at: string | null;
  resolved_at: string | null;
  is_response_breached: boolean;
  is_resolution_breached: boolean;
  is_breached: boolean;
  sla_status: SLAStatus;
  response_remaining_seconds: number | null;
  resolution_remaining_seconds: number | null;
}

export interface Ticket {
  id: string;
  ticket_number: string;
  title: string;
  description: string;
  category: string;
  priority: TicketPriority;
  status: TicketStatus;
  created_by_id: string;
  assignee_id: string | null;
  creator: UserRead;
  assignee: UserRead | null;
  first_response_due_at: string | null;
  resolution_due_at: string | null;
  first_responded_at: string | null;
  resolved_at: string | null;
  closed_at: string | null;
  rag_context_used: boolean;
  sla: TicketSLA;
  created_at: string;
  updated_at: string;
}

export interface TicketComment {
  id: string;
  ticket_id: string;
  author: UserRead;
  body: string;
  is_internal: boolean;
  created_at: string;
  updated_at: string;
}

export interface TicketStatusHistoryEntry {
  id: string;
  ticket_id: string;
  changed_by: UserRead;
  from_status: TicketStatus | null;
  to_status: TicketStatus;
  reason: string | null;
  created_at: string;
}

export interface TicketDetail extends Ticket {
  comments: TicketComment[];
  status_history: TicketStatusHistoryEntry[];
}

export interface SLAConfiguration {
  id: string;
  priority: TicketPriority;
  response_time_minutes: number;
  resolution_time_minutes: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface SLASummary {
  total_tickets: number;
  on_track: number;
  at_risk: number;
  breached: number;
  met: number;
}

export interface KnowledgeDocument {
  id: string;
  title: string;
  original_filename: string;
  file_type: DocumentFileType;
  category: string;
  status: IngestionStatus;
  chunk_count: number;
  content_hash: string;
  created_at: string;
  size_bytes: number;
}

export interface KnowledgeDocumentDetail extends KnowledgeDocument {
  source: string;
  file_size_bytes: number;
  error_message: string | null;
  updated_at: string;
}

export interface SearchResult {
  chunk_id: string;
  document_id: string;
  document_title: string;
  content: string;
  score: number;
  rank: number;
  metadata: Record<string, unknown>;
}

export interface SearchResponse {
  total_hits: number;
  query: string;
  results: SearchResult[];
  used_reranker: boolean;
  retrieval_mode: string;
}

export interface Citation {
  source_index: number;
  document_id: string;
  chunk_id: string;
  document_title: string;
  location: string;
  relevance_score: number;
  is_cited: boolean;
}

export interface WorkflowStep {
  node: string;
  status: string;
  detail?: string | null;
  duration_ms?: number | null;
  at?: number;
}

export interface ChatResponse {
  conversation_id: string;
  message_id: string;
  question: string;
  answer: string;
  outcome: AnswerOutcome;
  refusal_reason: string | null;
  citations: Citation[];
  retrieved_count: number;
  provider: string;
  model: string;
  faithfulness_score: number | null;
  workflow: WorkflowStep[];
}

export interface Message {
  id: string;
  role: "user" | "assistant" | "system";
  content: string;
  outcome: AnswerOutcome | null;
  refusal_reason: string | null;
  provider: string | null;
  model: string | null;
  retrieval_count: number;
  faithfulness_score: number | null;
  workflow: WorkflowStep[];
  citations: Citation[];
  created_at: string;
}

export interface Conversation {
  id: string;
  title: string;
  status: ConversationStatus;
  user_id: string;
  created_at: string;
  updated_at: string;
  message_count: number;
}

export interface ConversationDetail {
  id: string;
  title: string;
  status: ConversationStatus;
  user_id: string;
  created_at: string;
  updated_at: string;
  messages: Message[];
}

export interface Approval {
  id: string;
  action: string;
  resource_type: string;
  resource_id: string;
  payload_json: string;
  reason: string;
  status: ApprovalStatus;
  decision_note: string | null;
  decided_at: string | null;
  created_at: string;
  updated_at: string;
  requested_by: UserRead | null;
  reviewed_by: UserRead | null;
}

export interface ApiError {
  message: string;
  code?: string;
  status: number;
  details?: unknown;
}