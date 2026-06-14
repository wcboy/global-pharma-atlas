# Codex Local Agent Extraction Design

Date: 2026-05-09
Status: Draft for user review

## Goal

Add a one-click Policy Graph extraction path that uses the local Codex CLI as the agent engine after a user uploads a file. The feature must create normal BOT050 agent drafts for entities, relations, groups, issues, and solutions, so the existing canvas, citations, submit, and discard flows continue to work.

The hard billing constraint is: use the local Codex CLI logged in with ChatGPT subscription credentials. Do not use OpenAI API keys, BOT050 GLM keys, MiMo keys, or any external API fallback for this path.

## Existing System Fit

BOT050 already has the pieces this feature should reuse:

- Scene-scoped agent sessions under `/api/agent/sessions`.
- Prompt construction through `build_system_prompt`, including runtime facts, scene memory, and scene snapshot.
- Attachment upload and text extraction through scene attachments and agent attachment tools.
- Tool registry semantics for graph reads and draft writes.
- Read-before-write receipt checks and `just_wrote` behavior.
- Draft replay, commit, and discard endpoints.

The implementation should therefore avoid a separate ingestion schema path unless it is used only as a fallback or migration aid. The Codex path should behave like an agent editing the current scene.

## Non-Goals

- Do not replace GLM/MiMo globally.
- Do not make Codex the default chat provider for all user turns.
- Do not let Codex directly mutate project files or the DuckDB database.
- Do not silently switch to OpenAI API billing if ChatGPT/Codex subscription usage is unavailable.
- Do not remove the existing `/ingest/stream` GLM document pipeline.

## Architecture

Add a backend-only local executor layer:

- `CodexAuthGuard`
  - Runs `codex login status`.
  - Requires a ChatGPT login state.
  - Rejects API-key mode and reports a clear frontend error.

- `CodexLocalExecutor`
  - Builds an isolated job directory under the BOT050 data root, for example `data/codex_jobs/<job_id>/`.
  - Writes a prompt bundle containing the current BOT050 system prompt, selected attachment text, scene metadata, and the tool contract.
  - Runs `codex exec` non-interactively.
  - Uses an output schema so Codex returns a structured draft-operation transcript, not prose.
  - Strips API-related environment variables before launching the child process.

- `CodexDraftReplayer`
  - Validates Codex output.
  - Replays read and write operations through the existing BOT050 tool registry or equivalent repository helpers using a real `ToolContext`.
  - Emits the same draft SSE event shapes that the chat panel already understands.
  - Seeds read receipts only from data actually supplied to Codex in the prompt bundle or from explicit read operations in the transcript.

- `CodexExtractionRoute`
  - Adds an endpoint such as `POST /api/agent/sessions/{session_id}/codex-extract`.
  - Accepts attachment IDs and optional extraction instructions.
  - Streams progress over SSE.
  - Persists a user message and an assistant summary message into the selected agent session.

## Codex Invocation

The runner must call the local CLI, not the OpenAI SDK:

```sh
codex exec \
  --ignore-user-config \
  --model <BOT050_CODEX_MODEL default: gpt-5.5> \
  --cd <repo-root> \
  --sandbox read-only \
  --ask-for-approval never \
  --output-schema <job_dir>/output_schema.json \
  --json \
  -
```

The initial backend default should be `gpt-5.5`, configurable through a BOT050 setting. The command must not pass API keys or force a priority/fast service tier. `--ignore-user-config` is intentional because the user's global Codex config currently includes speed-tier preferences and unrelated MCP servers; this feature should run with a minimal controlled profile while still using the existing ChatGPT login credentials.

The subprocess environment must remove at least:

- `OPENAI_API_KEY`
- `OPENAI_BASE_URL`
- `BOT050_LLM_API_KEY`
- `BOT050_LLM_BASE_URL`
- `BOT050_MIMO_API_KEY`
- `ANTHROPIC_API_KEY`

If Codex reports subscription/quota/credit exhaustion, the route returns a typed error. It must not fall back to GLM, MiMo, or API-key Codex.

## Prompt And Tool Protocol

The Codex prompt bundle should include:

- The exact BOT050 system prompt from `build_system_prompt`.
- A runtime section saying this is a local Codex extraction job for the active scene and session.
- A manifest of selected attachments: ID, filename, MIME type, size, and extracted text.
- A compact list of existing scene entities/relations/issues relevant to the extraction.
- The same controlled vocabularies as the BOT050 agent.
- The output schema.

The output schema should require:

- `summary`: short Chinese summary.
- `read_receipts`: entity/relation/group/issue/solution IDs Codex relied on.
- `operations`: ordered draft operations.
- `citations`: source snippets for every issue and solution, and preferably for entity/relation writes.
- `warnings`: uncertain or skipped items.

Operations should map onto existing BOT050 agent write concepts:

- `upsert_entity`
- `upsert_artifact`
- `upsert_relation`
- `upsert_group`
- `upsert_issue`
- `upsert_solution`

The backend, not Codex, performs the actual writes. This keeps database mutation, draft stamping, citation validation, and read-before-write enforcement inside BOT050.

## Data Flow

1. User uploads one or more files in the Policy Graph chat panel.
2. User clicks `Codex 抽取`.
3. Frontend calls the new SSE endpoint with `session_id`, `attachment_ids`, and optional text instructions.
4. Backend verifies the session and scene.
5. Backend verifies local Codex is logged in using ChatGPT.
6. Backend extracts attachment text using the same supported formats as `read_attachment`.
7. Backend launches `codex exec` with a structured prompt and output schema.
8. Backend validates the JSON output.
9. Backend replays operations into the current session's draft layer.
10. Frontend receives standard draft events and updates the canvas.
11. User submits or discards drafts through existing controls.

## Frontend

Add a small explicit control near uploaded files or the chat input:

- Label: `Codex 抽取`
- Tooltip: `使用本机 Codex / ChatGPT 额度抽取关系`
- Disabled when no session, no selected attachment, or a turn is already streaming.

The UI should show progress stages:

- `checking_codex_login`
- `preparing_context`
- `running_codex`
- `validating_output`
- `applying_drafts`
- `done`

Typed errors should distinguish:

- Codex is not installed.
- Codex is not logged in with ChatGPT.
- Codex quota/credits unavailable.
- Codex timed out.
- Output schema validation failed.
- Draft replay failed.

## Security And Safety

Run Codex in read-only sandbox mode. Codex should not write files, shell into the database, or run arbitrary mutation commands. All graph writes go through backend replay.

Keep job artifacts under the BOT050 data root and mark them as local-only. They may include user-uploaded document text, so they should not be committed or exposed by static file serving.

The route should have a configurable timeout and maximum extracted text size. Large files should be truncated or chunked with explicit warnings rather than sent as unbounded prompt text.

## Testing

Backend tests:

- ChatGPT-login guard accepts `Logged in using ChatGPT`.
- Guard rejects API-key login mode.
- API env vars are removed before subprocess launch.
- Codex output schema validates happy path.
- Invalid output returns a typed failure without writing drafts.
- Draft replayer creates the same draft event shapes as existing agent write tools.
- Citation-required writes fail when issue/solution snippets are missing.

Frontend tests:

- `Codex 抽取` button is disabled without attachments.
- Clicking sends the correct session and attachment IDs.
- Progress events render.
- Draft events still flow through `applyAgentDraftEvent`.
- Typed errors display actionable Chinese messages.

Manual verification:

- Upload a small TXT or DOCX.
- Run one-click Codex extraction.
- Confirm draft nodes/edges/issues appear on canvas.
- Confirm `提交` persists them and `丢弃` removes them.
- Confirm no OpenAI API key is required or read by the process.

## Open Questions For Implementation

- Whether to store Codex job artifacts permanently for audit or delete them after successful replay.
- Whether to expose a model selector for Codex or keep one configured backend default.
- Whether long documents should use one Codex job with chunk summaries or multiple chunk jobs followed by a consolidation job.

Initial implementation should choose the simplest safe defaults: keep artifacts for local debugging, use one backend-configured Codex model, and reject files whose extracted text exceeds the initial prompt limit until chunking is added.
