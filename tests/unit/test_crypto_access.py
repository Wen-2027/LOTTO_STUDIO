"""Bundle and access protections checked with what D-089 allows.

Keys come from the documented generator, data files hold their header and no row, bundles
are really packed here and then cut or altered, sizes are filled with opaque zero bytes,
times are read from the system clock, and a refused parameter is a real value gone wrong.
No server answer, token, session or time is made up. The rest reads the shipped source:
it shows how the code is built, not what a repository, a browser or the cloud does.
"""
from __future__ import annotations

import ast
import base64
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from streamlit.testing.v1 import AppTest

ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "src" / "lotto_studio"
sys.path.insert(0, str(ROOT / "src"))

from lotto_studio.data import (blobstore, bundle, draws, githubstore, publish,  # noqa: E402
                               reader, store)
from lotto_studio.ui import app as app_module, deploy_data, local_data, remote  # noqa: E402

SHA = subprocess.run(["git", "rev-parse", "HEAD"], cwd=ROOT, check=True, capture_output=True,
                     text=True).stdout.strip()
EMPTY = (",".join(draws.CANONICAL) + "\n").encode()
MEMBERS = dict.fromkeys(bundle.MEMBERS, EMPTY)


def new_key() -> bytes:
    return os.urandom(32)  # as deploy/nas/README.md makes one


def plaintext(blob: bytes, key: bytes) -> bytes:
    """What remote.js would send for this bundle."""
    head, start = len(bundle.HEADER), len(bundle.HEADER) + bundle.NONCE_BYTES
    return AESGCM(key).decrypt(blob[head:start], blob[start:], blob[:head])


def tree(path: Path) -> ast.Module:
    return ast.parse(path.read_text("utf-8"))


def function(path: Path, name: str) -> ast.FunctionDef:
    """A function or Class.method of a shipped file."""
    nodes: list[ast.stmt] = tree(path).body
    for part in name.split("."):
        found = next(n for n in nodes if getattr(n, "name", "") == part)
        nodes = found.body
    return found


def calls(node: ast.AST) -> list[str]:
    """Names of the calls under a node, in the order they are written."""
    found = [n for n in ast.walk(node) if isinstance(n, ast.Call)]
    return [ast.unparse(n.func) for n in sorted(found, key=lambda n: (n.lineno, n.col_offset))]


def session_uses(source: str) -> tuple[set[str], list[str]]:
    """(keys written to the session state, writes or uses this cannot name) of one file.

    Sees st.session_state itself and every name bound to it, by item, attribute,
    setdefault, pop and update. Widget keys given as key= are not collected."""
    module = ast.parse(source)
    parents = {child: node for node in ast.walk(module) for child in ast.iter_child_nodes(node)}
    constants = {}
    aliases = {a.asname or a.name for n in ast.walk(module) if isinstance(n, ast.ImportFrom)
               and n.module == "streamlit" for a in n.names if a.name == "session_state"}

    def pairs(node: ast.Assign) -> list[tuple[ast.expr, ast.expr]]:
        found = []
        for target in node.targets:
            if isinstance(target, ast.Tuple) and isinstance(node.value, ast.Tuple):
                found += zip(target.elts, node.value.elts)
            else:
                found.append((target, node.value))
        return found

    def is_state(node: ast.AST) -> bool:
        return (isinstance(node, ast.Name) and node.id in aliases
                or isinstance(node, ast.Attribute) and node.attr == "session_state")

    assigns = [n for n in ast.walk(module) if isinstance(n, ast.Assign)]
    for node in module.body:
        if isinstance(node, ast.Assign):
            constants |= {t.id: v.value for t, v in pairs(node)
                          if isinstance(t, ast.Name) and isinstance(v, ast.Constant)}
    for _ in assigns:  # an alias of an alias
        aliases |= {t.id for n in assigns for t, v in pairs(n)
                    if isinstance(t, ast.Name) and is_state(v)}
    keys, unnamed = set(), []

    def write(key: ast.expr | str) -> None:
        if isinstance(key, ast.Constant):
            keys.add(key.value)
        elif isinstance(key, ast.Name) and key.id in constants:
            keys.add(constants[key.id])
        elif isinstance(key, str):
            keys.add(key)
        else:
            unnamed.append(ast.unparse(key))

    for node in ast.walk(module):
        if not is_state(node) or not isinstance(node.ctx, ast.Load):
            continue
        parent = parents[node]
        holder = parents[parent] if isinstance(parent, ast.Tuple) else parent
        if isinstance(parent, ast.Subscript) and parent.value is node:
            if not isinstance(parent.ctx, ast.Load):
                write(parent.slice)
        elif isinstance(parent, ast.Attribute):
            call = parents[parent]
            if not isinstance(call, ast.Call) or call.func is not parent:
                if not isinstance(parent.ctx, ast.Load):
                    write(parent.attr)
            elif parent.attr in ("setdefault", "pop"):
                write(call.args[0])
            elif parent.attr == "update":
                for arg in call.args:
                    if isinstance(arg, ast.Dict) and None not in arg.keys:
                        for key in arg.keys:
                            write(key)
                    else:
                        unnamed.append(ast.unparse(call))
                for keyword in call.keywords:
                    unnamed.append(ast.unparse(call)) if keyword.arg is None else write(keyword.arg)
            elif parent.attr != "get":
                unnamed.append(ast.unparse(call))
        elif isinstance(parent, ast.Compare) or isinstance(holder, ast.Assign) and all(
                isinstance(t, ast.Name) for t, v in pairs(holder) if v is node):
            pass  # "in", or an alias
        elif not (isinstance(parent, ast.Call) and ast.unparse(parent.func) == "list"):
            unnamed.append(ast.unparse(parent))  # handed to something else
    return keys, unnamed


def shipped() -> list[Path]:
    return [p for folder in ("src", "scripts", "deploy")
            for p in sorted((ROOT / folder).rglob("*.py"))]


class RefusedParameterTest(unittest.TestCase):
    """The real functions turn down real values gone wrong."""

    def refused(self, words: str, *args: object, **more: object) -> None:
        with self.assertRaisesRegex(bundle.BundleError, words):
            bundle.pack(*args, **more)

    def test_pack_refuses_a_cut_key_commit_or_member_list(self) -> None:
        key = new_key()
        self.refused("key must be", MEMBERS, SHA, key[:-1])
        self.refused("commit SHA", MEMBERS, SHA[:7], key)
        self.refused("members must be", {bundle.MEMBERS[0]: EMPTY}, SHA, key)
        self.refused("members must be", MEMBERS | {"README.md": EMPTY}, SHA, key)

    def test_a_time_not_written_as_the_clock_writes_it_is_refused(self) -> None:
        key, now = new_key(), bundle.now_utc()
        blob = bundle.pack(MEMBERS, SHA, key)
        for wrong in (now[:-1], now.replace("T", " "), now[:10]):
            with self.subTest(wrong=wrong):
                self.refused("created_at", MEMBERS, SHA, key, wrong)
                with self.assertRaisesRegex(bundle.BundleError, "not_before must be"):
                    bundle.unpack(blob, key, wrong)

    def test_a_reason_for_a_left_out_file_must_fit(self) -> None:
        key, daily = new_key(), bundle.DAILY[0]
        for members, skipped in ((MEMBERS, {bundle.MEMBERS[0]: "size"}),
                                 (MEMBERS, {daily: daily}),
                                 (MEMBERS | {daily: EMPTY}, {daily: "size"})):
            with self.subTest(skipped=skipped):
                self.refused("daily_skipped", members, SHA, key, daily_skipped=skipped)

    def test_header_only_daily_files_come_back(self) -> None:
        key, floor = new_key(), bundle.now_utc()
        members = MEMBERS | dict.fromkeys(bundle.DAILY, EMPTY)
        self.assertEqual(bundle.unpack(bundle.pack(members, SHA, key), key, floor).members,
                         members)

    def test_opaque_bytes_over_a_limit_are_refused(self) -> None:
        key, floor = new_key(), bundle.now_utc()
        for name, limit in bundle.LIMITS.items():
            with self.subTest(name=name):
                self.refused("member too large", MEMBERS | {name: bytes(limit + 1)}, SHA, key)
        with self.assertRaisesRegex(bundle.BundleError, "too large"):
            bundle.unpack(bytes(bundle.MAX_BUNDLE + 1), key, floor)
        with self.assertRaisesRegex(bundle.BundleError, "too large"):
            bundle.open_plain(bytes(bundle.MAX_PLAIN + 1),
                              bundle.parse_verify_key(bundle.verify_key(key)), floor)
        with tempfile.TemporaryDirectory() as temp:
            (Path(temp) / blobstore.BUNDLE_NAME).write_bytes(bytes(bundle.MAX_BUNDLE + 1))
            with self.assertRaisesRegex(bundle.BundleError, "too large"):
                blobstore.DirectoryStore(Path(temp)).get()


class OverwriteTest(unittest.TestCase):
    def test_a_write_that_fails_keeps_the_old_bundle(self) -> None:
        key = new_key()
        old, new = bundle.pack(MEMBERS, SHA, key), bundle.pack(MEMBERS, SHA, key)
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp) / blobstore.BUNDLE_NAME
            store.write_atomic(path, old)
            with self.assertRaises(TypeError):
                store.write_atomic(path, None)  # the real file write turns this down
            self.assertEqual(blobstore.DirectoryStore(Path(temp)).get(), old)
            self.assertEqual([p.name for p in Path(temp).iterdir()], [blobstore.BUNDLE_NAME])
            store.write_atomic(path, new)
            self.assertEqual(blobstore.DirectoryStore(Path(temp)).get(), new)

    def test_the_seal_cannot_be_passed_from_outside(self) -> None:
        blob = bundle.pack(MEMBERS, SHA, new_key())
        for seal in (None, object()):
            with self.assertRaises(publish.TransferDenied):
                publish.ClearedBundle(blob, seal)
        child = type("Child", (publish.ClearedBundle,), {})
        item = child.__new__(child)
        item._blob = blob
        with self.assertRaises(publish.TransferDenied):
            publish.cleared_bytes(item)

    def test_only_publish_seals_and_it_checks_before_it_sends(self) -> None:
        """Static: who names the seal, and the order inside publish()."""
        own = SRC / "data" / "publish.py"
        for path in shipped():
            if path != own:
                self.assertNotIn("_SEAL", path.read_text("utf-8"), path.name)
                self.assertNotIn("ClearedBundle", calls(tree(path)), path.name)
        self.assertEqual(calls(tree(own)).count("ClearedBundle"), 2)  # data and deployment (D-097)
        order = calls(function(own, "publish"))
        steps = ["_checked", "pack", "store.put", "ClearedBundle",
                 "deploy.put", "ClearedBundle", "deploy_file", "write_atomic"]
        self.assertEqual([name for name in order if name in steps], steps)
        self.assertIn("ClearedBundle(deploy_file(blob, key), _SEAL)",  # the checked bytes only
                      ast.unparse(function(own, "publish")))
        self.assertIn("checked = {name: _checked(data_dir, name) for name in MEMBERS}",
                      ast.unparse(function(own, "publish")))
        checked = function(own, "_checked")
        refusals = [n.lineno for n in ast.walk(checked)
                    if isinstance(n, ast.Raise) and "TransferDenied" in ast.unparse(n)]
        returns = [n.lineno for n in ast.walk(checked) if isinstance(n, ast.Return)]
        self.assertEqual((len(refusals), len(returns)), (2, 1))
        self.assertLess(max(refusals), returns[0])

    def test_the_writer_only_reads_and_puts_the_one_file_of_a_private_store(self) -> None:
        """Static: GitHubWriter's requests and what comes before them."""
        path = SRC / "data" / "githubstore.py"
        source = path.read_text("utf-8")
        methods = {n.args[0].value for n in ast.walk(tree(path))
                   if isinstance(n, ast.Call) and ast.unparse(n.func) == "self._call"
                   and isinstance(n.args[0], ast.Constant)}
        self.assertEqual(methods, {"GET", "PUT"})
        self.assertNotIn("DELETE", source)
        write = ast.unparse(function(path, "GitHubWriter._write"))
        self.assertLess(write.index("raise PublicRepository"), write.index("'PUT'"))
        self.assertIn("repository.get('private') is True", write)
        self.assertIn("change['sha'] = str(current.get('sha', ''))", write)
        self.assertIn("raise PublicRepository",
                      ast.unparse(function(path, "GitHubWriter.__init__")))
        self.assertIn('f"/repos/{repo}/contents/{BUNDLE_NAME}"', source)


class RepositoryNameTest(unittest.TestCase):
    def test_the_code_repository_and_wrong_forms_of_it_are_refused(self) -> None:
        code = githubstore.CODE_REPO  # this project's real public repository
        for name in (code, code.upper(), code.split("/")[0], f"https://github.com/{code}"):
            with self.subTest(name=name), self.assertRaises(githubstore.BadRepoName) as caught:
                githubstore.check_repo_name(name)
            self.assertNotIn(name, str(caught.exception))
        for name in (code.split("/")[0], f"https://github.com/{code}"):
            with self.assertRaises(githubstore.BadRepoName):
                githubstore.GitHubWriter(name, "")

    def test_no_token_no_store(self) -> None:
        with self.assertRaises(githubstore.BadCredential):
            githubstore.GitHubWriter(githubstore.CODE_REPO, "")


class SettingsRefusalTest(unittest.TestCase):
    """The real app in Streamlit's own test runtime, with refused deployment settings.
    Only refusals: accepted settings need the name of a real data repository."""

    def setUp(self) -> None:
        before = dict(os.environ)
        self.addCleanup(lambda: (os.environ.clear(), os.environ.update(before)))
        for name in (remote.REPO_ENV_VAR, remote.MIN_TIME_ENV_VAR, remote.VERIFY_KEY_ENV_VAR,
                     local_data.ENV_VAR, *remote.SECRET_NAMES):
            os.environ.pop(name, None)

    def pages(self, why: str, *hidden: str, secrets: dict[str, object] | None = None) -> None:
        app = AppTest.from_file(str(ROOT / "streamlit_app.py"), default_timeout=180)
        app.secrets.update(secrets or {})
        app.run()
        for page in app_module.PAGES:
            app.segmented_control(key="w_page").set_value(page).run()
            with self.subTest(page=page):
                self.assertEqual([e.value for e in app.exception], [])
                self.assertIn(why, [e.value for e in app.error])
                shown, nodes = [], [app._tree]
                while nodes:
                    node = nodes.pop()
                    nodes += getattr(node, "children", {}).values()
                    shown.append(f"{getattr(node, 'proto', '')}{getattr(node, 'value', '')}")
                self.assertIn("LOTTO STUDIO", "".join(shown))  # the search does see text
                for text in hidden:
                    self.assertNotIn(text, "".join(shown))
                self.assertNotIn("資料檔沒有任何期別", "".join(w.value for w in app.warning))

    def test_the_code_repository_as_data_store_stops_every_page(self) -> None:
        verify = bundle.verify_key(new_key())
        os.environ.update({remote.REPO_ENV_VAR: githubstore.CODE_REPO,
                           remote.MIN_TIME_ENV_VAR: bundle.now_utc(),
                           remote.VERIFY_KEY_ENV_VAR: verify})
        self.pages(remote.BAD_SETTINGS["BadRepoName"], githubstore.CODE_REPO, verify)

    def test_one_setting_alone_is_an_error_and_no_local_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            for name, content in MEMBERS.items():
                (Path(temp) / name).parent.mkdir(exist_ok=True)
                (Path(temp) / name).write_bytes(content)
            os.environ.update({remote.MIN_TIME_ENV_VAR: bundle.now_utc(),
                               local_data.ENV_VAR: temp})
            self.pages(remote.BAD_SETTINGS["BadRepoName"], temp)

    def test_a_real_key_left_in_the_settings_stops_it_and_is_not_shown(self) -> None:
        text = base64.b64encode(new_key()).decode()
        os.environ.update({remote.MIN_TIME_ENV_VAR: bundle.now_utc(),
                           "LOTTO_BUNDLE_KEY": text})
        self.pages(remote.SECRETS_PRESENT, text)

    def in_secrets(self, secrets: dict[str, object], why: str, *hidden: str) -> None:
        os.environ.update({remote.REPO_ENV_VAR: githubstore.CODE_REPO,
                           remote.MIN_TIME_ENV_VAR: bundle.now_utc(),
                           remote.VERIFY_KEY_ENV_VAR: bundle.verify_key(new_key())})
        self.pages(why, *hidden, secrets=secrets)

    def test_a_real_key_inside_a_section_of_the_secrets_stops_it(self) -> None:
        text, section = base64.b64encode(new_key()).decode(), remote.REPO_ENV_VAR
        self.in_secrets({section: {remote.SECRET_NAMES[0]: text}}, remote.SECRETS_PRESENT, text)

    def test_a_section_without_a_secret_does_not(self) -> None:
        section = remote.REPO_ENV_VAR
        self.in_secrets({section: {remote.MIN_TIME_ENV_VAR: bundle.now_utc()}},
                        remote.BAD_SETTINGS["BadRepoName"])


class NestedSecretTest(unittest.TestCase):
    """Secrets in sections. Names are the module's own constants and the key is a real one.
    No token is written: the prefix rule is read from the source only."""

    def test_a_secret_name_is_found_however_deep(self) -> None:
        section, key = remote.REPO_ENV_VAR, base64.b64encode(new_key()).decode()
        for name in (*remote.SECRET_NAMES, "auth"):
            held = {name: key}
            for secrets in (held, {section: held}, {section: {section: held}},
                            {section: [held]}):
                with self.subTest(name=name, secrets=list(secrets)):
                    self.assertTrue(remote._holds_secret(secrets))

    def test_sections_without_one_pass(self) -> None:
        section, now = remote.REPO_ENV_VAR, bundle.now_utc()
        self.assertFalse(remote._holds_secret(
            {section: {remote.MIN_TIME_ENV_VAR: now, section: [now, {}]}}))

    def test_token_prefixes_and_nothing_found_is_told(self) -> None:
        """Static."""
        self.assertEqual(remote.TOKEN_PREFIXES, ("github_pat_", "ghp_"))
        holds = function(SRC / "ui" / "remote.py", "_holds_secret")
        self.assertIn("if isinstance(value, str):\n"
                      "        return value.strip().startswith(TOKEN_PREFIXES)",
                      ast.unparse(holds))
        self.assertEqual(set(calls(holds)), {"isinstance", "value.strip().startswith",
                                             "value.strip", "value.items", "any",
                                             "_holds_secret", "map"})
        self.assertFalse([n for n in ast.walk(holds)
                          if isinstance(n, (ast.JoinedStr, ast.Raise))])
        present = ast.unparse(function(SRC / "ui" / "remote.py", "_secrets_present"))
        self.assertIn("st.secrets.load_if_toml_exists() and _holds_secret(st.secrets)", present)
        self.assertIn("raise _Refused(SECRETS_PRESENT)",
                      ast.unparse(function(SRC / "ui" / "remote.py", "_settings")))


class AccessEndsTest(unittest.TestCase):
    """Static: the paths that must clear a session's data. None of them is run here."""

    REMOTE = SRC / "ui" / "remote.py"
    SCRIPT = (SRC / "ui" / "remote.js").read_text("utf-8")

    def body(self, name: str) -> str:
        start = self.SCRIPT.index(f"function {name}(")
        return self.SCRIPT[start:self.SCRIPT.index("\n}\n", start)]

    def in_order(self, text: str, *parts: str) -> None:
        places = [text.index(part) for part in parts]
        self.assertEqual(places, sorted(places), parts)

    def test_every_refusal_and_the_time_limit_drop_the_bundle(self) -> None:
        for name, handlers in (("receive", 2), ("current", 1)):
            found = [n for n in ast.walk(function(self.REMOTE, name))
                     if isinstance(n, ast.ExceptHandler)]
            self.assertEqual(len(found), handlers, name)
            for handler in found:
                self.assertIn("_drop", calls(handler), name)
        gone = next(n for n in ast.walk(function(self.REMOTE, "receive"))
                    if isinstance(n, ast.If) and ast.unparse(n.test) == "'gone' in message")
        self.assertIn("_drop(GONE[code], code)", [ast.unparse(n.value) for n in gone.body
                                                  if isinstance(n, ast.Expr)])
        current = ast.unparse(function(self.REMOTE, "current"))
        self.in_order(current, "now - held.since >= HOLD_SECONDS", "_drop(why, gone)",
                      "return (held.bundle")
        self.assertEqual(remote.HOLD_SECONDS, 12 * 3600)

    def test_what_is_dropped_and_no_session_entry_goes_unclassified(self) -> None:
        drop = ast.unparse(function(self.REMOTE, "_drop"))
        for part in ("state.pop(_HELD, None)", "state[_SEEN], state[_GONE], state[_WHY] = ",
                     "del state['last_result']", "state.pop('backtest_result', None)",
                     "state.pop('backtest_batch', None)",
                     "state.pop('research_state', None)",
                     "state.get('pass_cache', {})", "if not k.endswith('}')"):
            self.assertIn(part, drop)
        written, unnamed = set(), []
        for path in [ROOT / "streamlit_app.py", *SRC.rglob("*.py")]:
            keys, others = session_uses(path.read_text("utf-8"))
            written |= keys
            unnamed += [f"{path.name}: {other}" for other in others]
        dropped = {"last_result", "backtest_result", "backtest_batch", "pass_cache",
                   "research_state",
                   remote._HELD, deploy_data.KEPT}
        fetched = ast.unparse(function(SRC / "ui" / "deploy_data.py", "_fetched"))
        self.in_order(fetched, "kept[1] is not None", "remote._drop()")
        forgot = ast.unparse(function(SRC / "ui" / "deploy_data.py", "forget"))
        self.in_order(forgot, "st.session_state.pop(KEPT, None)", "remote._drop()")
        reset = {remote._SEEN, remote._GONE, remote._WHY}  # a signature, a code, a message
        reset |= {remote._SINCE}  # T-246: when the wait for the browser began, a time only
        kept = {"records", "import_report", "saved_result", "relax_order", "profile_report",
                "backtest_runs",  # settings and period ids stay, with no drawn number
                "selection_settings",  # per game; history and previous draw are left out
                "confirm_clear"}  # T-149: how many records the question was about, a count only
        # T-86 device_store: switches and counters, plus the opt-in copy of what the user chose
        # and saved (its records keep no previous draw unless the user typed it)
        kept |= {"persist_on", "persist_gen", "persist_loaded", "persist_forget",
                 "persist_unavailable", "persist_problems", "persist_skipped", "persist_last",
                 "persist_pending", "persist_ack", "persist_run"}
        # T-89 url_settings: a flag, the settings-only address value and its refusal message
        kept |= {"persist_from_url", "url_seen", "url_link", "url_problem"}
        kept |= {"persist_held", "persist_base"}  # the stored settings, held as they were
        # T-114 widgets: a flag, the keys a reconnecting browser sent until the first run ends,
        # and the names of the settings taken from it
        kept |= {"session_begun", "session_brought", "session_adopted"}
        # T-203, T-204: two counts of the last save, and the message of the last mark (a count
        # and the period the user typed)
        kept |= {"save_report", "bought_marked"}
        kept |= {"result_while_loading"}  # T-246: a flag kept beside the last result
        self.assertEqual({k for k in written if not k.startswith("w_")},
                         dropped | reset | kept)
        # keys made at run time, one line per write: widgets' own "w_" keys, read in the source
        self.assertEqual(sorted(unnamed), sorted([
            "app.py: key", "backtest_view.py: end_key",
            "widgets.py: key", "widgets.py: key", "widgets.py: key",
            # T-114: "w_" values a reconnecting browser brought
            "widgets.py: get_script_run_ctx().session_state.get_widget_states()",
            "widgets.py: key",
            "profile_view.py: prefix + 'enabled'", "profile_view.py: prefix + 'locked'",
            "profile_view.py: prefix + 'Wsel'", "profile_view.py: prefix + 'Wcustom'",
            "profile_view.py: prefix + name", "profile_view.py: prefix + name",
            "profile_view.py: prefix + name",
            "profile_view.py: f'w_{code}_include'", "profile_view.py: f'w_{code}_exclude'",
            "profile_view.py: f'w_{code}_include2'", "profile_view.py: f'w_{code}_exclude2'",
            "profile_view.py: f'w_{code}_tails'",  # digits 0-9, no drawn number
            # T-86: restored widget keys ("w_", relax_order) and the toggle's own key
            "device_store.py: key", "device_store.py: key",
            # T-89: the user's own number lists ("w_") kept, or restored from the stored copy
            "device_store.py: key", "device_store.py: key", "device_store.py: key",
            "device_store.py: key",  # T-116: what was on screen, put back over the copy
            "device_store.py: f'w_{code}_tails'"]))

    def test_the_write_collector_sees_every_way_of_writing(self) -> None:
        """On small source texts, so that the check above cannot go blind unnoticed."""
        for source in ("st.session_state['held'] = x", "st.session_state.held = x",
                       "s = st.session_state\ns['held'] = x", "s = st.session_state\ns.held = x",
                       "a = st.session_state\nb = a\nb['held'] = x",
                       "s, n = st.session_state, 1\ns['held'] = x",
                       "from streamlit import session_state as s\ns['held'] = x",
                       "HELD = 'held'\nst.session_state[HELD] = x",
                       "st.session_state.setdefault('held', x)", "st.session_state['held'] += x",
                       "st.session_state.update({'held': x})", "st.session_state.update(held=x)"):
            with self.subTest(source=source):
                self.assertEqual(session_uses(source), ({"held"}, []))
        for source in ("st.session_state.update(x)", "st.session_state.update(**x)",
                       "st.session_state[x] = 1", "keep(st.session_state)",
                       "self.s = st.session_state", "def f():\n    return st.session_state"):
            with self.subTest(source=source):
                self.assertEqual(len(session_uses(source)[1]), 1)

    def test_counts_made_with_history_are_told_apart(self) -> None:
        render = ast.unparse(function(SRC / "ui" / "pass_ratio.py", "render"))
        self.in_order(render, "key = json.dumps(payload, sort_keys=True)",
                      "payload['history'] = list(data.history)", "key += data.history_hash")

    def test_the_browser_side_forgets_in_order(self) -> None:
        self.in_order(self.body("logout"), 'send({gone: "logout"})', 'kv.put(true, "out")',
                      "kv.clear()", "others?.postMessage(code)")
        self.in_order(self.body("read"), 'await get("out")', 'await get("auth")',
                      "await ask(", 'await drop("cache");  // withdrawn', "throw new Stop(answer")
        self.assertIn('if (answer.code !== "down" || !(age >= 0 && age < KEEP))',
                      self.body("read"))
        self.assertIn("const KEEP = 24 * 3600e3;", self.SCRIPT)
        self.assertRegex(self.body("sync"),
                         r"^function sync\(force = false\) \{\n  if \(stopped\) return gone")
        self.assertIn("send({gone: code})", self.body("gone"))


class ReplayTest(unittest.TestCase):
    def test_two_real_packs_the_floor_only_moves_forward(self) -> None:
        self.addCleanup(setattr, reader.MemoryFloor, "newest", reader.MemoryFloor.newest)
        key, minimum = new_key(), bundle.now_utc()
        public = bundle.parse_verify_key(bundle.verify_key(key))
        earlier = plaintext(bundle.pack(MEMBERS, SHA, key), key)
        time.sleep(1.1)  # the clock's next whole second
        later = plaintext(bundle.pack(MEMBERS, SHA, key), key)
        floor = reader.MemoryFloor(minimum)
        first = bundle.open_plain(earlier, public, floor.read()).created_at
        second = bundle.open_plain(later, public, floor.read()).created_at
        self.assertLess(first, second)
        threads = [threading.Thread(target=floor.advance, args=(when,))
                   for when in (second, first) * 50]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(reader.MemoryFloor(minimum).read(), second)
        with self.assertRaises(bundle.StaleBundle):
            bundle.open_plain(earlier, public, floor.read())

    def test_a_missing_minimum_time_is_refused(self) -> None:
        with self.assertRaises(reader.BadMinTime):
            reader.MemoryFloor("")

    def test_the_floor_rises_only_after_the_signature_held(self) -> None:
        """Static: receive() and the two comparisons."""
        receive = ast.unparse(function(SRC / "ui" / "remote.py", "receive"))
        self.assertIn("opened = bundle.open_plain(plain, settings.public, settings.floor.read())\n"
                      "        settings.floor.advance(opened.created_at)", receive)
        advancing = [p.name for p in shipped() for name in calls(tree(p))
                     if name.endswith(".advance")]
        self.assertEqual(advancing, ["remote.py"])
        parse = ast.unparse(function(SRC / "data" / "bundle.py", "_parse"))
        for part in ("if created > latest:\n        raise FutureBundle",
                     "if created < floor:\n        raise StaleBundle"):
            self.assertIn(part, parse)
        self.assertIn("return _parse(_signed(plain, public), *window)",
                      ast.unparse(function(SRC / "data" / "bundle.py", "open_plain")))


class FixedHostTest(unittest.TestCase):
    """Static: where a token can go."""

    def test_one_request_one_host_no_redirect(self) -> None:
        for path, host in ((SRC / "data" / "githubstore.py", "API"),
                           (ROOT / "deploy" / "nas" / "owner_pc.py", "GITHUB")):
            with self.subTest(path=path.name):
                module = tree(path)
                made = [n for n in ast.walk(module) if isinstance(n, ast.Call)
                        and ast.unparse(n.func) == "urllib.request.Request"]
                self.assertEqual([ast.unparse(n.args[0]) for n in made], [f"{host} + path"])
                self.assertIn(f"{host} = 'https://api.github.com'", ast.unparse(module))
                self.assertNotIn("urllib.request.urlopen", calls(module))
                opened = [ast.unparse(n.args[0]) for n in ast.walk(module)
                          if isinstance(n, ast.Call)
                          and ast.unparse(n.func) == "urllib.request.build_opener"]
                self.assertEqual([name.lstrip("_") for name in opened], ["NoRedirect"])
                redirect = function(path, f"{opened[0]}.redirect_request")
                self.assertEqual([ast.unparse(n) for n in redirect.body], ["return None"])
                self.assertEqual(ast.unparse(module).count("'Authorization'"), 1)
                self.assertIn("request.add_unredirected_header('Authorization', ",
                              ast.unparse(module))


class SecretTest(unittest.TestCase):
    """Static: nothing that holds a secret is logged, quoted in an error or cached."""

    QUIET = [SRC / "data" / f"{n}.py" for n in
             ("bundle", "publish", "blobstore", "githubstore", "reader")] + [
        SRC / "ui" / f"{n}.py" for n in ("remote", "local_data")]

    def quoted(self, path: Path) -> set[str]:
        """What the f-strings of the errors this file raises take in."""
        return {ast.unparse(value.value) for node in ast.walk(tree(path))
                if isinstance(node, ast.Raise) for value in ast.walk(node)
                if isinstance(value, ast.FormattedValue)}

    def test_no_log_call_in_the_secret_handling_modules(self) -> None:
        for path in self.QUIET:
            with self.subTest(path=path.name):
                for name in calls(tree(path)):
                    self.assertNotRegex(name, r"^(print|logging\.|log\.|logger\.|warnings\.)")

    def test_errors_quote_no_key_token_or_repository(self) -> None:
        data = SRC / "data"
        self.assertEqual(self.quoted(data / "bundle.py"),
                         {"field", "KEY_BYTES", "list(MEMBERS)", "list(DAILY)"})
        self.assertEqual(self.quoted(data / "publish.py"), {"name", "refused"})
        self.assertEqual(self.quoted(data / "githubstore.py"), {"status"})
        stop = function(data / "githubstore.py", "_GitHubStore._stop")
        self.assertEqual({ast.unparse(n.value) for n in ast.walk(stop)
                          if isinstance(n, ast.FormattedValue)}, {"status"})
        source = (data / "githubstore.py").read_text("utf-8")
        self.assertEqual(len(re.findall(r"self\._token\b", source)), 2)  # set, and the header
        printed = {ast.unparse(value.value)
                   for node in ast.walk(tree(ROOT / "deploy" / "nas" / "owner_pc.py"))
                   if isinstance(node, ast.Call) and ast.unparse(node.func) == "print"
                   for value in ast.walk(node) if isinstance(value, ast.FormattedValue)}
        self.assertFalse(printed & {"token", "write", "read", "key"})

    def test_data_and_interface_modules_cache_nothing_private(self) -> None:
        for folder in ("data", "ui"):
            for path in sorted((SRC / folder).glob("*.py")):
                with self.subTest(path=path.name):
                    text = path.read_text("utf-8")
                    for word in ("st.cache", "lru_cache", "functools.cache", "@cache"):
                        self.assertNotIn(word, text)
        self.assertNotIn("global ", (SRC / "ui" / "remote.py").read_text("utf-8"))


if __name__ == "__main__":
    unittest.main()
