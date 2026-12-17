import type {
  Approval,
  Citation,
  ConversationDetail,
  KnowledgeDocument,
  Message,
  SLAConfiguration,
  SLASummary,
  Ticket,
  TicketComment,
  TicketDetail,
  TicketSLA,
  TokenResponse,
  UserRead,
} from "@/types";

export function makeUser(overrides: Partial<UserRead> = {}): UserRead {
  return {
    id: "11111111-1111-1111-1111-111111111111",
    email: "alice@resolveai.test",
    full_name: "Alice Capstone",
    role: "employee",
    is_active: true,
    created_at: "2026-12-01T10:00:00Z",
    updated_at: "2026-12-01T10:00:00Z",
    ...overrides,
  };
}

export function makeTokenResponse(user = makeUser()): TokenResponse {
  return {
    access_token: "header.payload.signature",
    token_type: "bearer",
    expires_in: 1800,
    user,
  };
}

export function makeSLA(overrides: Partial<TicketSLA> = {}): TicketSLA {
  return {
    ticket_id: "22222222-2222-2222-2222-222222222222",
    priority: "medium",
    first_response_due_at: "2026-12-16T14:00:00Z",
    resolution_due_at: "2026-12-17T10:00:00Z",
    first_responded_at: null,
    resolved_at: null,
    is_response_breached: false,
    is_resolution_breached: false,
    is_breached: false,
    sla_status: "on_track",
    response_remaining_seconds: 3600,
    resolution_remaining_seconds: 72000,
    ...overrides,
  };
}

export function makeTicket(overrides: Partial<Ticket> = {}): Ticket {
  return {
    id: "22222222-2222-2222-2222-222222222222",
    ticket_number: "TKT-A1B2C3D4",
    title: "VPN will not connect",
    description: "The approved VPN client reports error 809.",
    category: "it_support",
    priority: "high",
    status: "open",
    created_by_id: makeUser().id,
    assignee_id: null,
    creator: makeUser(),
    assignee: null,
    first_response_due_at: "2026-12-16T14:00:00Z",
    resolution_due_at: "2026-12-17T10:00:00Z",
    first_responded_at: null,
    resolved_at: null,
    closed_at: null,
    rag_context_used: false,
    sla: makeSLA(),
    created_at: "2026-12-16T10:00:00Z",
    updated_at: "2026-12-16T10:00:00Z",
    ...overrides,
  };
}

export function makeComment(overrides: Partial<TicketComment> = {}): TicketComment {
  return {
    id: "33333333-3333-3333-3333-333333333333",
    ticket_id: makeTicket().id,
    author: makeUser(),
    body: "Checking the error log now.",
    is_internal: false,
    created_at: "2026-12-16T11:00:00Z",
    updated_at: "2026-12-16T11:00:00Z",
    ...overrides,
  };
}

export function makeTicketDetail(overrides: Partial<TicketDetail> = {}): TicketDetail {
  return {
    ...makeTicket(),
    comments: [makeComment()],
    status_history: [
      {
        id: "44444444-4444-4444-4444-444444444444",
        ticket_id: makeTicket().id,
        changed_by: makeUser(),
        from_status: null,
        to_status: "open",
        reason: "Ticket created",
        created_at: "2026-12-16T10:00:00Z",
      },
    ],
    ...overrides,
  };
}

export function makeCitation(overrides: Partial<Citation> = {}): Citation {
  return {
    source_index: 1,
    document_id: "55555555-5555-5555-5555-555555555555",
    chunk_id: "66666666-6666-6666-6666-666666666666",
    document_title: "Day6_Leave_Policy.txt",
    location: "page 1",
    relevance_score: 7.21,
    is_cited: true,
    ...overrides,
  };
}

export function makeMessage(overrides: Partial<Message> = {}): Message {
  return {
    id: "77777777-7777-7777-7777-777777777777",
    role: "assistant",
    content: "Employees receive 12 days of casual leave [1].",
    outcome: "answered",
    refusal_reason: null,
    provider: "extractive",
    model: "extractive-v1",
    retrieval_count: 1,
    faithfulness_score: 1.0,
    workflow: [{ node: "retrieve", status: "ok" }],
    citations: [makeCitation()],
    created_at: "2026-12-16T10:05:00Z",
    ...overrides,
  };
}

export function makeConversationDetail(
  overrides: Partial<ConversationDetail> = {},
): ConversationDetail {
  return {
    id: "88888888-8888-8888-8888-888888888888",
    title: "Leave policy question",
    status: "active",
    user_id: makeUser().id,
    created_at: "2026-12-16T10:00:00Z",
    updated_at: "2026-12-16T10:05:00Z",
    messages: [
      makeMessage({
        id: "99999999-9999-9999-9999-999999999999",
        role: "user",
        content: "How many casual leave days?",
        outcome: null,
        provider: null,
        model: null,
        citations: [],
        faithfulness_score: null,
      }),
      makeMessage(),
    ],
    ...overrides,
  };
}

export function makeDocument(overrides: Partial<KnowledgeDocument> = {}): KnowledgeDocument {
  return {
    id: "aaaaaaaa-aaaa-aaaa-aaaa-aaaaaaaaaaaa",
    title: "Day6_Leave_Policy",
    original_filename: "Day6_Leave_Policy.txt",
    file_type: "txt",
    category: "leave",
    status: "completed",
    chunk_count: 5,
    content_hash: "b".repeat(64),
    created_at: "2026-12-16T09:00:00Z",
    size_bytes: 1687,
    ...overrides,
  };
}

export function makeSLAConfig(overrides: Partial<SLAConfiguration> = {}): SLAConfiguration {
  return {
    id: "bbbbbbbb-bbbb-bbbb-bbbb-bbbbbbbbbbbb",
    priority: "high",
    response_time_minutes: 60,
    resolution_time_minutes: 480,
    is_active: true,
    created_at: "2026-12-01T00:00:00Z",
    updated_at: "2026-12-01T00:00:00Z",
    ...overrides,
  };
}

export function makeSLASummary(overrides: Partial<SLASummary> = {}): SLASummary {
  return {
    total_tickets: 12,
    on_track: 7,
    at_risk: 2,
    breached: 1,
    met: 2,
    ...overrides,
  };
}

export function makeApproval(overrides: Partial<Approval> = {}): Approval {
  return {
    id: "cccccccc-cccc-cccc-cccc-cccccccccccc",
    action: "ticket.close",
    resource_type: "ticket",
    resource_id: makeTicket().id,
    payload_json: '{"status": "closed"}',
    reason: "Employee requested closure",
    status: "pending",
    decision_note: null,
    decided_at: null,
    created_at: "2026-12-16T09:30:00Z",
    updated_at: "2026-12-16T09:30:00Z",
    requested_by: makeUser(),
    reviewed_by: null,
    ...overrides,
  };
}