"""Download of a public GitHub repository as a ZIP (#31).

Only what talks to GitHub lives here, so the tests can replace ``requests`` and never touch the network.
The ZIP that comes back goes through the same treatment as an uploaded one (``DataSetService``), so the
limits against zip slip and zip bomb are the ones of #30.

The host is fixed (``codeload.github.com`` and ``api.github.com``): the user only chooses the owner, the
repository and the branch, never the address, so the server cannot be pointed at other hosts (SSRF).
"""

import re
import time
from dataclasses import dataclass
from urllib.parse import unquote, urlparse

import requests

# What the server downloads at most: a repository is bigger than the CSV files it holds. The ZIP
# treatment applies its own limits to what is read from it afterwards.
MAX_GITHUB_ZIP_SIZE = 50 * 1024 * 1024
DOWNLOAD_TIMEOUT = (5, 20)  # connect and read timeouts of each request, in seconds
DOWNLOAD_DEADLINE = 40  # seconds for the whole download, whatever the speed of GitHub

_OWNER = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_BRANCH = re.compile(r"^[A-Za-z0-9._/-]{1,200}$")

_API_URL = "https://api.github.com/repos/{owner}/{repo}"
_ZIP_URL = "https://codeload.github.com/{owner}/{repo}/zip/{ref}"
_HEADERS = {"Accept": "application/vnd.github+json", "User-Agent": "FutbolHub"}


class GitHubImportError(Exception):
    """The repository cannot be imported. ``code`` is the HTTP status the route answers with."""

    def __init__(self, message: str, code: int = 400):
        super().__init__(message)
        self.message = message
        self.code = code


@dataclass(frozen=True)
class GitHubSource:
    owner: str
    repo: str
    branch: str | None = None  # None: the default branch of the repository
    folder: str = ""  # "" : the whole repository


def clean_folder(folder: str | None) -> str:
    """The folder as a relative path without empty or ``.`` parts, or an error if it could leave the repository."""
    folder = "/".join(part for part in (folder or "").strip().split("/") if part not in ("", "."))
    if not folder:
        return ""
    if "\\" in folder or "\x00" in folder or ".." in folder.split("/") or re.match(r"^[A-Za-z]:", folder):
        raise GitHubImportError("The folder is not valid")
    return folder


def parse_source(url: str, branch: str | None = None, folder: str | None = None) -> GitHubSource:
    """Read ``https://github.com/<owner>/<repo>[/tree/<branch>[/<folder>]]`` and the optional branch and folder.

    The ``branch`` and ``folder`` arguments win over the ones in the URL. A branch name with slashes cannot
    be told apart from a folder in a ``/tree/`` URL, so in that case it has to be given in ``branch``.
    """
    parsed = urlparse((url or "").strip())
    if parsed.scheme != "https" or (parsed.hostname or "").lower() not in ("github.com", "www.github.com"):
        raise GitHubImportError("Enter the URL of a GitHub repository: https://github.com/<owner>/<repository>")
    if parsed.port or parsed.username or parsed.password:
        raise GitHubImportError("Enter the URL of a GitHub repository: https://github.com/<owner>/<repository>")

    parts = [unquote(part) for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        raise GitHubImportError("The URL must include the owner and the repository")
    owner, repo = parts[0], parts[1]
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    if not _OWNER.match(owner) or not _REPO.match(repo) or repo in (".", ".."):
        raise GitHubImportError("The owner or the name of the repository is not valid")

    url_branch, url_folder = None, ""
    if len(parts) > 2:
        if parts[2] != "tree" or len(parts) < 4:
            raise GitHubImportError(
                "Only the repository, or a branch or folder (/tree/<branch>/<folder>), can be imported"
            )
        url_branch, url_folder = parts[3], "/".join(parts[4:])

    branch = (branch or "").strip() or url_branch
    if branch is not None and (not _BRANCH.match(branch) or ".." in branch or branch.startswith(("/", "-"))):
        raise GitHubImportError("The branch name is not valid")
    return GitHubSource(owner, repo, branch, clean_folder(folder) or clean_folder(url_folder))


def fetch_repository_zip(source: GitHubSource) -> bytes:
    """The ZIP of the branch (or the default branch) of a public repository.

    A repository that does not exist and a private one look the same to an anonymous request, so the
    message says both. A missing branch is told apart by asking for the repository itself.
    """
    ref = f"refs/heads/{source.branch}" if source.branch else "HEAD"
    url = _ZIP_URL.format(owner=source.owner, repo=source.repo, ref=ref)
    started = time.monotonic()
    try:
        with requests.get(url, headers=_HEADERS, stream=True, timeout=DOWNLOAD_TIMEOUT) as response:
            if response.status_code == 404:
                raise _not_found(source)
            _raise_for_status(response)
            declared = response.headers.get("Content-Length")
            if declared and declared.isdigit() and int(declared) > MAX_GITHUB_ZIP_SIZE:
                raise _too_large()
            chunks, size = [], 0
            for chunk in response.iter_content(chunk_size=64 * 1024):
                size += len(chunk)
                if size > MAX_GITHUB_ZIP_SIZE:
                    raise _too_large()
                if time.monotonic() - started > DOWNLOAD_DEADLINE:
                    raise GitHubImportError("GitHub took too long to answer. Try again later", 504)
                chunks.append(chunk)
    except requests.RequestException:
        # Without the cause: its text carries the URL that was requested (as in #38).
        raise GitHubImportError("GitHub is not available right now. Try again later", 502) from None
    return b"".join(chunks)


def _not_found(source: GitHubSource) -> GitHubImportError:
    """The download answered 404: the repository is missing or private, or only the branch is missing."""
    name = f"{source.owner}/{source.repo}"
    if source.branch:
        try:
            response = requests.get(
                _API_URL.format(owner=source.owner, repo=source.repo), headers=_HEADERS, timeout=DOWNLOAD_TIMEOUT
            )
        except requests.RequestException:
            return GitHubImportError("GitHub is not available right now. Try again later", 502)
        if response.status_code == 200:
            return GitHubImportError(f"The branch '{source.branch}' does not exist in {name}", 404)
    return GitHubImportError(f"The repository {name} does not exist or is private", 404)


def _raise_for_status(response) -> None:
    status = response.status_code
    # GitHub also answers 403 for other reasons: only an exhausted quota is a limit of requests.
    if status == 429 or (status == 403 and response.headers.get("X-RateLimit-Remaining") == "0"):
        raise GitHubImportError("GitHub is limiting the requests. Try again in a few minutes", 429)
    if status >= 400:
        raise GitHubImportError("GitHub is not available right now. Try again later", 502)


def _too_large() -> GitHubImportError:
    limit = MAX_GITHUB_ZIP_SIZE // (1024 * 1024)
    return GitHubImportError(f"The repository is too large (at most {limit} MB). Import a branch with fewer files", 400)
