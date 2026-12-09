"""Refresh a local snapshot of public JetBrains Professional Services sources."""

import argparse
from collections import defaultdict, deque
from contextlib import ExitStack
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import posixpath
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qsl, unquote, urljoin, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from xml.etree import ElementTree

from bs4 import BeautifulSoup
from playwright.sync_api import sync_playwright
from protego import Protego

if __package__:
    from .snapshot_format import markdown, normalize_headings, pdf_markdown, word_markdown
else:
    from snapshot_format import markdown, normalize_headings, pdf_markdown, word_markdown


LP = "https://lp.jetbrains.com"
WWW = "https://www.jetbrains.com"
TERMS = "/legal/docs/terms/professional-services"
LANDING = LP + "/ps/"
CATALOG = LP + "/ps/menu/"
CURRENT_TERMS = WWW + TERMS + "/"
SITEMAPS = (LP + "/sitemap.xml", WWW + "/sitemap.xml")
BLOG = "https://blog.jetbrains.com/teamcity/2025/10/livestream-recording-maximizing-teamcity/"
FORUM = (
    "https://platform.jetbrains.com/t/"
    "building-a-commercial-plugin-jetbrains-can-help-you-deliver-it-faster/2441"
)
REQUIRED = {LANDING, CATALOG, CURRENT_TERMS}
HOSTS = {
    "lp.jetbrains.com", "jetbrains.com", "www.jetbrains.com", "jb.gg",
    "resources.jetbrains.com", "blog.jetbrains.com", "platform.jetbrains.com",
}
USER_AGENT = "JetBrainsPSResearchCrawler/1.0"
MAX_BYTES = 24 * 1024 * 1024
MAX_SOURCES = 250
ATTACHMENTS = {".pdf", ".docx"}
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "professional-services"
VARIANT_LIST = "JETBRAINSPSVARIANTLIST"
SERVICE_FOLDERS = {
    "ps-con-ides": "ide-services-installation",
    "ps-con-kmp": "kotlin-multiplatform-consulting",
    "ps-con-mps": "mps-consulting",
    "ps-dep-tc": "teamcity-deployment-and-migration",
    "ps-dev-ai-agents": "ai-agents",
    "ps-dev-plugin": "custom-plugin-development",
    "ps-edu-ai": "ai-powered-development",
    "ps-edu-idea": "intellij-idea-training",
}


def fetchable(url):
    parts = urlsplit(url)
    return parts.scheme == "https" and parts.netloc in HOSTS


def clean_link(base, href):
    url = urljoin(base, href)
    parts = urlsplit(url)
    if parts.scheme == "http" and parts.netloc in HOSTS:
        return parts._replace(scheme="https").geturl()
    if parts.scheme in {"http", "https", "mailto"}:
        return url
    return ""


def source_url(url):
    parts = urlsplit(url)
    return urlunsplit((parts.scheme, parts.netloc, parts.path or "/", "", ""))


def category(url):
    parts = urlsplit(url)
    path = parts.path.rstrip("/")
    suffix = Path(path).suffix.lower()
    if suffix in ATTACHMENTS:
        return "attachment"
    if url == LANDING:
        return "overview"
    if url == CATALOG:
        return "catalog"
    if parts.netloc == "lp.jetbrains.com":
        return "service"
    if parts.netloc in {"www.jetbrains.com", "jetbrains.com"}:
        if path == TERMS:
            return "current_terms"
        if path.startswith(TERMS + "/"):
            return "terms_archive"
    return "related"


def is_ps_link(url, parent=None):
    if not fetchable(url):
        return False
    parts = urlsplit(url)
    path = unquote(parts.path).lower().rstrip("/")
    if parts.netloc in {"lp.jetbrains.com", "jb.gg"}:
        return bool(re.match(r"^/ps(?:$|[-/])", path))
    if re.search(r"/professional-services(?:/|$)", path):
        return True
    return (
        parent is not None
        and category(parent) in {"service", "catalog", "overview"}
        and Path(path).suffix in ATTACHMENTS
    )


class CheckedRedirect(HTTPRedirectHandler):
    def __init__(self, check):
        self.check = check

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        self.check(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class Crawler:
    def __init__(self, stack):
        self.stack = stack
        self.robots = {}
        self.last_request = {}
        self.opener = build_opener(CheckedRedirect(self.check))
        self.browser = None

    def request(self, url, opener):
        origin = urlsplit(url).netloc
        time.sleep(max(0, self.last_request.get(origin, 0) + 0.2 - time.monotonic()))
        self.last_request[origin] = time.monotonic()
        request = Request(url, headers={"User-Agent": USER_AGENT})
        with opener.open(request, timeout=25) as response:
            payload = response.read(MAX_BYTES + 1)
            if len(payload) > MAX_BYTES:
                raise ValueError(f"response exceeds {MAX_BYTES} bytes")
            return response.url, response.headers.get_content_type(), payload

    def check(self, url):
        if not fetchable(url):
            raise ValueError(f"URL outside crawl scope: {url}")
        host = urlsplit(url).netloc
        if host not in self.robots:
            # robots.txt itself may redirect, so check only the host for that request.
            def check_host(target):
                if not fetchable(target):
                    raise ValueError(f"robots.txt redirected outside crawl scope: {target}")

            opener = build_opener(CheckedRedirect(check_host))
            try:
                _, content_type, payload = self.request(f"https://{host}/robots.txt", opener)
                rules = payload.decode("utf-8-sig", errors="replace")
                if content_type == "text/html":
                    rules = ""
            except HTTPError as exc:
                if exc.code not in {404, 410}:
                    raise
                rules = ""
            self.robots[host] = Protego.parse(rules)
        if not self.robots[host].can_fetch(url, USER_AGENT):
            raise PermissionError(f"disallowed by robots.txt: {url}")

    def get(self, url):
        for attempt in range(3):
            try:
                self.check(url)
                return self.request(url, self.opener)
            except HTTPError as exc:
                if exc.code not in {429, 500, 502, 503, 504} or attempt == 2:
                    raise
                seconds = exc.headers.get("Retry-After", "")
                if seconds.isdigit() and int(seconds) > 30:
                    raise
                time.sleep(max(2 ** attempt, int(seconds) if seconds.isdigit() else 0))
            except (URLError, TimeoutError):
                if attempt == 2:
                    raise
                time.sleep(2 ** attempt)

    def tabs(self, url):
        if self.browser is None:
            playwright = self.stack.enter_context(sync_playwright())
            self.browser = playwright.chromium.launch()
            self.stack.callback(self.browser.close)
        page = self.browser.new_page(user_agent=USER_AGENT, accept_downloads=False)

        def route_tab_request(route):
            request = route.request
            if request.method != "GET" or request.resource_type in {"font", "image", "media"}:
                route.abort()
                return
            try:
                self.check(request.url)
            except (OSError, ValueError):
                route.abort()
            else:
                route.continue_()

        try:
            page.route("**/*", route_tab_request)
            page.goto(url, wait_until="load", timeout=25000)
            tabs = page.locator("[data-test='tab-list'] [role='tab']")
            if not tabs.count():
                raise ValueError("service tabs missing from rendered page")
            for tab in tabs.all():
                title = tab.inner_text().strip()
                tab.click(timeout=10000)
                page.wait_for_function(
                    """tab => tab.getAttribute('aria-selected') === 'true'
                        || [...tab.classList].some(name => name.startsWith('_selected_'))""",
                    arg=tab.element_handle(),
                    timeout=10000,
                )
                yield title, page.url, page.content()
        finally:
            page.close()


def html_content(html, url):
    soup = BeautifulSoup(html, "html.parser")
    kind = category(url)
    is_root = url == WWW + "/"
    fallback = soup.title.get_text(" ", strip=True) if soup.title else url
    content = soup.select_one(
        ".licenseContent, [data-test='v-wrapper-global'], .topic-body, main, .page__content"
    ) or soup.body
    if content is None:
        raise ValueError("HTML document missing its body")

    if url == BLOG:
        heading = next(
            (tag for tag in content.select("h2, h3") if "need a hand" in tag.get_text(" ", strip=True).lower()),
            None,
        )
        if heading is None:
            raise ValueError("TeamCity article section about Professional Services missing")
        excerpt = soup.new_tag("div")
        for sibling in list(heading.find_next_siblings()):
            if sibling.name in {"h2", "h3"}:
                break
            excerpt.append(sibling.extract())
        excerpt.insert(0, heading.extract())
        content = excerpt

    for tag in content.select(
        "script, style, svg, noscript, nav, iframe, img, footer, "
        "[hidden], [aria-hidden=true], form, [data-test='v-slim-wrapper']:has(form)"
    ):
        tag.decompose()
    heading = content.select_one("[data-test='page-title-section'] h2, h1")
    if heading is None and kind == "service":
        heading = content.select_one("h2[data-test='title'], h2")
    title = fallback if url in {BLOG, FORUM} or heading is None else heading.get_text(" ", strip=True)
    if heading is not None and url not in {BLOG, FORUM}:
        heading.decompose()

    if kind in {"overview", "catalog", "service"}:
        first = content.select_one("section")
        if first and first.get_text(" ", strip=True) == "Professional Services Learn more":
            first.decompose()

    links = set()
    request_url = None
    for tag in content.select("a[href]"):
        if tag.attrs is None:
            continue
        target = clean_link(url, tag["href"])
        if target:
            links.add(target)
            if source_url(target) == url and urlsplit(target).fragment == "request-a-service":
                request_url = target
                tag.decompose()
                continue
            tag["href"] = target
            neighbor = tag.next_sibling
            if getattr(neighbor, "name", None) == "a" and clean_link(url, neighbor.get("href", "")) == target:
                # The landing-page editor sometimes splits a single linked word across two anchors.
                for child in list(neighbor.contents):
                    tag.append(child.extract())
                neighbor.decompose()
        else:
            tag.unwrap()

    if is_root:
        return title, "", links, False, ""

    tab_list = content.select_one("[data-test='tab-list'] [role='tab']")
    panel_text = ""
    if tab_list is not None:
        wrapper = tab_list.find_parent(lambda tag: any(
            name.startswith("_tabsWrapper__") for name in tag.get("class", [])
        ))
        panel = wrapper.find_next_sibling() if wrapper else None
        if panel:
            normalize_headings(panel)
            panel_text = markdown(panel)
            panel.decompose()
        if wrapper:
            marker = soup.new_tag("p")
            marker.string = VARIANT_LIST
            wrapper.replace_with(marker)
    if len(content.get_text(" ", strip=True)) < 100:
        raise ValueError("page has too little readable content")
    normalize_headings(content)
    text = markdown(content)
    if request_url:
        text += f"\n\n[Request this service]({request_url})"
    return title, text, links, tab_list is not None, panel_text


def catalog_entries(payload, url):
    soup = BeautifulSoup(payload, "html.parser")
    entries = []
    for card in soup.select("[data-test='card-wrapper']"):
        title = card.select_one("h3")
        description = card.select_one("[data-test='v-article']")
        actions = [
            clean_link(url, link["href"])
            for link in card.select("[data-test='footer-actions'] a[href]")
        ]
        details = next((link for link in actions if link and source_url(link) != url), None)
        request = next((link for link in actions if source_url(link) == url and urlsplit(link).fragment), None)
        if title is None or description is None:
            raise ValueError("catalog card missing a title or description")
        for paragraph in description.select("p, li"):
            paragraph.append(" ")
        section = card.find_parent("section")
        heading = section.select_one("h2") if section else None
        entries.append({
            "category": heading.get_text(" ", strip=True) if heading else None,
            "title": title.get_text(" ", strip=True),
            "description": re.sub(r"\s+", " ", description.get_text()).strip(),
            "details_url": details,
            "request_url": request,
        })
    if not entries:
        raise ValueError("no catalog cards found")
    return entries


def write_text(stage, relative, text):
    path = stage / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("x", encoding="utf-8") as file:
        file.write(text.rstrip() + "\n")
    return relative.as_posix()


def slug(value):
    return re.sub(r"[^a-z0-9.-]+", "-", value.lower()).strip(".-") or "source"


def snapshot_path(url, found_on=()):
    kind = category(url)
    path = Path(unquote(urlsplit(url).path))
    name = slug(path.name)
    if kind in {"overview", "catalog"}:
        return Path(f"{kind}.md")
    if kind == "service":
        folder = SERVICE_FOLDERS.get(name, name.removeprefix("ps-"))
        return Path("services") / folder / "README.md"
    if path == Path(TERMS) or Path(TERMS) in path.parents:
        relative = path.relative_to(TERMS)
        version = relative.parts[0] if relative.parts and re.fullmatch(r"\d+(?:\.\d+)+", relative.parts[0]) else None
        folder = Path("terms", "archive", version) if version else Path("terms", "current")
        return folder / (f"terms-{path.suffix[1:].lower()}.md" if kind == "attachment" else "README.md")
    if kind == "attachment":
        services = sorted(parent for parent in found_on if category(parent) == "service")
        folder = snapshot_path(services[0]).parent / "documents" if services else Path("documents")
        return folder / f"{slug(path.stem)}.md"
    if url == BLOG:
        name = "teamcity-professional-services"
    elif url == FORUM:
        name = "custom-plugin-development-announcement"
    return Path("related") / f"{name}.md"


def write_source(stage, url, content_type, payload, crawler, found_on):
    kind = category(url)
    base = snapshot_path(url, found_on)
    variants = []
    original = None
    if kind == "attachment":
        path = Path(unquote(urlsplit(url).path))
        suffix = path.suffix.lower()
        title = {
            "PS-EDU-IDEA": "IntelliJ IDEA Training Service Description",
            "PS-EDU-AI": "AI-Powered Development Service Description",
            "Driving Business Growth With IntelliJ IDEA": "Driving Business Growth with IntelliJ IDEA",
        }.get(path.stem, f"Professional Services Terms ({suffix[1:].upper()})"
              if TERMS in url else path.stem.replace("-", " "))
        training = path.stem.startswith("PS-EDU-")
        publication = not training and not str(path).startswith(TERMS + "/")
        text = (pdf_markdown(payload, training, publication) if suffix == ".pdf" else word_markdown(payload))
        if not re.search(r"[a-zA-Z]{3}", re.sub(r"(?m)^## Page \d+$", "", text)):
            raise ValueError("no text extracted from attachment")
        original = base.with_name("terms" + suffix) if TERMS in url else base.with_suffix(suffix)
        (stage / original).parent.mkdir(parents=True, exist_ok=True)
        with (stage / original).open("xb") as file:
            file.write(payload)
        text = f"[Original {suffix[1:].upper()}]({original.name})\n\n{text}"
        if suffix == ".pdf" and publication:
            text = text.replace("\n\n", "\n\nFor charts and visual layout, refer to the original PDF.\n\n", 1)
        links = set()
    else:
        if content_type not in {"text/html", "application/xhtml+xml"}:
            raise ValueError(f"unexpected content type: {content_type}")
        title, text, links, has_tabs, _ = html_content(payload, url)
        if has_tabs and kind == "service":
            seen_text = set()
            for tab_title, tab_url, rendered in crawler.tabs(url):
                _, shared, tab_links, _, tab_text = html_content(rendered, url)
                links.update(tab_links)
                if not tab_text or tab_text in seen_text:
                    raise ValueError(f"tab {tab_title!r} did not expose distinct content")
                if not variants:
                    text = shared
                seen_text.add(tab_text)
                variants.append((tab_title, tab_url, tab_text))

    record = {
        "url": url, "title": title, "category": kind, "markdown": base.as_posix(),
        "links": sorted(links),
    }
    if original:
        record["attachment"] = original.as_posix()
        record["attachment_sha256"] = hashlib.sha256(payload).hexdigest()
    if variants:
        record["tabs"] = []
        variant_links = []
        for tab_title, tab_url, tab_text in variants:
            tab_path = Path("variants") / f"{slug(tab_title)}.md"
            filename = write_text(stage, base.parent / tab_path,
                                  f"# {title} — {tab_title}\n\nSource: <{tab_url}>\n\n{tab_text}")
            record["tabs"].append({"title": tab_title, "url": tab_url, "markdown": filename})
            variant_links.append(f"- [{tab_title}]({tab_path.as_posix()})")
        if VARIANT_LIST not in text:
            raise ValueError("could not locate the service variants in the page")
        text = text.replace(VARIANT_LIST, "\n".join(variant_links))
    else:
        text = text.replace(VARIANT_LIST + "\n\n", "")
    write_text(stage, base, f"# {title}\n\nSource: <{url}>\n\n{text}")
    return record


def crawl(stage, crawler):
    pending = deque((LANDING, CATALOG, CURRENT_TERMS, WWW + "/", BLOG, FORUM))
    entries = []
    referrers = defaultdict(set)
    for sitemap in SITEMAPS:
        _, _, body = crawler.get(sitemap)
        for tag in ElementTree.fromstring(body).iterfind(".//{*}url/{*}loc"):
            candidate = source_url(tag.text.strip())
            if is_ps_link(candidate):
                referrers[candidate].add(sitemap)
                pending.append(candidate)

    visited, redirects, records, unavailable = set(), {}, {}, []
    while pending:
        requested = pending.popleft()
        if requested in visited:
            continue
        if len(visited) >= MAX_SOURCES:
            raise ValueError("source limit reached. Review the crawl scope before publishing.")
        visited.add(requested)
        try:
            final, content_type, payload = crawler.get(requested)
            url = source_url(final)
            if requested != url:
                redirects[requested] = final
            if url in records:
                continue
            if url == WWW + "/":
                _, _, links, _, _ = html_content(payload, url)
            else:
                records[url] = write_source(stage, url, content_type, payload, crawler,
                                            referrers[requested] | referrers[url])
                links = records[url]["links"]
                if url == CATALOG:
                    entries = catalog_entries(payload, url)
                print(url, flush=True)
            visited.add(url)
            for link in sorted(links):
                if is_ps_link(link, url):
                    target = source_url(link)
                    referrers[target].add(url)
                    pending.append(target)
        except HTTPError as exc:
            if exc.code not in {404, 410} or requested in REQUIRED:
                raise ValueError(f"{requested}: {exc}") from exc
            unavailable.append({"url": requested, "status": exc.code})
            print(f"{requested}: HTTP {exc.code}", file=sys.stderr)
        except Exception as exc:
            raise RuntimeError(f"{requested}: {exc}") from exc

    if missing := REQUIRED.difference(records):
        raise ValueError(f"required sources missing: {sorted(missing)}")
    for item in unavailable:
        item["found_on"] = sorted(referrers[item["url"]])
    for url, final in redirects.items():
        referrers[source_url(final)].update(referrers[url])
    for url, record in records.items():
        record["found_on"] = sorted(referrers[url] - {url})
    link_snapshot(stage, records, redirects)
    for entry in entries:
        if entry["details_url"] is None:
            continue
        detail = source_url(entry["details_url"])
        entry["resolved_url"] = redirects.get(detail, entry["details_url"])
        entry["markdown"] = local_path(records, entry["resolved_url"])
    write_text(stage, Path("catalog.json"), json.dumps({
        "source_url": CATALOG,
        "entries": entries,
    }, ensure_ascii=False, indent=2))
    return {
        "schema_version": 1,
        "retrieved_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "sitemaps": SITEMAPS,
        "redirects": redirects,
        "unavailable": unavailable,
        "sources": sorted(records.values(), key=lambda record: record["markdown"]),
    }


def local_path(records, url):
    parts = urlsplit(url)
    record = records.get(source_url(url))
    if record is None or parts.fragment:
        return None
    if not parts.query:
        return record.get("attachment", record["markdown"])
    choices = {value for _, value in parse_qsl(parts.query)}
    for tab in record.get("tabs", ()):
        tab_values = {value for _, value in parse_qsl(urlsplit(tab["url"]).query)}
        if choices & (tab_values | {slug(tab["title"])}):
            return tab["markdown"]
        if "consultancy" in choices and slug(tab["title"]) == "hands-off":
            return tab["markdown"]
    return None


def link_snapshot(stage, records, redirects):
    def replace_link(match, folder):
        target = match[1]
        path = local_path(records, redirects.get(target, target))
        return f"]({posixpath.relpath(path, folder)})" if path else match[0]

    for record in records.values():
        for item in (record, *record.get("tabs", ())):
            relative = Path(item["markdown"])
            path = stage / relative
            text = path.read_text(encoding="utf-8")
            text = re.sub(r"\]\((https://[^\s)]+)\)",
                          lambda match: replace_link(match, relative.parent.as_posix()), text)
            if item is record:
                documents = [
                    doc for doc in records.values()
                    if "attachment" in doc and record["url"] in doc["found_on"]
                ]
                if documents:
                    text += "\n## Documents\n"
                    # The site links to the originals. Add links to their readable local copies as well.
                    for doc in sorted(documents, key=lambda source: source["title"]):
                        local = posixpath.relpath(doc["markdown"], relative.parent.as_posix())
                        original = posixpath.relpath(doc["attachment"], relative.parent.as_posix())
                        fmt = Path(original).suffix[1:].upper()
                        text += f"\n- [{doc['title']}]({local}) · [Original {fmt}]({original})"
                    text += "\n"
            path.write_text(text, encoding="utf-8")
            item["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()


def snapshot_index(manifest):
    rows = [
        "# JetBrains Professional Services", "", f"Retrieved {manifest['retrieved_at']}", "",
        "- [Overview](overview.md)",
        "- [Service catalog](catalog.md) · [JSON](catalog.json)",
        "- [Source manifest](manifest.json)",
    ]
    for kind, title in (
        ("service", "Services"),
        ("current_terms", "Current terms"),
        ("terms_archive", "Archived terms"),
        ("related", "Related publications"),
        ("attachment", "Other documents"),
    ):
        records = [record for record in manifest["sources"] if record["category"] == kind]
        if kind == "attachment":
            records = [record for record in records if record["markdown"].startswith("documents/")]
        if not records:
            continue
        rows.extend(["", f"## {title}", ""])
        if kind == "terms_archive":
            records.sort(key=lambda r: tuple(map(int, Path(r["markdown"]).parent.name.split("."))), reverse=True)
        else:
            records.sort(key=lambda r: r["title"].casefold())
        for record in records:
            label = (f"Version {Path(record['markdown']).parent.name}"
                     if kind == "terms_archive" else record["title"])
            label = label.replace("[", r"\[").replace("]", r"\]")
            rows.append(f"- [{label}]({record['markdown']})")
    return "\n".join(rows)


def build_knowledge_base(stage):
    agent_python = ROOT / ".venv-llamaindex" / "bin" / "python"
    python = str(agent_python) if agent_python.is_file() else sys.executable
    subprocess.run(
        [python, "-m", "ps_agent.knowledge", "--snapshot", str(stage.resolve())],
        cwd=ROOT,
        check=True,
    )


def publish(output):
    output.parent.mkdir(parents=True, exist_ok=True)
    backup = output.parent / ".professional-services-backup"
    with (output.parent / ".professional-services.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        if backup.exists() and not output.exists():
            backup.rename(output)
        if output.exists() and not (output / "manifest.json").is_file():
            raise ValueError(f"snapshot directory already exists without a manifest: {output}")
        if backup.exists():
            shutil.rmtree(backup)
        with tempfile.TemporaryDirectory(prefix=".professional-services-", dir=output.parent) as temp:
            stage = Path(temp) / "snapshot"
            stage.mkdir()
            with ExitStack() as stack:
                manifest = crawl(stage, Crawler(stack))
            write_text(stage, Path("manifest.json"), json.dumps(manifest, ensure_ascii=False, indent=2))
            write_text(stage, Path("README.md"), snapshot_index(manifest))
            build_knowledge_base(stage)
            if output.exists():
                output.rename(backup)
            try:
                stage.rename(output)
            except OSError:
                if backup.exists():
                    backup.rename(output)
                raise
            if backup.exists():
                shutil.rmtree(backup)
    return len(manifest["sources"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    try:
        count = publish(OUTPUT)
    except Exception as exc:
        print(f"Refresh failed: {exc}", file=sys.stderr)
        return 1
    print(f"Saved {count} sources to {OUTPUT.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
