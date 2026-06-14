# Specter State

expert_id: IEVBP
project_path: TBD
created: TBD
last_eval: TBD
phase: INIT
suspicion: 0
max_suspicion: 15

## Suspicion Log

| timestamp | delta | signal | source | notes |
|-----------|-------|--------|--------|-------|
| - | - | - | - | No verifications yet |

## Verification History

| timestamp | mode | result | notes |
|-----------|------|--------|-------|
| - | - | - | No verifications yet |

## State Transitions

```
INIT → RUNNING → VERIFIED
              ↘ SUSPICIOUS (suspicion 6-9)
              ↘ BLOCKED (suspicion ≥10)
```

## Recovery Actions

| State | Recovery |
|-------|----------|
| SUSPICIOUS | Run E5 mid-check, review warnings |
| BLOCKED | Fix issues, reset suspicion, resume |
