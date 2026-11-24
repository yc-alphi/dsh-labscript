r"""active_path.py 的回归测试（随插件打包）。

    & 'D:\anaconda3\envs\labscript_suite\python.exe' python\tests\test_branch.py -v

两类用例：
  * 合成脚本 —— 逐条钉住求值语义（elif 短路、else、and/or/not、==/!=/in、
    常量折叠、循环、try/with、函数体不展开）；
  * 三个真实 run —— 0000 / 0007 / 11-14/0034，各自用它自己目录里那份 .py 副本。
CONTROL 不可达时真实 run 的用例会 skip，合成用例照跑。
"""

import contextlib
import io
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from active_path import (  # noqa: E402
    UNK, and3, not3, or3, path, load_globals, render, script_of, truth, main)

RUNS = {
    "0000": r"\\CONTROL\Experiments\2026\11\16\0000",
    "0007": r"\\CONTROL\Experiments\2026\11\16\0007",
    "0034": r"\\CONTROL\Experiments\2026\11\14\0034",
}

# 合成脚本：每一道门用互不相同的表达式，方便按 test 文本定位
SYNTHETIC = '''
if do_a:
    x = 1
if do_b:
    x = 2
if do_a:
    x = 3
else:
    if do_c:
        x = 4
if 0:
    x = 5
if False:
    x = 6
if do_a and do_b:
    x = 7
if do_a or do_b:
    x = 8
if not do_b:
    x = 9
if do_a and not do_a:
    x = 10
if do_mode == 2:
    x = 11
if do_mode != 2:
    x = 12
if do_mode in [1, 2]:
    x = 13
if do_mode in [7, 8]:
    x = 14
if do_mode in some_list:
    x = 15
if do_a:
    x = 16
elif do_also1:
    x = 17
else:
    x = 18
if do_b:
    x = 19
elif do_also2:
    x = 20
if do_missing:
    x = 21
if do_a:
    for index in range(3):
        if do_c2:
            x = 22
if do_a:
    try:
        if do_t1:
            x = 23
    except Exception:
        if do_t2:
            x = 24
    with open("nope") as handle:
        if do_w1:
            x = 25


def helper(value):
    if do_fn:
        return 1
    return value


helper(1)
'''

SYNTHETIC_GLOBALS = {
    "do_a": True, "do_b": False, "do_c": True, "do_c2": True,
    "do_also1": True, "do_also2": True, "do_t1": True, "do_t2": True,
    "do_w1": True, "do_fn": True, "do_mode": 2,
}


def _analyse(run, script=None):
    """用 run 自己目录里那份脚本副本求值（--script 的默认行为）。"""
    if not os.path.isdir(run):
        raise unittest.SkipTest("CONTROL 不可达：%s" % run)
    globals_dict, h5 = load_globals(run)
    return path(script or script_of(os.path.dirname(h5)), globals_dict)


def _row(result, test_text, nth=0):
    found = [row for row in result["rows"] if row["test"] == test_text]
    return found[nth] if len(found) > nth else None


class TestThreeValued(unittest.TestCase):
    """三值逻辑本身。"""

    def test_truth(self):
        self.assertIs(truth(True), True)
        self.assertIs(truth(0), False)
        self.assertIs(truth(1), True)
        self.assertIs(truth("true"), True)
        self.assertIs(truth("False"), False)
        self.assertIs(truth("0"), False)
        self.assertIs(truth(UNK), UNK)

    def test_operators(self):
        self.assertIs(not3(UNK), UNK)
        self.assertIs(not3(False), True)
        self.assertIs(and3([True, False, UNK]), False)  # 有一个假就是假
        self.assertIs(and3([True, UNK]), UNK)
        self.assertIs(and3([True, True]), True)
        self.assertIs(or3([False, True, UNK]), True)  # 有一个真就是真
        self.assertIs(or3([False, UNK]), UNK)
        self.assertIs(or3([False, False]), False)


class TestSemantics(unittest.TestCase):
    """合成脚本上的求值语义。"""

    @classmethod
    def setUpClass(cls):
        handle = tempfile.NamedTemporaryFile("w", suffix=".py", delete=False,
                                             encoding="utf-8")
        handle.write(SYNTHETIC)
        handle.close()
        cls.script = handle.name
        cls.result = path(cls.script, SYNTHETIC_GLOBALS)

    @classmethod
    def tearDownClass(cls):
        os.unlink(cls.script)

    def verdict(self, test_text, nth=0):
        row = _row(self.result, test_text, nth)
        self.assertIsNotNone(row, "找不到门 %r" % test_text)
        return row["verdict"]

    def test_plain_switches(self):
        self.assertEqual(self.verdict("do_a"), "RUN")
        self.assertEqual(self.verdict("do_b"), "SKIP")

    def test_else_not_executed_when_parent_true(self):
        # do_a 为真 -> else 不执行，else 里的 do_c 必须是 SKIP
        self.assertEqual(self.verdict("do_c"), "SKIP")
        self.assertEqual(self.verdict("do_a", 1), "RUN")

    def test_constant_folding(self):
        self.assertEqual(self.verdict("0"), "SKIP")
        self.assertEqual(self.verdict("False"), "SKIP")

    def test_boolean_operators(self):
        self.assertEqual(self.verdict("do_a and do_b"), "SKIP")
        self.assertEqual(self.verdict("do_a or do_b"), "RUN")
        self.assertEqual(self.verdict("not do_b"), "RUN")
        self.assertEqual(self.verdict("do_a and (not do_a)"), "SKIP")

    def test_comparisons_and_in(self):
        self.assertEqual(self.verdict("do_mode == 2"), "RUN")
        self.assertEqual(self.verdict("do_mode != 2"), "SKIP")
        self.assertEqual(self.verdict("do_mode in [1, 2]"), "RUN")
        self.assertEqual(self.verdict("do_mode in [7, 8]"), "SKIP")
        # 容器不是字面量 -> 不可判定，不能猜
        self.assertEqual(self.verdict("do_mode in some_list"), "MAYBE")

    def test_elif_short_circuit(self):
        # do_a 成立 -> 第一个 elif 必须 SKIP，且 else 体不执行
        self.assertEqual(self.verdict("do_also1"), "SKIP")
        self.assertIn("do_a", _row(self.result, "do_also1")["reason"])
        # do_b 不成立 -> elif 接上
        self.assertEqual(self.verdict("do_also2"), "RUN")

    def test_unknown_name_is_maybe(self):
        self.assertEqual(self.verdict("do_missing"), "MAYBE")
        self.assertIn("do_missing", _row(self.result, "do_missing")["reason"])

    def test_loop_body_is_maybe(self):
        self.assertEqual(self.verdict("do_c2"), "MAYBE")
        self.assertIn("循环", _row(self.result, "do_c2")["reason"])

    def test_try_with_pass_through(self):
        self.assertEqual(self.verdict("do_t1"), "RUN")
        self.assertEqual(self.verdict("do_t2"), "RUN")
        self.assertEqual(self.verdict("do_w1"), "RUN")

    def test_function_body_not_walked(self):
        self.assertIsNone(_row(self.result, "do_fn"), "函数体不该进时间线")
        calls = [row for row in self.result["rows"] if row["kind"] == "call"]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["test"], "helper(...)")
        self.assertIn("helper", calls[0]["reason"])
        self.assertEqual(calls[0]["verdict"], "MAYBE")

    def test_stranded_and_counts(self):
        # do_c 为真，但它唯一的门在 else 里且 else 不执行 -> 死开关
        self.assertIn("do_c", self.result["stranded_names"])
        # do_c2 有 MAYBE 门 -> 归入 undecided 而不是死开关
        self.assertNotIn("do_c2", self.result["stranded_names"])
        self.assertIn("do_c2", [item["name"] for item in self.result["undecided"]])
        # 函数体里的 do_fn 没有门被走到 -> 既不 RUN 也不进 stranded
        self.assertNotIn("do_fn", self.result["stranded_names"])
        counts = self.result["counts"]
        self.assertEqual(counts["running"] + counts["skipped"] + counts["maybe"],
                         counts["gates"])

    def test_rows_are_in_execution_order(self):
        lines = [row["line"] for row in self.result["rows"]]
        self.assertEqual(lines, sorted(lines), "时间线必须按脚本顺序")

    def test_pure(self):
        before = dict(SYNTHETIC_GLOBALS)
        again = path(self.script, SYNTHETIC_GLOBALS)
        self.assertEqual(SYNTHETIC_GLOBALS, before, "path() 不该改 globals")
        self.assertEqual(again["counts"], self.result["counts"])

    def test_no_labscript_import(self):
        self.assertNotIn("labscript", sys.modules)

    def test_render_summary(self):
        text = render(self.result)
        tail = [line for line in text.splitlines() if line.strip()][-3:]
        self.assertRegex(tail[0], r"^\d+ running / \d+ skipped / \d+ maybe")
        self.assertRegex(tail[1], r"^\d+ 个死开关")
        self.assertRegex(tail[2], r"^\d+ 个不可判定的门")


class TestRealRuns(unittest.TestCase):
    """三个真实 run（各自用自己目录里的脚本副本）。"""

    def test_0000(self):
        result = _analyse(RUNS["0000"])
        counts = result["counts"]
        self.assertEqual(counts["gates"], 99)
        # 早上那一枪 Raman 关着：这三位值为 true 但门全关
        for name in ("do_ramp_852amp", "do_transfer_to_F2", "do_Raman_2nd_pulse"):
            self.assertIn(name, result["stranded_names"])
        self.assertEqual(len(result["stranded"]), 17)
        self.assertGreater(counts["running"], 0)

    def test_0007(self):
        result = _analyse(RUNS["0007"])
        counts = result["counts"]
        self.assertEqual(counts["gates"], 99)
        # 标定后 do30_Tweezer 真的会走：必须 RUN，且不能出现在死开关里
        self.assertEqual(_row(result, "do30_Tweezer == 1")["verdict"], "RUN")
        self.assertNotIn("do30_Tweezer", result["stranded_names"])
        self.assertIn("do_ramp_852amp", result["stranded_names"])
        self.assertEqual(len(result["stranded"]), 2)

    def test_0034(self):
        result = _analyse(RUNS["0034"])
        self.assertEqual(result["counts"]["gates"], 98)  # 11-14 的脚本少一道门
        self.assertGreater(result["counts"]["running"], 0)
        self.assertNotIn("do30_Tweezer", result["stranded_names"])

    def test_0000_versus_0007(self):
        """早晚两枪的差别必须落在 Raman 分支上，而不是随机。"""
        early = _analyse(RUNS["0000"])["counts"]
        late = _analyse(RUNS["0007"])["counts"]
        self.assertNotEqual(early, late)
        self.assertGreater(late["running"], early["running"])

    def test_cli_json_and_no_timeline(self):
        if not os.path.isdir(RUNS["0007"]):
            self.skipTest("CONTROL 不可达")
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = main(["--run", RUNS["0007"], "--json"])
        self.assertEqual(code, 0)
        payload = json.loads(buffer.getvalue())
        self.assertIn("rows", payload)
        self.assertTrue(payload["rows"])
        self.assertEqual(payload["counts"]["gates"], 99)

        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = main(["--run", RUNS["0007"], "--no-timeline"])
        text = buffer.getvalue()
        self.assertEqual(code, 0)
        self.assertNotIn("SKIP  ", text)  # 时间线被抑制
        self.assertIn("running /", text)
        self.assertIn("死开关", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
