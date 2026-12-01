# P0 — GitHub Synchronization and Branch Gate

This gate is mandatory before implementation.

## Verified repository state at task preparation

- Repository: `Judy-Github2003/observable-ai`
- Default branch: `main`
- Previous task branch: `research/nlp-knowledge-01`
- Expected previous task HEAD: `ccb8a63c801de567a1e50237599090e27e8613a1`
- NLP-KNOWLEDGE-01 PR: #4, open, head `research/nlp-knowledge-01`, base `codex/nlp-foundation-01-public`
- NLP-FOUNDATION-01 public PR: #3, open, head `codex/nlp-foundation-01-public`, base `main`
- Previous Foundation public head: `fe0fdf70c0ba71ee82a154f87df1b5860b41b2d0`
- `research/nlp-knowledge-01` was 2 commits ahead of `codex/nlp-foundation-01-public` and 0 commits behind when checked.

These are preparation-time observations. Recheck GitHub immediately before work; never assume they remain current.

## Start procedure

1. Inspect local repository root, `git status`, branch, HEAD, remotes, worktrees and recent commits.
2. Verify `research/nlp-knowledge-01` exists locally and its intended base / ancestry matches the current remote.
3. Verify PR #4 and PR #3 state, head SHA and base. Do not merge, close or retarget either PR automatically.
4. Verify the exact remote SHA with:
   `git ls-remote origin refs/heads/research/nlp-knowledge-01`
5. Preserve all dirty files and untracked local data. Never use `reset --hard`, `git clean`, force push, history rewrite or broad checkout.
6. Create `research/semantic-foundation-01` from the verified current `research/nlp-knowledge-01` HEAD, unless PR #4 has already been merged; if merged, base from the verified merge result and document the ancestry.
7. Record the base SHA and preflight in `evidence/GITHUB_PREFLIGHT.json`.

## End procedure

1. Commit only this task's research files and approved research-only code.
2. Push without force:
   `git push -u origin research/semantic-foundation-01`
3. Verify:
   `git ls-remote origin refs/heads/research/semantic-foundation-01`
4. The remote SHA must equal the intended local HEAD.
5. Open a scoped PR. If PR #4 remains open, use `research/nlp-knowledge-01` as the base so previous work is not duplicated. If PR #4 has merged, use its verified integration target.
6. Record PR URL, branch, local SHA, remote SHA, base SHA, changed-file count and any unpushed local state in `SYNC_RECEIPT.md`.
7. Do not merge automatically.

## Failure handling

If authentication, ancestry, dirty state, missing prior branch or data-integrity checks prevent safe work, stop before modifying project files and report the exact command and error. Do not claim synchronization without an exact remote SHA match.

## Large and restricted data

Do not commit raw corpora, private cohort files, full normalized JSONL, private answer keys, credentials or model API keys. Keep data local when required by source terms. Publish retrieval instructions, version pins, source IDs and checksums where permitted.
