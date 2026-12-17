# ResolveAI Backend Reference

## Database Models Overview

- **`users` (`User`)**: Stores `id` (UUID), `email` (unique, indexed), `full_name`, `hashed_password` (Argon2id), `role` (`admin`, `manager`, `support_agent`, `employee`), `is_active`, and UTC timestamps.
- **`sla_configurations` (`SLAConfiguration`)**: Stores `id`, unique `priority` (`low`, `medium`, `high`, `critical`), `response_time_minutes`, `resolution_time_minutes`, `is_active`, and check constraints ensuring positive targets with `resolution_time_minutes >= response_time_minutes`.
- **`tickets` (`Ticket`)**: Stores `id`, unique `ticket_number`, `title`, `description`, `category`, `priority`, `status` (`open`, `in_progress`, `waiting_on_customer`, `resolved`, `closed`), foreign keys `created_by_id`, `assignee_id`, and `sla_config_id`, UTC SLA timestamps (`first_response_due_at`, `resolution_due_at`, `first_responded_at`, `resolved_at`, `closed_at`), `rag_context_used` (reserved for future RAG integration), and composite indexes on `(status, priority)`, `(assignee_id, status)`, and `(created_by_id, created_at)`.
- **`ticket_comments` (`TicketComment`)**: Stores `id`, `ticket_id` (cascade delete), `author_id`, `body`, `is_internal` (visible only to `support_agent`, `manager`, and `admin`), and UTC timestamps.
- **`ticket_status_history` (`TicketStatusHistory`)**: Immutable audit log of `ticket_id`, `changed_by_id`, `from_status`, `to_status`, optional `reason`, and UTC `created_at`.

## API v1 Endpoints (`/api/v1`)

| Group | Method & Path | Access | Description |
| --- | --- | --- | --- |
| Health | `GET /health` | Public | Liveness check |
| Health | `GET /health/ready` | Public | Database connectivity readiness check |
| Auth | `POST /auth/register` | Public | Register an `employee` account |
| Auth | `POST /auth/login` | Public | Authenticate and issue JWT access token |
| Auth | `GET /auth/me` | Authenticated | Current user profile |
| Users | `GET /users` | Admin, Manager | Paginated user listing |
| Users | `GET /users/{user_id}` | Admin, Manager | Retrieve user profile |
| Users | `PATCH /users/{user_id}/role` | Admin | Update user role |
| Tickets | `POST /tickets` | Authenticated | Create ticket and compute SLA deadlines |
| Tickets | `GET /tickets` | Authenticated | Paginated, filtered ticket list (Employees see own tickets) |
| Tickets | `GET /tickets/{ticket_id}` | Owner / Staff | Full ticket details, visible comments, history, SLA |
| Tickets | `PATCH /tickets/{ticket_id}` | Owner (`open`) / Staff | Update metadata and recalculate SLA on priority change |
| Tickets | `PATCH /tickets/{ticket_id}/assign` | Staff | Assign or unassign ticket to staff |
| Tickets | `PATCH /tickets/{ticket_id}/status` | Staff | Validate status transition and log audit history |
| Tickets | `POST /tickets/{ticket_id}/comments` | Owner / Staff | Add public or internal (Staff only) comment |
| Tickets | `GET /tickets/{ticket_id}/comments` | Owner / Staff | List visible comments |
| Tickets | `GET /tickets/{ticket_id}/history` | Owner / Staff | Chronological status transition history |
| Tickets | `GET /tickets/{ticket_id}/sla` | Owner / Staff | Real-time SLA deadlines, remaining time, breach flags |
| SLA | `GET /sla/configs` | Authenticated | List SLA configurations by priority |
| SLA | `PUT /sla/configs/{priority}` | Admin, Manager | Create or update SLA targets for a priority |
| SLA | `GET /sla/breached` | Staff | Paginated list of breached tickets |
| SLA | `GET /sla/summary` | Staff | Aggregate SLA status counts |
