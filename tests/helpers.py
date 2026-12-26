"""A small made-up crawl for tests that need a whole store."""

import json

from skill_receipts.store import Store


def text(name, description, body="Do the work step by step and check it."):
    return f"---\nname: {name}\ndescription: {description}\n---\n{body}\n"


class World:
    """Collects repositories and files, and writes them the way the crawler does."""

    def __init__(self, folder):
        self.store = Store(folder / "crawl.sqlite")
        self._hashes = {}

    def sha(self, content):
        known = self._hashes.setdefault(content, f"{len(self._hashes):040x}")
        self.store.put_blobs([(known, content)])
        return known

    def repo(self, name, files, *, stars=100, verified=False, person=False, about=None, topics=(), created="2026-01-02T00:00:00Z"):
        owner = name.split("/")[0]
        kind = {"__typename": "User", "login": owner, "name": owner.title()} if person else {
            "__typename": "Organization", "login": owner, "name": owner.title(), "isVerified": verified,
        }  # fmt: skip
        self.store.put_meta(
            name,
            {
                "nameWithOwner": name, "stargazerCount": stars, "isArchived": False, "isFork": False, "isPrivate": False,
                "createdAt": created, "pushedAt": "2026-05-06T00:00:00Z", "licenseInfo": {"spdxId": "MIT"}, "owner": kind, "description": about,
                "repositoryTopics": {"nodes": [{"topic": {"name": topic}} for topic in topics]},
                "defaultBranchRef": {"name": "main", "target": {"oid": "f" * 40}},
            },
        )  # fmt: skip
        rows = [[path, self.sha(content), len(content), 0] for path, content in files.items()]
        self.store.put_tree(name, "f" * 40, rows)

    def benchmark(self, without, with_, skill=None):
        runs = [
            {"eval_id": 1, "configuration": "with_skill", "result": {"pass_rate": with_}},
            {"eval_id": 1, "configuration": "without_skill", "result": {"pass_rate": without}},
        ]
        return json.dumps({"metadata": {"skill_name": skill} if skill else {}, "runs": runs})
