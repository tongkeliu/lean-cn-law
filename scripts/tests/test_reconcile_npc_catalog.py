from hashlib import sha256
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

from reconcile_npc_catalog import DEPARTMENTS, parse_catalog, reconcile  # noqa: E402


def catalog_fixture():
    parts = [
        '<li class="zt_xilan_03">现行有效法律目录（310 件）<br>'
        '（截至 2026 年 3 月 12 日）</li>',
        '<div class="zt_xilan_07">',
        '<p>中华人民共和国宪法（1982 年）</p>',
        '<p>中华人民共和国宪法修正案（1988 年）</p>',
    ]
    for department, count in zip(DEPARTMENTS, (56, 24, 81, 68, 30, 36, 4, 10)):
        parts.append(f"<p>{department}（{count} 件）</p>")
        for number in range(1, count + 1):
            parts.append(f"<p>{number}．测试目录项{department}{number}（2026 年通过）</p>")
    return (
        "".join(parts) + "</div>"
    ).replace(
        "1．测试目录项民法商法1（2026 年通过）</p><p>2．测试目录项民法商法2（2026 年通过）",
        "1．中华人民共和国民 法典（2020 年通过）2．中华人民共和国专利法（2020 年修正）",
    ).replace(
        "4．测试目录项宪法相关法4（2026 年通过）",
        "4．全国人民代表大会常务委员会关于测试的决定（1980 年通过）",
    ).replace(
        "25．测试目录项生态环境法25（2026 年通过）",
        "5．中华人民共和国原子能法（2025 年通过）",
    ).replace(
        "30．测试目录项生态环境法30（2026 年通过）",
        "30．测试目录项生态环境法30（2026 年通过）* “*”表示该法律将于 2026 年 8 月 15 日废止",
    ).encode("utf-8")


class CatalogReconciliationTests(unittest.TestCase):
    def test_catalog_parses_joined_entries_and_known_reprint_error(self):
        rows = parse_catalog(catalog_fixture())
        self.assertEqual(len(rows), 310)
        self.assertEqual(rows[0].title, "中华人民共和国宪法")
        commercial = [row for row in rows if row.department == "民法商法"]
        self.assertEqual([row.title for row in commercial[:2]],
                         ["中华人民共和国民法典", "中华人民共和国专利法"])
        environment = [row for row in rows if row.department == "生态环境法"]
        self.assertEqual((environment[24].number, environment[24].title),
                         (25, "中华人民共和国原子能法"))
        self.assertEqual(environment[29].catalogued_repeal_date, "2026-08-15")
        self.assertIsNone(environment[28].catalogued_repeal_date)

    def test_catalog_rejects_other_numbering_errors_and_snapshots(self):
        raw = catalog_fixture()
        wrong_number = raw.replace("3．测试目录项民法商法3".encode(), "4．测试目录项民法商法3".encode())
        with self.assertRaisesRegex(ValueError, "numbering.*民法商法"):
            parse_catalog(wrong_number)
        with self.assertRaisesRegex(ValueError, "dated 2026-03-12"):
            parse_catalog(raw.replace("3 月 12".encode(), "4 月 12".encode()))

    def test_git_snapshot_hash_and_diagnostics(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)

            def git(*args):
                return subprocess.check_output(
                    ["git", "-C", temp, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                     "-c", "core.autocrlf=false", *args]
                ).decode().strip()

            git("init", "-q")
            files = {
                "宪法/序言.md": b"constitution\n",
                "法律/民法典/a.md": b"first\r\n",
                "法律/民法典/sub/z.md": b"second\n",
                "法律/专利法/README.md": b"candidate A\n",
                "法律/中华人民共和国专利法/README.md": b"candidate B\n",
                "决定/1980/第五届全国人民代表大会常务委员会关于测试的决定.md": b"decision\n",
                "决定/1981/第五届全国人民代表大会常务委员会关于测试的决定.md": b"other year\n",
            }
            for name, content in files.items():
                path = root / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            git("add", "--", "宪法", "法律", "决定")
            git("commit", "-qm", "fixture")
            pin = git("rev-parse", "HEAD")
            raw = catalog_fixture()
            before = reconcile(raw, root, pin)
            (root / "法律/民法典/a.md").write_bytes(b"worktree edit\n")
            (root / "法律/民法典/untracked.md").write_bytes(b"new file\n")
            self.assertEqual(before, reconcile(raw, root, pin))
            self.assertEqual(before["catalog"]["html_sha256"], sha256(raw).hexdigest())
            rows = {row["title"]: row for row in before["entries"]}
            self.assertEqual(rows["中华人民共和国民法典"]["candidates"], ["法律/民法典"])
            self.assertEqual(rows["中华人民共和国专利法"]["status"], "ambiguous")
            self.assertEqual(rows["中华人民共和国专利法"]["candidates"],
                             ["法律/专利法", "法律/中华人民共和国专利法"])
            self.assertEqual(rows["中华人民共和国原子能法"]["status"], "missing")
            decision = "决定/1980/第五届全国人民代表大会常务委员会关于测试的决定.md"
            self.assertEqual(rows["全国人民代表大会常务委员会关于测试的决定"]["candidates"],
                             [decision])
            decision_digest = sha256(
                decision.rsplit("/", 1)[-1].encode() + b"\0" + sha256(files[decision]).digest()
            ).hexdigest()
            self.assertEqual(before["archive_sha256"][decision],
                             {"files": 1, "sha256": decision_digest})
            self.assertEqual(before["counts"], {"matched": 3, "missing": 306, "ambiguous": 1})
            expected = sha256(
                b"a.md\0" + sha256(files["法律/民法典/a.md"]).digest()
                + b"sub/z.md\0" + sha256(files["法律/民法典/sub/z.md"]).digest()
            ).hexdigest()
            self.assertEqual(before["archive_sha256"]["法律/民法典"],
                             {"files": 2, "sha256": expected})
            self.assertNotIn("法律/专利法", before["archive_sha256"])
            with self.assertRaisesRegex(ValueError, "full lowercase"):
                reconcile(raw, root, "HEAD")

            (root / "法律/民法典/a.md").unlink()
            git("add", "--", "法律/民法典/a.md")
            git("commit", "-qm", "remove an archive file")
            self.assertNotEqual(before["archive_sha256"]["法律/民法典"],
                                reconcile(raw, root, git("rev-parse", "HEAD"))["archive_sha256"]["法律/民法典"])


if __name__ == "__main__":
    unittest.main()
