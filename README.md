# splent_github_mirror

[git.splent.io](https://git.splent.io/splent-io) is where SPLENT is developed. [github.com/splent-io](https://github.com/splent-io) holds a read-only copy of every public repository.

Every hour this repository looks for public repositories without a copy and creates it, with a push mirror over SSH and a deploy key of its own. The forge then pushes each commit by itself. Private, empty and archived repositories are left out, nothing is ever deleted, and a GitHub repository that was not made here is reported instead of overwritten.

It needs two secrets:

| Secret | Permissions |
|---|---|
| `FORGE_MIRROR_TOKEN` | Token of git.splent.io with `write:repository`, from an administrator of the organisation |
| `GH_MIRROR_TOKEN` | Fine-grained GitHub token owned by `splent-io`, for all repositories, with Administration in read and write |

To rehearse a run without changing anything, `python mirror.py --dry-run` with both in the environment.
