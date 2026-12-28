"""Give every public repository of git.splent.io its copy on GitHub.

git.splent.io is the source of truth. For each public repository of the
organisation without a push mirror to GitHub this creates the GitHub
repository, the push mirror over SSH and the deploy key the mirror writes with.
From then on the forge pushes every commit by itself.

It never deletes or overwrites: a GitHub repository with the same name that
this script did not create is reported and left alone.

    FORGE_MIRROR_TOKEN=... GH_MIRROR_TOKEN=... python mirror.py [--dry-run]
"""

import json
import os
import sys
import time
import urllib.error
import urllib.request

ORG = "splent-io"
FORGE = "https://git.splent.io"
FORGE_API = f"{FORGE}/api/v1"
GITHUB_API = "https://api.github.com"
KEY_TITLE = "git.splent.io mirror"
# A brake: a mistake in the listing cannot publish dozens of repositories.
MAX_NEW = 10


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(f"HTTP {status}: {message}")
        self.status = status


def call(base, token, method, path, body=None):
    headers = {"Accept": "application/json", "User-Agent": "splent-github-mirror"}
    if token:
        headers["Authorization"] = f"token {token}"
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(
        base + path, data=data, method=method, headers=headers
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read()
    except urllib.error.HTTPError as error:
        raise ApiError(error.code, error.read().decode("utf-8", "replace")[:300])
    return json.loads(raw) if raw else None


class Mirror:
    def __init__(self, forge, github, dry_run=False, wait=time.sleep, say=print):
        self.forge = forge
        self.github = github
        self.dry_run = dry_run
        self.wait = wait
        self.say = say
        self.problems = []

    def pages(self, api, path):
        items, page = [], 1
        while batch := api("GET", f"{path}&page={page}"):
            items += batch
            page += 1
        return items

    def problem(self, name, text):
        self.problems.append(name)
        self.say(f"PROBLEM {name}: {text}")

    def mirror_of(self, name):
        target = f"github.com/{ORG}/{name}.git".lower()
        for mirror in self.forge("GET", f"/repos/{ORG}/{name}/push_mirrors") or []:
            if mirror["remote_address"].lower().endswith(target):
                return mirror
        return None

    def github_repo(self, name):
        try:
            return self.github("GET", f"/repos/{ORG}/{name}")
        except ApiError as error:
            if error.status == 404:
                return None
            raise

    def add(self, repo):
        name, home = repo["name"], f"{FORGE}/{ORG}/{repo['name']}"
        existing = self.github_repo(name)
        # The homepage marks the ones this script made in a run that stopped
        # halfway, which it may finish.
        if existing and existing.get("homepage") != home:
            self.problem(name, "already on GitHub and not made here, left alone")
            return
        if self.dry_run:
            self.say(f"would mirror {name}")
            return
        if not existing:
            self.github(
                "POST",
                f"/orgs/{ORG}/repos",
                {
                    "name": name,
                    "description": repo.get("description") or "",
                    "homepage": home,
                    "private": False,
                    "has_issues": False,
                    "has_projects": False,
                    "has_wiki": False,
                },
            )
        mirror = self.forge(
            "POST",
            f"/repos/{ORG}/{name}/push_mirrors",
            {
                "remote_address": f"ssh://git@github.com/{ORG}/{name}.git",
                "use_ssh": True,
                "sync_on_commit": True,
                "interval": "8h0m0s",
            },
        )
        try:
            self.github(
                "POST",
                f"/repos/{ORG}/{name}/keys",
                {"title": KEY_TITLE, "key": mirror["public_key"], "read_only": False},
            )
        except (ApiError, KeyError):
            # Without its key the mirror would only fail, and the next run
            # would take it for a finished one.
            self.forge(
                "DELETE", f"/repos/{ORG}/{name}/push_mirrors/{mirror['remote_name']}"
            )
            raise
        self.forge("POST", f"/repos/{ORG}/{name}/push_mirrors-sync")
        self.say(f"mirrored {name}")
        self.set_default_branch(name, repo["default_branch"])

    def set_default_branch(self, name, branch):
        """GitHub takes the first branch it receives as the default one."""
        for _ in range(12):
            self.wait(5)
            try:
                self.github("GET", f"/repos/{ORG}/{name}/branches/{branch}")
            except ApiError as error:
                if error.status in (404, 409):
                    continue
                raise
            self.github("PATCH", f"/repos/{ORG}/{name}", {"default_branch": branch})
            return
        self.problem(name, f"branch {branch} has not reached GitHub yet")

    def run(self):
        repos = self.pages(self.forge, f"/orgs/{ORG}/repos?limit=50")
        public = [r for r in repos if not r["private"] and not r.get("internal")]
        pending = []
        for repo in public:
            if repo["empty"] or repo["archived"]:
                continue
            try:
                mirror = self.mirror_of(repo["name"])
            except ApiError as error:
                self.problem(repo["name"], error)
                continue
            if mirror is None:
                pending.append(repo)
            elif mirror.get("last_error"):
                self.problem(repo["name"], f"last sync failed, {mirror['last_error']}")
        for repo in pending[:MAX_NEW]:
            try:
                self.add(repo)
            except ApiError as error:
                self.problem(repo["name"], error)
        if len(pending) > MAX_NEW:
            self.say(f"{len(pending) - MAX_NEW} more wait for the next run")

        on_github = self.pages(
            self.github, f"/orgs/{ORG}/repos?type=public&per_page=100"
        )
        names = {r["name"].lower() for r in public}
        for repo in on_github:
            if repo["name"].lower() not in names:
                self.problem(repo["name"], "public on GitHub but not on the forge")
        self.say(f"{len(public)} public repositories, {len(self.problems)} problems")
        return 1 if self.problems else 0


def main():
    tokens = [os.environ.get(n) for n in ("FORGE_MIRROR_TOKEN", "GH_MIRROR_TOKEN")]
    if not all(tokens):
        print("FORGE_MIRROR_TOKEN and GH_MIRROR_TOKEN are both needed")
        return 2
    forge = lambda *a: call(FORGE_API, tokens[0], *a)  # noqa: E731
    github = lambda *a: call(GITHUB_API, tokens[1], *a)  # noqa: E731
    return Mirror(forge, github, "--dry-run" in sys.argv).run()


if __name__ == "__main__":
    sys.exit(main())
