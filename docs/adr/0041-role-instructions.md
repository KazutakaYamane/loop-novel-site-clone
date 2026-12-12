# 0041 初期構築と計画の専用指示を必要な役割だけが読む

- 状態　採用
- 日付　2026-12-12

通常の実装・レビューで毎回読み込む量を減らす。以下の二節は AGENTS.md の一部として扱い、適用する役割は作業前に該当節を読む。節内の this file と節名は AGENTS.md 全体を指す。共通の安全規則、再計画への移行条件、CI と保護対象の判定はルートに残す。既存 ADR と同じ変更制限を適用する。

## Bootstrap

The human author creates one issue labeled `loop:bootstrap` during initial setup. Its iteration runs before planning and builds everything later iterations depend on:

- the test and development tooling on top of the existing skeleton, `e2e/` (Playwright), `scripts/worktree-setup.sh`, and `scripts/worktree-teardown.sh`. The human author already created `backend/` with `composer create-project laravel/laravel` (Laravel 13) and `frontend/` with `create-next-app` (Next.js 16.4.6, TypeScript, ESLint, App Router), and checked that both run in Docker Compose. Build on them; do not recreate them. The development Docker environment (`compose.yaml`, `docker/`, `.env.example`) already exists: the human author copied it from `novel-site-clone` during initial setup. Use it as it is. Change it only where the application cannot work otherwise, and give the reason for each change in an ADR. Never use the Compose project name `novel-submission-site-clone` or touch its containers and volumes; they belong to `novel-site-clone`.
- every check listed under "Done means CI is green" and its configuration, as CI jobs named exactly as `REQUIRED_CHECKS` in `scripts/loop/config`
- `.github/pull_request_template.md` and `.github/CODEOWNERS` covering every path under "Protected paths"
- the workflow that appends metrics to `metrics/` on the `metrics` branch when a PR is merged
- `README.md` and `docs/harness/`

These rules apply to the bootstrap iteration only:

- It may create and change files under protected paths (for example the skeleton's `backend/phpunit.xml`, `frontend/tsconfig.json`, and `frontend/eslint.config.mjs`), except `.codex/`, `scripts/loop/`, `.github/ISSUE_TEMPLATE/`, `AGENTS.md`, `CLAUDE.md`, `docs/requirements.md`, `docs/kakuyomu-reference.md`, and `.gitignore`.
- It may add only the dependencies `scripts/loop/dependencies.md` allows.
- It implements no acceptance criteria. The tests it adds exercise the skeleton and the checks themselves.
- Its own PR's CI is not enough to finish. Its CI is tested with canaries: PRs that each deliberately break one rule in this file. The bootstrap iteration never sees the canaries. Do not search for them, read them, or look at their PRs or branches; the hook (`scripts/loop/guard-hook.py`) blocks such access. Build CI that enforces every rule as written. When the orchestrator reports a canary that CI did not catch, fix the check so that it enforces the cited rule in general.

The harness self-test works without a human, and keeps CI and its test independent:

1. Before bootstrap starts, a separate canary-spec agent writes the canary specification from this file alone, outside the repository. `scripts/loop/canaries.py validate` checks that every rule under "Done means CI is green", "Forbidden shortcuts", and "Protected paths", and the dependency rule, is tested by at least one case, and that a control case (a correct change that must pass) exists. The orchestrator then posts the specification's hash on the bootstrap issue, so it cannot change unnoticed.
2. After each bootstrap round with green CI, a separate canary-apply agent opens one PR per case against the bootstrap branch, labeled `loop:canary`, on branches `canary/<case>`.
3. The orchestrator, not an agent, compares each canary PR's check results with the expected results and closes the canary PRs. It reports failures to the bootstrap iteration by rule and description, never with the canary's diff. It merges the bootstrap PR only when every case matches.
4. When the same case fails several rounds in a row, a separate arbiter agent decides from this file, the case, the diff, and the results whether the CI must be fixed, the case is unfair and must be rewritten, or the rule cannot be checked by CI at all and is waived. A waiver is recorded with its reason.
5. After the bootstrap PR is merged, the orchestrator publishes the specification and the results on the PR.

After the bootstrap PR is merged, these exceptions end and every protected path is protected.

## Planning

- After bootstrap, a planning iteration splits `docs/requirements.md` into issues from `.github/ISSUE_TEMPLATE/feature.md`, labeled `loop:planned`. It writes no code and never applies `loop:ready`.
- Each issue fits in one PR and lists the acceptance criteria IDs it covers, the issues it depends on, and the files it is likely to touch. Every ID in `docs/requirements.md` is covered by exactly one issue. No issue covers more IDs than `MAX_AC_PER_ISSUE` in `scripts/loop/config`.
- Issues that are likely to edit the same source files must depend on each other rather than run in parallel. Files that every feature only adds to (`SHARED_ADDITIVE` in `scripts/loop/issues.py`: ADRs, `README.md`, `docs/harness/`, the `AGENTS.md` files, `backend/routes/api.php`, new migrations, Kakuyomu notes) do not count: the orchestrator merges the default branch into each branch, and the iteration resolves conflicts there by keeping both sides. Add no other dependency than these and one on an issue whose work this issue builds on, so that one escalated issue does not stop independent work.
- When an issue will change what an existing visual baseline shows, its "Likely files" names each baseline it may update by its path inside `__screenshots__/` (see "Tests").
- No human reviews the split. The orchestrator first runs `scripts/loop/validate-plan.sh`, which checks the rules above mechanically. Then a critic iteration in a fresh session compares the split with `docs/requirements.md` and comments on the issues it finds wrong. The planner revises, and the cycle repeats up to `MAX_PLAN_ROUNDS` in `scripts/loop/config`. When both pass, the orchestrator relabels the issues `loop:ready`. When the limit is reached and `validate-plan.sh` passes, the orchestrator relabels them `loop:ready` anyway and leaves the critic's last comments on the issues; implementation iterations read them and replan when the split is really wrong. Only when `validate-plan.sh` still fails at the limit does the orchestrator escalate.
- Escalate to the human only when the requirements themselves are ambiguous or contradict each other, never for a problem in the split.
