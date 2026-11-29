import base64
import collections
import html
import json
import os
from pathlib import Path
import subprocess
import tempfile
import urllib.parse
import urllib.request

LOGIN = "PengyuW007"
LANGUAGES = {
    ".ts": ("TypeScript", "#3178c6"), ".tsx": ("TypeScript", "#3178c6"),
    ".js": ("JavaScript", "#a3d94e"), ".jsx": ("JavaScript", "#a3d94e"),
    ".mjs": ("JavaScript", "#a3d94e"), ".java": ("Java", "#b07219"),
    ".py": ("Python", "#f4d35e"), ".cpp": ("C++", "#f34b7d"),
    ".cc": ("C++", "#f34b7d"), ".cxx": ("C++", "#f34b7d"),
    ".hpp": ("C++", "#f34b7d"), ".h": ("C/C++ headers", "#a6a6a6"),
    ".c": ("C", "#555555"), ".css": ("CSS", "#39c5bb"),
    ".scss": ("SCSS", "#c6538c"), ".html": ("HTML", "#e34c26"),
    ".sql": ("SQL", "#e38c00"), ".swift": ("Swift", "#b68aff"),
    ".kt": ("Kotlin", "#a97bff"), ".kts": ("Kotlin", "#a97bff"),
    ".go": ("Go", "#00add8"), ".rs": ("Rust", "#dea584"),
    ".sh": ("Shell", "#89e051"), ".m": ("MATLAB/Objective-C", "#e16737"),
    ".cs": ("C#", "#178600"), ".php": ("PHP", "#4f5d95"),
    ".rb": ("Ruby", "#701516"), ".vue": ("Vue", "#41b883"),
}
EXCLUDED_DIRS = {"node_modules", "vendor", "third_party", "third-party", "dist", "build", ".gradle", ".next", "target", "coverage"}
EXCLUDED_FILES = {"catch.hpp", "catch_amalgamated.hpp", "catch_amalgamated.cpp"}


def github_pages(url, token):
    while url:
        request = urllib.request.Request(url, headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "profile-language-stats",
        })
        with urllib.request.urlopen(request, timeout=60) as response:
            data = json.load(response)
            link = response.headers.get("Link", "")
        yield from data
        url = next((part.split(";")[0].strip(" <>") for part in link.split(",") if 'rel="next"' in part), None)


def git(path, *args, env=None):
    return subprocess.run(["git", "-C", str(path), *args], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env).stdout


def eligible(path):
    parts = Path(path).parts
    return not any(part.lower() in EXCLUDED_DIRS or part.lower().startswith("cmake-build-") for part in parts) and Path(path).name.lower() not in EXCLUDED_FILES


def collect(owner, token, total):
    if owner == LOGIN:
        url = "https://api.github.com/user/repos?affiliation=owner&per_page=100"
    else:
        url = f"https://api.github.com/orgs/{owner}/repos?type=all&per_page=100"
    repositories = [repo for repo in github_pages(url, token) if repo["owner"]["login"].lower() == owner.lower()]
    if not repositories:
        raise RuntimeError(f"No repositories returned for {owner}; check token permissions")
    with tempfile.TemporaryDirectory() as directory:
        for index, repo in enumerate(repositories):
            print(f"Processing {owner} repository {index + 1}/{len(repositories)}", flush=True)
            if repo["size"] == 0:
                continue
            path = Path(directory) / str(index)
            env = os.environ.copy()
            auth = base64.b64encode(f"x-access-token:{token}".encode()).decode()
            env.update({"GIT_CONFIG_COUNT": "1", "GIT_CONFIG_KEY_0": "http.https://github.com/.extraheader", "GIT_CONFIG_VALUE_0": "AUTHORIZATION: basic " + auth, "GIT_TERMINAL_PROMPT": "0"})
            subprocess.run(["git", "clone", "--quiet", "--single-branch", "--", repo["clone_url"], str(path)], check=True, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
            commits_url = f"https://api.github.com/repos/{urllib.parse.quote(owner)}/{urllib.parse.quote(repo['name'])}/commits?author={LOGIN}&per_page=100"
            commits = {commit["sha"] for commit in github_pages(commits_url, token)}
            if not commits:
                continue
            files = git(path, "ls-files", "-z").decode("utf-8", "surrogateescape").split("\0")
            for filename in files:
                language = LANGUAGES.get(Path(filename).suffix.lower())
                if not language or not eligible(filename) or not (path / filename).is_file():
                    continue
                result = git(path, "blame", "--line-porcelain", "--", filename)
                author_commit = None
                for line in result.splitlines():
                    if line.startswith(b"\t"):
                        if author_commit in commits and line[1:].strip():
                            total[language] += 1
                    elif len(line) > 41 and line[40:41] == b" ":
                        author_commit = line[:40].decode("ascii", "ignore")


def render(total):
    ranked = total.most_common(6)
    if not ranked:
        raise RuntimeError("No attributed code lines found")
    # Percentages describe all recognized languages, including those outside the top six.
    denominator = sum(total.values())
    for name in ("CSS", "SQL"):
        count = sum(value for (language, _), value in total.items() if language == name)
        print(f"{name}: {count} lines ({count / denominator * 100:.2f}%)", flush=True)
    parts = ['<svg xmlns="http://www.w3.org/2000/svg" width="400" height="210" viewBox="0 0 400 210" role="img" aria-label="Languages by authored lines">',
             '<rect width="400" height="210" rx="8" fill="#151515"/>',
             '<text x="24" y="38" fill="#f0f0f0" font-family="Arial,sans-serif" font-size="19" font-weight="bold">Most Used Languages</text>']
    x = 24.0
    for (name, color), count in ranked:
        width = 352 * count / denominator
        parts.append(f'<rect x="{x:.2f}" y="58" width="{width:.2f}" height="9" fill="{color}"/>')
        x += width
    for i, ((name, color), count) in enumerate(ranked):
        x, y = 24 + (i // 3) * 180, 99 + (i % 3) * 30
        label = html.escape(f"{name} {count / denominator * 100:.2f}%")
        parts.append(f'<circle cx="{x + 5}" cy="{y - 4}" r="5" fill="{color}"/><text x="{x + 17}" y="{y}" fill="#c9c9c9" font-family="Arial,sans-serif" font-size="12">{label}</text>')
    parts.append('<text x="24" y="196" fill="#999" font-family="Arial,sans-serif" font-size="10">Your attributed nonblank lines on default branches</text></svg>')
    Path("assets").mkdir(exist_ok=True)
    Path("assets/languages.svg").write_text("\n".join(parts) + "\n", encoding="utf-8")


if __name__ == "__main__":
    counts = collections.Counter()
    collect(LOGIN, os.environ["PERSONAL_LANGUAGE_TOKEN"], counts)
    collect("AreoneDev", os.environ["AREONEDEV_LANGUAGE_TOKEN"], counts)
    render(counts)
