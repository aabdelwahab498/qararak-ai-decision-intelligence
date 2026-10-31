<img width="1231" height="752" alt="image" src="https://github.com/user-attachments/assets/781dd6c7-2e3d-4e9a-afed-8af4dad1cfc6" />
<img width="615" height="743" alt="image" src="https://github.com/user-attachments/assets/5a821e80-2318-4a97-a5da-3dcb012acb63" />
# System Architecture

## 1. Architecture Overview

**Qararak — AI Decision Intelligence Platform** is a containerized, modular decision-support platform built around a centralized multi-agent orchestration architecture.

The platform separates the presentation layer, API services, orchestration execution, persistent data, and research document storage.

Its architectural direction follows **ADR-009: Central Multi-Agent Orchestrator**, providing centralized task dispatch while keeping specialized agent implementations modular.

### Core Technology Stack

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | React, TypeScript, TanStack Start | Interactive application interface |
| API Gateway | Nginx | Internal request routing |
| Backend | Python, FastAPI | API endpoints, authentication, business logic |
| Orchestration | Custom central orchestrator | Agent registration, task dispatch and lifecycle management |
| Background Processing | Independent Python worker | Asynchronous workflow execution |
| Database | PostgreSQL 16 | Durable application and workflow data |
| Database Migrations | Alembic | Schema versioning and upgrades |
| Analytical Components | GDAL, PyMC and specialized adapters | Geospatial and probabilistic analysis capabilities |
| Document Storage | Persistent VPS filesystem | Uploaded research documents and references |
| Deployment | Docker, Docker Compose | Containerized services |
| Public Access | Nginx, HTTPS | Secure public entry point |

## 2. High-Level Component Architecture

The platform follows a layered architecture:

**Client Layer**

Administrators, analysts, and reviewers access the platform through the web application.

**Presentation Layer**

The React frontend provides dashboards, user management, analysis workspaces, research library tools, and agent workflow interfaces.

**API and Application Layer**

FastAPI provides authenticated access to application services, user management, research library operations, analysis records, and orchestration endpoints.

**Orchestration Layer**

The central orchestrator coordinates registered agents and manages workflow execution, dispatch, lifecycle states, and durable task records.

**Execution Layer**

An independent background worker processes orchestration work and invokes the appropriate agent adapters.

**Persistence Layer**

PostgreSQL stores structured application records. Uploaded research documents are retained in persistent filesystem storage outside the application container.

## 3. Multi-Agent Orchestration

The platform uses a central orchestrator rather than allowing specialized agents to coordinate independently.

Its implementation includes:

- Agent registration and task dispatch.
- Workflow execution lifecycle tracking.
- Persistent execution records.
- Background processing through an independent worker.
- Execution status and result retrieval.
- Specialized adapters for different analytical tasks.

The deployed registry has previously been verified with **8 registered agents and 17 task types**.

The current architecture includes capabilities associated with evidence retrieval, terrain analysis, Bayesian risk estimation, trade-off assessment, quality assurance, and recommendation generation.

**Implementation note:** Agent registration and orchestration execution do not imply that every agent performs a fully validated real-world analysis. Demonstration and simulation outputs must remain clearly identified, and analytical reliability must be evaluated independently.

## 4. Durable Workflow Execution

Workflow execution is separated from incoming HTTP requests.

1. An authorized user submits an orchestration request through the application.
2. FastAPI validates the request and initiates a persisted workflow.
3. The orchestrator determines the appropriate registered task handler.
4. An independent background worker retrieves and executes pending work.
5. Execution state and results are persisted in PostgreSQL.
6. The frontend retrieves workflow status and displays the result.

This structure provides durable workflow tracking independently of the browser session.

The worker currently runs as a separate Docker container and is **not managed as a regular service within the main Docker Compose project**. This distinction must be preserved during migration or addressed through a reviewed deployment configuration.

## 5. Authentication and Authorization

Qararak implements database-backed authentication and role-based access control.

**Authentication model**

- Server-side sessions persisted in PostgreSQL.
- Opaque session tokens.
- HttpOnly authentication cookies.
- Secure cookie configuration for HTTPS deployment.

**Supported roles**

- `administrator` — administration and user management.
- `analyst` — authorized analytical workflows and research operations.
- `reviewer` — review-oriented access as permitted by backend authorization rules.

The registration workflow supports:

- New account registration.
- Pending administrator approval.
- Administrator approval or rejection.
- Role assignment and account activation management.

Authorization is enforced by backend endpoints rather than relying solely on frontend navigation.

## 6. Research Library Architecture

The Research Library provides persistent storage and retrieval of research references.

**Implemented functions**

- Upload PDF, DOCX and TXT references.
- Store reference metadata in PostgreSQL.
- Store uploaded file content in persistent filesystem storage.
- Maintain private user libraries.
- Share references with other authorized platform users.
- Discover shared research references.
- Search references by metadata.
- Identify similar references using metadata-based matching.
- Retrieve authorized documents through authenticated endpoints.

Reference records are associated with their owners, and access to private and shared documents is checked by the backend.

**Current limitations**

Full-text document indexing, semantic similarity search, and automatic use of document content in the decision-analysis engine require further integration.

Metadata similarity scores must not be presented as scientific validity or source reliability scores.

## 7. Database and Persistent Storage

PostgreSQL is used for structured application persistence, including:

- User accounts and registration status.
- Authentication sessions.
- Analysis and review records.
- Orchestration and workflow records.
- Research reference metadata.

Alembic is used to manage database schema changes.

Research documents are stored separately from the database in a persistent host directory mounted into the backend container.

This prevents uploaded documents from being lost when application containers are recreated, provided the underlying host storage is preserved.

## 8. Deployment Architecture

The current deployment runs on an Ubuntu Linux VPS.

**Public application endpoint**

`https://qararak.nextnext-gen.com`

**Runtime topology**

| Service | Runtime | Current role |
|---|---|---|
| Host reverse proxy | Nginx | HTTPS termination and public routing |
| Gateway | Nginx container | Internal application routing |
| Frontend | Application container | React application |
| Backend | FastAPI container | API and application services |
| Database | PostgreSQL container | Persistent structured data |
| Worker | Independent Python container | Orchestration background processing |

The current local forwarding arrangement uses the following loopback ports:

- `4820` — Frontend.
- `4821` — Backend API.
- `4822` — Gateway.

These ports are deployment-specific and are not a permanent architectural requirement.

Docker Compose configurations, environment settings, storage mounts, and worker startup parameters must be reviewed when migrating to another VPS.

The deployment is isolated from unrelated applications hosted on the same VPS.

## 9. Backup and Disaster Recovery

Qararak maintains separate recovery artifacts:

**Source-code backup**

A private GitHub repository contains the application source, deployment definitions, and version history.

**Portable source archive**

A verified ZIP snapshot contains the frontend, backend, gateway, orchestration code, and related project files.

**Encrypted recovery data**

An encrypted archive contains a PostgreSQL database dump, research file storage, production environment configuration, and runtime configuration snapshots.

**Docker image archive**

An encrypted archive preserves the five Docker images required by the current deployment, including the independent worker image.

The source and recovery archives have been collected into an independently verified Windows transfer package.

### Recovery requirements

Restoring Qararak to a new VPS requires:

1. Preparing an isolated Ubuntu environment.
2. Installing Docker and the required deployment tooling.
3. Verifying all backup checksums.
4. Restoring the source files and runtime images.
5. Decrypting and restoring PostgreSQL and research storage.
6. Reconstructing environment variables and Docker networking.
7. Starting the database, gateway, backend, frontend, and worker.
8. Configuring HTTPS and the public domain.
9. Verifying authentication, document access, and orchestration behavior.

**Recovery status:** Backup creation and archive-integrity verification have succeeded. A complete restore test on an independent VPS has not yet been performed.

## 10. Architectural Principles

The implementation follows these principles:

- **Modularity:** Clear separation between frontend, API, orchestration, agents, and persistence.
- **Central coordination:** Specialized agents are dispatched through a central orchestration layer.
- **Durability:** Important workflow and application state is stored in PostgreSQL.
- **Security:** Authentication and authorization are enforced server-side.
- **Extensibility:** Additional agents and analytical capabilities can be integrated through defined interfaces.
- **Portability:** Container images, source code, and recovery data are preserved for deployment migration.
- **Evidence integrity:** Simulated outputs must be distinguished from verified analytical evidence.
- **Operational isolation:** Deployment changes must not affect unrelated applications sharing the VPS.

## 11. Implementation Status

| Capability | Status |
|---|---|
| Frontend and API integration | Deployed |
| HTTPS reverse proxy | Deployed |
| PostgreSQL authentication | Deployed |
| Administrator user management | Deployed |
| Registration approval workflow | Deployed |
| Central orchestrator and agent dispatch | Deployed |
| Independent background worker | Deployed |
| Research document library | Deployed |
| Reference sharing and metadata search | Deployed |
| Full-text and semantic research retrieval | Not yet integrated |
| Automatic document-grounded decision analysis | Not yet integrated |
| Full production validation of all analytical agents | Pending |
| Encrypted backup and external transfer package | Created and verified |
| Independent end-to-end disaster recovery test | Pending |

---

**Architecture baseline:** 31 October 2026  
**Deployment:** Qararak AI Decision Intelligence Platform  
**Architectural direction:** ADR-009 — Central Multi-Agent Orchestrator
