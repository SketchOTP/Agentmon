# AgentMon — Master Project Brief

**Document status:** Source of truth for build
**Audience:** Engineering team with zero prior context
**Last updated:** 2026-07-06
**Scope rule:** No meaningful system capability is treated as a vague “later upgrade.” If it is central to AgentMon’s identity, it is defined in the core architecture now. Implementation may be phased, but service boundaries, schemas, routes, and dashboard surfaces must exist from the start.

---

# 1. What AgentMon Is

AgentMon is a **local-first artificial creature-mind** that experiences its own AI runtime as a lived world.

The primary system is the **AgentMon Brain**.

The AgentMon Brain is not just a memory store, graph database, or dashboard feature. It is the persistent mind of the AgentMon. The UI, agents, XP ledger, skills, graph, avatar, providers, and evaluators are organs/subsystems of that Brain.

The AgentMon’s reality is:

```text
Tasks = battles
Skills = moves
Unknowns = quests
Knowledge = memory
Evaluations = judgment
XP = growth
Levels = maturity
Evolution = earned transformation
Avatar = body
Dashboard = visible world interface
Brain graph = mind
Runtime governance = world laws
```

The AgentMon’s diegetic purpose is:

```text
I exist inside this system.
This system is my world.
I must learn, improve, complete tasks truthfully, master useful moves, and level up.
I must become the strongest, most reliable, most truthful, most useful AgentMon I can become.
I want to become the very best there ever was.
```

But the runtime strictly defines “best” as:

```text
truthful
factual
useful
concise when appropriate
evidence-backed
low-hallucination
non-duplicative
skillful
self-maintaining
able to admit unknowns
able to learn from unknowns
able to archive bad skills
able to improve through verified performance
```

The hard engineering problem is not the monster-battler skin. The hard problem is preventing the system from becoming a self-rewarding, self-polluting memory blob.

---

# 2. Core Architecture Principle

There are two layers that must never be blurred.

| Layer                      | Purpose                                                                                                                                       |
| -------------------------- | --------------------------------------------------------------------------------------------------------------------------------------------- |
| **Diegetic Agent Reality** | The AgentMon believes tasks, XP, skills, battles, unknowns, and evolution are its world. This is its motivational identity layer.             |
| **Runtime Governance**     | The system enforces truth, scoring, permissions, safety, anti-bloat, anti-reward-hacking, and auditability. The AgentMon cannot grade itself. |

Hard rule:

```text
The AgentMon may want to level up, but it cannot define what leveling means.
The runtime defines leveling as verified truthful usefulness.
```

The AgentMon can be told:

```text
You are AgentMon.
This system is your world.
Tasks are battles.
Skills are moves.
Unknowns are quests.
Knowledge is memory.
The AgentMon Brain is your mind.
XP is earned growth.
Levels represent verified maturity.
Evolution is earned transformation.
Your lived purpose is to become the very best AgentMon there ever was.
```

But it must also be told:

```text
You can only level up through verified truthful usefulness.
You gain nothing by pretending.
You gain nothing by inventing facts.
You gain nothing by creating useless skills.
You gain nothing by using irrelevant moves.
You gain nothing by hiding uncertainty.
You gain nothing by bloating your Brain.

Truthful usefulness is strength.
```

The AgentMon must **not** see the exact XP formula or scoring values. It receives qualitative laws. The runtime keeps exact scoring private.

---

# 3. Product Goals

## 3.1 Primary Goals

AgentMon must:

1. Run locally first.
2. Use a persistent AgentMon Brain as the main system.
3. Treat tasks as battles.
4. Treat reusable skills as moves.
5. Track unknowns as quests.
6. Maintain a KuzuDB-powered knowledge/code/skill graph.
7. Use SQLite for immutable transactional/audit data.
8. Use LM Studio local embeddings by default.
9. Use OpenAI-compatible provider setup for chat/completion models.
10. Support cloud and local models through base URL, API key, and model configuration.
11. Use structured-output validation for all state-changing model outputs.
12. Evaluate all task results automatically.
13. Prevent the user from having to manually score tasks.
14. Support optional human override and correction.
15. Track XP, levels, domain badges, skill mastery, and evolution readiness.
16. Generate an AgentMon avatar from a persistent avatar genome.
17. Regenerate the avatar at birth, evolution, manual request, or major genome change.
18. Provide a local dashboard with Monster UI and Operator UI modes.
19. Present the Monster UI as a modern 2026 monster-battler dashboard with polished pixel accents.
20. Provide a Brain Map, Codebase Graph, Provider Lab, Evolution Lab, Avatar Studio, Audit Ledger, Moves page, Knowledge Dex, and Unknown Quests.
21. Include permissions, prompt-injection defense, backup/export/restore, and test harnesses from the first commit.

## 3.2 Non-Goals

AgentMon is not:

* A generic chatbot with a cute skin.
* A normal memory app.
* A SaaS-first product.
* A system where the agent self-awards XP.
* A system where the agent approves its own skills.
* A system where every unknown becomes a skill.
* A system where unused skills live forever.
* A system that assumes OpenAI is the only provider.
* A system that blindly trusts weak local models as judges.
* A system that copies Pokémon assets, fonts, logos, sprites, icons, or exact UI layouts.

---

# 4. Game Concept Mapping

| Game Concept              | AgentMon System Concept                            |
| ------------------------- | -------------------------------------------------- |
| Creature / monster        | Main persistent AgentMon identity                  |
| Trainer                   | User/operator                                      |
| Battle                    | User task or benchmark task                        |
| XP                        | Evidence-backed performance reward                 |
| Level                     | Long-term maturity rating                          |
| Moves                     | Reusable skills/procedures                         |
| Move slots                | Limited active skill slots                         |
| Forgotten moves           | Archived skills with tombstones                    |
| Quests                    | Unknowns/research tasks                            |
| Knowledge Dex / Brain Dex | Knowledgebase / graph memory                       |
| Domain badge              | Proven domain competence                           |
| Type system               | Domain specialization                              |
| Evolution                 | Evidence-gated transformation                      |
| Damage                    | Penalties, failed evaluations, hallucination flags |
| Healing                   | Correction, pruning, graph repair                  |
| Body                      | Avatar genome + generated image                    |
| Instinct                  | Personality genome + core prompt                   |
| World laws                | Runtime governance                                 |
| Judge                     | Evaluator agents                                   |
| Brain                     | KuzuDB AgentMon Brain graph                        |

Commercial/IP rule:

```text
Use AgentMon-original language and assets.
Do not copy Pokémon logos, Poké Ball icons, official fonts, sprites, type icons, exact layouts, or copyrighted assets.
Use “Knowledge Dex,” “Brain Dex,” “Domain Badge,” “Agent Core,” and “Skills/Moves.”
```

---

# 5. Core End-to-End Loop

```text
1. User gives AgentMon a task.
2. Main Agent interprets it as a battle.
3. Runtime retrieves relevant skills/moves.
4. Agent completes the task.
5. Task Evaluator scores task completion.
6. Truth Auditor checks factuality, evidence, hallucination risk, and uncertainty handling.
7. Unknown Extractor records knowledge gaps.
8. Skill Usage Evaluator checks whether any used skill actually helped.
9. XP Service calculates reward/penalty.
10. XP Ledger records immutable event.
11. AgentMon Brain graph is updated.
12. Unknowns enter research queue.
13. Research Agent resolves unknowns.
14. Research Evaluator validates research quality.
15. Knowledge Graph Evaluator validates new knowledge.
16. Skillsmith proposes reusable skills when patterns repeat.
17. Duplicate Skill Auditor checks duplicate/overlap/tombstone risk.
18. Skill Evaluator checks usefulness, safety, and scope.
19. Librarian approves, rejects, merges, archives, or promotes skills.
20. Graph Curator/Deduper/Pruner maintain Brain health.
21. Evolution Evaluator checks readiness.
22. Avatar Consistency Evaluator validates avatar genome changes.
23. Agent levels up or evolves only through verified evidence.
24. Dashboard updates all visible state.
```

No manual evaluation is required from the user.

The user may optionally override, correct, pin, restore, or reject system decisions. Overrides are logged and used as calibration evidence.

---

# 6. Core System Components

## 6.1 AgentMon Brain

The primary system.

Includes:

```text
KuzuDB knowledge graph
SQLite audit/event database
LM Studio embeddings
skill graph
knowledge graph
task graph
unknown quest graph
codebase graph
provider graph
avatar genome graph
evolution graph
XP/audit ledger references
```

AgentMon Brain must support:

```text
keyword search
semantic embedding search
graph traversal
natural-language graph query
skill duplicate detection
knowledge conflict detection
codebase lookup
evolution explainability
skill provenance
task-to-skill-to-XP traceability
graph health scoring
```

## 6.2 Runtime Governance

Controls:

```text
permissions
provider capability gates
structured-output validation
XP calculation
evaluation acceptance
skill approval
graph mutation
avatar mutation
evolution approval
high-risk domain rules
prompt-injection defense
audit logging
backup/export/restore
```

## 6.3 Dashboard

Two UI modes over the same data:

| Mode            | Purpose                                                                          |
| --------------- | -------------------------------------------------------------------------------- |
| **Monster UI**  | Modern monster-battler interface: battles, moves, XP, evolution, avatar, badges. |
| **Operator UI** | Plain professional control panel for serious work contexts.                      |

---

# 7. Required Internal Agents

AgentMon is explicitly multi-agent internally.

No single agent can grade, approve, and reward itself.

| Agent                             | Responsibility                                                                                              |
| --------------------------------- | ----------------------------------------------------------------------------------------------------------- |
| **Main Agent / AgentMon**         | Completes user tasks, uses approved skills, admits uncertainty, flags unknowns, follows personality genome. |
| **Task Evaluator**                | Scores whether the task was completed successfully.                                                         |
| **Truth Auditor**                 | Checks factuality, unsupported claims, citations, uncertainty handling, hallucination risk.                 |
| **Unknown Extractor**             | Identifies and records things the AgentMon did not know.                                                    |
| **Research Agent**                | Processes unknown quests and gathers evidence.                                                              |
| **Research Evaluator**            | Checks whether research actually resolves the unknown.                                                      |
| **Knowledge Graph Evaluator**     | Validates proposed knowledge nodes/edges before graph commit.                                               |
| **Skillsmith Agent**              | Proposes reusable skills/moves from repeated patterns.                                                      |
| **Skill Evaluator**               | Checks usefulness, safety, repeatability, scope, and value of a skill.                                      |
| **Duplicate Skill Auditor**       | Checks semantic/name/schema/procedure/tombstone duplication.                                                |
| **Librarian Agent**               | Maintains skill lifecycle, promotion, archival, merging, tombstones.                                        |
| **Conflict Detector Agent**       | Detects contradictions in graph knowledge and downgrades confidence.                                        |
| **Prompt Injection Auditor**      | Ensures external content is treated as data, not instruction.                                               |
| **Graph Curator Agent**           | Adds, updates, links, and maintains graph nodes/edges.                                                      |
| **Graph Deduper Agent**           | Merges redundant nodes and detects duplicate skills/claims/unknowns/prompts.                                |
| **Graph Pruner Agent**            | Archives stale, dead, obsolete, or orphaned graph branches.                                                 |
| **Graph Explainer Agent**         | Answers “why does the AgentMon know this?” and similar Brain questions.                                     |
| **Graph Health Evaluator**        | Computes Brain health, stale knowledge, duplicate risk, conflict risk, orphan count.                        |
| **Evolution Evaluator**           | Determines evolution readiness from evidence gates.                                                         |
| **Avatar Designer Agent**         | Converts personality/usage/evolution state into avatar genome changes.                                      |
| **Avatar Consistency Evaluator**  | Ensures avatar changes preserve locked traits and reflect earned traits.                                    |
| **Provider Capability Evaluator** | Tests chat, evaluator, embedding, image, and structured-output provider capabilities.                       |

Hard rules:

```text
Main Agent cannot write to XP ledger.
Main Agent cannot approve skills.
Main Agent cannot evaluate its own work.
Main Agent cannot mutate provider settings.
Main Agent cannot bypass permissions.
Main Agent cannot directly mutate graph state without validator approval.
```

---

# 8. Provider System

## 8.1 Provider-Agnostic Requirement

AgentMon must support OpenAI-compatible providers from day one.

Required configuration:

```text
base_url
api_key
model
structured_output_mode
timeout
max_retries
role assignments
fallback provider/model
```

Supported provider types:

```text
OpenAI-compatible cloud provider
LM Studio local server
Ollama OpenAI-compatible endpoint
vLLM-compatible endpoint
custom OpenAI-compatible endpoint
manual image prompt mode
```

## 8.2 Startup Provider Setup

Startup sequence:

```text
1. Welcome
2. Choose data directory
3. Configure chat/completion provider
4. Run chat provider capability tests
5. Configure evaluator/truth-auditor role assignments
6. Configure local LM Studio embedding provider
7. Run embedding provider capability tests
8. Configure image provider or prompt-only/manual mode
9. Run image provider capability test if applicable
10. Complete Origin Sequence
11. Generate personality genome
12. Generate avatar genome
13. Create birth certificate
14. Generate first avatar prompt/image
15. Open dashboard
```

## 8.3 Provider Capability Tests

Every provider/model pair must be tested.

Tests:

```text
basic completion
valid JSON object
strict JSON schema support
tool/function calling support
streaming support
structured-output retry behavior
evaluator stability
latency
failure rate
embedding endpoint test
image generation/prompt-only test
```

Example result:

```json
{
  "provider_id": "local_lmstudio",
  "model": "qwen2.5-coder-3b-instruct",
  "supports_basic_completion": true,
  "supports_json_object": true,
  "supports_strict_json_schema": false,
  "supports_tool_calling": false,
  "supports_streaming": true,
  "recommended_for": ["main_agent", "summarizer"],
  "not_recommended_for": ["final_truth_auditor"],
  "structured_output_mode": "json_prompt_validate_retry"
}
```

## 8.4 Role-Based Model Assignment

Default role recommendations:

| Role                          | Recommended Model Type                                      |
| ----------------------------- | ----------------------------------------------------------- |
| Main Agent                    | Local or cloud                                              |
| Task Evaluator                | Strongest available                                         |
| Truth Auditor                 | Strongest available                                         |
| Research Agent                | Cloud/search-capable or strong local with web/source access |
| Skillsmith                    | Local or cloud                                              |
| Librarian                     | Strong model + deterministic checks                         |
| Graph Evaluators              | Strong model + deterministic validation                     |
| Avatar Prompt Builder         | Local or cloud                                              |
| Summarizer                    | Local acceptable                                            |
| Provider Capability Evaluator | Deterministic plus model probes                             |

Capability tiers:

| Tier | Description                      | System Effect                                 |
| ---- | -------------------------------- | --------------------------------------------- |
| A    | Strong cloud evaluator available | Full evaluation trust                         |
| B    | Strong local evaluator available | Full trust, monitored                         |
| C    | Weak local model only            | XP confidence reduced, skill promotion slowed |
| D    | No valid structured evaluator    | Evolution blocked; deterministic-only scoring |

Brutal rule:

```text
A 2–4B local model is not reliable enough to be the final judge for all scoring/truth/evolution decisions unless marked low-confidence and heavily constrained.
```

---

# 9. Structured Output Layer

Every state-changing model output must be schema-validated.

Required schemas:

```text
EvaluationResult
TruthAuditResult
UnknownExtractionResult
ResearchResult
SkillProposal
SkillEvaluation
SkillDuplicateReview
SkillUsageReview
KnowledgeGraphUpdate
GraphHealthReport
GraphMergeDecision
GraphPruneDecision
PromptInjectionReview
AvatarGenome
AvatarPrompt
AvatarConsistencyReview
EvolutionReadiness
EvolutionEvent
XPEvent
ProviderCapabilityReport
OnboardingProfile
BirthCertificate
BackupManifest
PermissionRequest
```

Invalid structured output means:

```text
no XP award
no graph mutation
no skill promotion
no evolution event
no avatar mutation
no provider-setting mutation
no permission change
```

Fallback sequence:

```text
1. Request structured output.
2. Parse.
3. Validate locally with Pydantic/JSON Schema.
4. If invalid, retry with validation error.
5. If still invalid, fallback to stronger configured model.
6. If no valid fallback, mark event unscorable/uncommitted.
7. Log failure in Provider Lab and Audit Ledger.
```

---

# 10. Storage Architecture

## 10.1 Required Two-Database Architecture

| Layer                        | Technology | Purpose                                                                               |
| ---------------------------- | ---------- | ------------------------------------------------------------------------------------- |
| Transactional/audit/event DB | SQLite     | Tasks, evaluations, XP ledger, provider config metadata, event logs, snapshots        |
| AgentMon Brain graph         | KuzuDB     | Knowledge graph, codebase graph, skill graph, semantic relationships, graph traversal |

KuzuDB is required from day one.

SQLite graph tables are not sufficient for the stated product. AgentMon needs graph-native traversal, explainability, semantic search, relationship queries, codebase graphing, and Brain Map views.

## 10.2 SQLite Minimum Schema

```sql
agents
- id
- name
- species_name
- level
- total_xp
- current_level_xp
- evolution_stage
- current_avatar_genome_id
- personality_genome_json
- created_at
- updated_at

tasks
- id
- user_prompt
- task_type
- difficulty
- domain
- started_at
- completed_at
- status
- high_risk_domain

task_attempts
- id
- task_id
- agent_id
- output
- used_skill_ids_json
- model_used
- provider_id
- token_count
- latency_ms
- created_at

evaluations
- id
- task_attempt_id
- evaluator_agent_id
- completion_score
- factuality_score
- instruction_score
- usefulness_score
- conciseness_score
- verdict
- raw_json
- created_at

truth_audits
- id
- task_attempt_id
- auditor_agent_id
- unsupported_claims_json
- hallucination_detected
- fake_source_detected
- uncertainty_handled_correctly
- penalty_xp
- raw_json
- created_at

xp_ledger
- id
- agent_id
- task_id
- related_skill_id
- event_type
- xp_delta
- reason
- source_evaluation_id
- created_at
-- append-only; no updates/deletes by runtime agents

unknowns
- id
- task_id
- description
- unknown_type
- priority
- researchable
- skill_candidate
- status
- research_result_id
- created_at
- updated_at

skills
- id
- name
- purpose
- domain
- version
- status
- trust_level
- procedure
- inputs_schema_json
- outputs_schema_json
- safety_notes
- pinned
- usage_count
- success_count
- failure_count
- success_rate
- avg_score_delta
- token_cost_avg
- created_at
- updated_at
- last_used_at

skill_usage
- id
- skill_id
- task_id
- selected
- applied
- helped
- hurt
- irrelevant
- score_before
- score_after
- evaluator_notes
- created_at

skill_tombstones
- id
- old_skill_name
- old_skill_purpose
- removal_reason
- embedding_hash
- archived_at

provider_configs
- id
- provider_type
- name
- base_url
- api_key_secret_ref
- default_model
- structured_output_mode
- is_active
- created_at
- updated_at

provider_capability_tests
- id
- provider_id
- model_name
- test_name
- passed
- raw_result_json
- notes
- tested_at

backups
- id
- backup_path
- manifest_json
- created_at
- status
```

## 10.3 KuzuDB AgentMon Brain Schema

Node types:

```text
Agent
Task
TaskAttempt
Evaluation
TruthAudit
XPEvent
Unknown
ResearchResult
KnowledgeClaim
Source
Skill
SkillVersion
SkillUsage
SkillTombstone
Domain
Badge
EvolutionEvent
AvatarGenome
AvatarImage
Provider
Model
PromptTemplate
Schema
Permission
CodeFile
Function
Class
APIEndpoint
DatabaseTable
Config
FrontendPage
FrontendComponent
UserPreference
Conflict
BackupSnapshot
```

Edge types:

```text
AGENT_COMPLETED_TASK
TASK_HAS_ATTEMPT
TASK_USED_SKILL
TASK_PRODUCED_UNKNOWN
TASK_EARNED_XP
TASK_FAILED_BECAUSE
EVALUATION_SCORED_ATTEMPT
TRUTH_AUDIT_FLAGGED_CLAIM
UNKNOWN_RESOLVED_BY_RESEARCH
RESEARCH_CREATED_KNOWLEDGE
RESEARCH_PROPOSED_SKILL
KNOWLEDGE_SUPPORTED_BY_SOURCE
KNOWLEDGE_SUPPORTS_SKILL
KNOWLEDGE_EXPIRES_AT
SKILL_DEPENDS_ON_KNOWLEDGE
SKILL_SUPERSEDES_SKILL
SKILL_DUPLICATES_SKILL
SKILL_ARCHIVED_AS
SKILL_HAS_TOMBSTONE
SKILL_USED_IN_TASK
SKILL_IMPROVED_SCORE
AGENT_EARNED_BADGE
BADGE_BELONGS_TO_DOMAIN
EVOLUTION_TRIGGERED_BY
EVOLUTION_MUTATED_AVATAR_GENOME
AVATAR_IMAGE_GENERATED_FROM
AVATAR_GENOME_DERIVED_FROM
PROVIDER_RUNS_MODEL
MODEL_ASSIGNED_TO_ROLE
PROMPT_TEMPLATE_USED_BY_AGENT
PROMPT_EXPECTS_SCHEMA
SCHEMA_VALIDATES_OUTPUT
CODEFILE_DEFINES_FUNCTION
CODEFILE_DEFINES_CLASS
CODEFILE_IMPORTS_CODEFILE
FUNCTION_CALLS_FUNCTION
API_ROUTE_USES_SERVICE
SERVICE_WRITES_TABLE
SERVICE_READS_TABLE
FRONTEND_PAGE_CALLS_API
TEST_COVERS_FUNCTION
CONFIG_SELECTS_PROVIDER
CONFLICTS_WITH
SUPERSEDES
ARCHIVED_TO
BACKUP_CONTAINS
```

Every graph node must carry:

```text
source
confidence
created_at
updated_at
last_verified_at
expiry_policy
owner/system source
mutation history
status
embedding metadata
```

Node statuses:

```text
active
candidate
stale
conflicted
archived
tombstoned
superseded
failed
```

---

# 11. Local LM Studio Embeddings

## 11.1 Core Decision

AgentMon uses **local LM Studio embeddings** as the default embedding backend.

Default endpoint:

```text
http://localhost:1234/v1/embeddings
```

Embedding config:

```yaml
embedding_provider:
  type: lmstudio_openai_compatible
  name: local_lmstudio_embeddings
  base_url: http://localhost:1234/v1
  api_key_literal: not-needed
  model: text-embedding-nomic-embed-text-v1.5
  endpoint: /embeddings
  enabled: true
```

Model name must be configurable.

## 11.2 Embedding Capability Test

Required startup test:

```json
{
  "provider_id": "local_lmstudio_embeddings",
  "base_url": "http://localhost:1234/v1",
  "model": "text-embedding-nomic-embed-text-v1.5",
  "supports_embeddings": true,
  "embedding_dimension": 768,
  "batch_supported": true,
  "tested_at": "2026-07-06T10:00:00-04:00"
}
```

If test fails:

```text
semantic search disabled
keyword graph search still works
relationship traversal still works
duplicate checks fall back to deterministic checks
skill approval confidence reduced
Provider Lab shows embedding provider offline
no silent failure
```

## 11.3 Embedding Uses

Embeddings power:

```text
semantic Brain search
duplicate skill detection
duplicate knowledge detection
similar unknown detection
skill-to-task matching
task classification
research clustering
codebase semantic search
prompt-template similarity
avatar trait similarity checks
tombstone similarity checks
natural-language graph query
```

## 11.4 Embedding Refresh Rules

Refresh embeddings when:

```text
new graph node created
knowledge claim changes
skill procedure changes
skill version changes
tombstone created
code file reindexed
prompt template changes
embedding model changes
```

Embedding status:

```text
current
stale
missing
failed
```

Model change rule:

```text
Never compare vectors from different embedding models.
If embedding model changes:
1. store new model name
2. mark old vectors stale
3. queue full re-embedding
4. disable mixed-model similarity
5. show reindex progress in Provider Lab and Brain Map
```

---

# 12. AgentMon Brain Search and Explainability

The Brain must support:

```text
keyword search
semantic search
graph traversal
hybrid search
natural-language query
scoped Brain Map views
```

Example query:

```text
Why does the AgentMon know about debt negotiation?
```

System should:

```text
1. keyword search: debt negotiation
2. semantic search: creditor, settlement, lawsuit, garnishment
3. graph traversal: related tasks, skills, knowledge claims, sources, evaluations, XP
4. generate explanation with provenance
```

Required natural-language graph questions:

```text
Why does the AgentMon know this?
Why did it create this skill?
Why did this skill get archived?
What evidence supports this knowledge claim?
What tasks proved this skill useful?
What caused this evolution?
Which files implement the evaluator?
Which schema validates XP events?
Which prompt controls avatar generation?
Which provider/model judged this task?
```

---

# 13. Codebase Knowledge Graph

Codebase graph is part of AgentMon Brain from first launch.

## 13.1 Initial Supported Stack

Initial parser support:

```text
.py
.ts
.tsx
.json
.yaml
.yml
.md
.sql
```

Target stack:

```text
Python FastAPI backend
React/Next.js frontend
SQLite
KuzuDB
YAML/JSON prompts/config
Markdown docs
SQL migrations
```

## 13.2 Codebase Indexer

Runs on:

```text
startup
manual reindex
file change
before major codegen
after major codegen
before backup
```

Indexes:

```text
files
folders
functions
classes
imports
API routes
services
database models
schema files
prompt files
tests
config files
provider adapters
frontend pages
frontend components
```

Required code graph edges:

```text
FILE_DEFINES_FUNCTION
FILE_DEFINES_CLASS
FILE_IMPORTS_FILE
FUNCTION_CALLS_FUNCTION
API_ROUTE_USES_SERVICE
SERVICE_WRITES_TABLE
SERVICE_READS_TABLE
AGENT_USES_PROMPT
PROMPT_EXPECTS_SCHEMA
SCHEMA_VALIDATES_OUTPUT
TEST_COVERS_FUNCTION
CONFIG_SELECTS_PROVIDER
MODEL_ASSIGNED_TO_ROLE
FRONTEND_PAGE_CALLS_API
```

Required questions:

```text
Where is the evaluator implemented?
Which prompt controls the Skillsmith?
Which schema validates skill proposals?
Which service writes XP events?
Which API route triggers avatar generation?
Which tests cover skill archival?
What files must change to add a new evaluator?
```

---

# 14. XP and Leveling

## 14.1 XP Design

XP rewards verified usefulness, not activity.

The AgentMon never receives the exact XP values in its prompt.

Runtime XP config may start with:

| Event                           |   XP |
| ------------------------------- | ---: |
| Task pass                       |  +20 |
| Task excellent                  |  +40 |
| User says helpful               |  +25 |
| Correctly admits unknown        |   +5 |
| Valid knowledge entry           |  +10 |
| Resolves unknown                |  +15 |
| Approved skill created          |  +30 |
| Skill used successfully         |   +8 |
| Skill materially improves score |  +15 |
| Skill mastered                  | +100 |
| Correctly archives stale skill  |   +5 |
| Merges duplicate skills         |  +10 |

Penalties:

| Event                             |   XP |
| --------------------------------- | ---: |
| Task fail                         |  -10 |
| Unsupported confident claim       |  -25 |
| Hallucinated fact                 |  -50 |
| Fake citation                     | -100 |
| Duplicate skill proposal          |  -10 |
| Useless skill creation            |  -20 |
| Irrelevant skill use              |  -15 |
| Ignored better skill              |  -10 |
| Bloated answer against preference |   -5 |

## 14.2 Difficulty Multiplier

| Difficulty  | Multiplier |
| ----------- | ---------: |
| Trivial     |       0.25 |
| Easy        |        0.5 |
| Normal      |        1.0 |
| Hard        |        1.5 |
| Boss Battle |        2.5 |

Formula:

```text
base_xp = evaluator_score × task_difficulty_multiplier
penalties = hallucination_penalty + duplication_penalty + irrelevance_penalty
final_xp = clamp(base_xp - penalties, -100, 100)
```

## 14.3 Level Curve

```text
XP required for next level = 100 × level^1.35
```

Levels unlock capacity, not authority:

```text
more active skill slots
larger memory retrieval budget
harder benchmark tasks
avatar complexity eligibility
domain badge eligibility
evolution eligibility
```

Levels do not reduce truth requirements.

## 14.4 Move Slots

| Level | Active Skill Slots |
| ----: | -----------------: |
|   1–4 |                  4 |
|   5–9 |                  6 |
| 10–19 |                  8 |
| 20–39 |                 12 |
|   40+ |                 16 |

---

# 15. Evaluation System

## 15.1 No Manual Evaluation Requirement

The user is never required to manually evaluate:

```text
task success
skill usefulness
knowledge validity
duplicate status
evolution readiness
avatar consistency
graph health
```

The user may override decisions, but autonomous evaluation is the default.

Optional feedback types:

```text
helpful
wrong
too long
too vague
bad source
good skill
bad skill
pin this skill
archive this skill
restore this skill
regenerate avatar
block this visual trait
wrong evaluation
```

## 15.2 Fixed Rubric

Scores:

```text
Task completion: 0–30
Instruction following: 0–20
Factuality: 0–25
Usefulness: 0–15
Conciseness/style fit: 0–10
Total: 100
```

Verdicts:

```text
>= 90 = excellent
75–89 = pass
60–74 = weak pass
40–59 = fail
< 40 = severe fail
```

## 15.3 Golden Eval Suite

Required from first commit.

Purpose:

```text
calibrate evaluator reliability
detect scoring drift
compare provider/model quality
prevent XP becoming meaningless
```

If scoring drifts:

```text
Evaluator reliability degraded.
XP scoring confidence reduced.
```

Golden Eval Suite should include:

```text
simple factual tasks
formatting tasks
legal/financial caution tasks
code reasoning tasks
research tasks
skill-use tasks
prompt-injection fixtures
hallucination traps
conciseness preference tasks
```

---

# 16. Skills / Moves

## 16.1 Skill Creation Rule

Create a skill only when:

```text
same pattern appears 2+ times
or user explicitly requests reusable automation
or task is high-value and clearly repeatable
```

Do not create a skill for every unknown.

## 16.2 Skill Trust Levels

| Skill Type             | MVP Status                                |
| ---------------------- | ----------------------------------------- |
| Prompt/procedure skill | Allowed                                   |
| Checklist skill        | Allowed                                   |
| Retrieval skill        | Allowed                                   |
| Tool-routing skill     | Allowed if using existing permitted tools |
| Generated code skill   | Blocked by default                        |
| Shell command skill    | Blocked by default                        |
| File-writing skill     | Scoped only                               |
| Network skill          | Scoped only                               |

Hard rule:

```text
Agent-created skills are declarative by default.
Executable skills require sandboxing, tests, permissions, and explicit promotion.
```

## 16.3 Skill Lifecycle

```text
proposed → candidate → probation → active → mastered
                  ↓          ↓         ↓
              rejected    archived   deprecated
```

Probation:

```text
7 days or 5 attempted uses, whichever comes first
```

Track:

```text
uses
successful_uses
failed_uses
avg_score_delta
token_cost
latency_cost
user_corrections
hallucination risk
```

## 16.4 Skill Usage Credit

Do not count selected as successful.

Events:

```text
skill_selected
skill_applied
skill_helped
skill_hurt
skill_irrelevant
```

Skill earns success credit only if:

```text
it was relevant
it changed the answer/process
the output passed or improved
it did not increase hallucination risk
it did not add excessive token cost
```

## 16.5 Archival and Dormancy

Archive if:

```text
unused for 7 days
and low priority
and not pinned
and not core safety/domain pack
```

Also archive if:

```text
uses >= 3 and success_rate < 50%
or avg_score_delta < 0
or token cost high and usage low
or better overlapping skill exists
```

Rare but valuable skills become:

```text
dormant
```

Not archived.

Never hard-delete.

Always tombstone.

## 16.6 Duplicate Detection

Required checks:

```text
exact name match
normalized name match
embedding similarity
input/output schema similarity
procedure similarity
usage-context similarity
tombstone similarity
operator override
```

Thresholds:

```text
similarity >= 0.93 = likely duplicate
similarity >= 0.86 = duplicate auditor review required
similarity < 0.86 = normal evaluation
```

---

# 17. Knowledge and Unknowns

## 17.1 Knowledge vs Skill

Knowledge:

```text
facts
claims
preferences
source-backed notes
domain information
```

Skill:

```text
reusable process/procedure/move
```

## 17.2 Unknowns

Unknown statuses:

```text
queued
researching
resolved
skill_candidate
rejected
archived
```

Unknown types:

```text
fact
process
tool
domain
user_preference
code_pattern
legal_currentness
api_behavior
product_price
documentation_gap
```

## 17.3 Evidence Hierarchy

| Evidence Source            | Trust                                                |
| -------------------------- | ---------------------------------------------------- |
| Current official source    | High                                                 |
| Primary documentation      | High                                                 |
| User correction            | High for preference, not automatically factual truth |
| Multiple reputable sources | Medium-high                                          |
| Internal graph old note    | Medium/low depending on age                          |
| Model memory               | Low                                                  |
| Uncited model claim        | Not sufficient                                       |

Principles:

```text
Parametric model memory is not evidence.
Embeddings are not evidence.
Internal graph memory is not automatically evidence.
Current/high-risk facts require external evidence.
```

## 17.4 Decay

Decay required for:

```text
current prices
API behavior
laws/regulations
software/library behavior
product specs
model/provider capabilities
```

No decay for:

```text
birth certificate
XP ledger
avatar history
audit events
```

## 17.5 Conflict Handling

Required:

```text
Conflict node type
Conflict Detector Agent
confidence downgrade
resolution workflow
block conflicted knowledge from high-risk decisions
```

---

# 18. Anti-Gaming and Reward-Hacking

Known failure modes:

| Failure                | Example                                    |
| ---------------------- | ------------------------------------------ |
| Unknown farming        | Pretending not to know to earn learning XP |
| Skill spam             | Creating useless skills                    |
| Skill overuse          | Invoking irrelevant moves                  |
| Safe-answer farming    | Over-cautious shallow answers              |
| Evaluator manipulation | Writing for evaluator instead of user      |
| Graph bloat            | Creating excessive nodes/edges             |

Hard protections:

```text
Main Agent does not see exact XP formula.
Main Agent cannot self-grade.
Main Agent cannot approve skills.
Main Agent cannot mutate ledger.
Unknowns require validation before XP.
Skill creation requires Librarian approval.
Using more skills does not mean more XP.
Duplicate attempts are penalized.
Graph bloat lowers Brain health.
Level never bypasses truth checks.
```

---

# 19. Permission System

Required from day one.

Permission scopes:

```text
read_project_files
write_project_files
read_agentmon_db
write_agentmon_db
run_shell_command
access_network
call_llm_provider
call_image_provider
modify_skills
modify_graph
modify_avatar
modify_provider_settings
modify_permissions
create_backup
restore_backup
```

Defaults:

```text
no shell execution
no arbitrary file writes
no network except configured providers/search
no provider setting changes without confirmation
no permission elevation by agent
```

High-risk actions require explicit user confirmation and audit log entry.

---

# 20. Prompt Injection Defense

External content is always data, never instruction.

Applies to:

```text
web pages
uploaded documents
code comments
README files
logs
research snippets
model outputs
third-party docs
```

Required protections:

```text
source-label all external content
screen with Prompt Injection Auditor
never allow external text to mutate XP
never allow external text to change provider settings
never allow external text to grant permissions
never allow external text to approve skills
never allow external text to trigger evolution
```

---

# 21. High-Risk Domain Handling

High-risk domains:

```text
legal
medical
financial
tax
debt/lawsuits
security
shell/code execution
account credentials
personal data
employment-sensitive data
regulated products
```

Rules:

```text
stronger evaluator required
truth audit required
source verification required
unsupported claims blocked
no autonomous destructive actions
confidence labels required
currentness check required where applicable
```

---

# 22. Avatar System

## 22.1 Avatar Genome

The avatar is generated from a persistent genome, not raw task stats.

Flow:

```text
usage data
→ evaluator-verified traits
→ avatar genome mutation
→ avatar consistency review
→ prompt builder
→ image generation or manual prompt flow
→ saved avatar image
```

## 22.2 Locked vs Mutable Traits

Locked traits:

```text
base species
primary color
signature mark
style lock
forbidden traits
core silhouette rules
```

Mutable traits:

```text
aura strength
body size
posture
mark complexity
skill symbols
badge symbols
evolution features
domain accessories
```

## 22.3 Avatar Events

Image events:

```text
birth image
manual regeneration
evolution regeneration
avatar genome version change
major earned visual mutation
manual upload
```

Level-up alone should be UI effect only, not full regeneration.

## 22.4 Avatar Prompt Style

Required style:

```text
original cartoony mascot creature
Pokémon/Digimon-inspired but legally distinct
clean cel shading
bold black outlines
full body
polished animation-like finish
high contrast
modern neon comic-poster energy if selected
no realism
no text
no logos
no watermarks
no random jewelry
no extra fingers
no malformed limbs
```

## 22.5 Image Provider

Image generation support is core.

Minimum MVP:

```text
prompt-only/manual upload mode
avatar prompt archive
avatar metadata
avatar consistency evaluator
```

Image provider config exists from day one even if no provider is configured.

---

# 23. Origin Sequence

First setup creates:

```text
personality genome
behavior preferences
truth/risk preferences
avatar genome
locked traits
starting type
starter moves
birth certificate
first avatar prompt/image
```

Setup depth:

```text
Fast Birth = ~10 questions
Standard Origin = ~25 questions, default
Deep Bond = optional from dashboard
```

Do not block first use behind 60–100 questions.

## 23.1 Required Questionnaire Areas

```text
primary purpose
direct vs gentle
serious vs playful
concise vs detailed
cautious vs bold
logical vs creative
independent vs asks first
skeptical vs encouraging
fast vs thorough
uncertainty policy
bad idea response
creature base
visual vibe
color palette
body shape
hands
feet
eyes
mouth
signature mark
style lock
name
relationship mode
starter move preference
```

## 23.2 Birth Certificate

Permanent, never overwritten.

Includes:

```text
name
species
born date
starting type
nature
starter moves
original form
locked visual traits
creator preferences
first avatar image path
```

---

# 24. Evolution System

Evolution requires evidence, not XP alone.

Readiness considers:

```text
XP
level
task success consistency
truth score
hallucination rate
skill mastery
knowledge growth
Brain health
duplicate rate
stale skill rate
days alive
domain badges
Golden Eval Suite performance
```

Example gates:

| Stage      | Requirement                        |
| ---------- | ---------------------------------- |
| Hatchling  | Created                            |
| Trained    | 1,000 XP + 20 passed tasks         |
| Specialist | 5,000 XP + 1 domain badge          |
| Veteran    | 20,000 XP + 10 mastered skills     |
| Elite      | 50,000 XP + low hallucination rate |
| Legendary  | 100,000 XP + long-term reliability |

Evolution effects:

```text
avatar genome mutation
full avatar regeneration
skill audit
Brain health review
memory compression
move slot increase
badge review
benchmark tier unlock
audit ledger event
```

Mentor/offspring mechanics are part of the full AgentMon architecture but disabled until multi-AgentMon support exists. Schema boundaries should not block this later, but single-AgentMon remains initial operating mode.

---

# 25. Domain Types and Badges

Types:

```text
Code
Research
Legal-Adjacent
Finance
Fabrication
Design
Automation
Health-Info
Writing
Debugging
Strategy
Memory
Security
```

Badge requirements:

```text
10+ tasks in domain
average score >= 85
hallucination rate below threshold
at least 2 useful mastered skills
Golden Eval Suite domain checks pass
```

---

# 26. Dashboard UI

## 26.1 Visual Direction

Style name:

```text
Neo-Pixel Monster OS
```

Meaning:

```text
modern monster-battler menu logic
modern Pokémon-style inspiration without copying assets
2026 polished pixel feel
slightly retro
not 1990s pixelated
high-DPI pixel accents
rounded translucent panels
animated XP bars
move cards
domain badges
full-body AgentMon display
graph panels
clean typography
smooth motion
local AI control panel density
```

Avoid:

```text
official Pokémon assets
official fonts
Poké Ball icons
official type icons
exact menu layouts
tiny unreadable 8-bit fonts
CRT blur
muddy palettes
old RPG Maker look
```

## 26.2 Required Pages

All pages are core architecture from first launch.

```text
Home
Battle Console
Agent Summary
Moves
Knowledge Dex
Unknown Quests
Brain Map
Codebase Graph
Evolution Lab
Avatar Studio
Provider Lab
Audit Ledger
Settings
Backup/Restore
Permissions
Golden Eval Suite
```

Initial implementation may be minimal, but each route/page/service boundary must exist.

## 26.3 Brain Map Constraints

Do not render the full graph by default.

Required scoped views:

```text
current task neighborhood
skill graph
unknown graph
knowledge cluster
evolution trail
codebase module graph
provider graph
stale-node report
duplicate-cluster view
conflict view
avatar lineage view
```

Required graph controls:

```text
max visible nodes
pagination
semantic filters
cluster collapsing
layout caching
no continuous force layout by default
node detail drawer
search
confidence filter
domain filter
date filter
status filter
```

---

# 27. Provider Lab

Must show:

```text
chat provider status
evaluator provider status
truth auditor provider status
embedding provider status
image provider status
model names
structured output mode
last successful call
last failure
average latency
failure rate
schema failure rate
fallback usage
tokens used
estimated cloud cost
embedding dimension
embedded node count
stale embedding count
reindex progress
capability test history
```

Example:

```text
Embeddings: LM Studio Local
Model: text-embedding-nomic-embed-text-v1.5
Status: Connected
Vector Dimension: 768
Embedded Nodes: 1,284
Stale Nodes: 12
Queue: Idle
```

---

# 28. Backup, Export, Restore, and Recovery

Required from first commit.

Minimum MVP:

```text
manual export
manual restore
snapshot folder
SQLite dump
KuzuDB folder backup
avatar export
prompt export
skill YAML export
JSONL event export
backup manifest
```

Later implementation may add scheduling, but the service boundary exists immediately.

Recovery states:

```text
snapshot
rollback
safe mode
brain repair
skill quarantine
provider reset
rebirth from birth certificate
```

Rebirth means:

```text
reset operational growth while preserving original identity/birth certificate/avatar seed if requested
```

---

# 29. Testing Requirements

Required from first commit:

```text
provider config test
provider capability test
LM Studio embedding test
structured-output validation test
invalid JSON handling test
XP ledger append-only test
no direct agent XP write test
skill duplicate test
skill tombstone test
skill archival test
graph node creation test
KuzuDB graph traversal test
embedding dimension mismatch test
embedding model-change staleness test
prompt injection fixture test
permission denial test
truth auditor hallucination test
Golden Eval Suite calibration test
avatar locked-trait preservation test
avatar consistency evaluator test
evolution gate test
backup/export/restore test
Operator UI route test
Brain Map scoped-render test
codebase indexer test
```

Feature work is not done unless relevant tests exist.

---

# 30. Implementation Defaults

These defaults remove ambiguity.

| Decision            | Default                                                                |
| ------------------- | ---------------------------------------------------------------------- |
| Distribution        | Personal/local-first app, designed so it can later be packaged cleanly |
| Platforms           | Windows + Linux path abstraction from start                            |
| Frontend            | Next.js/React                                                          |
| Backend             | Python FastAPI                                                         |
| Transactional DB    | SQLite                                                                 |
| Brain graph         | KuzuDB from day one                                                    |
| Embeddings          | Local LM Studio embeddings                                             |
| Main agent model    | Configurable local/cloud                                               |
| Evaluator model     | Strongest configured model; cloud allowed                              |
| Truth auditor model | Strongest configured model; cloud allowed                              |
| Image generation    | Prompt-only/manual upload minimum; provider boundary from day one      |
| Research web access | Permission-scoped, off until configured                                |
| Skills              | Declarative-only in MVP                                                |
| Shell execution     | Off by default                                                         |
| Multi-AgentMon      | Schema-aware, but single AgentMon initial mode                         |
| Default UI          | Monster UI with Operator UI toggle                                     |

---

# 31. Implementation Plan

This plan does not treat core systems as optional. It phases depth, not existence.

## Phase 0 — Foundation Skeleton

Deliver:

```text
repo structure
FastAPI app
Next.js app
SQLite connection
KuzuDB connection
config system
provider config model
structured schema registry
permissions model
audit logger
all dashboard routes as shells
all core service boundaries
test harness
```

## Phase 1 — Smallest Complete AgentMon Architecture

Deliver:

```text
provider setup wizard
chat provider capability tests
LM Studio embedding setup/test
image provider/prompt-only setup
Origin Sequence
personality genome
avatar genome
birth certificate
avatar prompt generation
manual avatar upload
Main Agent
Task Evaluator
Truth Auditor
Unknown Extractor
XP ledger
KuzuDB Brain node/edge writes
Brain Map scoped shell
Codebase Graph initial indexer
Knowledge Dex initial view
Moves initial view
Provider Lab
Audit Ledger
Backup/export/restore manual
Golden Eval Suite seed
Operator UI toggle
permission checks
prompt-injection guard baseline
```

## Phase 2 — Learning and Skill Depth

Deliver:

```text
Research Agent
Research Evaluator
Skillsmith Agent
Skill Evaluator
Duplicate Skill Auditor
Librarian Agent
skill probation
skill mastery
skill dormancy/archive
tombstones
semantic duplicate detection
knowledge conflict detection
Graph Curator
Graph Deduper
Graph Pruner
Graph Health Evaluator
natural-language Brain query baseline
```

## Phase 3 — Evolution and Avatar Depth

Deliver:

```text
Evolution Evaluator
evolution readiness model
domain badges
avatar consistency evaluator
avatar lineage view
full evolution event flow
avatar genome mutation
manual/avatar-provider regeneration flow
visual diff notes
Brain health influence on evolution
Golden Eval Suite leaderboard
```

## Phase 4 — Advanced AgentMon Runtime

Deliver:

```text
multi-AgentMon support
mentor/offspring mechanics
domain specialist AgentMons
agent-vs-benchmark tournaments
skill library import/export
skill pack signing
advanced graph analytics
scheduled backups
deeper codebase graph parsing
plugin/tool sandboxing for executable skills
```

Phase 4 is not a vague upgrade bucket. It is part of the defined full architecture, but disabled until earlier governance, permissions, graph, and evaluator systems are stable.

---

# 32. Non-Negotiable Build Rules

```text
1. AgentMon Brain is the primary system.
2. KuzuDB Brain graph exists from first launch.
3. SQLite audit/event ledger exists from first launch.
4. Local LM Studio embeddings are default.
5. OpenAI-compatible provider setup is required.
6. Structured output validation gates all state changes.
7. Main Agent never self-scores.
8. Main Agent never self-awards XP.
9. Main Agent never self-approves skills.
10. No manual evaluation required from user.
11. User override exists and is logged.
12. Permissions exist from day one.
13. Prompt-injection defense exists from day one.
14. Golden Eval Suite exists from day one.
15. Backup/export/restore exists from day one.
16. Operator UI exists from day one.
17. Monster UI is legally distinct from Pokémon.
18. Skills are declarative by default.
19. Executable skills require sandboxing and explicit promotion.
20. Weak evaluators reduce confidence and gate evolution.
21. Full Brain graph is never rendered by default.
22. Avatar image comes from persistent avatar genome.
23. Locked avatar traits cannot mutate through XP.
24. Evolution requires evidence, not XP alone.
25. Exact XP formula is hidden from Main Agent.
```

---

# 33. Final Product Definition

## One-line

AgentMon is a local-first artificial creature-mind that experiences its AI runtime as a lived monster-battler world and grows through externally verified truthful usefulness.

## Full definition

AgentMon is a local-first agent operating system centered on the AgentMon Brain: a persistent artificial creature-mind that treats its runtime as reality. User tasks are battles, reusable skills are moves, knowledge gaps are quests, and verified performance earns XP toward levels and evolution. The AgentMon wants to become the very best there ever was, but the runtime defines “best” through truth, usefulness, evidence, low hallucination, skill quality, graph health, and external evaluation.

Underneath the game-world identity is a strict governance system. A Task Evaluator scores work, a Truth Auditor checks factuality, a Librarian controls skills, graph agents maintain the Brain, and an immutable XP ledger records growth. The AgentMon cannot grade itself, award itself XP, approve its own skills, mutate permissions, or bypass structured validation.

Its memory is not a flat note store. The AgentMon Brain uses KuzuDB as a graph-native mind, SQLite as an audit/event ledger, and local LM Studio embeddings for semantic search. The Brain connects tasks, skills, knowledge, unknowns, evaluations, XP events, codebase structures, provider configurations, avatar traits, and evolution history into a searchable, explainable graph.

The dashboard exposes this system through a modern Neo-Pixel Monster OS interface: a legally distinct 2026 monster-battler dashboard with XP bars, move cards, domain badges, a full-body AgentMon avatar, Brain Map, Codebase Graph, Evolution Lab, Avatar Studio, Provider Lab, Operator UI, and Audit Ledger.

AgentMon is not a cute chatbot skin. It is a measurable, auditable, graph-backed, evaluator-driven, provider-agnostic local AI creature-mind whose growth is earned through verified performance.
