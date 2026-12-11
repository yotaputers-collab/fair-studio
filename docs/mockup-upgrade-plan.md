# FAIR Studio: plan to match the mock-ups

Date: 10 December 2026

## 1. What the mock-ups add

The mock-ups are one product story in eight screens:

| # | Screen | What it shows |
|---|---|---|
| 7 | Setup wizard | 6-step onboarding. Import an Excel workbook. "What the AI found" preview before anything is saved. |
| 5 | Scenario, step 2 | AI suggests risks to assess. Each one has an asset, an actor and a relevance score. A side panel gives the reason: your control gap, the regulator, overlap with the register. |
| 2 | Scenario, step 3 | Input table: your range, the AI range, a confidence pill and a "View basis" panel with sources, a gap and the method. Accept, edit or reject per factor. |
| 3 | Scenario, step 4 | Control table with TEF, vulnerability and loss reductions. Basis panel. A line that shows how controls combine. Accept, edit value, attach evidence. |
| 6 | Scenario, step 6 | Health checks: Fix, Warn and OK. Each problem has a fix button. Save draft or submit for review. |
| 1 | Dashboard | Portfolio KPIs, "Risks by exposure" table, loss exceedance curve with the appetite line, suggested next steps. |
| 4 | Agent workspace | Skills rail, chat with tool chips, basis and caveat blocks, pending approval card with a run trace. |
| 8 | Help & guides | Slide-over panel with search, guided tours and a plain-language glossary. |

The idea behind all of them: **every value carries its origin** (analyst, AI accepted, AI not yet reviewed), and the AI always shows its basis and its gaps.

## 2. Where the code is today

Already built and working:

- Monte Carlo engine, triangular default, controls, what-if cases, sensitivity.
- Multi-organisation, roles, login, sessions.
- Scenario versions, evidence library, control library, risk register.
- Submit for review and reviewer decision: API **and** a working UI in the risk register.
- AI: `/ai/status`, `/ai/settings`, `/ai/suggest`, `/ai/changes`, approve and reject, agent harness.
- Scenario estimate step has a generic "Ask the AI" panel. Controls step has one too.
- Control library can start from a NIST entry. NIST catalogue has 25 entries.
- Organisation context and assets pages exist.

Missing or different from the mock-ups:

- No 6-step wizard. The editor has 4 steps: Scenario, Estimate, Controls, Results.
- No origin badges and no per-factor confidence or basis panel.
- AI suggestions are a table below the form, not a column inside it.
- No AI risk suggestions ("Which risks should we assess?").
- No health checks and no review step in the editor.
- Dashboard has no "Risks by exposure" table, no suggested next steps, no wizard button.
- Agent workspace has no skills rail, no run trace and no pending approval card.
- No onboarding wizard and no workbook import. `openpyxl` is not a runtime dependency.
- "Reports" and "Help & guides" are placeholders in the sidebar.
- `scenario_inputs` stores `origin` and `confidence`, but the detail API does not read them back.

## 3. Rules for the whole build

1. The AI never saves a value. A person accepts or rejects every one. This is true today; keep it.
2. Every suggestion carries: range, confidence, sources, gap, method. If a field is missing, say "none found". Never show raw model output.
3. Health checks are code, not AI. The same inputs must always give the same checks.
4. One new migration per stage that needs one. Do not edit old migrations.
5. Each stage ends with: web build passes, tests pass, and a short manual check list.

## 4. Stages

**Status, 11 December 2026:** Stage 0 and Stages 2 to 9 are built. Stage 1 (the 6-step wizard shell in the editor)
remains open; the setup wizard and import from Stage 8 are a separate page. Stage 8 added migration 009
(`import_jobs`, `import_rows`). Stage 9 added the Reports page and the Help slide-over; it needs no migration. Stage 3
added migration 007 (`control_suggestions`, `scenario_control_evidence`, `scenario_controls.origin`). Stage 5 added
migration 008 (`risk_candidates`). Stage 1 (the 6-step wizard) is still open, so the Estimate and Controls steps live
in the existing editor. The editor now has 5 steps: Scenario, Estimate, Controls, Results, Review. Stage 7 added
`POST /agent/ask`, two read tools (`control.lookup`, `asset.insights`) and the rewritten Agent workspace. It needs no
migration.

### Stage 0: Baseline and demo data (size S, about 1 day)

Goal: a screen that looks like the mock-ups with data in it.

- Rebuild the containers: `docker compose up -d --build`.
- Put the sidebar in mock-up order: Dashboard, Context & assets, Scenarios, Risk register, Control library, Agent workspace, Reports, Org & users, Help & guides. Move Settings, AI settings and AI proposals under "Org & users" or a small "Admin" group.
- Show "Switch (N orgs)" in the organisation block.
- Add a seed script for a demo organisation: 4 scenarios, ~20 controls, one workbook-like register, appetite ₦50M.
- Check: every page loads with data; no page shows raw JSON.

Why first: every later screen needs scenarios, controls and runs to look right.

### Stage 1: Wizard shell, origin legend, review step (size M, about 3 days)

Goal: the 6-step frame the other screens sit in.

- Steps: 1 Context, 2 Scenario, 3 Estimate, 4 Controls, 5 Simulate, 6 Review.
- Step 1 reads the organisation context and assets, and asks for anything missing.
- Add the origin legend strip under the step bar.
- Move the existing Estimate and Controls content into steps 3 and 4 unchanged.
- Step 6 starts as: result summary card, "Save draft", "Submit for review". Wire submit to the existing `POST /scenarios/{id}/submit` endpoint, and show the review state.
- Check: a new scenario can be made, run, saved and sent for review from one page.

### Stage 2: Estimate step with suggestion columns (size L, about 4 days)

Goal: screen 2.

- Backend: store and return per-factor suggestions: `factor`, `min`, `likely`, `max`, `confidence`, `sources`, `gap`, `method`, `status`, `created_at`. New table `ai_suggestions` (migration 006).
- Extend `/ai/suggest` with `focus="inputs"` to return that shape. Keep the proposal tools so approval still applies.
- API: return `origin` and `confidence` in the scenario detail for each factor.
- Web: table with "Your range", "AI suggestion", confidence pill and a "View basis" drawer.
- Actions: Accept, "Accept all reviewed", "Ask AI to re-suggest", "Add my own data", per-factor Edit and Reject.
- The low-confidence note under the table comes from the lowest confidence in the table.
- Check: accept one factor and see origin change to "AI-suggested, accepted by you". Reject one and see it stay as analyst input.

### Stage 3: Controls step with reductions and basis (size L, about 4 days)

Goal: screen 3.

- Backend: return each linked control's proposed effects with basis (source standard, regulator, caveat) and its status. Reuse the control-effect prompt that exists.
- Web: table with Control, Status, TEF, Vuln, LM, Basis, as in the mock-up.
- Keep the combine line: `reduction = 1 - (1 - r1)(1 - r2) ...`, showing current and proposed.
- Actions: Accept, Edit value, Attach evidence. "Attach evidence" opens the evidence library and links a source to the control link.
- Check: accepting a control effect changes the simulated result; the combine line matches the engine.

### Stage 4: Executive dashboard (size M, about 3 days)

Goal: screen 1.

- Cards: total residual risk, P90/P95, appetite, appetite status.
- "Risks by exposure" table: scenario, inherent, residual, controls level, level pill. Rows open the scenario.
- Exceedance curve already exists. Add the appetite line and the caption text.
- "Suggested next steps" card: build from real data (unreviewed AI values, draft scenarios, controls not implemented). Each step has a link.
- "+ New scenario (wizard)" button in the header.
- Check: numbers on the dashboard match a single scenario run and the register.

### Stage 5: AI risk suggestions (size L, about 4 days)

Goal: screen 5.

- Backend: `POST /ai/suggest-risks`. Input: context, assets, existing register, control library. Output per candidate: name, asset, actor, relevance, control gap, regulator, overlap check, what the AI will fill, what it still needs. Use the existing NIST catalogue and `org_context`.
- New table `risk_candidates` (migration 008) with status `new`, `drafted`, `dismissed`.
- Web: step 2 shows the candidate list with checkboxes, the reason panel on the right, "Already in your register" with Re-assess, and "describe a risk in your own words" with Draft.
- Accepting a candidate creates a draft scenario with the four ranges filled and marked AI-unreviewed.
- Check: pick two candidates, draft both, and find them in the register as drafts.

### Stage 6: Health checks and review (size M, about 3 days)

Goal: screen 6.

- Backend: `GET /scenarios/{id}/health`. Deterministic checks:
  - AI values not reviewed (Fix)
  - Primary loss rests on one source (Fix)
  - Possible double counting between scenarios (Warn)
  - No cost entered for controls (Warn)
  - Ranges in order (OK)
  - Units consistent (OK)
  - Every control has a status (OK)
- Each Fix and Warn item carries an action: review now, for me (ask the AI), suggest costs.
- Web: check list with Fix, Warn and OK pills; "What this result means" card; "Ready to submit?" card with Save draft and Submit for review, disabled until Fix items are gone.
- Reviewer sees the frozen version and can approve, request changes or reject. This already exists; link it here.
- Check: a scenario with an unreviewed AI value cannot be submitted.

### Stage 7: Agent workspace (size M, about 3 days)

Goal: screen 4.

- Skills rail from `GET /skills`, grouped in plain words.
- Transcript with tool chips (`fair.simulate`, `control.lookup`, `asset.insights`).
- Basis block with a source line and a caveat line. Never raw JSON.
- Right column: pending approval card with Approve and Reject, then a run trace from the harness events.
- "Try asking" chips.
- Check: ask the MFA question from the mock-up and get a proposal, a basis and a trace.

### Stage 8: Onboarding and workbook import (size L to XL, about 5 to 6 days)

Goal: screen 7.

- 6-step setup with saved progress.
- Upload an `.xlsx` with `openpyxl` (make it a runtime dependency).
- Read sheets and map them: Executive_Dashboard to settings and appetite, Risk_Register to scenarios, SCN_01 to SCN_04 to scenario inputs, Control_Library to controls.
- Preview: what was found, what it becomes, status OK or Check, plus tidy-ups.
- Import only after "Import and continue". One transaction. Show a report of what was skipped and why.
- "Start fresh" path asks the AI for sector-typical scenarios.
- Check: import a copy of the workbook, then compare the counts with the sheets by hand.

### Stage 9: Help & guides and Reports (size M, about 3 days)

Goal: screens 8, and the empty Reports slot.

- Slide-over help panel: search, guided tours with time labels, plain-language glossary, "Ask the AI assistant", "Replay welcome wizard", "Contact support".
- Tooltips (?) on dashboard cards.
- Reports: one page that exports a PDF-ready summary per scenario and per portfolio. Start with HTML and print styles; add PDF later only if asked.
- Check: search finds glossary terms; the tour starts the wizard at step 1.

## 5. Order and dependencies

```
Stage 0  baseline + demo data
   |
Stage 1  wizard shell + review step
   |\
   | Stage 2  estimate suggestions
   | Stage 3  control suggestions
   | Stage 4  dashboard
   | Stage 5  AI risk suggestions   (needs 1)
   | Stage 6  health checks         (needs 2, 3)
   | Stage 7  agent workspace
   | Stage 8  onboarding + import   (needs 1, 2, 3)
   | Stage 9  help + reports
```

Stages 2 and 3 can run together. Stage 5 needs only Stage 1. Total: about 4 to 5 weeks for one developer.

## 6. Data changes in one place

| Migration | Table | Stage |
|---|---|---|
| 006 | `ai_suggestions` (range, confidence, sources, gap, method, status) | 2 |
| 007 | `control_suggestions`, `scenario_control_evidence`, `scenario_controls.origin` | 3 |
| 008 | `risk_candidates` | 5 |
| 009 | `import_jobs` and `import_rows` | 8 |

Health checks need no table. They are computed from existing data.

## 7. What to check by hand at the end

1. New scenario through all 6 steps, with the AI on, end to end.
2. Accept 2 factors and 1 control effect; confirm origins change and the run changes.
3. Submit for review as analyst, approve as reviewer, confirm the dashboard counts it.
4. Import a workbook, then open one imported scenario.
5. Ask the agent one question and approve its proposal.
6. Open Help and search "P90".

## 8. Known limits

- No model key and no Tavily key on this machine, so real AI replies must be checked on your environment.
- Your running containers are older than the files on disk. Rebuild before you judge any stage.
- Cost columns are empty in the sample workbook. Some mock-up rows (cost per control) will stay blank until you add costs.
