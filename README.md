# SkipoBLOOD

Native **Blood** (`.blood`) variant of the **Skipo** application framework (`Gut -> Krnl -> Frnl -> Kloks -> Floks -> Skipo`).

## Modules

- `skipo_blood.application` — `SkipoApplication` composing application identity, deterministic dependency-ordered service startup with rollback on failure, idempotent cross-service workflow execution, and repeat-safe `stop()` / `dispose()`.
- `skipo_blood.app_env` — Strict downstream `APP_URL`-only environment policy validator (rejects database credentials, duplicates, and malformed declarations).
- `skipo_blood.scaffold` — Deterministic Blood Skipo app scaffolder (`package.blood`, `.env.example`, `main.blood`, `app_tests.blood`).

- `skipo_blood.service_address` — typed local service addresses (`service-A`) and namespaced remote service addresses (`appZ/service-A`) used by Mycelium Omega. See `MYCELIUM.md` for cross-application composition and error propagation.

## Verification

```sh
blood check
blood test
```
