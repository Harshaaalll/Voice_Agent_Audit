# The live site is broken: how to go back

Site: https://voice-agent-audit-y1g9.vercel.app. Vercel builds it from `main`, folder `web/`.

## 1. See what is wrong

```bash
python scripts/check_live_site.py
```

It needs only Python 3.12. Exit code 0 = all good, 1 = something is wrong, 2 = the check could not start.
The same check runs every day on GitHub (Actions, `live-check`). GitHub sends a mail when it fails.

## 2. Go back

**Fast way, by hand (nothing is built again):**
1. Vercel → project `voice-agent-audit-y1g9` → Deployments.
2. Open the last deployment that was good → menu (three dots) → **Instant Rollback**. (On the free plan only the one just before
   the current one can be chosen; otherwise use the normal way.)
3. After this, Vercel does not put new pushes live by itself. When `main` is fixed, open its new deployment and choose
   **Promote to Production**. That also turns automatic updates on again.

**Normal way, with git (also do this after the fast way, so that `main` is good again):**

```bash
git switch main && git pull
git log --oneline -5          # find the bad commit
git revert <commit>           # makes a new commit that undoes it; for a merge commit add: -m 1
git push
```

Vercel then builds `main` again. Wait until the deployment says Ready. Never use `reset` or a forced push on `main`.

## 3. Check again

Run step 1 again, then open the site on a phone. If only the safety headers are "not the one in web/vercel.json", your copy of
the repo and the live site are at different versions: `git pull` first.

## What does not go back

- **Answers and settings in a visitor's browser.** The answers given on `/label` are only in that phone's browser. A rollback does not
  delete or change them, but an older version may not be able to show them. Send or download them first. Never change the site's
  address or the storage key while somebody is labelling.
- Files people already downloaded, and what GitHub already sent.

Last practised: 29 December 2026, the git way, on a local copy of the site (bad robots.txt and a loosened policy, check failed, `git revert`,
check all good; 40 s). Not practised yet: Vercel's Instant Rollback.
