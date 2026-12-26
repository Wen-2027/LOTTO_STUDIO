"""Checks restored under D-089 / D-090: the D-091 C1 set, as far as real input can reach.

Damaged files are really exported ones altered; tickets come from the shipped generator;
refused parameters are real values gone wrong; connections really are refused and folders
really cannot be read. No server answer, token, session, DSM output, record of an operation,
time or draw row is made up. Three checks at the end read only the shipped source or a
shipped pattern: they are supplements, not replacements.
"""
from __future__ import annotations

import ast
import base64
import contextlib
import csv
import getpass
import io
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

from starlette.exceptions import HTTPException
from streamlit.runtime.memory_uploaded_file_manager import MemoryUploadedFileManager
from streamlit.runtime.uploaded_file_manager import UploadedFileRec
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "deploy" / "nas"))

import install  # noqa: E402
import nas_run  # noqa: E402
import owner_pc  # noqa: E402

from lotto_studio.data import provenance  # noqa: E402
from lotto_studio.domain import DEFAULT_RELAX_ORDER, parse_request  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.stats import extra_statistics  # noqa: E402
from lotto_studio.ui import remote, upload_guard as guard  # noqa: E402
from lotto_studio.ui.profile import (MAX_BYTES as PROFILE_MAX, ProfileError,  # noqa: E402
                                     build_profile, parse_profile)
from lotto_studio.ui.records import (MAX_BYTES, from_result, parse_upload,  # noqa: E402
                                     to_csv, to_json)


def settings_file() -> bytes:
    """A settings file as the product writes it."""
    request = parse_request({
        "game": "P", "m": 3, "mode": "strict", "h4_disjoint": False,
        "relax_order": ["S03", *(c for c in DEFAULT_RELAX_ORDER if c != "S03")]})
    conditions = {c: s.to_dict() for c, s in request.conditions.items()}
    return build_profile("P", request.mode, request.m, request.h4_disjoint,
                         request.h6_second_disjoint, conditions, request.relax_order).encode()


def made(**extra: object) -> list[dict]:
    """Records of tickets the shipped generator just made."""
    request = {"game": "P", "m": 2, "mode": "strict", "h4_disjoint": True,
               "h6_second_disjoint": True, "seed": 3, **extra}
    response = generate(request)
    assert response.tickets
    return from_result(request, response)


class SettingsFileTest(unittest.TestCase):
    def test_rejected_files(self) -> None:
        data = settings_file()
        parse_profile(data)  # the unaltered file is accepted

        def altered(**changes: object) -> bytes:
            return json.dumps({**json.loads(data), **changes}).encode()

        def condition(cid: str, params: dict) -> bytes:
            conditions = json.loads(data)["conditions"]
            conditions[cid] = {**conditions.get(cid, {}), "params": params}
            return altered(conditions=conditions)

        short = {k: v for k, v in json.loads(data).items() if k != "m"}
        cases = {
            "not json": data[:1],
            "not utf-8": b"\xff\xfe" + data,
            "deep": b"[" * 50_000 + data,
            "too big": data + b" " * PROFILE_MAX,
            "duplicate key": data.replace(b"{", b'{"m": 1,', 1),
            "other schema": altered(schema="x"),
            "bool version": altered(version=True),
            "unknown key": altered(history=[]),
            "records key": altered(records=[]),
            "seed key": altered(seed=1),
            "missing key": json.dumps(short).encode(),
            "bad mode": altered(mode="loose"),
            "bool m": altered(m=True),
            "over cap": altered(m=9),
            "unknown condition": altered(conditions={"S99": {}}),
            "unknown param": condition("S02", {"x": 1}),
            "old S05": condition("S05", {"range": [1, 6]}),
            "nan": condition("S01", {"beta": float("nan")}),
            "short order": altered(relax_order=json.loads(data)["relax_order"][:-1]),
        }
        for name, content in cases.items():
            with self.subTest(name=name), self.assertRaises(ProfileError):
                parse_profile(content)


class RecordFileTest(unittest.TestCase):
    def test_old_settings_are_refused_with_a_reason(self) -> None:
        text = to_json(made(conditions={"S05": {"params": {"tau": 19, "big": [2, 3, 4]}},
                                        "S06": {"params": {"hot_n": 9}}})[:1])
        self.assertEqual(parse_upload("a.json", text.encode())[1], [])
        for cid, new, old, value in (("S05", "big", "range", [1, 6]), ("S06", "hot_n", "h", 10)):
            with self.subTest(cid=cid):
                data = json.loads(text)
                params = data["settings"][0]["conditions"][cid]["params"]
                del params[new]
                params[old] = value
                loaded, errors = parse_upload("a.json", json.dumps(data).encode())
                self.assertEqual(loaded, [])
                self.assertIn("舊版", errors[0])
                self.assertIn("不支援的參數", errors[0])

    def test_bad_rows_are_reported_and_good_rows_kept(self) -> None:
        header, good = list(csv.reader(io.StringIO(to_csv(made(m=1)))))

        def row(**cells: str) -> list[str]:
            return [cells.get(name, value) for name, value in zip(header, good)]

        rows = [good, row(n2=good[1]), row(n6="39"), row(second="9"), row(game="L"),
                row(game="X"), row(n6=good[6] + ".0"), good[:3]]
        out = io.StringIO()
        csv.writer(out, lineterminator="\r\n").writerows([header, *rows])
        loaded, errors = parse_upload("a.csv", out.getvalue().encode())
        self.assertEqual(len(loaded), 1)
        self.assertEqual(len(errors), 7)
        self.assertTrue(errors[0].startswith("第 3 列"))

    def test_file_level_limits(self) -> None:
        records = made(m=1)
        sheet, text = to_csv(records).encode(), to_json(records).encode()
        header, row = sheet.split(b"\r\n")[:2]
        unknown = json.loads(text)
        del unknown["format"]
        cases = {
            "big.csv": sheet * (MAX_BYTES // len(sheet) + 1),
            "rows.csv": b"\r\n".join([header, *[row] * 1001]),
            "header.csv": sheet.replace(b"game", b"Game", 1),
            "quote.csv": header + b'\r\n"' + row[:1],
            "latin.csv": b"\xff\xfe" + sheet,
            "deep.json": b"[" * 100_000 + text,
            "other.json": json.dumps(unknown).encode(),
            "a.txt": b"",
            "b.txt": sheet,
        }
        for name, data in cases.items():
            with self.subTest(name=name):
                loaded, errors = parse_upload(name, data)
                self.assertEqual((loaded, len(errors)), ([], 1))

    def test_bad_json_records(self) -> None:
        data = json.loads(to_json(made(m=1)))
        del data["settings"]
        good = data["records"][0]
        del good["settings_ref"]
        data["records"] = [good, {**good, "note": "x"}, {**good, "second": True},
                           {**good, "game": ["P"]}, {**good, "main": None},
                           {**good, "settings_ref": 0}, 5]
        loaded, errors = parse_upload("a.json", json.dumps(data).encode())
        self.assertEqual((len(loaded), len(errors)), (1, 6))


class SessionMessageTest(unittest.TestCase):
    def test_messages_that_say_nothing(self) -> None:
        def script() -> None:
            import streamlit as st

            from lotto_studio.ui import remote

            for message in (None, "", 1, [], {}, {"late": 5}, {"held": True}):
                remote.receive(message)
                st.text("remote_held" in st.session_state)

        app = AppTest.from_function(script, default_timeout=60).run()  # a real session
        self.assertEqual(list(app.exception), [])
        self.assertEqual([t.value for t in app.text], ["False"] * 7)


class UploadLimitTest(unittest.TestCase):
    """The real upload manager, filled with bytes of a really exported record file."""

    def setUp(self) -> None:
        guard.install()
        guard.install()  # installing again must change nothing
        self.manager = MemoryUploadedFileManager("/_stcore/upload_file")
        self.export = to_csv(made(m=50, h4_disjoint=False, h6_second_disjoint=False)
                             ).encode("utf-8-sig")

    def file(self, size: int, name: str = "lotto_records.csv") -> UploadedFileRec:
        data = (self.export * (size // len(self.export) + 1))[:size]
        return UploadedFileRec(file_id=uuid.uuid4().hex, name=name, type="text/csv", data=data)

    def add(self, session: str, size: int) -> str:
        record = self.file(size)
        self.manager.add_file(session, record)
        return record.file_id

    def stored(self, session: str, ids: list[str]) -> list[str]:
        found = {f.file_id for f in self.manager.get_files(session, ids)}
        return [i for i in ids if i in found]

    def assert_rejected(self, session: str, record: UploadedFileRec) -> None:
        with self.assertRaises(HTTPException) as caught:
            self.manager.add_file(session, record)
        self.assertEqual(caught.exception.status_code, 413)
        self.assertEqual(self.manager.get_files(session, [record.file_id]), [])

    def test_session_bytes_cap_evicts_own_oldest(self) -> None:
        session = uuid.uuid4().hex
        ids = [self.add(session, 900_000) for _ in range(3)]
        self.assertEqual(self.stored(session, ids), ids[1:])

    def test_session_file_count_evicts_oldest(self) -> None:
        session = uuid.uuid4().hex
        ids = [self.add(session, 0) for _ in range(guard.SESSION_MAX_FILES + 3)]
        self.assertEqual(self.stored(session, ids), ids[-guard.SESSION_MAX_FILES:])

    def test_oversized_file_rejected_and_others_kept(self) -> None:
        session = uuid.uuid4().hex
        kept = self.add(session, 10)
        text, over = self.export.decode("utf-8-sig"), guard.SESSION_MAX_BYTES + 1
        long_name = (text * (over // len(text) + 1))[:over]  # the name counts, not only the data
        self.assert_rejected(session, self.file(0, name=long_name))
        self.assertEqual(self.stored(session, [kept]), [kept])

    def test_global_cap_spans_sessions_and_keeps_own_files(self) -> None:
        mine, others = uuid.uuid4().hex, []
        kept = self.add(mine, 10)
        for _ in range(guard.GLOBAL_MAX_BYTES // 1_000_000 - 1):
            others.append(uuid.uuid4().hex)
            self.add(others[-1], 1_000_000)
        self.assert_rejected(mine, self.file(1_000_000))
        self.assertEqual(self.stored(mine, [kept]), [kept])
        self.manager.remove_session_files(others[0])
        self.add(mine, 900_000)

    def test_global_file_count_cap(self) -> None:
        for _ in range(guard.GLOBAL_MAX_FILES):
            self.add(uuid.uuid4().hex, 0)
        self.assert_rejected(uuid.uuid4().hex, self.file(0))


class ManifestLineTest(unittest.TestCase):
    def test_unreadable_lines_are_left_out(self) -> None:
        """Lines made from a really exported file. No source record is written or altered."""
        export = to_json(made(m=1)).encode()
        with tempfile.TemporaryDirectory() as temp:
            for name, line in (("cut", export[:-1]), ("list", b"[" + export + b"]"),
                               ("deep", b"[" * 100_000 + export)):
                with self.subTest(name=name):
                    (Path(temp) / "manifest.jsonl").write_bytes(line + b"\n")
                    self.assertEqual(provenance.read_facts(Path(temp)), ((), True))


class ExtraStatisticsParameterTest(unittest.TestCase):
    def test_bad_input_is_reported_not_raised(self) -> None:
        bad = [
            ((), "X", None), ((), None, None), ((), ["P"], None),
            ((), "P", []), ((), "P", {"h": 1}), ((), "P", {"W": 5}),
            ((), "P", {"W": True}), ((), "P", {"hot_n": 8}),
            ((), "P", {"hot_n": 5, "cold_n": 4}), ((), "P", {"theta": 0}),
            ((), "P", {"r": 6}), (None, "P", None), ([{}], "P", None),
        ]
        for index, (data, game, params) in enumerate(bad):
            with self.subTest(index=index):
                out = extra_statistics(data, game, params)
                self.assertEqual(out.error.value, "INVALID_REQUEST")
                self.assertTrue(out.messages)


class InstallerCommandTest(unittest.TestCase):
    def test_unknown_command(self) -> None:
        digest = nas_run.code_digest(ROOT)
        with contextlib.redirect_stderr(io.StringIO()):
            for argv in ([], ["remove"], ["install"], ["install", "x"], ["check"], ["verify", "x"],
                         ["cli", "status"], ["install", digest, "x"], ["publish"],
                         ["publish-on", "x"], ["publish_on"], ["auto"], ["auto", "x"],
                         ["auto", digest, "x"], ["auto", "drill"]):
                with self.subTest(argv=argv[:1]):
                    self.assertEqual(install.main(argv), 2)


class DanglingLinkTest(unittest.TestCase):
    def test_a_dangling_link_is_no_obstacle(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            top = Path(temp).resolve()
            folder = top / "share" / "deps"
            (folder / "bin").mkdir(parents=True)
            (folder / "bin" / "plain").write_bytes(Path(install.__file__).read_bytes())
            (folder / "bin" / "python").symlink_to(top / "absent")
            root, chown, seen = os.geteuid() == 0, os.chown, []

            def change(path: str, user: int, group: int, *, follow_symlinks: bool = True) -> None:
                seen.append((Path(path).name, follow_symlinks))
                # a real change either way; without root only our own group may be given
                chown(path, user, group if root else os.getegid(),
                      follow_symlinks=follow_symlinks)

            owner = install.ID if root else os.geteuid()
            try:
                with mock.patch.object(install.os, "chown", change):
                    install.Nas(top / "share", ROOT).own(folder, owner, 0o755, 0o755)
                self.assertEqual(len(seen), 4)
                self.assertFalse(any(follow for _, follow in seen))
                self.assertEqual((folder / "bin" / "plain").stat().st_mode & 0o777, 0o755)
                self.assertTrue((folder / "bin" / "python").is_symlink())
            finally:
                if root:  # a root without CAP_DAC_OVERRIDE could not delete them
                    for item in [folder, *folder.rglob("*")]:
                        chown(str(item), 0, 0, follow_symlinks=False)


# Runs the real damage() as an account that the folder's permissions really stop.
AS_PLAIN_ACCOUNT = """
import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import owner_pc
if os.geteuid() == 0:
    os.setgroups([]); os.setgid(65534); os.setuid(65534)
try:
    print(len(owner_pc.damage(Path(sys.argv[2]))))
except PermissionError:
    print("PermissionError")
"""


class OwnerPcFailureTest(unittest.TestCase):
    """Real ssh against a port of this computer that really refuses, real permissions."""

    def refused(self, *argv: object) -> tuple[int, str]:
        out = io.StringIO()
        with socket.socket() as held:
            held.bind(("127.0.0.1", 0))  # bound and not listening: connections are refused
            command, *rest = argv
            full = [command, "--ssh", f"{getpass.getuser()}@127.0.0.1",
                    "--port", held.getsockname()[1], *rest]
            with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                code = owner_pc.main([str(a) for a in full])
        return code, out.getvalue()

    def test_a_refused_connection_leaves_nothing_in_the_way(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            to = Path(temp) / "backup"
            code, text = self.refused("backup", "--to", to)
            self.assertEqual(code, 1, text)
            self.assertEqual([p.name for p in to.iterdir()], ["backup_log.jsonl"])
            lines = (to / "backup_log.jsonl").read_text("utf-8").splitlines()
            self.assertEqual([json.loads(line)["ok"] for line in lines], [False])

    def test_a_key_that_cannot_be_registered_points_to_the_manual_backup(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            key = Path(temp) / "key"  # ssh-keygen really makes it
            code, text = self.refused("backup-key", "--key", key)
            self.assertEqual(code, 1, text)
            self.assertIn("手動備份", text)
            self.assertTrue(key.with_name("key.pub").is_file())

    def test_a_folder_that_cannot_be_read_is_not_called_damaged(self) -> None:
        def judged(kept: Path) -> str:
            done = subprocess.run(
                [sys.executable, "-B", "-c", AS_PLAIN_ACCOUNT, str(ROOT / "deploy" / "nas"),
                 str(kept)], capture_output=True, text=True, timeout=120)
            self.assertEqual(done.returncode, 0, done.stderr[-2000:])
            return done.stdout.strip()

        with tempfile.TemporaryDirectory() as temp:
            os.chmod(temp, 0o755)
            for name, locked in (("folder", "raw"), ("list", "SHA256SUMS")):
                with self.subTest(name=name):
                    kept = Path(temp) / name
                    kept.mkdir(mode=0o755)
                    kept.chmod(0o755)
                    target = kept / locked
                    if locked == "raw":
                        target.mkdir()
                    else:
                        target.touch()
                    target.chmod(0o755)
                    self.assertNotEqual(judged(kept), "PermissionError")  # readable: judged
                    target.chmod(0)
                    try:
                        self.assertEqual(judged(kept), "PermissionError")
                    finally:
                        target.chmod(0o755)


class SupplementTest(unittest.TestCase):
    """Static or pattern only. The checks they stand beside stay unverified."""

    @staticmethod
    def receive() -> ast.FunctionDef:
        source = Path(remote.__file__).read_text("utf-8")
        return next(n for n in ast.parse(source).body
                    if isinstance(n, ast.FunctionDef) and n.name == "receive")

    def test_static_length_is_checked_before_decoding(self) -> None:
        tried = next(n for n in self.receive().body if isinstance(n, ast.Try))
        body = [ast.unparse(n) for n in tried.body]
        check = next(i for i, text in enumerate(body) if "len(text) > 4 *" in text
                     and "raise bundle.BundleError" in text)
        decode = next(i for i, text in enumerate(body) if "b64decode" in text)
        self.assertLess(check, decode)

    def test_static_a_refused_bundle_is_noted_as_seen(self) -> None:
        tried = next(n for n in self.receive().body if isinstance(n, ast.Try))
        handler = next(h for h in tried.handlers if ast.unparse(h.type) == "ValueError")
        self.assertIn("state[_SEEN] = seen", [ast.unparse(n) for n in handler.body])

    def test_pattern_of_each_publish_setting(self) -> None:
        forms = [form for _, form in install.PUBLISHING.values()]
        repo, token, key = forms
        real = base64.b64encode(os.urandom(32)).decode()  # as deploy/nas/README.md makes one
        self.assertTrue(re.fullmatch(key, real))
        for form, value in ((repo, "name"), (repo, "Wen-2027/LOTTO_STUDIO\nLOTTO_UID=0"),
                            (token, "a b"), (token, "$X" * 20), (key, real[:-1]),
                            (key, real + "$")):
            with self.subTest(value=value[:4]):
                self.assertIsNone(re.fullmatch(form, value))


if __name__ == "__main__":
    unittest.main()
