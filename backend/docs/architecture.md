# RecoverySim AI — Architecture Documentation

RecoverySim AI provides an enterprise-grade AI-assisted disaster recovery, reliability testing, incident analysis, and recovery verification platform.

## System Topology

```mermaid
graph TD
    Client[Next.js Web Client] -->|REST / JWT| API[FastAPI Application Layer]
    API --> MW[Middleware: Correlation & Security]
    MW --> Auth[Auth & RBAC Guards]
    Auth --> Svc[Domain Services Layer]
    
    Svc --> RAG[RAG Pipeline]
    Svc --> Sim[Simulation Engine]
    Svc --> Rec[Recovery Planner & Human Approvals]
    
    RAG --> Vec[pgvector / VectorStore]
    RAG --> LLM[LLM Provider: OpenAI / Gemini / Local]
    
    Sim --> Sandbox[Execution Sandbox]
    Sim --> Policy[Safety Policy Enforcement]
    
    Rec --> Approvals[Mandatory Human Authorization]
    Rec --> Executor[Dry-Run Execution Adapters]
    
    Svc --> Repo[Workspace-Isolated Repositories]
    Repo --> DB[(Supabase PostgreSQL)]
    Svc --> Cache[(Redis Cache & Broker)]
```

## Layer Responsibilities

1. **API Layer (`app/api/`)**: Versioned routing (`/api/v1/`), dependency injection, request validation, error translation.
2. **Core Layer (`app/core/`)**: Typed Pydantic configuration, structured JSON logging, exception definitions, security primitives.
3. **Database Layer (`app/db/` & `app/models/`)**: Declarative Base, connection pooling with QueuePool, pgvector compatibility, and multi-tenant repositories.
4. **Services Layer (`app/services/`)**: Pure business logic orchestrating domain operations.
5. **RAG Pipeline (`app/rag/`)**: Chunking, metadata lineage, vector retrieval, reranking, and citation validation.
6. **Simulation Engine (`app/simulation/`)**: Explicit scenario registry, strict safety boundaries, sandboxed execution.
7. **Recovery Module (`app/recovery/`)**: Evidence-grounded recovery planning, mandatory human approval gates, post-action verification, and rollback.
