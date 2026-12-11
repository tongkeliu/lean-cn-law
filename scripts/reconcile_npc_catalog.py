"""Reconcile the March 2026 NPC catalogue with a local china-law Git commit."""

import argparse
from collections import defaultdict
from dataclasses import asdict, dataclass
from datetime import date
from hashlib import sha256
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import subprocess
import sys


CATALOG_URL = (
    "https://www.npc.gov.cn/c2/c30834/202603/P020260316580245162685.pdf"
)
HTML_URL = (
    "https://www.samr.gov.cn/fgs/sjdt/art/2026/art_90e35faa8fc8479eb86162a3bcfaca14.html"
)
AS_OF = "2026-03-12"
CATALOG_COUNT = 310
DEPARTMENTS = (
    "宪法相关法", "民法商法", "行政法", "经济法", "社会法", "生态环境法", "刑法",
    "诉讼与非诉讼程序法",
)
DEPARTMENT_RE = re.compile(
    r"^(" + "|".join(DEPARTMENTS) + r")（([0-9]+)\s*件）\s*$", re.MULTILINE
)
NUMBER_RE = re.compile(r"(?<![0-9])([0-9]{1,3})[．.]\s*(?=[^\W\d_])")
EDITION_RE = re.compile(r"（\s*(?:19|20)[0-9]{2}\s*年[^）]*）")
REPEAL_RE = re.compile(
    r'“\*”\s*表示该法律将于\s*([0-9]{4})\s*年\s*([0-9]{1,2})\s*月'
    r'\s*([0-9]{1,2})\s*日废止'
)
CONGRESS_TERM_RE = re.compile(r"^第[一二三四五六七八九十]+届(?=全国人民代表大会)")
GIT_ENV = {**os.environ, "GIT_NO_LAZY_FETCH": "1", "GIT_NO_REPLACE_OBJECTS": "1"}


class CatalogHTML(HTMLParser):
    """Collect the catalogue body, keeping paragraph boundaries."""

    def __init__(self):
        super().__init__()
        self.depth = 0
        self.bodies = []
        self.in_heading = False
        self.heading = []

    def handle_starttag(self, tag, attrs):
        classes = (dict(attrs).get("class") or "").split()
        if tag == "li" and "zt_xilan_03" in classes:
            self.in_heading = True
        if tag == "div":
            if self.depth:
                self.depth += 1
            elif "zt_xilan_07" in classes:
                self.bodies.append([])
                self.depth = 1
        elif self.depth and tag in {"p", "br"}:
            self.bodies[-1].append("\n")

    def handle_endtag(self, tag):
        if tag == "li":
            self.in_heading = False
        if self.depth and tag == "div":
            self.depth -= 1

    def handle_data(self, data):
        if self.in_heading:
            self.heading.append(data)
        if self.depth:
            self.bodies[-1].append(data)


@dataclass(frozen=True)
class CatalogEntry:
    title: str
    department: str | None
    number: int | None
    edition_note: str
    catalogued_repeal_date: str | None


def compact(text):
    return "".join(text.split())


def parse_entry(text, department, number, repeal_date):
    edition = EDITION_RE.search(text)
    if edition is None or not (title := compact(text[:edition.start()])):
        raise ValueError(f"missing title or edition note at {department} {number}")
    marked = text[edition.end():].lstrip().startswith("*")
    if marked and repeal_date is None:
        raise ValueError(f"missing catalogue repeal date for {title}")
    return CatalogEntry(
        title, department, number, compact(edition.group()), repeal_date if marked else None
    )


def parse_catalog(raw):
    html = CatalogHTML()
    html.feed(raw.decode("utf-8-sig"))
    html.close()
    heading = compact("".join(html.heading))
    if f"现行有效法律目录（{CATALOG_COUNT}件）" not in heading or "截至2026年3月12日" not in heading:
        raise ValueError("expected the 310-law catalogue dated 2026-03-12")
    if len(html.bodies) != 1 or html.depth:
        raise ValueError("expected one complete SAMR catalogue body")
    body = "".join(html.bodies[0])
    sections = list(DEPARTMENT_RE.finditer(body))
    if tuple(section[1] for section in sections) != DEPARTMENTS:
        raise ValueError("catalogue departments are missing, duplicated or out of order")
    repeal_dates = set(REPEAL_RE.findall(body))
    if len(repeal_dates) > 1:
        raise ValueError("catalogue contains conflicting repeal dates")
    repeal_date = (
        date(*map(int, next(iter(repeal_dates)))).isoformat() if repeal_dates else None
    )
    constitution = parse_entry(body[:sections[0].start()], None, None, repeal_date)
    if constitution.title != "中华人民共和国宪法":
        raise ValueError("expected the Constitution before the numbered departments")
    entries = [constitution]
    for index, section in enumerate(sections):
        end = sections[index + 1].start() if index + 1 < len(sections) else len(body)
        department, count = section[1], int(section[2])
        # The official HTML joins some adjoining entries in a single paragraph.
        items = NUMBER_RE.split(body[section.end():end])
        numbers = [int(value) for value in items[1::2]]
        # SAMR drops the 2 in item 25. The NPC original has 25 on page 27.
        if (
            department == "生态环境法" and len(numbers) >= 25 and numbers[24] == 5
            and compact(items[50]).startswith("中华人民共和国原子能法（2025年通过）")
        ):
            numbers[24] = 25
        if items[0].strip() or len(numbers) != count or numbers != list(range(1, len(numbers) + 1)):
            raise ValueError(f"catalogue numbering does not match the count for {department}")
        entries.extend(
            parse_entry(item, department, number, repeal_date)
            for number, item in zip(numbers, items[2::2])
        )
    if len(entries) != CATALOG_COUNT or len({entry.title for entry in entries}) != len(entries):
        raise ValueError(f"expected {CATALOG_COUNT} distinct catalogue titles")
    return entries


@dataclass(frozen=True)
class ArchiveFile:
    path: bytes
    oid: bytes
    mode: bytes


def git_command(repo, *args):
    return ["git", "-C", str(repo), *args]


def read_archive_tree(repo, commit):
    if not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", commit):
        raise ValueError("use a full lowercase Git commit ID")
    resolved = subprocess.check_output(
        git_command(repo, "rev-parse", "--verify", commit + "^{commit}"), env=GIT_ENV
    ).strip()
    if resolved != commit.encode("ascii"):
        raise ValueError("the specified Git object must be a commit")
    tree = subprocess.check_output(
        git_command(repo, "ls-tree", "-rz", "--full-tree", commit, "--", "宪法", "法律", "决定"),
        env=GIT_ENV,
    )
    archives = defaultdict(list)
    for row in tree.split(b"\0")[:-1]:
        metadata, path = row.split(b"\t", 1)
        mode, _, oid = metadata.split()
        decoded_path = path.decode("utf-8")
        parts = decoded_path.split("/")
        if parts[0] == "宪法" and len(parts) >= 2:
            archives["宪法"].append(ArchiveFile(path, oid, mode))
        elif parts[0] == "法律" and len(parts) >= 3:
            archives["/".join(parts[:2])].append(ArchiveFile(path, oid, mode))
        elif (
            parts[0] == "决定" and len(parts) == 3 and re.fullmatch(r"[0-9]{4}", parts[1])
            and parts[2].endswith(".md")
        ):
            archives[decoded_path].append(ArchiveFile(path, oid, mode))
    if not archives:
        raise ValueError("the commit has no archives under 宪法/, 法律/ or 决定/")
    return archives


def archive_hashes(repo, archives, paths):
    """Hash raw Git blobs in bytewise path order without checking out the tree."""
    locks = {}
    if not paths:
        return locks
    with subprocess.Popen(
        git_command(repo, "cat-file", "--batch"), stdin=subprocess.PIPE,
        stdout=subprocess.PIPE, env=GIT_ENV,
    ) as git:
        for path in sorted(paths):
            files = archives[path]
            digest = sha256()
            archive_path = path.encode("utf-8")
            for file in sorted(files, key=lambda item: item.path):
                if file.mode not in {b"100644", b"100755"}:
                    raise ValueError(f"unsupported file mode in {file.path.decode('utf-8')}")
                git.stdin.write(file.oid + b"\n")
                git.stdin.flush()
                header = git.stdout.readline().split()
                if len(header) != 3 or header[:2] != [file.oid, b"blob"]:
                    raise ValueError(f"cannot read Git blob for {file.path.decode('utf-8')}")
                size = int(header[2])
                contents = git.stdout.read(size)
                if len(contents) != size or git.stdout.read(1) != b"\n":
                    raise ValueError(f"incomplete Git blob for {file.path.decode('utf-8')}")
                relative = (
                    file.path.rsplit(b"/", 1)[-1] if file.path == archive_path
                    else file.path.removeprefix(archive_path + b"/")
                )
                digest.update(relative + b"\0" + sha256(contents).digest())
            locks[path] = {"files": len(files), "sha256": digest.hexdigest()}
        git.stdin.close()
        if git.wait() != 0:
            raise ValueError("git cat-file failed")
    return locks


def match_catalog(entries, archives):
    by_title = defaultdict(list)
    for path in sorted(archives):
        title = compact(path.rsplit("/", 1)[-1]).removeprefix("中华人民共和国")
        year = None
        if path.startswith("决定/"):
            year = path.split("/")[1]
            title = CONGRESS_TERM_RE.sub("", title.removesuffix(".md"))
        by_title[year, title].append(path)
    records = []
    counts = dict.fromkeys(("matched", "missing", "ambiguous"), 0)
    for entry in entries:
        title = entry.title.removeprefix("中华人民共和国")
        year = entry.edition_note[1:5]
        candidates = sorted(by_title[None, title] + by_title[year, CONGRESS_TERM_RE.sub("", title)])
        status = {0: "missing", 1: "matched"}.get(len(candidates), "ambiguous")
        records.append({**asdict(entry), "status": status, "candidates": candidates})
        counts[status] += 1
    return records, counts


def reconcile(catalog, repo, commit):
    entries = parse_catalog(catalog)
    archives = read_archive_tree(repo, commit)
    records, counts = match_catalog(entries, archives)
    matched_paths = {record["candidates"][0] for record in records if record["status"] == "matched"}
    return {
        "catalog": {
            "as_of": AS_OF, "source": CATALOG_URL, "html_source": HTML_URL,
            "html_sha256": sha256(catalog).hexdigest(),
        },
        "upstream_commit": commit,
        "counts": counts,
        "entries": records,
        "archive_sha256": archive_hashes(repo, archives, matched_paths),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--catalog", type=Path, required=True, help="saved official SAMR HTML")
    parser.add_argument("--repo", type=Path, required=True, help="local china-law Git repository")
    parser.add_argument("--commit", required=True, help="full local upstream commit ID")
    args = parser.parse_args()
    try:
        report = reconcile(args.catalog.read_bytes(), args.repo, args.commit)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"error: {exc}\n")
    sys.stdout.buffer.write((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))


if __name__ == "__main__":
    main()
