r"""Which branches of a labscript sequence will actually run under a given panel?

    & 'D:\anaconda3\envs\labscript_suite\python.exe' tools\active_path.py --script latest_seq.py --run 11-16/0007
    & 'D:\anaconda3\envs\labscript_suite\python.exe' tools\active_path.py --run \\CONTROL\Experiments\2026\11\16\0007
    & 'D:\anaconda3\envs\labscript_suite\python.exe' tools\active_path.py --run 0007 --json --no-timeline

库里：

    import sys; sys.path.insert(0, r"D:\dsh-amo-assistant")
    from tools.active_path import path
    result = path(r"D:\dsh-amo-assistant\scratch\seq\latest_seq.py", globals_dict)

一个 166 KB 的时序脚本就是层层嵌套的 `if doXX:`。把每一层门按这一枪的 `globals`
求值，就得到真正的时间线：哪些段会执行、哪些不会、以及是哪一位开关被关掉了。
求值是三值的（True / False / UNK）：面板里查不到的名字一律 UNK，绝不当成猜。
「值为 true、但引用它的门全都不开」的开关单独列出——那些才是让时间线看起来比
实际更热闹的元凶。

刻意不做的三件事（见 knowledge/panel_path.md）：
  * 函数体不展开；模块级调用了本地函数时，只标一条 MAYBE 说明逻辑不在本查询里；
  * 循环体内一律按 MAYBE 走，不模拟迭代次数；
  * `exec`/`eval` 生成的代码看不见。
"""

import argparse
import ast
import glob
import json
import operator
import os
import re
import sys
import time

RUN_ROOT = r"\\CONTROL\Experiments"
UNK = object()  # 第三值：不可判定
SWITCH_PREFIXES = ("do", "use_")  # 面板里「开关」的命名习惯
GUARD_HINTS = ("sys.", "os.")  # sys.path 一类簿记，不算实验分支


# ---------------------------------------------------------------- 三值逻辑

def truth(value):
    """True / False / UNK。字符串先按面板惯例（"true"/"1"…），其余按 Python 真值。"""
    if value is UNK:
        return UNK
    if isinstance(value, str):
        text = value.strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off", ""):
            return False
        return bool(value)
    try:
        return bool(value)
    except Exception:  # 数组之类没有真值的东西
        return UNK


def not3(value):
    return UNK if value is UNK else (not value)


def and3(values):
    """Kleene 与：只要有一个 False 就是 False，否则有 UNK 就是 UNK。"""
    values = list(values)
    if any(value is False for value in values):
        return False
    if any(value is UNK for value in values):
        return UNK
    return True


def or3(values):
    values = list(values)
    if any(value is True for value in values):
        return True
    if any(value is UNK for value in values):
        return UNK
    return False


# ---------------------------------------------------------------- 表达式求值

def literal_of(node, globals_dict):
    """AST 节点 -> 字面量 / 名字的值 / UNK。列表字面量整条求值，供 `in [...]` 用。"""
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.Name):
        return globals_dict.get(node.id, UNK)
    if isinstance(node, ast.List):
        items = [literal_of(item, globals_dict) for item in node.elts]
        return UNK if any(item is UNK for item in items) else items
    if isinstance(node, ast.Tuple):
        items = [literal_of(item, globals_dict) for item in node.elts]
        return UNK if any(item is UNK for item in items) else tuple(items)
    if isinstance(node, ast.Set):
        items = [literal_of(item, globals_dict) for item in node.elts]
        return UNK if any(item is UNK for item in items) else set(items)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        inner = literal_of(node.operand, globals_dict)
        if inner is UNK or isinstance(inner, (list, tuple, set)):
            return UNK
        try:
            return -inner if isinstance(node.op, ast.USub) else +inner
        except TypeError:
            return UNK
    return UNK  # 函数调用、下标、属性… 一律不可判定


_PAIRS = [
    (ast.Eq, operator.eq), (ast.NotEq, operator.ne),
    (ast.Lt, operator.lt), (ast.LtE, operator.le),
    (ast.Gt, operator.gt), (ast.GtE, operator.ge),
    (ast.In, lambda left, right: left in right),
    (ast.NotIn, lambda left, right: left not in right),
    (ast.Is, operator.is_), (ast.IsNot, operator.is_not),
]


def pair_of(op, left, right):
    if left is UNK or right is UNK:
        return UNK
    for kind, func in _PAIRS:
        if isinstance(op, kind):
            try:
                return bool(func(left, right))
            except TypeError:  # 类型不搭（1 in 2）
                return UNK
    return UNK


def ev(node, globals_dict):
    """一个门表达式的三值结果。"""
    if isinstance(node, ast.Constant):
        return truth(node.value)  # `if 0:` / `if False:` 常量折叠
    if isinstance(node, ast.Name):
        return truth(globals_dict.get(node.id, UNK))
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
        return not3(ev(node.operand, globals_dict))
    if isinstance(node, ast.BoolOp):
        values = [ev(value, globals_dict) for value in node.values]
        return and3(values) if isinstance(node.op, ast.And) else or3(values)
    if isinstance(node, ast.Compare):  # 含链式比较 a < b < c
        left, results = literal_of(node.left, globals_dict), []
        for op, comparator in zip(node.ops, node.comparators):
            right = literal_of(comparator, globals_dict)
            results.append(pair_of(op, left, right))
            left = right
        return and3(results)
    return UNK


def test_text(node):
    return " ".join(ast.unparse(node).split())


def names_in(node):
    """表达式里出现的全部 Name（按出现顺序去重），属性名不算。"""
    out = []
    for child in ast.walk(node):
        if isinstance(child, ast.Name) and child.id not in out:
            out.append(child.id)
    return out


def is_guard(node, globals_dict):
    """sys.path 这类簿记门：没有开关名字、名字也不在面板里。不计入时间线与统计。"""
    names = names_in(node.test)
    if any(name.startswith(SWITCH_PREFIXES) for name in names):
        return False
    if any(name in globals_dict for name in names):
        return False
    text = test_text(node.test)
    return any(hint in text for hint in GUARD_HINTS)


# ---------------------------------------------------------------- 走查

class Walker(object):
    """按模块级执行顺序走一遍，把每一道门连同它真实的可达性记下来。"""

    def __init__(self, tree, source, globals_dict):
        self.g = globals_dict
        self.lines = source.splitlines()
        self.rows = []
        self.mentions = {}  # 开关名 -> [row]（只收门，不收循环/调用）
        self.local_names = {node.name for node in tree.body
                            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))}
        self.called = []  # 模块级调用到的本地函数名（按首次出现）
        self.exec_seen = []

    # -- 行的构造 --------------------------------------------------------

    def _value(self, name):
        value = self.g.get(name, UNK)
        return value.item() if hasattr(value, "item") else value

    def _false_terms(self, node):
        """把门表达式拆成合取项，挑出真正为假的那几项（`and` 链上可能不止一个）。"""
        if isinstance(node, ast.BoolOp) and isinstance(node.op, ast.And):
            terms = [term for term in node.values if ev(term, self.g) is False]
        else:
            terms = [node] if ev(node, self.g) is False else []
        return terms or [node]

    def _describe_term(self, term):
        """一项为什么为假：开关关着 / 取反项成立 / 比较不符（附实际值）。"""
        if isinstance(term, ast.Constant):
            return "常量 %r 为假" % (term.value,)
        pairs = ["%s=%r" % (name, self._value(name))
                 for name in names_in(term) if name in self.g]
        if isinstance(term, ast.UnaryOp) and isinstance(term.op, ast.Not):
            inner = term.operand
            inner_pairs = ["%s=%r" % (name, self._value(name))
                           for name in names_in(inner) if name in self.g]
            return "not %s 不成立（%s）" % (test_text(inner), ", ".join(inner_pairs) or "无")
        if isinstance(term, ast.Name):
            return "%s=False" % term.id
        return "%s 不成立（%s）" % (test_text(term), ", ".join(pairs) or "无开关名字")

    def _reason(self, node, own, effective, open_reach, blocked):
        """一句中文，说清这一行为什么是现在这个判定（只看门表达式，不看门体）。"""
        if effective is True:
            return ""
        if effective is False:
            # 先归因到关门的上游——`not doXX` 这种门自身可能是成立的
            if open_reach is False:
                return "父分支关着（%s）" % (blocked or "上游门不成立")
            if own is False:
                return "因为 " + "; ".join(self._describe_term(term)
                                          for term in self._false_terms(node.test)[:3])
            return "条件恒假"
        # MAYBE：分清是门本身不可判定，还是门成立只不过父分支不确定
        if own is UNK:
            missing = [name for name in names_in(node.test) if name not in self.g]
            why = ("面板里没有 %s" % ", ".join(missing)) if missing else "条件含无法静态求值的表达式"
            base = "不可判定：%s" % why
        else:
            base = "条件%s，但父分支不确定" % ("成立" if own is True else "不成立")
        if open_reach is UNK and blocked:
            return "%s（%s）" % (base, blocked)
        return base

    def _emit(self, node, depth, kind, own, effective, open_reach, blocked):
        row = {
            "depth": depth,
            "line": node.lineno,
            "kind": kind,  # if / elif / guard / loop / call / exec
            "verdict": "MAYBE" if effective is UNK else ("RUN" if effective else "SKIP"),
            "test": test_text(node.test),
            "comment": comment_above(self.lines, node.lineno),
            "reason": self._reason(node, own, effective, open_reach, blocked),
        }
        self.rows.append(row)
        if kind in ("if", "elif"):
            for name in names_in(node.test):
                self.mentions.setdefault(name, []).append(row)
        return row

    def _emit_note(self, node, depth, kind, text, reason):
        self.rows.append({"depth": depth, "line": node.lineno, "kind": kind, "verdict": "MAYBE",
                          "test": text, "comment": comment_above(self.lines, node.lineno),
                          "reason": reason})

    # -- 语句分类 --------------------------------------------------------

    def _scan_calls(self, node, depth):
        """模块级调用到本地函数：标一条，说明逻辑在函数里、本查询不展开。"""
        for child in ast.walk(node):
            if not isinstance(child, ast.Call):
                continue
            func = child.func
            name = getattr(func, "id", None) or getattr(func, "attr", None)
            if name == "exec" and name not in self.exec_seen:
                self.exec_seen.append(name)
                self._emit_note(node, depth, "exec", "exec(...)",
                                "exec 生成的代码本查询看不见")
            elif name in self.local_names and name not in self.called:
                self.called.append(name)
                self._emit_note(node, depth, "call", "%s(...)" % name,
                                "逻辑在函数 %s 里，本查询不展开" % name)

    # -- 主循环 ----------------------------------------------------------

    def body(self, statements, depth, reach, blocked):
        for node in statements:
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue  # 函数/类体不是模块级执行，不当时序走
            if isinstance(node, ast.If):
                self._chain(node, depth, reach, blocked)
            elif isinstance(node, (ast.For, ast.AsyncFor, ast.While)):
                kind = "for" if isinstance(node, (ast.For, ast.AsyncFor)) else "while"
                head = "%s %s" % (kind, test_text(node.iter if kind == "for" else node.test))
                self._emit_note(node, depth, "loop", head,
                                "循环体内一律按 MAYBE 走（不模拟迭代次数）")
                loop_blocked = blocked or ("L%d 循环体内可达性不确定" % node.lineno)
                self.body(node.body, depth + 1, and3([reach, UNK]), loop_blocked)
                self.body(node.orelse, depth, reach, blocked)
                self._scan_descend(node, depth)
            elif isinstance(node, ast.Try):
                for field in ("body", "orelse", "finalbody"):
                    self.body(getattr(node, field, None) or [], depth + 1, reach, blocked)
                for handler in node.handlers:
                    self.body(handler.body, depth + 1, reach, blocked)
                self._scan_descend(node, depth)
            elif isinstance(node, ast.With):
                self.body(node.body, depth + 1, reach, blocked)
                self._scan_descend(node, depth)
            else:
                self._scan_calls(node, depth)

    def _scan_descend(self, node, depth):
        """复合语句自身的表达式里也可能调用本地函数（如 with open(...)）。"""
        heads = []
        if isinstance(node, (ast.For, ast.AsyncFor)):
            heads = [node.iter]
        elif isinstance(node, ast.While):
            heads = [node.test]
        elif isinstance(node, ast.With):
            heads = [item.context_expr for item in node.items]
        for head in heads:
            self._scan_calls(head, depth)

    def _chain_cause(self, prior):
        """链上让后续分支提前短路的那一次测试。"""
        for prior_node, value in prior:
            if value is True:
                return "L%d %s 成立" % (prior_node.lineno, test_text(prior_node.test))
        for prior_node, value in prior:
            if value is UNK:
                return "L%d %s 不可判定" % (prior_node.lineno, test_text(prior_node.test))
        return ""

    def _chain(self, head, depth, reach, blocked):
        """一条 if/elif/else 链：按顺序短路，后面的分支要求前面全为假。"""
        prior = []  # 链上已经求过的 [(节点, 结果)]
        node, first = head, True
        while isinstance(node, ast.If):
            own = ev(node.test, self.g)
            open_reach = and3([reach] + [not3(value) for _prior, value in prior])
            effective = and3([open_reach, own])
            kind = "if" if first else "elif"
            if is_guard(node, self.g):
                kind = "guard"  # sys.path 一类簿记，不进时间线与统计
            cause = self._chain_cause(prior)
            # elif 被链上短路时，原因要写成「L<前一门> 成立」，而不是含糊的「上游门不成立」
            self._emit(node, depth, kind, own, effective, open_reach, blocked or cause)
            # 门体：只有 open_reach 与本测试同时成立才执行
            child_blocked = blocked
            if open_reach is False:
                child_blocked = blocked or cause
            elif effective is False:
                child_blocked = "L%d %s 不成立" % (node.lineno, test_text(node.test))
            elif effective is UNK:
                child_blocked = blocked or cause or ("L%d 不可判定" % node.lineno)
            self.body(node.body, depth + 1, effective, child_blocked)
            prior.append((node, own))
            if len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If):
                node, first = node.orelse[0], False
                continue
            # else 分支：要求链上每个测试都为假（父 gate 为真时 else 不执行）
            else_reach = and3([reach] + [not3(value) for _prior, value in prior])
            else_blocked = blocked
            if else_reach is False and reach is not False:
                else_blocked = (cause + "，走了 if 分支") if cause else (
                    "L%d 处 if 分支成立" % head.lineno)
            elif else_reach is UNK:
                else_blocked = cause or "链上有不可判定的门"
            self.body(node.orelse, depth + 1, else_reach, else_blocked)
            return


def comment_above(lines, lineno):
    """紧邻上方的注释（最多两行），给时间线当注脚。"""
    out, index = [], lineno - 2
    while index >= 0 and len(out) < 2:
        text = lines[index].strip()
        if text.startswith("#"):
            out.insert(0, text.lstrip("# ").strip())
            index -= 1
        else:
            break
    return " / ".join(out)


# ---------------------------------------------------------------- 汇总

def _mention_reason(row):
    return row["reason"] or "门不成立"


def summarize(rows, mentions, globals_dict):
    """counts / stranded / unknown：三份给人看的账。"""
    counts = {"running": 0, "skipped": 0, "maybe": 0,
              "gates": 0, "guards": 0, "calls": 0, "loops": 0}
    unknown = []
    for row in rows:
        kind, verdict = row["kind"], row["verdict"]
        if kind in ("if", "elif"):
            counts["gates"] += 1
            counts[{"RUN": "running", "SKIP": "skipped", "MAYBE": "maybe"}[verdict]] += 1
            if verdict == "MAYBE":
                unknown.append({"line": row["line"], "depth": row["depth"],
                                "test": row["test"], "reason": row["reason"]})
        elif kind == "guard":
            counts["guards"] += 1
        elif kind == "call":
            counts["calls"] += 1
        elif kind == "loop":
            counts["loops"] += 1

    # 死开关：值为 true，但引用它的每一道门都不执行（有 MAYBE 的算「不可判定」，不算死）
    stranded, undecided = [], []
    for name, uses in mentions.items():
        if not name.startswith(SWITCH_PREFIXES) or name not in globals_dict:
            continue
        if truth(globals_dict[name]) is not True:
            continue
        verdicts = [row["verdict"] for row in uses]
        if "RUN" in verdicts:
            continue  # 至少有一道门真的开了，这个开关是活的
        if "MAYBE" in verdicts:
            undecided.append({"name": name, "lines": [row["line"] for row in uses]})
            continue
        closest = max(uses, key=lambda row: row["depth"])
        if len(uses) == 1:
            reason = "只在 L%d 被引用，门不执行：%s" % (closest["line"], _mention_reason(closest))
        else:
            reason = "在 %d 道门里被引用、全都不执行；最近一处 L%d：%s" % (
                len(uses), closest["line"], _mention_reason(closest))
        stranded.append({"name": name,
                         "value": globals_dict[name] if not hasattr(globals_dict[name], "item")
                         else globals_dict[name].item(),
                         "lines": [row["line"] for row in uses],
                         "reason": reason})
    stranded.sort(key=lambda item: item["name"])
    undecided.sort(key=lambda item: item["name"])
    return counts, stranded, undecided, unknown


def path(script_path, globals_dict):
    """纯函数：给定脚本和这一枪的 globals，返回它会走的路径。

    dict 键：
      rows       时间线，每行 {depth, line, kind, verdict, test, comment, reason}
      counts     各判定计数（running/skipped/maybe + gates/guards/calls/loops）
      stranded   ON but never reached，每项 {name, value, lines, reason}
      stranded_names  同上的纯名单，方便 `"doXX" in xxx`
      undecided  值为 true、但有门不可判定的开关
      unknown    MAYBE 的门 {line, depth, test, reason}
      gates      门总数（running+skipped+maybe）
    """
    with open(script_path, encoding="utf-8", errors="replace") as handle:
        source = handle.read()
    tree = ast.parse(source)  # SyntaxError 交给调用方
    walker = Walker(tree, source, globals_dict)
    walker.body(tree.body, 0, True, "")
    rows = walker.rows
    counts, stranded, undecided, unknown = summarize(rows, walker.mentions, globals_dict)
    return {
        "script": os.path.abspath(script_path),
        "lines": len(source.splitlines()),
        "n_globals": len(globals_dict),
        "rows": rows,
        "counts": counts,
        "stranded": stranded,
        "stranded_names": [item["name"] for item in stranded],
        "undecided": undecided,
        "unknown": unknown,
        "calls": [row["test"] for row in rows if row["kind"] == "call"],
    }


# ---------------------------------------------------------------- 读 run

def _open_h5(target, tries=4):
    import h5py  # 延迟导入：path() 本身不需要 h5py
    last = None
    for attempt in range(tries):
        try:
            return h5py.File(target, "r", locking=False)
        except OSError as error:  # lyse 可能还在往同一个文件里写
            last = error
            if attempt == tries - 1:
                raise
            time.sleep(0.4)
    raise last


def load_globals(target):
    """run 目录（取排序第一个 h5）或单个 h5 -> (globals dict, h5 路径)，只读。"""
    h5 = resolve_run(target)
    if os.path.isdir(h5):
        found = sorted(glob.glob(os.path.join(h5, "*.h5")))
        if not found:
            raise SystemExit("这个 run 目录里没有 .h5：%s" % h5)
        h5 = found[0]
    if not os.path.isfile(h5):
        raise SystemExit("找不到 h5：%s" % h5)
    with _open_h5(h5) as handle:
        if "globals" not in handle:
            raise SystemExit("h5 里没有 globals 组：%s" % h5)
        return {key: (value.item() if hasattr(value, "item") else value)
                for key, value in handle["globals"].attrs.items()}, h5


def resolve_run(text):
    """run 目录或 h5 原样返回；也认 `11-16/0007`、`0007`（今天）两种简写。"""
    text = str(text).strip().strip('"')
    if os.path.isdir(text) or os.path.isfile(text):
        return text
    normal = text.replace("\\", "/").strip("/")
    match = re.match(r"^(\d{1,2})-(\d{1,2})/(\d{1,4})$", normal)
    if match:
        month, day, number = match.groups()
        guess = os.path.join(RUN_ROOT, time.strftime("%Y"), month.zfill(2), day.zfill(2), number.zfill(4))
    elif re.match(r"^\d{1,4}$", normal):
        guess = os.path.join(RUN_ROOT, time.strftime("%Y/%m/%d"), normal.zfill(4))
    else:
        return text  # 交给上层报「找不到」
    return guess if os.path.isdir(guess) else text


def script_of(folder):
    """run 目录里那一份脚本副本（就是真正跑的那份）。"""
    copies = sorted(glob.glob(os.path.join(folder, "*.py")), key=os.path.getmtime)
    return copies[-1] if copies else None


# ---------------------------------------------------------------- 输出

def render(result, timeline=True):
    """给人看的：缩进时间线 + 三行摘要。可直接贴给实验者。"""
    out = ["# 脚本 %s（%d 行 / %d 个 global）" % (
        result["script"], result["lines"], result["n_globals"])]
    if timeline:
        out.append("# 时间线：RUN 会执行 / SKIP 不执行 / MAYBE 不可判定")
        out.append("")
        for row in result["rows"]:
            if row["kind"] == "guard":
                continue  # sys.path 一类簿记，不占时间线
            tail = row["comment"] if row["verdict"] == "RUN" else row["reason"]
            if row["verdict"] == "RUN" and row["comment"]:
                tail = "# " + row["comment"]
            out.append("%sL%-5d %-5s %-52s %s" % (
                "  " * row["depth"], row["line"], row["verdict"],
                row["test"][:52], (tail or "")[:70]))
        out.append("")
    counts = result["counts"]
    if result["stranded"]:
        out += ["", "ON but never reached（%d）：" % len(result["stranded"])]
        out += ["  %-26s %s" % (item["name"], item["reason"]) for item in result["stranded"]]
    if result["unknown"]:
        out += ["", "不可判定的门（%d）：" % len(result["unknown"])]
        out += ["  L%-5d %-46s %s" % (item["line"], item["test"][:46], item["reason"])
                for item in result["unknown"]]
    # 结尾三行摘要：贴给实验者就看完这三行
    note = "%d 个门" % counts["gates"]
    if counts["calls"]:
        note += "；%d 处本地函数调用不展开" % counts["calls"]
    if counts["loops"]:
        note += "；%d 处循环体内按 MAYBE" % counts["loops"]
    out += ["", "%d running / %d skipped / %d maybe（%s）" % (
        counts["running"], counts["skipped"], counts["maybe"], note),
        "%d 个死开关：值为 true，但引用它的门全部不执行" % len(result["stranded"]),
        "%d 个不可判定的门（MAYBE）" % len(result["unknown"])]
    return "\n".join(out)


def main(argv=None):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(
        description="这一枪会走哪条路：把时序脚本的 if doXX 求值成时间线")
    parser.add_argument("--script", help="时序脚本；省略则用 --run 目录里的 .py 副本")
    parser.add_argument("--run", required=True, help="run 目录、单个 h5，或 11-16/0007 简写")
    parser.add_argument("--json", action="store_true", help="输出完整结果 JSON")
    parser.add_argument("--no-timeline", action="store_true", help="只要摘要，不要逐行时间线")
    args = parser.parse_args(argv)

    try:
        globals_dict, h5_path = load_globals(args.run)
    except (SystemExit, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    script = args.script or script_of(os.path.dirname(h5_path))
    if not script:
        print("没给 --script，run 目录里也没有 .py 副本", file=sys.stderr)
        return 2
    try:
        result = path(script, globals_dict)
    except SyntaxError as error:
        print("脚本语法错误，无法解析：%s" % error, file=sys.stderr)
        return 2
    result["run"] = args.run
    result["h5"] = h5_path
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2, default=str))
        return 0
    print("# %s" % os.path.basename(h5_path))
    print(render(result, timeline=not args.no_timeline))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
