# ResolveAI Deployment Guide

ResolveAI can be deployed containerized using Docker Compose or run locally for development.

## Docker Deployment

1. **Prerequisites**: Docker Engine and Docker Compose installed.
2. **Configuration**: Copy `.env.example` to `.env` and configure environment variables (database credentials, JWT secret key, optional Google GenAI API key).
3. **Build & Start**:
   ```bash
   docker compose -f infra/docker-compose.yml up --build -d
   ```
4. **Health Check**:
   - Frontend: `http://localhost/`
   - Backend API Health: `http://localhost:8000/api/v1/health`
   - API Docs: `http://localhost:8000/docs`
5. **Database Migrations**: Alembic migrations run automatically on backend container startup (`alembic upgrade head`).
6. **Persistence**: Docker volumes (`postgres_data`, `knowledge_data`, `uploads_data`) preserve database records and uploaded documents across restarts.
7. **Stopping Services**:
   ```bash
   docker compose -f infra/docker-compose.yml down
   ```
   *(Note: Do not pass `-v` unless you want to delete persistent database data).*
