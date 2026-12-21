"""GitHub REST API client for PR file retrieval and idempotent comment publishing."""

import base64
import binascii
from dataclasses import dataclass
from typing import Any

import httpx


@dataclass
class PRChangedFile:
    filename: str
    status: str
    additions: int
    deletions: int
    patch: str | None = None
    content: str | None = None


class GitHubClient:
    """Thin httpx wrapper over GitHub REST v3 with injectable transport for testing."""

    def __init__(
        self,
        *,
        token: str = "",
        base_url: str = "https://api.github.com",
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.token = token
        self.base_url = base_url.rstrip("/")
        self.transport = transport

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        return headers

    def _client(self) -> httpx.Client:
        return httpx.Client(
            base_url=self.base_url,
            headers=self._headers(),
            timeout=20.0,
            transport=self.transport,
        )

    @staticmethod
    def _paginate_list(
        client: httpx.Client,
        path: str,
        *,
        per_page: int = 100,
        max_pages: int = 30,
    ) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        page = 1
        next_url: str = path
        next_params: dict[str, Any] | None = {"per_page": per_page, "page": page}

        for _ in range(max_pages):
            resp = client.get(next_url, params=next_params)
            resp.raise_for_status()
            page_items = resp.json()
            if not isinstance(page_items, list) or not page_items:
                break
            items.extend(page_items)

            next_link = resp.links.get("next")
            if next_link and next_link.get("url"):
                next_url = next_link["url"]
                next_params = None
            elif any(k.lower() == "link" for k in resp.headers) or len(page_items) < per_page:
                break
            else:
                page += 1
                next_url = path
                next_params = {"per_page": per_page, "page": page}

        return items

    def get_pull_request(self, *, repo_full_name: str, pr_number: int) -> dict[str, Any]:
        """Fetch pull request metadata including the actual head commit SHA."""
        with self._client() as client:
            resp = client.get(f"/repos/{repo_full_name}/pulls/{pr_number}")
            resp.raise_for_status()
            data = resp.json()
            return data if isinstance(data, dict) else {}

    def list_pull_request_files(
        self,
        *,
        repo_full_name: str,
        pr_number: int,
        head_sha: str,
    ) -> list[PRChangedFile]:
        """Fetch all paginated changed files on a PR and retrieve Python file contents."""
        with self._client() as client:
            items = self._paginate_list(
                client,
                f"/repos/{repo_full_name}/pulls/{pr_number}/files",
            )

            results: list[PRChangedFile] = []
            for item in items:
                filename = str(item.get("filename") or "")
                status = str(item.get("status") or "modified")
                content: str | None = None
                if status != "removed" and filename.endswith(".py"):
                    content = self._fetch_file_content(client, repo_full_name, filename, head_sha)
                results.append(
                    PRChangedFile(
                        filename=filename,
                        status=status,
                        additions=int(item.get("additions") or 0),
                        deletions=int(item.get("deletions") or 0),
                        patch=item.get("patch"),
                        content=content,
                    )
                )
            return results

    @staticmethod
    def _fetch_file_content(
        client: httpx.Client,
        repo_full_name: str,
        file_path: str,
        ref: str,
    ) -> str | None:
        resp = client.get(
            f"/repos/{repo_full_name}/contents/{file_path}",
            params={"ref": ref},
        )
        if resp.status_code != 200:
            return None
        data = resp.json()
        raw_b64 = data.get("content")
        if not isinstance(raw_b64, str):
            return None
        try:
            return base64.b64decode(raw_b64).decode("utf-8", errors="replace")
        except (ValueError, binascii.Error):
            return None

    def list_issue_comments(self, *, repo_full_name: str, pr_number: int) -> list[dict[str, Any]]:
        with self._client() as client:
            return self._paginate_list(
                client,
                f"/repos/{repo_full_name}/issues/{pr_number}/comments",
            )

    def post_issue_comment(self, *, repo_full_name: str, pr_number: int, body: str) -> dict[str, Any]:
        with self._client() as client:
            resp = client.post(
                f"/repos/{repo_full_name}/issues/{pr_number}/comments",
                json={"body": body},
            )
            resp.raise_for_status()
            return resp.json()

    def create_pull_review(
        self,
        *,
        repo_full_name: str,
        pr_number: int,
        commit_id: str,
        body: str,
        comments: list[dict[str, Any]],
    ) -> dict[str, Any]:
        with self._client() as client:
            resp = client.post(
                f"/repos/{repo_full_name}/pulls/{pr_number}/reviews",
                json={
                    "commit_id": commit_id,
                    "event": "COMMENT",
                    "body": body,
                    "comments": comments,
                },
            )
            resp.raise_for_status()
            return resp.json()
