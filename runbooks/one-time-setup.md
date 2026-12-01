# One-time setup

Without this, nothing breaks: the update pull requests are opened with the workflow's own token
and say what to do by hand, as before. With it, releases need no one.

## For the organization (once)

1. **Install the App on the wheel repositories.** In the organization's settings, under
   *GitHub Apps*, configure **cpp-linter-publisher** and add each wheel repository (or choose *All
   repositories*, so new ones need no step). It needs the repository permissions *Contents: read
   and write* and *Pull requests: read and write*.
2. **Share its credentials with them.** Under *Secrets and variables → Actions*, move the App's
   client ID and private key from cpp-linter-rs to the organization:
   - variable `RELEASE_APP_CLIENT_ID`
   - secret `RELEASE_APP_PRIVATE_KEY`

   Give both access to the wheel repositories and cpp-linter-rs, then delete the copies in
   cpp-linter-rs.

## For each wheel repository

3. **Allow auto-merge.** *Settings → General → Pull Requests*: check *Allow auto-merge* and
   *Automatically delete head branches*.
4. **Require the tests before a merge.** *Settings → Rules → Rulesets*, the `default-branch` ruleset:
   add *Require status checks to pass* with the check **wheels / All wheels pass** (the last job
   of `binary-wheels.yml`; it fails unless every build and test job passed). Without a required
   check, the App does not turn on auto-merge, because the pull request would merge before its CI
   ran; the update pull request then waits for a person to merge it.
5. **Trusted publishers on PyPI and TestPyPI**, see [new-wheel.md](new-wheel.md#3-pypi).

## Check it

Run **Automation** by hand (*Actions → Automation → Run workflow*). Its *update* job prints
whether the tool is up to date; on a new version it opens the pull request as
`cpp-linter-publisher[bot]` and the log shows `auto-merge` turned on.
