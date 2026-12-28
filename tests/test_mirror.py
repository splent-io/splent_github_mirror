import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from mirror import FORGE, MAX_NEW, ORG, ApiError, Mirror  # noqa: E402


def repo(name, **kw):
    base = dict(private=False, empty=False, archived=False, default_branch="main")
    return {"name": name, "description": "d", **base, **kw}


class World:
    """Both servers, in memory."""

    def __init__(self, repos, mirrored=(), github=None, key_fails=False):
        self.repos, self.key_fails, self.writes = repos, key_fails, []
        self.mirrors = {n: [self.entry(n)] for n in mirrored}
        self.gh = {n: {"name": n, "homepage": self.home(n)} for n in mirrored}
        self.gh.update(github or {})

    home = staticmethod(lambda n: f"{FORGE}/{ORG}/{n}")

    @staticmethod
    def entry(n):
        address = f"ssh://git@github.com/{ORG}/{n}.git"
        return dict(
            remote_address=address, remote_name="m1", public_key="k", last_error=""
        )

    def forge(self, method, path, body=None):
        if method != "GET":
            self.writes.append((method, path))
        if path.startswith("/orgs/"):
            return self.repos if path.endswith("&page=1") else []
        name = path.split("/")[3]
        if path.endswith("push_mirrors") and method == "GET":
            return self.mirrors.get(name, [])
        if path.endswith("push_mirrors"):
            self.mirrors[name] = [self.entry(name)]
            return self.mirrors[name][0]
        if method == "DELETE":
            self.mirrors.pop(name)

    def github(self, method, path, body=None):
        if method != "GET":
            self.writes.append((method, path))
        if path.startswith("/orgs/"):
            if method == "POST":
                self.gh[body["name"]] = body
                return body
            return list(self.gh.values()) if path.endswith("&page=1") else []
        name = path.split("/")[3]
        if path.endswith("/keys") and self.key_fails:
            raise ApiError(403, "no")
        if name not in self.gh:
            raise ApiError(404, "Not Found")
        return self.gh[name]


def run(world, **kw):
    mirror = Mirror(
        world.forge, world.github, wait=lambda s: None, say=lambda *a: None, **kw
    )
    return mirror.run(), mirror.problems


def test_a_new_public_repository_gets_its_copy():
    world = World([repo("old"), repo("new")], mirrored=["old"])
    assert run(world) == (0, [])
    assert "new" in world.mirrors and world.gh["new"]["private"] is False
    world.writes.clear()
    assert run(world) == (0, [])
    assert world.writes == []


def test_private_empty_and_archived_ones_are_left_out():
    world = World(
        [repo("a", private=True), repo("b", empty=True), repo("c", archived=True)]
    )
    assert run(world) == (0, [])
    assert world.writes == []


def test_a_repository_made_by_somebody_on_github_is_not_touched():
    world = World([repo("x")], github={"x": {"name": "x", "homepage": ""}})
    assert run(world) == (1, ["x"])
    assert world.writes == []


def test_a_mirror_without_its_key_is_undone_and_finished_later():
    world = World([repo("x")], key_fails=True)
    assert run(world) == (1, ["x"])
    assert "x" not in world.mirrors
    world.key_fails = False
    assert run(world) == (0, [])
    assert "x" in world.mirrors


def test_a_copy_of_a_repository_no_longer_public_is_reported():
    world = World([repo("x", private=True)], github={"x": {"name": "x"}})
    assert run(world) == (1, ["x"])


def test_a_run_never_creates_more_than_the_brake_allows():
    world = World([repo(f"r{i}") for i in range(MAX_NEW + 5)])
    run(world)
    assert len(world.gh) == MAX_NEW


def test_a_rehearsal_writes_nothing():
    world = World([repo("x")])
    assert run(world, dry_run=True) == (0, [])
    assert world.writes == []
