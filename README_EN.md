# Senly

[简体中文](README.md) | English

Senly is an enterprise AI platform and collaborative workbench that brings enterprise knowledge, agent orchestration, approval-gated business actions, and model metering into a single system with row-level permission isolation and auditable execution history. The repository includes a pharmaceutical retail reference domain covering knowledge lookup, operational approvals, inventory workflows, visual workflow authoring, and desktop assistance.

| Goal | Workbench |
|---|---|
| Search enterprise knowledge, run agents, and handle tasks | Business Workbench |
| Orchestrate models, tools, and human approvals into apps | Developer Workbench |
| Review knowledge, manage RBAC, and audit runs & metering | Governance Workbench |
| Receive contextual step guidance and voice dictation on desktop | HeySenly Desktop Assistant |

## Architecture Overview

```mermaid
flowchart TB
    Web["Web Workbenches (React / TypeScript)"] --> Gateway["FastAPI Platform & Unified Entry"]
    Desktop["HeySenly Desktop (Electron) / Browser Extension"] --> Gateway
    Desktop --> Device["Local Device Executor (Unix Socket / Native Messaging)"]
    Gateway --> Identity["Organization Identity, Session Scope & RBAC"]
    Gateway --> Knowledge["Knowledge Lifecycle, Chunking & Citations"]
    Gateway --> Runtime["Durable Runtime Engine (Run / Step / Job / SSE)"]
    Gateway --> CP01["CP01 Model Gateway & Token Metering"]
    Gateway --> CP03["CP03 Tool Approval & MCP Gateway"]
    Gateway --> Gov["V1.8.0 Governance (Harness / Ontology / Plugin Gateway)"]
    Identity --> PG["PostgreSQL 18 (RLS + pgvector)"]
    Knowledge --> S3["S3-Compatible Object Storage"]
    Runtime --> PG
    Gov --> PG
```

## Key Capabilities & Previews

- **Permission Isolation & Durable Execution**: Backed by PostgreSQL 18 Row-Level Security (RLS), versioned session scopes, immutable audit trails, Run snapshot resume, and human-in-the-loop wait states (FR12).
- **Knowledge Governance & Traceable Citations**: Format verification, independent review/publish workflow, and revocation propagation across retrieval indexes and personal artifacts.
- **CP01 Model Gateway & Metering**: Centralized model invocation proxy, native usage capture, budget reservation, and independent reconciliation.
- **CP03 Tool & MCP Gateway**: Allow / Ask / Deny policy enforcement, parameter digest verification, idempotency keys, and original receipt reconciliation.
- **V1.8.0 Three-Domain Governance Upgrade (Harness / Ontology / Plugin Gateway)**:
  - **Harness Engineering Governance (`J09—J13`)**: Six-mountpoint AST hook policies, isolated sandbox ledgers, trajectory replay, dual-loop evaluations, plus `J09` searchable offline evaluation picker (`GET /api/v1/harness/offline-evaluations`), direct binding target inspection, and caller-scoped validation checks.
  - **Strong-Typed Business Ontology & Action Proposals (`N17—N20`)**: Typed object/link/interface pack import, security markings, lineage blocking, and `ActionProposal` review with business consequence summaries, action-specific approvals, recursive field redaction, and `Unknown`-state read-only reconciliation.
  - **Private Plugin Market & MCP Drift Defense (`T15—T19`)**: Plugin signature and schema/`SKILL.md` prompt-injection scanning, OAuth 2.1 OBO credential broker isolation, org-level emergency disable impact counts, and installation-scoped MCP drift inspection and diff review.
- **HeySenly Desktop Assistant**: Scoped window capture, dictation, browser extension native messaging bridge, and independent local stop control.

| Business Workbench (`H01`) | Workflow Studio (`F02`) |
|---|---|
| ![Business Workbench](design/assets/ui-v10/H01.png) | ![Workflow Studio](design/assets/ui-v10/F02.png) |

| Model & Metering Governance (`M01`) | HeySenly Desktop (`Y01`) |
|---|---|
| ![Model & Metering Governance](design/assets/ui-v10/M01.png) | ![HeySenly Desktop](design/assets/ui-v10/Y01.png) |

## Quickstart (Simulated Platform)

The demo environment runs entirely with local simulated models and sample fixtures—no external model API key is required.

### Option 1: Docker Compose

Recommended for quick evaluation without installing PostgreSQL 18, Python 3.12, or Node.js 24 locally:

```bash
git clone https://github.com/LIUgongxi2046/AIplatform-Senly.git
cd AIplatform-Senly
docker compose up --build
```

Once container logs report `ready_at`, open `https://localhost:5199/#/L01` in your browser and inspect `test-accounts.json` inside the container volume (`/app/.research_work/`). You can override the exposed host port with `SENLY_DEMO_WEB_PORT`.

### Option 2: Run from Source

> **Platform Support**: Native demo scripts target **macOS** and **Linux** (requiring Bash, Unix domain sockets, and `fcntl`). On Windows, please use **WSL2** or **Docker Compose**.

Prerequisites: Python 3.12.7, Node.js 24.13.0, npm 11.6.2, `uv`, PostgreSQL 18 CLI tools (`initdb`, `pg_ctl`, `createdb` on `PATH`), `libmagic`, `OpenSSL`, and `curl`.

```bash
git clone https://github.com/LIUgongxi2046/AIplatform-Senly.git
cd AIplatform-Senly
mkdir -p .research_work/install-temp
export TMPDIR="$PWD/.research_work/install-temp"
uv sync --frozen
ELECTRON_SKIP_BINARY_DOWNLOAD=1 npm ci
npm run build --workspace @senly/web
bash deploy/simulation-demo.sh
```

Configurable demo environment variables: `SENLY_DEMO_WEB_PORT` (default `5199`), `SENLY_DEMO_DB_PORT` (default `55459`), `SENLY_DEMO_WEB_HOST`, `SENLY_DEMO_BIND_HOST`, and `SENLY_DEMO_SOCKET_DIR` (useful if a deep checkout path exceeds the 103-byte Unix socket limit).

When `ready_at` appears (database migrated to `0149_governance_wiring` with the **V1.8.0 Inventory Anomaly Starter Pack**, local TLS Ed25519 OAuth 2.1 OBO IdP, and Streamable HTTP MCP mock services), open `https://localhost:5199/#/L01` and sign in using credentials generated in `test-accounts.json`.

| Demo Account | Accessible Areas |
|---|---|
| `senly.employee` | Business Workbench, training courses, enterprise knowledge, and published inventory anomaly app (`W02`) |
| `senly.developer` | Developer Workbench, sample projects, workflow drafts, and Harness offline evaluation gates |
| `senly.governance` | Governance Workbench, knowledge review, inventory exceptions, Harness (`J09—J13`), Ontology (`N17—N20`), and Plugin Gateway (`T15—T19`) |

Press `Ctrl+C` to stop services; runtime artifacts are stored under `.research_work/`. For multi-terminal manual launch, Starter Pack verification, HeySenly desktop pairing, and production switchover checklists, see [Quickstart & Switchover](docs/operations/quickstart-and-switchover.md#211-v180-库存异常处置-starter-pack), [S009-V07 Verification](docs/verification/S009-V07.md), and [S010-V02 Security Verification](docs/verification/S010-V02.md).

## Repository Layout

| Path | Description |
|---|---|
| [apps/web/](apps/web/) | React workbenches, routing, and API clients |
| [services/platform/](services/platform/) | FastAPI services, platform app factory (`senly.app:create_platform_app`), model adapter (`senly.model_gateway.real_adapter`), and Alembic migrations |
| [apps/desktop/](apps/desktop/) · [apps/browser-extension/](apps/browser-extension/) · [services/device-executor/](services/device-executor/) | HeySenly Electron shell, browser extension, and local device executor |
| [packages/contracts/](packages/contracts/) | Generated TypeScript interfaces from shared JSON Schemas |
| [deploy/](deploy/) · [tests/](tests/) | Demo/deployment scripts, engineering, security, and acceptance tests |
| [design/](design/) · [planning/](planning/) | Preserved [PRD](design/PRD.md), [V1.8.0 Governance Upgrade PRD](design/PRD-V1.8.0-治理升级.md), architecture & detailed designs ([HLD](design/HLD.md), [V1.2.0 Governance HLD](design/HLD-V1.2.0-治理升级.md), [LLD Index](design/LLD索引.md)), interactive UI prototype (`design/ui/new/Senly_AIplatform_v10/`), product specification (`docs/Senly_产品功能说明书.html`), and planning specs |

## Roadmap

| Milestone | Status | Scope |
|---|---|---|
| `v0.1.0` (Baseline) | Completed (SIMULATED) | Full domain services, 288-screen UI, HeySenly desktop shell, Docker demo, public PR CI |
| `v0.2.0` (Modularization) | Core Decoupling & Modularization Done | `senly.app:create_platform_app` factory, `real_adapter` packaged under `senly`, Web CSS deduplication, pure-Python device tests in CI, and modularization of oversized `tooling`, `cases`, `model_gateway`, and `desktop` governance modules |
| `V1.8.0` (Current Governance Upgrade) | SIMULATED Closed-Loop, UX & Security Hardening Done | Added 14 governance screens on top of the 288 baseline screens (302 total, 42 FRs) with migrations `0145—0149`; completed 4 UX optimizations (`J09`, `N20`, `T17`, `T18`) and `S010-UX01`—`S010-UX04` remediations; V10 vertical slice 37/37, web unit tests 358/358, security suite 112/112, and domain suites passed; production `ENV01—ENV09` and `visual_validation` remain `NOT_RUN`, and standalone `FR16` remains `INACTIVE` (authoritative task state in [implementation-tasks.md](planning/implementation-tasks.md)) |
| Community | Welcome | Production connectors (ERP / POS / WMS / CRM / OIDC), translations, and deployment guides |

## Contributing & License

Please read [CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md) before opening a pull request. Documentation starts at [docs/README.md](docs/README.md).

First-party source code is licensed under [Apache-2.0](LICENSE). See [THIRD_PARTY.md](THIRD_PARTY.md) for third-party notices and [SECURITY.md](SECURITY.md) for vulnerability reporting.
