# Keeping the fork in step with upstream

## Automatic check

The **Sync with upstream** workflow runs every Monday. If the original project has new commits, it merges them into the `sync/upstream` branch, runs the tests and opens a pull request. You decide whether to merge it.

It fails, and GitHub emails you, when the changes conflict with this fork or GitHub refuses the push. Merge locally in that case.

GitHub switches scheduled workflows off after 60 days without activity in the repository. Re-enable it on the **Actions** tab.

## Merge locally

```bash
git remote add upstream https://github.com/jens-duttke/usage-monitor-for-claude.git   # once
git switch main && git pull
git fetch upstream
git merge upstream/main
python -m unittest discover -s tests
git push
```

Merge, never rebase: the fork's history is public.

## Releasing

Push a tag to build Windows and macOS and publish both:

```bash
git tag v2.2.0
git push origin v2.2.0
```

If the Apple Silicon job fails with "not acquired by Runner", open the run later and choose **Re-run failed jobs**. Its file is added to the same release.

## Keeping conflicts small

macOS code lives in its own files (`platforms/*_macos.py`, `platforms/macos.py`, `requirements-macos.txt`, `usage_monitor_for_claude_macos.spec`). Upstream files only carry the few lines that select them.
