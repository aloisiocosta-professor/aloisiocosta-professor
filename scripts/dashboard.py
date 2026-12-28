"""Public-only GitHub profile observability. No raw API payloads are persisted."""
import argparse
import collections
import datetime as dt
import html
import json
import os
from pathlib import Path
import re
import urllib.parse
import urllib.request
import urllib.error

API = "https://api.github.com"
VERSION = "2026-03-10"
MAX_PAGES = 10

class Unavailable(Exception):
    pass

class Client:
    def __init__(self, token=None):
        self.token = token
        self.logs = []

    def request(self, path, query=None, anonymous=False):
        url = API + path + ("?" + urllib.parse.urlencode(query) if query else "")
        headers = {"Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": VERSION, "User-Agent": "public-profile-dashboard"}
        if self.token and not anonymous:
            headers["Authorization"] = "Bearer " + self.token
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=20) as res:
                self.logs.append({"endpoint": path, "status": res.status})
                return json.load(res), 'rel="next"' in res.headers.get("Link", "")
        except urllib.error.HTTPError as exc:
            self.logs.append({"endpoint": path, "status": exc.code})
            raise Unavailable(f"HTTP {exc.code}") from None
        except (OSError, ValueError):
            self.logs.append({"endpoint": path, "status": "unavailable"})
            raise Unavailable("network or invalid response") from None

    def pages(self, path, query=None, key=None, anonymous=False):
        result = []
        for page in range(1, MAX_PAGES + 1):
            payload, more = self.request(path, {**(query or {}), "page": page, "per_page": 100}, anonymous)
            items = payload.get(key) if key and isinstance(payload, dict) else payload
            if not isinstance(items, list):
                raise Unavailable("unexpected response")
            result.extend(items)
            if not more:
                if key and type(payload.get("total_count")) is int and payload["total_count"] > len(result):
                    raise Unavailable("incomplete collection")
                return result
        raise Unavailable("pagination limit")

    def search(self, query):
        data, _ = self.request("/search/issues", {"q": query + " is:public", "per_page": 1})
        if data.get("incomplete_results") or type(data.get("total_count")) is not int:
            raise Unavailable("incomplete search")
        return data["total_count"]

def safe(fn):
    try:
        return fn()
    except (Unavailable, KeyError, TypeError, ValueError):
        return None

def collect(client, user, now):
    if not re.fullmatch(r"[A-Za-z0-9-]{1,39}", user):
        raise ValueError("invalid GitHub login")
    # Only explicitly public owned repositories may enter the report.
    repos = client.pages(f"/users/{user}/repos", {"type": "owner"})
    repos = [r for r in repos if r.get("private") is False and
             r.get("owner", {}).get("login", "").lower() == user.lower()]
    metrics = {"Repositórios públicos": len(repos),
               "Estrelas recebidas": sum(r["stargazers_count"] for r in repos),
               "Forks recebidos": sum(r["forks_count"] for r in repos),
               "Issues públicas abertas pelo titular": safe(lambda: client.search(f"is:issue author:{user} is:open")),
               "Issues públicas fechadas do titular": safe(lambda: client.search(f"is:issue author:{user} is:closed")),
               "PRs públicos abertos pelo titular": safe(lambda: client.search(f"is:pr author:{user} is:open")),
               "PRs públicos integrados do titular": safe(lambda: client.search(f"is:pr author:{user} is:merged")),
               "PRs públicos revisados pelo titular": safe(lambda: client.search(f"is:pr reviewed-by:{user}")),
               "Issues públicas comentadas pelo titular": safe(lambda: client.search(f"is:issue commenter:{user}")),
               "PRs públicos comentados pelo titular": safe(lambda: client.search(f"is:pr commenter:{user}"))}
    projects = safe(lambda: client.pages(f"/users/{user}/projectsV2", anonymous=True))
    public_projects = None if projects is None else [p for p in projects if p.get("public") is True]
    metrics["Projects públicos"] = None if public_projects is None else len(public_projects)
    metrics["Projects públicos abertos"] = None if public_projects is None else sum(p.get("state") == "open" for p in public_projects)
    metrics["Projects públicos encerrados"] = None if public_projects is None else sum(p.get("state") == "closed" for p in public_projects)
    since = (now - dt.timedelta(days=30)).date().isoformat()
    per_repo = []
    for repo in sorted(repos, key=lambda r: r["name"].lower()):
        name = repo["name"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+", name):
            continue
        path = f"/repos/{user}/{name}"
        issues = safe(lambda: client.pages(path + "/issues", {"state": "all"}))
        milestones = safe(lambda: client.pages(path + "/milestones", {"state": "all"}))
        releases = safe(lambda: client.pages(path + "/releases"))
        runs = safe(lambda: client.pages(path + "/actions/runs", {"created": ">=" + since}, "workflow_runs"))
        workflows = safe(lambda: client.pages(path + "/actions/workflows", key="workflows"))
        commits = safe(lambda: client.pages(path + "/commits", {"author": user, "since": since + "T00:00:00Z"}))
        # No titles, bodies, emails, raw logs or private project items are stored.
        per_repo.append({"repository": name, "language": repo.get("language"),
            "issues_open": None if issues is None else sum("pull_request" not in i and i["state"] == "open" for i in issues),
            "issues_closed": None if issues is None else sum("pull_request" not in i and i["state"] == "closed" for i in issues),
            "prs_open": None if issues is None else sum("pull_request" in i and i["state"] == "open" for i in issues),
            "milestones_open": None if milestones is None else sum(m["state"] == "open" for m in milestones),
            "milestones_closed": None if milestones is None else sum(m["state"] == "closed" for m in milestones),
            "releases": None if releases is None else sum(not r.get("draft", True) for r in releases),
            "workflows": None if workflows is None else len(workflows),
            "default_branch_commits_30d": None if commits is None else len(commits),
            "ci_runs_30d": None if runs is None else len(runs),
            "ci_success_30d": None if runs is None else sum(r.get("conclusion") == "success" for r in runs),
            "ci_failure_30d": None if runs is None else sum(r.get("conclusion") == "failure" for r in runs)})
    for label, key in [("Issues abertas nos repos próprios", "issues_open"),
                       ("PRs abertos nos repos próprios", "prs_open"),
                       ("Milestones abertos", "milestones_open"),
                       ("Milestones fechados", "milestones_closed"),
                       ("Releases públicas", "releases"), ("Workflows", "workflows"),
                       ("Commits do titular na branch padrão (30d)", "default_branch_commits_30d"),
                       ("Execuções CI (30 dias)", "ci_runs_30d"),
                       ("CI sucesso (30 dias)", "ci_success_30d"),
                       ("CI falha (30 dias)", "ci_failure_30d")]:
        values = [r[key] for r in per_repo]
        metrics[label] = None if None in values else sum(values)
    events = safe(lambda: client.pages(f"/users/{user}/events/public"))
    counts = None if events is None else collections.Counter(
        e["type"] for e in {e["id"]: e for e in events if e.get("public") is True}.values())
    for label, key in [("Pushes públicos observados", "PushEvent"),
                       ("Reviews públicas observadas", "PullRequestReviewEvent"),
                       ("Comentários em issues/PR observados", "IssueCommentEvent"),
                       ("Comentários de review observados", "PullRequestReviewCommentEvent")]:
        metrics[label] = None if counts is None else counts[key]
    # Projects are counted, not scraped for private item data.
    languages = dict(sorted(collections.Counter(r["language"] for r in per_repo if r["language"]).items()))
    return {"schema_version": "1.0.0", "user": user, "collected_at": now.isoformat(),
            "metrics": metrics, "repositories": per_repo, "primary_languages": languages,
            "coverage": {"event_window": "até 30 dias / até 300 eventos; atraso possível",
                         "observed_events": None if counts is None else sum(counts.values()),
                         "pagination_max_pages": MAX_PAGES,
                         "unavailable": [k for k, v in metrics.items() if v is None],
                         "ci_window_start_utc_date": since,
                         "source": "GitHub REST API", "api_version": VERSION}}

def display(value):
    return "N/D" if value is None else str(value)

def markdown(report):
    out = ["# Observabilidade pública do GitHub", "", "Coleta UTC: " + report["collected_at"], "",
           "| Indicador | Valor |", "|---|---:|"]
    out += [f"| {k} | {display(v)} |" for k, v in report["metrics"].items()]
    out += ["", "## Repositórios", "", "| Repositório | Linguagem principal | Issues abertas | PRs abertos | Milestones abertos | Releases | CI 30d | Sucesso | Falha |",
            "|---|---|---:|---:|---:|---:|---:|---:|---:|"]
    for repo in report["repositories"]:
        name = repo["repository"]
        values = [repo[k] for k in ("language", "issues_open", "prs_open", "milestones_open", "releases", "ci_runs_30d", "ci_success_30d", "ci_failure_30d")]
        out.append("| [" + name + "](https://github.com/" + report["user"] + "/" + name + ") | " + " | ".join(display(v).replace("|", "&#124;") for v in values) + " |")
    out += ["", "## Cobertura e interpretação", "",
            "- N/D: API indisponível, limite de paginação, erro ou resposta incompleta. Não é zero.",
            "- Reviews e comentários de busca contam PRs ou issues distintos, não comentários individuais.",
            "- Eventos: amostra de até 300 eventos dos últimos 30 dias; não é histórico integral.",
            "- CI: execuções desde a data UTC indicada no JSON. Sucesso e falha não incluem canceladas ou em progresso.",
            "- Commits: autor associado ao login na branch padrão dos próprios repositórios, desde a data UTC indicada; não são prova de autoria humana.",
            "- Linguagens principais por repositório, não linhas de código.",
            "- Commits do bot de atualização não são produção humana; nenhum indicador comprova competência profissional.",
            "- Apenas dados públicos no momento da coleta; não são armazenados textos privados, corpos de comentários, credenciais ou logs brutos.",
            "- [Projects](https://github.com/users/" + report["user"] + "/projects) · [Actions](https://github.com/" + report["user"] + "/" + report["user"] + "/actions) · [Metodologia](https://github.com/" + report["user"] + "/" + report["user"] + "/blob/main/docs/dashboard.md)", ""]
    return "\n".join(out)

def svg(report):
    rows = list(report["metrics"].items())
    height = 100 + 32 * len(rows)
    lines = [f'<svg xmlns="http://www.w3.org/2000/svg" width="660" height="{height}" viewBox="0 0 660 {height}" role="img" aria-label="Painel público GitHub">',
             '<rect width="100%" height="100%" rx="14" fill="#111827"/>',
             '<text x="24" y="36" fill="#f9fafb" font-family="sans-serif" font-size="22" font-weight="bold">Observabilidade GitHub</text>',
             f'<text x="24" y="62" fill="#a5b4fc" font-family="sans-serif" font-size="14">{html.escape(report["collected_at"][:19])} UTC · público · N/D = indisponível</text>']
    for idx, (label, value) in enumerate(rows):
        y = 91 + idx * 32
        if idx % 2 == 0:
            lines.append(f'<rect x="12" y="{y-20}" width="636" height="30" rx="5" fill="#1f2937"/>')
        lines.append(f'<text x="24" y="{y}" fill="#e5e7eb" font-family="sans-serif" font-size="15">{html.escape(label)}</text>')
        lines.append(f'<text x="632" y="{y}" text-anchor="end" fill="#86efac" font-family="monospace" font-size="16" font-weight="bold">{html.escape(display(value))}</text>')
    return "\n".join(lines + ["</svg>", ""])

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--user", required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    now = dt.datetime.now(dt.timezone.utc).replace(microsecond=0)
    client = Client(os.environ.get("GH_TOKEN"))
    report = collect(client, args.user, now)
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "snapshot.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (args.output / "dashboard.md").write_text(markdown(report), encoding="utf-8")
    (args.output / "dashboard.svg").write_text(svg(report), encoding="utf-8")
    (args.output / "collection-log.json").write_text(json.dumps({"collected_at": report["collected_at"], "requests": client.logs}, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"coverage": report["coverage"], "api_requests": len(client.logs)}, ensure_ascii=False))

if __name__ == "__main__":
    main()
