"""D-091 core A5: what can be added with inputs D-089 allows (A5_STATIC.md, class 3).

Keys come from the documented generator, data files hold their header and no row, bundles,
exports, code copies and run records are made here by the product and then altered, sizes
are filled with zero bytes that only meet a length check, times are read from the system
clock, and files, accounts and processes are the real ones. No server answer, token,
session, draw row or hand-written time is used. The register is not changed by this file.
"""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from typing import Any, Callable
from unittest import mock

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
for folder in ("src", "scripts", "deploy/nas", "tools"):
    sys.path.insert(0, str(ROOT / folder))

import check_repo  # noqa: E402
import data_cli  # noqa: E402
import install  # noqa: E402
import nas_run  # noqa: E402
import owner_acceptance  # noqa: E402
import owner_pc  # noqa: E402
import owner_report  # noqa: E402
from lotto_studio.data import blobstore, bundle, daily, draws, publish, runs  # noqa: E402
from lotto_studio.engine import generate  # noqa: E402
from lotto_studio.ui import local_data, records, remote  # noqa: E402

SHA = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True,
                     text=True).stdout.strip()
EMPTY = (",".join(draws.CANONICAL) + "\n").encode()
MEMBERS = dict.fromkeys(bundle.MEMBERS, EMPTY)
KEY_TEXT = base64.b64encode(os.urandom(32)).decode()
KEY = bundle.parse_key(KEY_TEXT)
PUBLIC = bundle.parse_verify_key(bundle.verify_key(KEY))
OTHER = base64.b64decode(base64.b64encode(os.urandom(32)))
L_DAILY, P_DAILY = bundle.DAILY


def plaintext(blob: bytes) -> bytes:
    """What remote.js would send for this bundle."""
    head, start = len(bundle.HEADER), len(bundle.HEADER) + bundle.NONCE_BYTES
    return AESGCM(KEY).decrypt(blob[head:start], blob[start:], blob[:head])


def parts(plain: bytes) -> tuple[dict[str, Any], bytes]:
    """(manifest, member bytes) of a real plaintext."""
    body = plain[bundle.SIGNATURE_BYTES:]
    end = 4 + int.from_bytes(body[:4], "big")
    return json.loads(body[4:end]), body[end:]


def signed(body: bytes, key: bytes = KEY, header: bytes = bundle.HEADER) -> bytes:
    return bundle._signing_key(key).sign(header + body) + body


def body_of(manifest: bytes, members: bytes) -> bytes:
    return len(manifest).to_bytes(4, "big") + manifest + members


def compact(value: object) -> bytes:
    return json.dumps(value, separators=(",", ":")).encode()


class TamperedBundleTest(unittest.TestCase):
    """A real pack of header-only files, altered and signed again with the same key."""

    def setUp(self) -> None:
        self.floor = bundle.now_utc()
        self.plain = plaintext(bundle.pack(MEMBERS, SHA, KEY))
        self.manifest, self.members = parts(self.plain)

    def refused(self, reason: str, body: bytes) -> None:
        with self.assertRaisesRegex(bundle.BundleError, reason):
            bundle.open_plain(signed(body), PUBLIC, self.floor)

    def altered(self, reason: str, change: Callable[[dict[str, Any]], object]) -> None:
        manifest = json.loads(compact(self.manifest))
        change(manifest)
        self.refused(reason, body_of(compact(manifest), self.members))

    def test_the_helper_leaves_a_real_bundle_readable(self) -> None:
        same = signed(body_of(compact(self.manifest), self.members))
        self.assertEqual(same, self.plain)
        self.assertEqual(bundle.open_plain(same, PUBLIC, self.floor).members, MEMBERS)

    def test_strict_manifest(self) -> None:
        cut = self.manifest["created_at"][:-1]
        for reason, change in (
                ("manifest fields", lambda m: m.update(extra=m["code_sha"])),
                ("manifest fields", lambda m: m.pop("sources")),
                ("member list", lambda m: m["members"][0].update(path=m["code_sha"])),
                ("run record", lambda m: m["run"].update(attempt=m["code_sha"])),
                ("created_at", lambda m: m.update(created_at=cut)),
                ("code_sha", lambda m: m.update(code_sha=m["code_sha"][:7])),
                ("bad member size", lambda m: m["members"][0].update(size=True)),
                ("bad member size",
                 lambda m: m["members"][0].update(size=bundle.MAX_MEMBER + 1)),
                ("does not match",
                 lambda m: m["members"][0].update(sha256=m["members"][0]["sha256"][::-1])),
                ("source records", lambda m: m.update(sources={})),
                ("source records", lambda m: m.update(sources_skipped=1))):
            with self.subTest(reason=reason):
                self.altered(reason, change)

    def test_altered_bytes_around_the_manifest(self) -> None:
        text = compact(self.manifest)
        repeated = text[:-1] + b',"code_sha":' + compact(self.manifest["code_sha"]) + b"}"
        self.refused("after the last", body_of(text, self.members + self.members[-1:]))
        self.refused("not valid JSON", body_of(text[:-1], self.members))
        self.refused("repeats a field", body_of(repeated, self.members))
        self.refused("manifest length",
                     (bundle.MAX_MANIFEST + 1).to_bytes(4, "big") + text + self.members)
        for short in (b"", text[:2]):
            self.refused("manifest length", short)

    def test_only_the_known_members(self) -> None:
        for change in (lambda m: m["members"][0].update(name=m["members"][0]["name"][1:]),
                       lambda m: m["members"].reverse(),
                       lambda m: m["members"].append(m["members"][0]),
                       lambda m: m["members"].pop(),
                       lambda m: m["members"].insert(0, {**m["members"][0], "name": L_DAILY})):
            self.altered("unknown, missing or reordered", change)
        for extra in ("observations/" + SHA, "../" + bundle.MEMBERS[0]):
            with self.subTest(extra=extra), \
                    self.assertRaisesRegex(bundle.BundleError, "members must be"):
                bundle.pack(MEMBERS | {extra: EMPTY}, SHA, KEY)

    def test_daily_files_one_or_both_and_bad_reasons(self) -> None:
        for names in ((L_DAILY,), (P_DAILY,), (P_DAILY, L_DAILY)):
            members = MEMBERS | dict.fromkeys(names, EMPTY)
            opened = bundle.unpack(bundle.pack(members, SHA, KEY), KEY, self.floor)
            self.assertEqual(opened.members, members)
        for bad in ({L_DAILY: SHA}, {bundle.MEMBERS[0]: "source"}, {L_DAILY: ["source"]},
                    [L_DAILY], None):
            with self.subTest(bad=bad):
                self.altered("daily_skipped", lambda m: m.update(daily_skipped=bad))

    def test_left_out_reasons_come_back_and_a_signed_bundle_grows_old(self) -> None:
        members = MEMBERS | {L_DAILY: EMPTY}
        skipped = {P_DAILY: "source"}
        blob = bundle.pack(members, SHA, KEY, daily_skipped=skipped)
        opened = bundle.unpack(blob, KEY, self.floor)
        self.assertEqual((opened.members, opened.daily_skipped), (members, skipped))
        time.sleep(1.1)  # the clock itself moves past the second of the bundle
        with self.assertRaises(bundle.StaleBundle):
            bundle.open_plain(plaintext(blob), PUBLIC, bundle.now_utc())

    def test_signature_key_and_header(self) -> None:
        body = self.plain[bundle.SIGNATURE_BYTES:]
        for plain in (bytes(bundle.SIGNATURE_BYTES) + body, signed(body, OTHER), b"", body,
                      signed(body, header=b""),
                      signed(body, header=bundle.UNSIGNED_HEADER)):
            with self.assertRaises(bundle.BadSignature):
                bundle.open_plain(plain, PUBLIC, self.floor)

    def test_parts_of_two_signed_bundles_cannot_be_mixed(self) -> None:
        time.sleep(1.1)  # the second pack gets another created_at
        other = plaintext(bundle.pack(MEMBERS, SHA, KEY))
        size = bundle.SIGNATURE_BYTES
        self.assertEqual(len(other), len(self.plain))
        self.assertNotEqual(other, self.plain)
        for mixed in (self.plain[:size] + other[size:], other[:size] + self.plain[size:]):
            with self.assertRaises(bundle.BadSignature):
                bundle.open_plain(mixed, PUBLIC, self.floor)


class BundleParameterTest(unittest.TestCase):
    def test_keys_of_a_wrong_length_or_form(self) -> None:
        floor = bundle.now_utc()
        blob = bundle.pack(MEMBERS, SHA, KEY)
        for bad in (KEY[:0], KEY[:16], KEY + KEY[:1]):
            with self.subTest(length=len(bad)), \
                    self.assertRaisesRegex(bundle.BundleError, "key must be"):
                bundle.unpack(blob, bad, floor)
        for text in ("", KEY_TEXT[:-1], "!" + KEY_TEXT, base64.b64encode(KEY[:16]).decode()):
            with self.assertRaises(bundle.BadKey):
                bundle.parse_key(text)
        public = bundle.verify_key(KEY)
        for text in ("", bundle.VERIFY_PREFIX, f"{bundle.VERIFY_PREFIX} {KEY_TEXT}x",
                     public.removeprefix(bundle.VERIFY_PREFIX)):
            with self.assertRaises(bundle.BadKey):
                bundle.parse_verify_key(text)

    def test_the_minimum_itself_is_accepted_and_an_unusable_one_is_not(self) -> None:
        floor = bundle.now_utc()
        blob = bundle.pack(MEMBERS, SHA, KEY)
        created = bundle.unpack(blob, KEY, floor).created_at
        self.assertEqual(bundle.unpack(blob, KEY, created).created_at, created)
        for floor in (None, "", 0, created[:10]):
            with self.subTest(floor=floor), \
                    self.assertRaisesRegex(bundle.BundleError, "not_before must be"):
                bundle.unpack(blob, KEY, floor)

    def test_neither_get_nor_put_can_be_replaced(self) -> None:
        def method(*args: object) -> None:
            return None
        mixin = type("Mixin", (), {"put": method})
        for bases, body in (((blobstore.DirectoryStore,), {"get": method}),
                            ((blobstore.BlobStore,), {"get": method}),
                            ((mixin, blobstore.BlobStore), {})):
            with self.assertRaisesRegex(TypeError, "_read and _write"):
                type("Skips", bases, body)


class PublishRefusalTest(unittest.TestCase):
    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.data, self.out = Path(temp.name) / "data", Path(temp.name) / "out"
        for name, content in MEMBERS.items():
            (self.data / name).parent.mkdir(parents=True, exist_ok=True)
            (self.data / name).write_bytes(content)

    def test_a_data_file_with_an_altered_header_sends_nothing(self) -> None:
        (self.data / bundle.MEMBERS[0]).write_bytes(EMPTY.replace(b",", b";", 1))
        with self.assertRaises(draws.DataError):
            publish.publish(self.data, blobstore.DirectoryStore(self.out), KEY_TEXT, SHA)
        self.assertFalse(self.out.exists())

    def test_daily_files_that_are_left_out_say_why(self) -> None:
        """Only the daily step: publish() itself needs observation rows to get here."""
        self.assertTrue(daily.enabled())
        self.assertEqual(publish._checked_daily(self.data), ({}, {}))
        (self.data / "daily").mkdir()
        for content, expected in ((EMPTY, {}), (b"", {L_DAILY: "unreadable"}),
                                  (EMPTY[1:], {L_DAILY: "unreadable"}),
                                  (bytes(daily.MAX_DAILY + 1), {L_DAILY: "size"})):
            (self.data / L_DAILY).write_bytes(content)
            with self.subTest(length=len(content)):
                self.assertEqual(publish._checked_daily(self.data), ({}, expected))

    def test_the_command_line_refuses_with_exit_2(self) -> None:
        errors = io.StringIO()
        with mock.patch.dict(os.environ, {"LOTTO_BUNDLE_KEY": KEY_TEXT}), \
                contextlib.redirect_stderr(errors):
            code = data_cli.main(["--data-dir", str(self.data), "publish",
                                  "--to", str(self.out), "--code-ref", SHA])
        self.assertEqual(code, 2)
        self.assertIn("DENIED", errors.getvalue())
        self.assertNotIn(KEY_TEXT, errors.getvalue())
        self.assertFalse((self.out / blobstore.BUNDLE_NAME).exists())


class PathAndCodeTest(unittest.TestCase):
    """NAS and Owner PC guards on real files, processes and accounts."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.temp = Path(temp.name)

    def test_links_and_a_folder_that_only_starts_like_data(self) -> None:
        (self.temp / "back").symlink_to(ROOT / "tests")
        for bad in (ROOT / "datax", self.temp / "back"):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                data_cli.check_data_dir(bad, ROOT)
        data_cli.check_data_dir(self.temp / "outside", ROOT)

    def test_data_and_archive_names_are_not_allowed_in_the_repository(self) -> None:
        for rel in ("data/raw/x.bin", "data/canonical/draws_L.csv", "data/x.py", "x.zip", "a.csv", "a.json", "a.txt", "a.pkl",
                    ".env.local", ".ENV", "Secrets.toml", "id_rsa"):
            with self.subTest(rel=rel):
                self.assertFalse(check_repo.is_allowed(rel))

    def test_the_commit_log_reaches_below_head(self) -> None:
        def git(*args: str) -> None:
            subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                            "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null",
                            *args], cwd=self.temp, check=True, capture_output=True, timeout=60)
        git("init", "-q")
        for message in (SHA, SHA[::-1]):
            git("commit", "-q", "--allow-empty", "-m", "head", "-m", message)
        log = check_repo.commit_log(self.temp)
        self.assertIn(SHA, log)
        self.assertIn(SHA[::-1], log)

    def test_two_real_old_messages_are_found_without_the_exception_list(self) -> None:
        """The two published commits of the exception list; only that list is emptied."""
        records_ = []
        for sha in sorted(check_repo.KNOWN_LINK_COMMITS):
            done = subprocess.run(["git", "log", "-1", "-z", "--format=%H%n%B", sha],
                                  cwd=ROOT, capture_output=True, timeout=60)
            if done.returncode:
                self.skipTest("the old commits are not in this clone")
            records_.append(done.stdout.decode("utf-8", "replace").rstrip("\0"))
        log = "\0".join(records_)
        self.assertEqual(check_repo.scan_messages(log), [])
        with mock.patch.object(check_repo, "KNOWN_LINK_COMMITS", frozenset()):
            found = check_repo.scan_messages(log)
            upper = check_repo.scan_messages("\0".join(
                r.partition("\n")[0] + "\n" + r.partition("\n")[2].upper() for r in records_))
        wanted = [f"commit {r[:7]}: session link or ID in message" for r in records_]
        self.assertEqual((found, upper), (wanted, wanted))

    def test_planted_modules_do_not_stand_in(self) -> None:
        for name in ("install.py", "nas_run.py"):
            shutil.copyfile(ROOT / "deploy" / "nas" / name, self.temp / name)
        self.assertNotIn("sys.path.insert",
                         Path(install.__file__).read_text("utf-8"))
        for name in ("signal.py", "nas_run.so", "json.py"):
            (self.temp / name).write_bytes(b"")
        done = subprocess.run([sys.executable, "-I", "-B", str(self.temp / "install.py")],
                              capture_output=True, timeout=60)
        self.assertEqual(done.returncode, 2, done.stderr)

    def test_only_python_files_are_deployed_and_no_link(self) -> None:
        for name in ("a.py", "a.so", "run.sh"):
            (self.temp / name).write_bytes(b"")
        (self.temp / "sub").mkdir()
        (self.temp / "link.py").symlink_to("a.py")
        names = ["a.py", "a.so", "run.sh", "sub", "link.py"]
        self.assertEqual(install.not_code(str(self.temp), names), ["a.so", "run.sh", "link.py"])

    def test_a_delivered_code_tree_altered_by_one_byte_is_refused(self) -> None:
        digest = nas_run.code_digest(ROOT)
        with contextlib.redirect_stdout(io.StringIO()):
            owner_pc.prepare(self.temp, SHA, digest, None)
        nas = install.Nas(self.temp, self.temp / "incoming" / "code", digest)
        self.assertEqual(nas.handover()["sha"], SHA)
        for name in ("src/lotto_studio/data/bundle.py", *nas_run.CODE_FILES):
            path = self.temp / "incoming" / "code" / name
            old = path.read_bytes()
            path.write_bytes(old + b"#\n")
            with self.subTest(name=name), self.assertRaisesRegex(install.Stop, "稽核版本不符"):
                nas.handover()
            path.write_bytes(old)

    def test_prepare_hands_over_nothing_when_it_refuses(self) -> None:
        digest = nas_run.code_digest(ROOT)
        base = ["prepare", "--nas", str(self.temp), "--sha", SHA]
        for more in (["--digest", digest[::-1]], ["--digest", digest, "--data", str(self.temp)]):
            with contextlib.redirect_stdout(io.StringIO()), \
                    contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(owner_pc.main(base + more), 1)
            self.assertFalse((self.temp / "incoming" / "handover.json").exists())

    def test_unsafe_backup_arguments_start_no_program(self) -> None:
        started: list[str] = []
        live = [True]  # an audit hook cannot be removed; this one goes quiet
        sys.addaudithook(lambda event, args: started.append(event)
                         if live[0] and event in ("subprocess.Popen", "os.system") else None)
        self.addCleanup(live.__setitem__, 0, False)
        to = str(self.temp / "to")
        for argv in (["--ssh", "lotto@nas", "--share", "/volume1/LOTTO_STUDIO;"],
                     ["--ssh=-oProxyCommand=:"]):
            with contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(owner_pc.main(["backup", *argv, "--to", to]), 1)
        self.assertEqual(started, [])

    def test_a_child_gets_none_of_our_variables_and_a_failure_is_told(self) -> None:
        nas = install.Nas(self.temp, ROOT)
        code = ("import os,sys;print([k for k in os.environ if k.startswith('LOTTO_')]);"
                "sys.exit(%d)")
        with mock.patch.dict(os.environ, {"LOTTO_DATA_DIR": str(self.temp)}):
            self.assertEqual(nas.run([sys.executable, "-c", code % 0]).strip(), "[]")
            with self.assertRaisesRegex(install.Stop, "結束碼 7"):
                nas.run([sys.executable, "-c", code % 7])
        with self.assertRaises(install.Stop):
            nas.run([str(self.temp / "absent")])

    def test_every_real_account_but_root_is_known(self) -> None:
        import pwd  # the NAS and this machine are Unix
        lines = Path("/etc/passwd").read_text("utf-8", "replace").splitlines()
        local = {line.split(":")[0] for line in lines}
        expected = sorted((p.pw_uid, p.pw_gid) for p in pwd.getpwall()
                          if p.pw_uid and p.pw_name in local)
        found = install.Nas.accounts()
        self.assertEqual(sorted((uid, gid) for uid, gid, _ in found), expected)
        self.assertTrue(all(gid in groups for _, gid, groups in found))

    @unittest.skipUnless(os.getuid() == 0, "only root can try the other accounts, as on the NAS")
    def test_settings_others_could_read_are_refused(self) -> None:
        nas = install.Nas(self.temp, ROOT)
        nas.config.parent.mkdir(mode=0o700)
        nas.config.write_bytes(b"")
        nas.config.chmod(0o600)
        nas.root_only()
        for path, mode, back in ((nas.config.parent, 0o750, 0o700),
                                 (nas.config.parent, 0o705, 0o700),
                                 (nas.config, 0o644, 0o600)):
            path.chmod(mode)
            with self.subTest(mode=oct(mode)), self.assertRaises(install.Stop):
                nas.root_only()
            path.chmod(back)
        self.assertEqual(os.geteuid(), 0)

    def test_a_wrong_pin_stops_every_entry_before_any_command(self) -> None:
        digest = nas_run.code_digest(ROOT)

        def never(*args: object, **kwargs: object) -> None:
            raise AssertionError("a command was started")

        for env in ({}, {"LOTTO_CODE_SHA": SHA, "LOTTO_CODE_DIGEST": digest[::-1]},
                    {"LOTTO_CODE_SHA": SHA[:7], "LOTTO_CODE_DIGEST": digest}):
            for entry in (nas_run.run_once, nas_run.run_scheduled, nas_run.run_daily):
                with self.subTest(entry=entry.__name__, env=sorted(env)), \
                        self.assertRaisesRegex(ValueError, "LOTTO_CODE"):
                    entry(env, ROOT, never)


class RecordAndReportTest(unittest.TestCase):
    def test_a_report_time_is_written_anew_or_dropped(self) -> None:
        now = bundle.now_utc()
        self.assertEqual(owner_report.moment(now), now)
        wide = now.translate({ord(d): 0xFF10 + int(d) for d in "0123456789"})
        self.assertEqual(owner_report.moment(wide), "?")
        self.assertEqual(owner_report.moment(now + now), "?")
        unpadded = time.strptime(now, "%Y-%m-%dT%H:%M:%SZ")
        self.assertEqual(owner_report.moment("{0}-{1}-{2}T{3}:{4}:{5}Z".format(*unpadded[:6])),
                         now)
        self.assertEqual(owner_report.text({}).splitlines()[0], "結果 ? ?")

    def test_unexpected_errors_withhold_details(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            try:
                Path(temp, SHA).read_bytes()
            except OSError as exc:
                self.assertNotIn(temp, owner_acceptance._safe_reason(exc))
            else:
                self.fail("the file system gave no error")
        try:
            {}[SHA]
        except KeyError as exc:
            self.assertNotIn(SHA, owner_acceptance._safe_reason(exc))

    def test_an_altered_export_with_a_formula_is_refused(self) -> None:
        request = {"game": "P", "m": 1, "seed": 1, "history": [], "previous_draw": None}
        made = records.from_result(request, generate(request))
        good_csv, good_json = records.to_csv(made), records.to_json(made)
        version = made[0]["rng_version"]
        for name, text in (("a.csv", good_csv), ("a.json", good_json)):
            self.assertEqual(records.parse_upload(name, text.encode("utf-8"))[1], [])
        for prefix in ("=", "+", "-", "@", "\t"):
            altered = good_csv.replace(version, prefix + version, 1)
            self.assertNotEqual(altered, good_csv)
            loaded, errors = records.parse_upload("a.csv", altered.encode("utf-8"))
            with self.subTest(prefix=prefix):
                self.assertEqual((loaded, len(errors)), ([], 1))
                self.assertTrue(records.safe_cell(prefix + version).startswith("'"))
        altered = good_json.replace(version, "=" + version, 1)
        self.assertEqual(records.parse_upload("a.json", altered.encode("utf-8"))[0], [])

    def test_an_altered_run_record_is_refused(self) -> None:
        good = runs.to_json(runs.RunState())
        self.assertEqual(runs.from_json(good), runs.RunState())
        for change in ({"attempt": SHA}, {"attempt": len(SHA)}, {"attempt_at": SHA},
                       {"success_at": None}, {"download_at": 0}, {"changes": []},
                       {"changes": {"X": {}}}, {SHA: 1},
                       {"changes": {"L": {"added": [bundle.now_utc()]}}}):
            with self.subTest(change=change), self.assertRaises(ValueError):
                runs.from_json(good | change)
        for data in (None, [], {}, SHA):
            with self.subTest(data=data), self.assertRaises(ValueError):
                runs.from_json(data)

    @unittest.skipUnless(Path("/proc/self/mem").is_file(), "needs Linux")
    def test_a_read_error_of_the_system_does_not_escape(self) -> None:
        """The data file is a link to a real file that the system refuses to read."""
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / bundle.MEMBERS[0]
            path.parent.mkdir(parents=True)
            path.symlink_to("/proc/self/mem")
            data = local_data.load(temp, "L")
            self.assertEqual((data.problem, data.history), ("資料檔無法讀取。", ()))

    def test_a_health_problem_of_a_damaged_file_carries_nothing_else(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / bundle.MEMBERS[0]
            path.parent.mkdir(parents=True)
            path.write_bytes(EMPTY.replace(b",", b";", 1))
            health = local_data.load_health(temp, "L")
            self.assertIn("壞檔", health.problem)
            self.assertEqual(health, local_data.Health(problem=health.problem))
            self.assertNotIn(temp, health.problem)


class LeftoverSecretTest(unittest.TestCase):
    """The real app with every secret name in the environment, and with an [auth] section."""

    def setUp(self) -> None:
        before = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(before)))
        for name in (local_data.ENV_VAR, *remote.SECRET_NAMES):
            os.environ.pop(name, None)
        os.environ[remote.MIN_TIME_ENV_VAR] = bundle.now_utc()

    def stopped(self, secrets: dict[str, object]) -> None:
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
        app.secrets.update(secrets)
        app.run()
        app.segmented_control(key="w_page").set_value("資料健康").run()
        self.assertEqual([e.value for e in app.exception], [])
        self.assertIn(remote.SECRETS_PRESENT, [e.value for e in app.error])
        self.assertNotIn(KEY_TEXT, "".join(e.value for e in app.error))

    def test_each_secret_name_in_the_environment(self) -> None:
        for name in remote.SECRET_NAMES:
            with self.subTest(name=name), mock.patch.dict(os.environ, {name: KEY_TEXT}):
                self.stopped({})

    def test_an_auth_section(self) -> None:
        self.stopped({"auth": {}})


if __name__ == "__main__":
    unittest.main()
