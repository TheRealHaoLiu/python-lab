"""labkit: the Python side of the lab page.

Runs inside a Web Worker on Pyodide (real CPython compiled to WebAssembly).
The page calls dispatch(fn, args_json) and gets JSON back. Everything a
student types is executed by real Python; this file only captures output,
formats errors the way the python command does, and reports which boxes
of the picture a line touched.
"""
import ast
import builtins
import codeop
import copy
import io
import json
import linecache
import sys
import traceback

SCRIPT = "homework.py"
SHELL = "<stdin>"
CELL = "<cell>"
MAX_LINES = 500

SHELLS = {}  # question id -> namespace behind the picture and the >>> prompt
STEPS = {}   # question id -> state for the Step button
INPUTS = None  # answers waiting for input() while homework.py runs; None = input() isn't offered here


def _input(prompt=""):
    """input() for homework.py: takes the next answer from the box next to Run.
    Shows the prompt and the answer together, like a terminal does."""
    if INPUTS is None:
        raise RuntimeError("input() doesn't work in this box. Put the value straight into your code instead.")
    if not INPUTS:
        raise EOFError("EOF when reading a line")
    answer = INPUTS.pop(0)
    sys.stdout.write(f"{prompt}{answer}\n")
    return answer


builtins.input = _input


class _Stdin(io.TextIOBase):
    """sys.stdin for homework.py: sys.stdin.readline() takes the next answer from the same box
    as input(), echoed like a terminal shows what you type, and keeps its newline like real
    Python. With no answer left it returns "" (end of input), as readline() does."""

    def readable(self):
        return True

    def readline(self, size=-1):
        if INPUTS is None:
            raise RuntimeError("sys.stdin doesn't work in this box. Put the value straight into your code instead.")
        if not INPUTS:
            return ""
        answer = INPUTS.pop(0)
        sys.stdout.write(f"{answer}\n")
        return answer + "\n"

    def read(self, size=-1):
        out = []
        while True:
            line = self.readline()
            if not line:
                return "".join(out)
            out.append(line)

    def readlines(self, hint=-1):
        return self.read().splitlines(keepends=True)

    def __iter__(self):
        return iter(self.readlines())


sys.stdin = _Stdin()


class LoopLimit(Exception):
    """A loop ran far longer than any homework answer should."""


LoopLimit.__module__ = "builtins"  # shows as "LoopLimit: ..." like a built-in error
STEP_LIMIT = 20000
TURTLE_STEP_LIMIT = 8000  # a turtle step draws something, so far fewer are needed to show "this never ends"
STUDENT_FILES = {SCRIPT, SHELL, CELL, "<loop>", "<flow>", "<draw>"}
CUR_LINE = None  # the student's line being run right now (set by Budget's tracer)


class Budget:
    """Stops student code that never ends (while count < 3 with no count = count + 1)
    cleanly, with its output so far, instead of letting the page kill Python after 5 s."""

    def __init__(self, n=None):
        self.n, self.k = n or (STEP_LIMIT if TURTLE is None else TURTLE_STEP_LIMIT), 0

    def __enter__(self):
        def tracer(frame, event, arg):
            global CUR_LINE
            if frame.f_code.co_filename not in STUDENT_FILES:
                return None  # library code (the turtle module) isn't the student's steps
            if event == "line":
                CUR_LINE = frame.f_lineno
                self.k += 1
                if self.k > self.n:
                    raise LoopLimit(f"Stopped after {self.n} steps. Does this loop ever end?")
            return tracer
        self.old = sys.gettrace()
        sys.settrace(tracer)
        return self

    def __exit__(self, *exc):
        sys.settrace(self.old)
        return False


# ---------- turtle (turtle pages only) ----------
# The vendored basthon-turtle package (vendor/basthon-turtle/) draws by handing one JSON
# command per turtle action to a module named basthon_turtle_transport. labkit is that
# module: each command is stamped with the student's line and kept in TURTLE, and the
# page draws them (turtle/turtle-view.js). The homework scripts stay plain `import turtle`.

TURTLE = None        # commands since the last reset; None = this page has no turtle
TURTLE_OWNER = None  # the question whose >>> prompt owns the live turtle picture


def turtle_boot(root):
    """Called once by the worker after the package files are in place."""
    global TURTLE
    import types
    sys.path.insert(0, root)
    mod = types.ModuleType("basthon_turtle_transport")

    def emit(payload):
        cmd = json.loads(payload)
        cmd["line"] = CUR_LINE
        TURTLE.append(cmd)
    mod.emit = emit
    mod.set_event_handler = lambda handler: None
    sys.modules["basthon_turtle_transport"] = mod
    from basthon.turtle._startup import install
    install()
    TURTLE = []


def turtle_reset():
    """A fresh screen for the >>> prompt (Reset picture, or another question's prompt)."""
    global TURTLE_OWNER, CUR_LINE
    if TURTLE is None:
        return
    import turtle
    turtle.restart()
    del TURTLE[:]
    TURTLE_OWNER = None
    CUR_LINE = None


class turtle_scratch:
    """Run homework.py or a practice check on its own screen, leaving the >>> prompt's
    turtle as it was. The package keeps one Screen (a singleton); swap it out and back."""

    def __enter__(self):
        global TURTLE, CUR_LINE
        if TURTLE is None:
            return self
        import turtle
        S = turtle.Singleton._instances
        self.screen, self.pen, self.cmds, self.cfg = S.pop(turtle.Screen, None), turtle.Turtle._pen, TURTLE, dict(turtle._CFG)
        turtle.Turtle._pen = None
        turtle._CFG.update(turtle._default_cfg())
        TURTLE = []
        CUR_LINE = None
        return self

    def __exit__(self, *exc):
        global TURTLE
        if TURTLE is None:
            return False
        import turtle
        S = turtle.Singleton._instances
        self.drawn = TURTLE
        if self.screen is not None:
            S[turtle.Screen] = self.screen
        else:
            S.pop(turtle.Screen, None)
        turtle.Turtle._pen = self.pen
        turtle._CFG.update(self.cfg)
        TURTLE = self.cmds
        return False


def draw(src, setup=None):
    """For the picture: run a small program on its own screen and report every turtle
    command (stamped with the line that made it), what it printed, and any error."""
    with turtle_scratch() as ts:
        ns = new_ns(setup)
        register("<draw>", src)
        out, err = [], None
        try:
            with Capture() as cap, Budget():
                exec(compile(src, "<draw>", "exec"), ns)
        except BaseException as e:  # noqa: BLE001
            err = fmt_exc(e, "<draw>")
        out = cap.lines()
    cmds = ts.drawn if TURTLE is not None else []
    # a loop that never ends is stopped by the step budget; keep the picture a page can draw
    return {"cmds": cmds[:4000], "more": max(0, len(cmds) - 4000), "out": out, "error": err}


# ---------- helpers ----------

def simple(v, depth=0):
    """A JSON-safe copy of a value, so the page can draw it."""
    if v is None or isinstance(v, (bool, str)):
        return v
    if isinstance(v, int) and abs(v) < 2**53:
        return v
    if isinstance(v, (list, tuple)) and depth < 4 and len(v) <= 60:
        return {"t": "list" if isinstance(v, list) else "tuple",
                "items": [simple(x, depth + 1) for x in v]}
    if isinstance(v, dict) and depth < 4 and len(v) <= 60:
        return {"t": "dict", "items": [[simple(k, depth + 1), simple(x, depth + 1)] for k, x in v.items()]}
    return {"t": "other", "r": repr(v)[:300]}


def register(filename, src):
    """Let tracebacks quote the student's source line, like real Python."""
    linecache.cache[filename] = (len(src), None, src.splitlines(True), filename)


def _only(e):
    # Built from the traceback so NameError/AttributeError keep "Did you mean ...?"
    return list(traceback.TracebackException(type(e), e, e.__traceback__).format_exception_only())


def fmt_exc(e, filename):
    if isinstance(e, SyntaxError):
        return "".join(_only(e)).rstrip()
    frames = [f for f in traceback.extract_tb(e.__traceback__) if f.filename == filename]
    parts = ["Traceback (most recent call last):\n"]
    parts += traceback.format_list(frames)
    parts += _only(e)
    return "".join(parts).rstrip()


def last_line(e):
    lines = "".join(_only(e)).strip().splitlines()
    return lines[-1] if lines else type(e).__name__


MAX_CHARS = 200_000


class _Bounded(io.StringIO):
    """Keeps the first MAX_CHARS of output and drops the rest, so a loop that never
    ends can't fill memory before the page stops it."""

    def write(self, s):
        room = MAX_CHARS - self.tell()
        if room <= 0:
            return len(s)
        return super().write(s[:room])


class Capture:
    def __enter__(self):
        self.buf = _Bounded()
        self.old = sys.stdout, sys.stderr
        sys.stdout = sys.stderr = self.buf
        return self

    def __exit__(self, *exc):
        sys.stdout, sys.stderr = self.old
        return False

    def lines(self):
        text = self.buf.getvalue()
        if not text:
            return []
        out = text.split("\n")
        if out[-1] == "":
            out.pop()
        return out[:MAX_LINES]


def new_ns(setup=None):
    ns = {"__name__": "__main__"}
    if setup:
        exec(compile(setup, "<setup>", "exec"), ns)
    return ns


def silent(node):
    """An expression statement whose value a script would throw away."""
    if not isinstance(node, ast.Expr):
        return False
    v = node.value
    if isinstance(v, ast.Call):
        if isinstance(v.func, ast.Attribute):
            return False
        if isinstance(v.func, ast.Name) and v.func.id == "print":
            return False
    return True


# ---------- which boxes did a line touch? ----------

DRAWN = (list, tuple, dict)


def _ev(node, ns):
    return eval(compile(ast.Expression(node), "<peek>", "eval"), dict(ns))


def _idx(node, ns, n):
    try:
        i = _ev(node, ns)
    except Exception:
        return None
    if not isinstance(i, int) or isinstance(i, bool):
        return None
    k = i + n if i < 0 else i
    return k if 0 <= k < n else None


def _pos(node, ns, seq):
    """Which box a subscript points at: the index for a list/tuple, the key's place for a dict."""
    if isinstance(seq, dict):
        try:
            return list(seq).index(_ev(node, ns))
        except Exception:
            return None
    return _idx(node, ns, len(seq))


def _at(seq, i):
    return list(seq.values())[i] if isinstance(seq, dict) else seq[i]


def touched(e, ns, vars):
    if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "print" and len(e.args) == 1:
        e = e.args[0]
    for var in vars:
        hl = _touched(e, ns, var)
        if hl:
            hl["var"] = var
            return hl
    return None


def _touched(e, ns, var):
    seq = ns.get(var)
    if not isinstance(seq, DRAWN):
        return None
    n = len(seq)

    def is_var(x):
        return isinstance(x, ast.Name) and x.id == var

    if isinstance(e, ast.Subscript) and is_var(e.value):
        if isinstance(e.slice, ast.Slice):
            if isinstance(seq, dict):
                return None
            s = e.slice
            try:
                a, b, c = [None if x is None else _ev(x, ns) for x in (s.lower, s.upper, s.step)]
                start, stop, step = slice(a, b, c).indices(n)
            except Exception:
                return None
            idxs = list(range(start, stop, step))
            return {"idxs": idxs, "slice": True, "fence": max(stop, start) if step == 1 else None}
        k = _pos(e.slice, ns, seq)
        return {"idxs": [k]} if k is not None else None
    if (isinstance(e, ast.Subscript) and isinstance(e.value, ast.Subscript)
            and is_var(e.value.value) and not isinstance(e.value.slice, ast.Slice)):
        i = _pos(e.value.slice, ns, seq)
        if i is None:
            return None
        inner, j = _at(seq, i), None
        if isinstance(inner, (list, tuple)) and not isinstance(e.slice, ast.Slice):
            j = _idx(e.slice, ns, len(inner))
        return {"idxs": [i], "inner": j}
    if (isinstance(e, ast.Call) and isinstance(e.func, ast.Attribute) and e.func.attr == "get"
            and is_var(e.func.value) and isinstance(seq, dict) and e.args):
        k = _pos(e.args[0], ns, seq)
        return {"idxs": [k]} if k is not None else None
    if isinstance(e, ast.Call) and isinstance(e.func, ast.Name) and e.func.id == "len" and len(e.args) == 1:
        if is_var(e.args[0]):
            return {"idxs": list(range(n))}
        a = e.args[0]
        if isinstance(a, ast.Subscript) and is_var(a.value) and not isinstance(a.slice, ast.Slice):
            k = _pos(a.slice, ns, seq)
            return {"idxs": [k]} if k is not None else None
    return None


def before_change(tree, ns, vars):
    if len(tree.body) != 1:
        return None
    for var in vars:
        pre = _before(tree.body[0], ns, var)
        if pre:
            pre["var"] = var
            return pre
    return None


def _before(st, ns, var):
    seq = ns.get(var)
    if not isinstance(seq, DRAWN):
        return None

    def is_var(x):
        return isinstance(x, ast.Name) and x.id == var

    if isinstance(st, ast.Expr) and isinstance(st.value, ast.Call) and isinstance(st.value.func, ast.Attribute):
        obj = st.value.func.value
        if is_var(obj):
            return {"kind": "method", "len": len(seq)}
        # teams['red'].append('Zoe'): a method on the list inside one box
        if isinstance(obj, ast.Subscript) and is_var(obj.value) and not isinstance(obj.slice, ast.Slice):
            k = _pos(obj.slice, ns, seq)
            if k is not None:
                return {"kind": "inner", "idx": k}
        return None
    if isinstance(st, ast.Assign) and len(st.targets) == 1:
        kind, tgt = "assign", st.targets[0]
    elif isinstance(st, ast.AugAssign):
        kind, tgt = "assign", st.target
    elif isinstance(st, ast.Delete) and len(st.targets) == 1:
        kind, tgt = "del", st.targets[0]
    else:
        return None
    if not (isinstance(tgt, ast.Subscript) and is_var(tgt.value) and not isinstance(tgt.slice, ast.Slice)):
        return None
    k = _pos(tgt.slice, ns, seq)
    if k is not None:
        return {"kind": kind, "idx": k}
    if isinstance(seq, dict) and kind == "assign":
        return {"kind": "add"}  # a new key goes on the end
    return None


def state(ns, vars):
    return {v: {"exists": v in ns, "value": simple(ns[v]) if v in ns else None} for v in vars}


# ---------- the >>> prompt under each picture ----------

def shell(qid, src, var, setup, reset=False, vars=None, replay=False):
    """replay (turtle pages): the page lost the live picture (it showed a sample program);
    send every command since the screen was last reset so it can be drawn again."""
    global TURTLE_OWNER
    vars = vars or [var]
    # a turtle page has one live screen: the first prompt to use it after a reset, or after
    # another question used it, starts from the question's setup again
    fresh = reset or qid not in SHELLS or (TURTLE is not None and TURTLE_OWNER != qid)
    if fresh:
        turtle_reset()
        SHELLS[qid] = new_ns(setup)
        TURTLE_OWNER = qid
    ns = SHELLS[qid]
    n0 = 0 if fresh or replay or TURTLE is None else len(TURTLE)
    tcmds = lambda: {"turtle": TURTLE[n0:], "turtle_reset": fresh or replay} if TURTLE is not None else {}
    src = src.strip()
    if not src:
        return {"lines": [], "hl": None, "state": state(ns, vars), **tcmds()}
    register(SHELL, src)
    lines = []
    try:
        tree = ast.parse(src, SHELL)
    except SyntaxError as e:
        return {"lines": [["err", last_line(e)]], "hl": None, "state": state(ns, vars), **tcmds()}
    pre = before_change(tree, ns, vars)
    hl = None
    try:
        for node in tree.body:
            with Capture() as cap, Budget():
                if isinstance(node, ast.Expr):
                    value = eval(compile(ast.Expression(node.value), SHELL, "eval"), ns)
                else:
                    value = None
                    exec(compile(ast.Module(body=[node], type_ignores=[]), SHELL, "exec"), ns)
            lines += [["out", x] for x in cap.lines()]
            if value is not None:
                lines.append(["out", repr(value)])
            if isinstance(node, ast.Assert):
                lines.append(["note", "assert passed"])
            if isinstance(node, ast.Expr):
                hl = touched(node.value, ns, vars) or hl
    except BaseException as e:  # noqa: BLE001 - show every error to the student
        lines += [["out", x] for x in cap.lines()]
        lines.append(["err", last_line(e)])
        if pre and "idx" in pre:
            hl = {"var": pre["var"], "idxs": [pre["idx"]], "fx": "shake"}
    else:
        seq = ns.get(pre["var"]) if pre else None
        if pre and pre["kind"] in ("assign", "inner"):
            hl = {"var": pre["var"], "idxs": [pre["idx"]], "fx": "pop"}
        elif pre and pre["kind"] == "add" and isinstance(seq, dict) and seq:
            hl = {"var": pre["var"], "idxs": [len(seq) - 1], "fx": "pop"}
        elif pre and pre["kind"] == "del" and isinstance(seq, list):
            hl = {"var": pre["var"], "idxs": [], "from": pre["idx"]}
        elif pre and pre["kind"] == "method":
            if isinstance(seq, (list, dict)) and len(seq) > pre["len"]:
                hl = {"var": pre["var"], "idxs": [len(seq) - 1], "fx": "pop"}
    return {"lines": lines, "hl": hl, "state": state(ns, vars), **tcmds()}


# ---------- homework.py ----------

def _loop_depth(node):
    """1 for a loop, 2 for a loop with a loop inside it, ..."""
    return 1 + max((_loop_depth(n) for n in ast.walk(node) if n is not node and isinstance(n, (ast.For, ast.While))), default=0)


def _jumps(node):
    """The break/continue lines that belong to this loop (not to a loop inside it)."""
    found, todo = [], list(node.body)
    while todo:
        n = todo.pop()
        if isinstance(n, (ast.Break, ast.Continue)):
            found.append("break" if isinstance(n, ast.Break) else "continue")
        elif not isinstance(n, (ast.For, ast.While, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)):
            todo.extend(ast.iter_child_nodes(n))
    return sorted(set(found))


def _loop_info(node):
    """What a top-level for/while is made of, for grading: never the student's whole code."""
    if isinstance(node, ast.For):
        return {"kind": "for", "target": ast.unparse(node.target), "iter": ast.unparse(node.iter), "depth": _loop_depth(node), "jumps": _jumps(node)}
    if isinstance(node, ast.While):
        return {"kind": "while", "test": ast.unparse(node.test), "depth": _loop_depth(node), "jumps": _jumps(node)}
    return {"kind": type(node).__name__.lower()}


def _run_node(node, ns):
    entry = {"line": node.lineno, "end": node.end_lineno, "out": [], "silent": silent(node), **_loop_info(node)}
    value = None
    try:
        with Capture() as cap, Budget():
            if entry["silent"]:
                value = eval(compile(ast.Expression(node.value), SCRIPT, "eval"), ns)
            else:
                exec(compile(ast.Module(body=[node], type_ignores=[]), SCRIPT, "exec"), ns)
    except BaseException as e:  # noqa: BLE001
        entry["error"] = fmt_exc(e, SCRIPT)
    entry["out"] = cap.lines()
    # The print() hint is only for a value the script throws away: a call like greet(who)
    # that prints and returns None is fine as it is.
    entry["silent"] = entry["silent"] and not entry["out"] and value is not None
    return entry


# ---------- if / elif / else ----------

def _arms(node):
    """An if/elif/.../else chain: the if and elif nodes in order, and the else body."""
    arms = [node]
    while (len(node.orelse) == 1 and isinstance(node.orelse[0], ast.If)
           and node.orelse[0].col_offset == node.col_offset):  # elif, not else: + an indented if
        node = node.orelse[0]
        arms.append(node)
    return arms, node.orelse


def _ops(arms):
    """The and/or and comparison operators used in a chain's conditions."""
    ops = set()
    for a in arms:
        for n in ast.walk(a.test):
            if isinstance(n, ast.BoolOp):
                ops.add("and" if isinstance(n.op, ast.And) else "or")
            elif isinstance(n, ast.Compare):
                ops.update(type(o).__name__ for o in n.ops)
    return sorted(ops)


def _input_names(tree):
    """Top-level names that get their value from input(), like height = int(input(...))."""
    names = set()
    for n in tree.body:
        if isinstance(n, ast.Assign) and any(
                isinstance(c, ast.Call) and isinstance(c.func, ast.Name) and c.func.id == "input"
                for c in ast.walk(n.value)):
            names.update(t.id for t in n.targets if isinstance(t, ast.Name))
    return names


def branches(tree, ns, var, values):
    """Run each top-level if statement on its own, once per test value of var.
    Grading uses this, so a condition is checked at every edge (119, 120, 200, 201…)
    and a later height = 130 in the script can't hide what an if does."""
    global INPUTS
    names = {var} | _input_names(tree)
    found = []
    for node in tree.body:
        if not isinstance(node, ast.If):
            continue
        arms, else_body = _arms(node)
        code = compile(ast.Module(body=[node], type_ignores=[]), SCRIPT, "exec")
        outs = []
        for lit in values:
            v = eval(lit, {})
            scratch = dict(ns)
            scratch.update({n: v for n in names})
            INPUTS = [str(v)] * 5
            try:
                with Capture() as cap:
                    exec(code, scratch)
                outs.append(cap.lines())
            except BaseException:  # noqa: BLE001 - an error means this value fails
                outs.append(None)
            finally:
                INPUTS = None
        found.append({"line": node.lineno, "end": node.end_lineno, "outs": outs,
                      "ops": _ops(arms), "elifs": len(arms) - 1, "else": bool(else_body)})
    return found


def flow(src, var, values, setup=None):
    """For the picture: which branch of an if/elif/else chain runs for each value,
    what each condition gave on the way, and what the branch printed."""
    try:
        tree = ast.parse(src, "<flow>")
    except SyntaxError as e:
        return {"error": last_line(e)}
    node = next((n for n in tree.body if isinstance(n, ast.If)), None)
    if node is None:
        return {"error": "There is no if statement here."}
    arms, else_body = _arms(node)
    tests = [compile(ast.Expression(a.test), "<flow>", "eval") for a in arms]
    bodies = [compile(ast.Module(body=a.body, type_ignores=[]), "<flow>", "exec") for a in arms]
    else_code = compile(ast.Module(body=else_body, type_ignores=[]), "<flow>", "exec") if else_body else None
    base = new_ns(setup)
    runs = []
    for lit in values:
        ns = dict(base)
        ns[var] = eval(lit, {})
        r = {"tests": [], "branch": -1}
        with Capture() as cap:
            try:
                for k, t in enumerate(tests):
                    got = eval(t, ns)
                    # keep the raw value when it isn't True/False: age == 13 or 14 gives 14
                    r["tests"].append([bool(got), None if isinstance(got, bool) else repr(got)])
                    if got:
                        r["branch"] = k
                        exec(bodies[k], ns)
                        break
                else:
                    if else_code:
                        r["branch"] = len(arms)
                        exec(else_code, ns)
            except BaseException as e:  # noqa: BLE001
                r["error"] = last_line(e)
        r["out"] = cap.lines()
        runs.append(r)
    return {"arms": [{"line": a.lineno, "body": [a.body[0].lineno, a.body[-1].end_lineno]} for a in arms],
            "else": [else_body[0].lineno, else_body[-1].end_lineno] if else_body else None,
            "runs": runs}


def finals(ns, vars):
    return ({v: simple(ns[v]) for v in vars if v in ns},
            {v: repr(ns[v]) for v in vars if v in ns})


def run(src, var, vars=None, inputs=None, probe=None):
    """inputs: answers for input(), in order (None = input() isn't offered).
    probe: {var, values} = also report what each if statement does for those values."""
    global INPUTS
    register(SCRIPT, src)
    try:
        tree = ast.parse(src, SCRIPT)
    except SyntaxError as e:
        return {"syntax": fmt_exc(e, SCRIPT), "entries": [], "outputs": [], "final": None}
    ns = new_ns()
    entries, outputs = [], []
    INPUTS = None if inputs is None else list(inputs)
    with turtle_scratch() as ts:
        try:
            for node in tree.body:
                entry = _run_node(node, ns)
                entries.append(entry)
                outputs += entry["out"]
                if "error" in entry:
                    break
        finally:
            INPUTS = None
        final = ns.get(var)
        vals, reprs = finals(ns, vars or [var])
        res = {"entries": entries, "outputs": outputs[:MAX_LINES],
               "final": simple(final) if var in ns else None,
               "final_repr": repr(final) if var in ns else None,
               "finals": vals, "final_reprs": reprs}
        if TURTLE is not None:
            res["turtle"] = list(TURTLE)  # before the probe runs the ifs again
        if probe:
            res["probe"] = branches(tree, ns, probe["var"], probe["values"])
    return res


def step(qid, src, var, restart=False, vars=None, inputs=None):
    global INPUTS
    st = STEPS.get(qid)
    if restart or st is None or st["src"] != src or st["done"]:
        turtle_reset()  # Step draws on the live screen, so it starts from a blank one
        register(SCRIPT, src)
        try:
            tree = ast.parse(src, SCRIPT)
        except SyntaxError as e:
            STEPS.pop(qid, None)
            return {"syntax": fmt_exc(e, SCRIPT)}
        st = STEPS[qid] = {"src": src, "nodes": tree.body, "i": 0, "ns": new_ns(), "outputs": [], "done": False,
                           "inputs": None if inputs is None else list(inputs)}
    if st["i"] >= len(st["nodes"]):
        st["done"] = True
        return {"entry": None, "done": True, "outputs": st["outputs"], "final": simple(st["ns"].get(var)) if var in st["ns"] else None,
                "finals": finals(st["ns"], vars or [var])[0]}
    INPUTS = st["inputs"]  # the same list each step, so answers are used up in order
    n0 = len(TURTLE) if TURTLE is not None else 0
    try:
        entry = _run_node(st["nodes"][st["i"]], st["ns"])
    finally:
        INPUTS = None
    if TURTLE is not None:
        entry["turtle"] = TURTLE[n0:]
    st["i"] += 1
    st["outputs"] += entry["out"]
    st["done"] = "error" in entry or st["i"] >= len(st["nodes"])
    nxt = None if st["done"] else st["nodes"][st["i"]].lineno
    ns = st["ns"]
    return {"entry": entry, "next": nxt, "done": st["done"], "errored": "error" in entry,
            "outputs": st["outputs"], "final": simple(ns.get(var)) if var in ns else None,
            "finals": finals(ns, vars or [var])[0]}


# ---------- assert practice cells ----------

def _draw_cell(inp, s):
    """A turtle practice check: run the student's code on its own screen; the page
    looks at the commands it drew."""
    r = draw(inp, s.get("setup"))
    return {"state": "fail" if r["error"] else "ran", "printed": r["out"],
            "error": r["error"].splitlines()[-1] if r["error"] else None, "cmds": r["cmds"]}


def cells(setup, var, specs, vars=None):
    vars = vars or [var]
    ns = new_ns(setup)
    out, blocked = [], None
    for k, s in enumerate(specs):
        kind = s.get("kind")
        if kind is None:
            out.append(None)
            continue
        inp = (s.get("input") or "").strip()
        if kind == "prog":
            out.append(_prog_cell(inp, s, ns) if inp else {"state": "empty"})
            continue
        if kind == "draw":
            out.append(_draw_cell(inp, s) if inp else {"state": "empty"})
            continue
        if blocked is not None:
            out.append({"state": "blocked", "blocked_by": blocked, "has_input": bool(inp)})
            continue
        if not inp or s.get("skip"):
            out.append({"state": "skip" if inp else "empty"})
            if kind == "stmt":
                blocked = k
            continue
        register(CELL, inp)
        if kind == "stmt":
            try:
                with Capture() as cap, Budget():
                    exec(compile(inp, CELL, "exec"), ns)
            except BaseException as e:  # noqa: BLE001
                out.append({"state": "fail", "printed": cap.lines(), "error": last_line(e)})
                blocked = k
                continue
            failed = None
            for a in s.get("asserts", []):
                try:
                    ok = bool(eval(a, dict(ns)))
                except Exception:  # noqa: BLE001
                    ok = False
                if not ok:
                    failed = a
                    break
            out.append({"state": "fail" if failed else "pass", "printed": cap.lines(),
                        "assert_failed": bool(failed), "now": {v: repr(ns.get(v)) for v in vars}})
            if failed:
                blocked = k
            continue
        try:
            tree = ast.parse(inp, CELL, mode="eval")
        except SyntaxError as e:
            try:
                ast.parse(inp, CELL, mode="exec")
                is_stmt = True
            except SyntaxError:
                is_stmt = False
            out.append({"state": "fail", "error": last_line(e), "not_expr": is_stmt})
            continue
        scratch = {key: copy.deepcopy(v) for key, v in ns.items() if key != "__builtins__"}
        try:
            with Capture() as cap, Budget():
                value = eval(compile(tree, CELL, "eval"), scratch)
        except BaseException as e:  # noqa: BLE001
            out.append({"state": "fail", "printed": cap.lines(), "error": last_line(e)})
            continue
        want = eval(s["expect"], {})
        body = tree.body
        is_print = isinstance(body, ast.Call) and isinstance(body.func, ast.Name) and body.func.id == "print"
        printed = cap.lines()
        if is_print:
            # print(x) passes when it shows exactly what print(<answer>) would show
            good = printed == [str(want)]
            shown = printed
        else:
            good = value == want
            shown = printed + ([repr(value)] if value is not None else [])
        out.append({"state": "pass" if good else "fail", "shown": shown, "assert_failed": not good})
    return out


def _said(lines):
    """What some print() calls showed, compared loosely: case, spacing, commas and curly quotes don't matter."""
    s = " ".join(lines).lower().replace("\u2018", "'").replace("\u2019", "'").replace("\u201c", '"').replace("\u201d", '"')
    return " ".join(s.replace(",", " ").split())


def _prog_cell(inp, s, ns):
    """A code box: run the student's few lines once for every test value of var.
    s["want"] is only what should be printed for each value (the task text says it),
    so the page never holds the answer's code."""
    global INPUTS
    try:
        code = compile(inp, CELL, "exec")
    except SyntaxError as e:
        return {"state": "fail", "error": last_line(e)}
    register(CELL, inp)
    for lit, want in zip(s["values"], s["want"]):
        v = eval(lit, {})
        scratch = {key: copy.deepcopy(x) for key, x in ns.items() if key != "__builtins__"}
        scratch[s["var"]] = v
        INPUTS = [str(v)] * 5
        try:
            with Capture() as cap, Budget():
                exec(code, scratch)
        except BaseException as e:  # noqa: BLE001
            return {"state": "fail", "v": repr(v), "printed": cap.lines(), "error": last_line(e)}
        finally:
            INPUTS = None
        got = cap.lines()
        if want is None:
            # the lesson judges the lines itself (cell.outOk): any wording, same numbers
            return {"state": "ran", "printed": got[:MAX_LINES], "n_got": len(got)}
        if isinstance(want, list):
            # one line per expected line, in order: name the first line that differs
            if len(got) != len(want) or any(_said([a]) != _said([b]) for a, b in zip(got, want)):
                k = next((i for i, (a, b) in enumerate(zip(got, want)) if _said([a]) != _said([b])), min(len(got), len(want)))
                return {"state": "fail", "v": repr(v), "printed": got[:6], "want": want[:6], "assert_failed": True,
                        "at": k + 1, "got_line": got[k] if k < len(got) else None, "want_line": want[k] if k < len(want) else None,
                        "n_got": len(got), "n_want": len(want)}
        elif _said(got) != _said([want]):
            return {"state": "fail", "v": repr(v), "printed": got, "want": want, "assert_failed": True}
    return {"state": "pass"}


def peek(qid, expr, var, setup):
    if qid not in SHELLS:
        SHELLS[qid] = new_ns(setup)
    try:
        v = eval(expr, dict(SHELLS[qid]))
    except Exception as e:  # noqa: BLE001
        return {"error": last_line(e)}
    r = {"repr": repr(v)}
    if isinstance(v, str):
        r["str"] = v  # the text itself, for pictures that show a string's parts (hw3)
    return r


# ---------- for / while pictures ----------

LOOP_LIMIT = 60
BENCH = []  # the variables the question's bench draws; trace() reports them after every turn


def _watch(ns, vars):
    return {v: repr(ns[v]) for v in vars if v in ns and not isinstance(ns[v], DRAWN)}


def _box(node, ns, var, i=None):
    """Which box of the drawn list this turn is about: the turn number when the loop walks
    the list itself, else the first list[i]-style look-up in the body."""
    seq = ns.get(var)
    if not isinstance(seq, DRAWN) or isinstance(seq, dict):
        return None
    if isinstance(node, ast.For) and isinstance(node.iter, ast.Name) and node.iter.id == var and i is not None:
        return i if i < len(seq) else None
    for n in ast.walk(ast.Module(body=node.body, type_ignores=[])):
        if (isinstance(n, ast.Subscript) and isinstance(n.value, ast.Name) and n.value.id == var
                and not isinstance(n.slice, ast.Slice)):
            k = _pos(n.slice, ns, seq)
            if k is not None:
                return k
    return None


class _Jump(Exception):
    """break or continue, raised by a body statement the picture runs on its own."""

    def __init__(self, kind, line):
        super().__init__(kind)
        self.kind, self.line = kind, line


class _Jumps(ast.NodeTransformer):
    """A loop body runs one statement at a time, where a bare break/continue is a
    SyntaxError, so this loop's own break/continue become `raise __jump(kind, line)`.
    A loop inside the statement keeps its own."""

    def _raise(self, node, kind):
        call = ast.Call(func=ast.Name(id="__jump", ctx=ast.Load()),
                        args=[ast.Constant(kind), ast.Constant(node.lineno)], keywords=[])
        return ast.copy_location(ast.Raise(exc=call, cause=None), node)

    def visit_Break(self, node):
        return self._raise(node, "break")

    def visit_Continue(self, node):
        return self._raise(node, "continue")

    def _keep(self, node):
        return node
    visit_For = visit_While = visit_AsyncFor = visit_FunctionDef = visit_AsyncFunctionDef = visit_ClassDef = visit_Lambda = _keep


def _body_code(st):
    tree = _Jumps().visit(ast.Module(body=[copy.deepcopy(st)], type_ignores=[]))
    return compile(ast.fix_missing_locations(tree), "<loop>", "exec")


def _run_body(body, ns, var, vars, limit, depth):
    """Run a loop body once, statement by statement. A loop inside it is traced too
    (one level down), so the picture can step through the inner turns.
    jump: {kind: break|continue, line} when the turn ended early.
    ran: the body lines that ran this turn (an if lights only the branch it took)."""
    out, inner, err, jump, ran = [], None, None, None, set()

    def lines(frame, event, arg):
        if frame.f_code.co_filename != "<loop>":
            return None
        if event == "line":
            ran.add(frame.f_lineno)
        return lines
    ns["__jump"] = _Jump
    for st in body:
        if isinstance(st, (ast.For, ast.While)) and depth < 2 and inner is None:
            inner = _trace_loop(st, ns, var, vars, limit, depth + 1)
            out += [l for t in inner["turns"] for l in t["out"]]
            if inner.get("error") or inner.get("endless"):
                err = inner.get("error"); break
            continue
        old = sys.gettrace()
        try:
            with Capture() as cap:
                sys.settrace(lines)
                try:
                    exec(_body_code(st), ns)
                finally:
                    sys.settrace(old)
            out += cap.lines()
        except _Jump as j:
            out += cap.lines(); jump = {"kind": j.kind, "line": j.line}; break
        except BaseException as e:  # noqa: BLE001
            out += cap.lines(); err = last_line(e); break
    return out, inner, err, jump, sorted(ran)


def _trace_loop(node, ns, var, vars, limit, depth=1):
    is_for = isinstance(node, ast.For)
    res = {"kind": "for" if is_for else "while", "line": node.lineno, "end": node.end_lineno,
           "body": [node.body[0].lineno, node.body[-1].end_lineno], "turns": [], "endless": False}
    if is_for:
        res["target"], res["iter"] = ast.unparse(node.target), ast.unparse(node.iter)
        try:
            items = list(eval(compile(ast.Expression(node.iter), "<loop>", "eval"), ns))
        except BaseException as e:  # noqa: BLE001
            res["error"] = last_line(e); return res
        res["count"] = len(items)
        assign = ast.fix_missing_locations(ast.Module(body=[ast.Assign(targets=[node.target], value=ast.Name(id="__item", ctx=ast.Load()))], type_ignores=[]))
        assign = compile(assign, "<loop>", "exec")
        for i, item in enumerate(items[:limit]):
            ns["__item"] = item
            try:
                exec(assign, ns)
            except BaseException as e:  # noqa: BLE001
                res["error"] = last_line(e); break
            val = ns[node.target.id] if isinstance(node.target, ast.Name) else item
            turn = {"n": i + 1, "val": repr(val), "idx": _box(node, ns, var, i)}
            turn["out"], turn["inner"], err, turn["jump"], turn["ran"] = _run_body(node.body, ns, var, vars, limit, depth)
            turn["vars"] = _watch(ns, vars)
            turn["state"] = state(ns, BENCH)
            res["turns"].append(turn)
            if err:
                res["error"] = err; break
            if turn["jump"] and turn["jump"]["kind"] == "break":
                res["broke"] = True; break
        ns.pop("__item", None)
        res["truncated"] = len(items) > limit and not res.get("broke")
        return res
    test = compile(ast.Expression(node.test), "<loop>", "eval")
    for i in range(limit + 1):
        try:
            got = eval(test, ns)
        except BaseException as e:  # noqa: BLE001
            res["error"] = last_line(e); break
        turn = {"n": i + 1, "test": [bool(got), None if isinstance(got, bool) else repr(got)], "idx": None, "out": [], "inner": None}
        if not got:
            turn["vars"] = _watch(ns, vars); turn["state"] = state(ns, BENCH); res["turns"].append(turn); break
        if i == limit:
            res["endless"] = True; break
        turn["idx"] = _box(node, ns, var)
        turn["out"], turn["inner"], err, turn["jump"], turn["ran"] = _run_body(node.body, ns, var, vars, limit, depth)
        turn["vars"] = _watch(ns, vars)
        turn["state"] = state(ns, BENCH)
        res["turns"].append(turn)
        if err:
            res["error"] = err; break
        if turn["jump"] and turn["jump"]["kind"] == "break":
            res["broke"] = True; break
    return res


def trace(src, var, setup=None, vars=None, limit=LOOP_LIMIT, bench=None):
    """For the picture: every turn of the first loop in src (and of a loop inside it):
    the loop variable, what the body printed, which box of var it touched, and the
    watched variables afterwards. A while loop still True after `limit` turns is reported
    as endless instead of run forever. bench: the variables the page draws; each turn
    carries their values (state), plus state0 before the loop and state_end after it."""
    global BENCH
    BENCH = list(bench or [])
    try:
        tree = ast.parse(src, "<loop>")
    except SyntaxError as e:
        return {"error": last_line(e)}
    at = next((k for k, n in enumerate(tree.body) if isinstance(n, (ast.For, ast.While))), None)
    if at is None:
        return {"error": "There is no for or while loop here."}
    ns = new_ns(setup)
    before = []
    try:
        with Capture() as cap:
            exec(compile(ast.Module(body=tree.body[:at], type_ignores=[]), "<loop>", "exec"), ns)
        before = cap.lines()
    except BaseException as e:  # noqa: BLE001
        return {"error": last_line(e)}
    state0 = state(ns, BENCH)
    res = _trace_loop(tree.body[at], ns, var, vars or [], limit)
    res["state0"] = state0
    res["before"] = before
    after = tree.body[at + 1:]
    res["after"] = [after[0].lineno, after[-1].end_lineno] if after else None
    res["after_out"] = []
    if after and not res.get("error") and not res["endless"]:
        try:
            with Capture() as cap:
                exec(compile(ast.Module(body=after, type_ignores=[]), "<loop>", "exec"), ns)
        except BaseException as e:  # noqa: BLE001
            res["after_error"] = last_line(e)
        res["after_out"] = cap.lines()
    res["state_end"] = state(ns, BENCH)
    return res


def seq(expr, setup=None, limit=LOOP_LIMIT):
    """What a for loop would walk through: list(expr), item by item."""
    try:
        v = eval(expr, new_ns(setup))
        kind = type(v).__name__
        if isinstance(v, (str, bytes, dict)) or not hasattr(v, "__iter__"):
            if isinstance(v, (str, dict)):
                items = list(v)
            else:
                return {"error": f"a for loop can't walk through {kind}: {repr(v)[:60]} isn't a list or a range"}
        else:
            items = list(v)
    except BaseException as e:  # noqa: BLE001
        return {"error": last_line(e)}
    return {"kind": kind, "n": len(items), "items": [repr(x) for x in items[:limit]], "more": max(0, len(items) - limit)}


def incomplete(src):
    """For the >>> prompt: does this line need more lines (a block header, an open bracket)?
    Python's own interactive rule, via codeop."""
    try:
        return {"incomplete": codeop.compile_command(src, SHELL, "exec") is None}
    except (SyntaxError, OverflowError, ValueError):
        return {"incomplete": False}  # let the real run show the error


FUNCS = {"shell": shell, "run": run, "step": step, "cells": cells, "peek": peek, "flow": flow, "trace": trace, "seq": seq, "draw": draw,
         "incomplete": incomplete}


def dispatch(fn, args_json):
    return json.dumps(FUNCS[fn](**json.loads(args_json)))
