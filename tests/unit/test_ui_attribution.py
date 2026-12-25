"""Attribution of dataset 72921 on every view that shows figures of imported draws (T-82).

Every input is the ABSTRACT TEST VALUE of test_ui_local_data: none of it is a draw
record; hashes, times and file names are made up and files exist only in temporary
directories.
"""
from __future__ import annotations

import json
import unittest
from pathlib import Path

import pandas as pd
from streamlit.testing.v1 import AppTest

import test_ui_local_data as fixtures
from test_ui_batch_prize import ticket
from test_ui_stats_page import PageBase
from lotto_studio.ui import local_data
from lotto_studio.ui.attribution import (DATASET_URL, ISSUER, LICENCE_URL, NOT_AFFILIATED,
                                         PROCESSED, PROVIDER, STATEMENT)

DIRECT = "tlc:72921-linked-zip"
OWNER = "tlc:72921-linked-zip:owner_supplied"
CDN = "https://cdn.taiwanlottery.com.tw/abstract-test"
TIME = "2001-02-03T04:05:06Z"
ROW_TIME = "2001-01-01T00:00:00Z"  # set by abstract_frame


def record(source_id: str, origin: str, digit: str = "a", time: str = TIME) -> dict[str, str]:
    return {"sha256": digit * 64, "source_id": source_id, "origin": origin, "retrieved_at": time}


def manifest(root: Path, *records: object) -> None:
    lines = [r if isinstance(r, str) else json.dumps(r) for r in records]
    (root / "manifest.jsonl").write_text("\n".join(lines) + "\n", "utf-8")


def rows(source: str, count: int = 60, game: str = "L") -> pd.DataFrame:
    return fixtures.abstract_frame(list(range(1, count + 1)), game=game, source=source)


class ManifestTest(fixtures.Base):
    def health(self) -> local_data.Health:
        health = local_data.load_health(str(self.root), "L")
        self.assertEqual(health.problem, "")
        return health

    def test_recorded_files_and_link_list(self) -> None:
        fixtures.write(self.root, rows(DIRECT, 3))
        manifest(self.root,
                 record(DIRECT, f"{CDN}/a.zip"),
                 record(OWNER, f"owner_supplied:{CDN}/b.zip", "b"),
                 record(DIRECT, f"{'a' * 64}!member.csv", "c"),  # unpacked, not a source file
                 record("data.gov.tw:72921:index", "https://data.gov.tw/abstract", "d"),
                 record("abstract-test", "other.csv", "e"))
        health = self.health()
        self.assertEqual([(f.sha256[0], f.url, f.owner_supplied) for f in health.files],
                         [("a", f"{CDN}/a.zip", False), ("b", f"{CDN}/b.zip", True)])
        self.assertEqual(health.index_file.sha256, "d" * 64)
        self.assertEqual((health.imported[0], health.downloaded, health.other_rows,
                          health.manifest_skipped), (ROW_TIME, True, 0, False))

    def test_records_in_another_format_are_left_out(self) -> None:
        fixtures.write(self.root, rows(DIRECT, 3))
        good = record(DIRECT, f"{CDN}/a.zip")
        manifest(self.root, "not json", "[1]", "[" * 100_000,
                 {**good, "sha256": "[x](https://example.invalid)"},
                 {**good, "sha256": 7}, {**good, "origin": ["x"]}, {**good, "source_id": ["x"]},
                 {**good, "retrieved_at": "yesterday"},
                 {**good, "origin": "https://example.invalid/a.zip"},
                 {**good, "origin": f"{CDN}/a b.zip"},
                 {**good, "origin": f"{CDN}/a\n.zip"})
        health = self.health()
        self.assertEqual((health.files, health.index_file, health.manifest_skipped),
                         ((), None, True))

    def test_no_manifest_and_unreadable_manifest(self) -> None:
        fixtures.write(self.root, rows(OWNER, 3))
        health = self.health()
        self.assertEqual((health.files, health.manifest_skipped, health.downloaded),
                         ((), False, False))
        (self.root / "manifest.jsonl").write_bytes(b"\xff\xfe")
        self.assertTrue(self.health().manifest_skipped)

    def test_import_times_in_another_format_are_not_shown(self) -> None:
        frame = rows(OWNER, 2)
        frame["retrieved_at"] = "**bold**"
        fixtures.write(self.root, frame)
        self.assertEqual(self.health().imported, ())


class ViewsTest(PageBase):
    def views(self) -> dict[str, list[str]]:
        """view name -> texts shown there that carry an attribution."""
        def texts(app: AppTest) -> list[str]:
            self.assert_clean(app)
            return [c.value for c in app.caption if "資料來源顯名" in c.value]

        out = {"策略選號": texts(self.open("策略選號"))}
        app = self.open("歷史統計")  # main figures plus the extra panel of the loaded game
        out["歷史統計"] = texts(app)
        out["策略回測"] = texts(self.open("策略回測"))  # already before a run
        app = self.open("歷史對獎")
        app.session_state["records"] = [ticket()]
        app.radio(key="w_prize_mode").set_value("batch").run()
        out["批次對獎"] = texts(app)
        return out

    def assert_statement(self, text: str) -> None:
        for part in (PROVIDER, DATASET_URL, STATEMENT, LICENCE_URL, ISSUER, PROCESSED,
                     NOT_AFFILIATED, "年份（民國）：999", f"匯入時間（寫入本機資料檔，UTC）：{ROW_TIME}",
                     "尚未完全核實"):
            self.assertIn(part, text)

    def test_every_view_carries_the_statement(self) -> None:
        fixtures.write(self.root, rows(OWNER))
        manifest(self.root, record(OWNER, f"owner_supplied:{CDN}/b.zip", "b"))
        views = self.views()
        self.assertEqual({k: len(v) for k, v in views.items()},
                         {"策略選號": 1, "歷史統計": 2, "策略回測": 1, "批次對獎": 1})
        for name, found in views.items():
            with self.subTest(view=name):
                for text in found:
                    self.assert_statement(text)
                    self.assertIn("「資料健康」", text)
                    self.assertNotIn("取得時間", text)  # nothing was downloaded
                    self.assertNotIn("b" * 64, text)

        app = self.open("資料健康")
        self.assert_statement("\n".join(m.value for m in app.markdown))
        files = "\n".join(c.value for c in app.code)
        self.assertIn("b" * 64, files)
        self.assertIn(f"網址（宣稱值，手動提供）：{CDN}/b.zip\n匯入時間（UTC）：{TIME}", files)
        self.assertNotIn("取得時間", files)

    def test_direct_download_shows_retrieval_time_and_version_evidence(self) -> None:
        fixtures.write(self.root, rows(DIRECT, 3))
        manifest(self.root, record(DIRECT, f"{CDN}/a.zip"),
                 record("data.gov.tw:72921:index", "https://data.gov.tw/abstract", "d"))
        app = self.open("歷史統計")
        text = next(c.value for c in app.caption if "資料來源顯名" in c.value)
        self.assertIn(f"年度檔取得時間（UTC）：{TIME}", text)
        self.assertIn(f"下載連結清單取得時間（UTC）{TIME}", text)
        files = "\n".join(c.value for c in self.open("資料健康").code)
        for part in (f"網址：{CDN}/a.zip\n取得時間（UTC）：{TIME}", "a" * 64, "d" * 64):
            self.assertIn(part, files)

    def test_other_sources_do_not_get_the_attribution(self) -> None:
        fixtures.write(self.root, rows("abstract-test"))
        manifest(self.root, record(DIRECT, f"{CDN}/a.zip"))
        self.assertEqual(set(map(tuple, self.views().values())), {()})
        app = self.open("資料健康")
        self.assertFalse(any(PROVIDER in m.value for m in app.markdown))
        digest = local_data.load_health(str(self.root), "L").digest
        self.assertEqual([c.value for c in app.code], [digest])  # no source file is listed

    def test_mixed_sources_and_hostile_source_name(self) -> None:
        other = fixtures.abstract_frame([4], source="[x](https://example.invalid)")
        fixtures.write(self.root, pd.concat([rows(OWNER, 3), other]))
        app = self.open("資料健康")
        self.assertIn("另有 1 列觀測來自其他來源", "\n".join(m.value for m in app.markdown))
        names = next(t.value for t in app.table if "來源代號" in t.value.columns)["來源代號"]
        self.assertFalse(any("[x](" in n for n in names))
        self.assertTrue(any("本機資料未記錄年度來源檔" in c.value for c in app.caption))


if __name__ == "__main__":
    unittest.main()
