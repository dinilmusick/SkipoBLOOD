# SkipoBLOOD 0.3.0 — TypeScript Parity & Blood Ecosystem Matrix

Pinned TypeScript reference: `dinilmusick/Skipo@9ca08ee`.

| Skipo TypeScript Subsystem | SkipoBLOOD Native Module | Verified GitHub Blood Ecosystem Replacement |
|---|---|---|
| `src/app.ts`, `scaffolds/*` | `app_env.blood`, `application.blood`, `scaffold.blood` | `anomalyco/blood-web`, `elcoosp/aorte` (CLI), `anomalyco/bpack` (OCI container builder) |
| `src/libraries/composition_concepts/*` | `composition.blood` | Native Blood (`anomalyco/blood/pkg/verify`) |
| `src/backend/*`, `execution/*`, `orchestration/*` | `backend.blood` | `ryuzcorp/blade` (durable execution), `ahmethacibalgil/blood-edict` (RBAC), `lestercrafton/blood-scrub` (PII/secret redaction), `anomalyco/blood/pkg/{jwt,otel,config}` |
| `src/backend/external/*`, `src/contracts/*` | `external.blood` | `anomalyco/blood/pkg/{http,mcp,jsonrpc}`, `psnwd/vein`, `lestercrafton/blood-mcp-http`, `slovakian/workers-blood` |
| `src/backend/semantic/*`, `src/agent/*` | `semantic.blood` | `hlix-ai/bloody-agents`, `anomalyco/blood/pkg/{sql,bsqlite,pg,redis}` |
| `backend/ecosystem/*` (deployment proofs & discovery) | `ecosystem.blood` | `anomalyco/blood/pkg/{crypto,tls,verify,http}` |

## Verification
- Toolchain: Blood `v0.0.26`
- Commands: `blood check`, `blood lint` (0 findings), `blood test --engine vm`
