"""Executable stat index (#374) on hand-made files and instructions. No client file is needed."""
import importlib.util
import json
import sqlite3
import struct
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("exe_stat_index", ROOT / "scripts" / "exe_stat_index.py")
X = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(X)
sys.modules.setdefault("exe_stat_index", X)
_spec = importlib.util.spec_from_file_location("check_exe_stat_index", ROOT / "scripts" / "check_exe_stat_index.py")
CHECK = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(CHECK)

BASE = 0x140000000
TEXT, RDATA, DATA, PDATA = 0x1000, 0x3000, 0x5000, 0x6000
TOP = 2001                       # 2000 stats
GETTER, FIND, REGISTRAR = 0x1000, 0x1040, 0x1080


def pe(text=b"", rdata=b"", data=b"", pdata=b""):
    """A PE32+ file with four sections at the addresses above."""
    parts = [(b".text", TEXT, text), (b".rdata", RDATA, rdata), (b".data", DATA, data), (b".pdata", PDATA, pdata)]
    head = bytearray(0x400)
    head[0x3C:0x40] = struct.pack("<I", 0x80)
    head[0x80:0x84] = b"PE\0\0"
    head[0x86:0x88], head[0x94:0x96] = struct.pack("<H", 4), struct.pack("<H", 0xF0)
    head[0x98 + 24:0x98 + 32], head[0x98 + 56:0x98 + 60] = struct.pack("<Q", BASE), struct.pack("<I", 0x8000)
    body = b""
    for i, (name, va, blob) in enumerate(parts):
        off = 0x98 + 0xF0 + 40 * i
        head[off:off + 24] = name.ljust(8, b"\0") + struct.pack("<IIII", len(blob), va, len(blob), 0x400 + len(body))
        body += blob
    return bytes(head) + body


def code(start, *lines):
    """[(address, size, mnemonic, operands)] with 4-byte instructions; `L<n>` is the address of line n."""
    out = []
    for i, line in enumerate(lines):
        mn, _, ops = line.partition(" ")
        if ops.startswith("L"):
            ops = hex(start + 4 * int(ops[1:]))
        out.append((start + 4 * i, 4, mn, ops))
    return out


def trace(*lines, image=None, start=0x2000):
    return X.Tracer(code(start, *lines), image or X.Image(pe(rdata=bytes(64)))).run()


def edx(tracer, n=0):
    v = tracer.calls[n][4][1]
    return sorted(X.ints(v)) or v


def test_functions_merge_chained_fragments_and_find_leaves():
    def info(flags, chain=b""):
        return bytes([1 | flags << 3, 0, 0, 0]) + chain
    root = (TEXT + 0x10, TEXT + 0x20)
    unwind = info(0) + info(4, struct.pack("<III", *root, RDATA))
    second = struct.pack("<III", TEXT + 0x40, TEXT + 0x50, RDATA + 4)
    text = bytearray(b"\xcc" * 0x80)
    text[0x10:0x20] = text[0x40:0x50] = b"\x90" * 16
    text[0x60:0x66] = b"\x39\x11\x0f\x9c\xc0\xc3"
    # the third entry continues the second: the chain is followed to its root
    unwind += info(4, second)
    third = struct.pack("<III", TEXT + 0x50, TEXT + 0x58, RDATA + 4 + 16)
    text[0x50:0x58] = b"\x90" * 8
    image = X.Image(pe(bytes(text), unwind, pdata=struct.pack("<III", *root, RDATA) + second + third))
    functions = image.functions()
    assert functions == {root[0]: [root, (TEXT + 0x40, TEXT + 0x50), (TEXT + 0x50, TEXT + 0x58)]}
    assert image.leaves(functions) == [(TEXT + 0x60, TEXT + 0x66)]


def spans(*lines, hints=()):
    return [((b - 0x2000) // 4, (e - 0x2000) // 4) for b, e in X.split_code(code(0x2000, *lines), {0x2000 + 4 * h for h in hints})]


def test_leaf_functions_without_padding_are_split():
    assert spans("mov rcx, rdx", "jmp 0x1000", "mov eax, ecx", "ret ", "int3 ", "xor eax, eax", "ret ") == [(0, 2), (2, 4), (5, 7)]
    # a jump over the first ret keeps the function together, unless the target is known to be a function
    assert spans("test ecx, ecx", "je L3", "ret ", "mov eax, ecx", "ret ") == [(0, 5)]
    assert spans("test ecx, ecx", "je L3", "ret ", "mov eax, ecx", "ret ", hints=[3]) == [(0, 3), (3, 5)]
    # the cases of a jump table belong to the function
    assert spans("add rcx, rdx", "jmp rcx", "mov eax, ecx", "ret ", "xor eax, eax", "ret ") == [(0, 6)]
    # a hint in the middle of straight code is chance
    assert spans("mov eax, ecx", "add eax, 1", "ret ", hints=[1]) == [(0, 3)]


def test_leaves_are_cut_at_known_starts_and_where_the_code_ends():
    text = bytearray(b"\xcc" * 0x40)
    text[0x10:0x20] = b"\x90" * 16
    image = X.Image(pe(bytes(text)))
    lines = code(TEXT + 0x10, "jmp 0x9000", "mov eax, ecx", "ret ", "ret ")
    decode = lambda rva, blob: [c for c in lines if rva <= c[0] < rva + len(blob)]
    assert image.leaves({}, decode) == [(TEXT + 0x10, TEXT + 0x14), (TEXT + 0x14, TEXT + 0x1C), (TEXT + 0x1C, TEXT + 0x20)]
    assert image.leaves({}, None, {TEXT + 0x18}) == [(TEXT + 0x10, TEXT + 0x18), (TEXT + 0x18, TEXT + 0x20)]


def test_a_function_that_runs_on_into_the_next_calls_it():
    t = X.Tracer(code(0x2000, "mov edx, 0x5dc"), X.Image(pe())).run()
    assert [c[1] for c in t.calls] == [0x2004] and edx(t) == [1500]


def test_operands():
    assert X.operands("edx, dword ptr [rip - 0x10]") == (("r", X.RDX, 4), ("m", X.RIP, None, 1, -16, 4))
    assert X.operands("r8d, dword ptr [rcx + rax*4 + 0x20]") == (("r", 8, 4), ("m", X.RCX, X.RAX, 4, 32, 4))
    assert X.operands("xmmword ptr [rsp + 0x20], xmm0") == (("m", X.RSP, None, 1, 32, 16), ("x", 0))


@pytest.mark.parametrize("lines, expected", [
    (["mov edx, 0x5dc", "call 0x1000"], [1500]),
    (["mov ebx, 0x5dc", "call 0x1400", "mov edx, ebx", "call 0x1000"], [1500]),                # through a saved register
    (["mov edx, 0x5dc", "mov eax, 0x5dd", "test cl, cl", "cmove edx, eax", "call 0x1000"], [1500, 1501]),
    (["test cl, cl", "je L4", "mov edx, 0x5dc", "jmp L5", "mov edx, 0x5dd", "call 0x1000"], [1500, 1501]),
    (["neg ecx", "sbb edx, edx", "and edx, 2", "add edx, 0x5dc", "call 0x1000"], [1500, 1502]),
    (["xor eax, eax", "test cl, cl", "setne al", "lea edx, [rax + 0x5dc]", "call 0x1000"], [1500, 1501]),
    (["sub rsp, 0x28", "mov dword ptr [rsp + 0x20], 0x5dc", "mov edx, dword ptr [rsp + 0x20]", "call 0x1000"], [1500]),
])
def test_constants_reach_the_call(lines, expected):
    assert edx(trace(*lines), -1) == expected


def test_a_constant_on_one_path_is_kept_as_partial():
    t = trace("mov edx, dword ptr [rax]", "test cl, cl", "je L4", "mov edx, 0x5dc", "call 0x1000")
    assert edx(t) == ("U", frozenset([1500]))
    consts = X.compact(0x2000, t, TOP)[1]
    assert [c[1:] for c in consts if c[2] == 1] == [(0x1000, 1, "partial", (1500,))]


def test_a_call_clears_what_it_may_change():
    assert edx(trace("mov edx, 0x5dc", "call 0x1400", "call 0x1000"), 1) is None


def test_a_loop_counter_is_known_for_the_first_pass_only():
    t = trace("mov ebx, 0x5dc", "mov edx, ebx", "call 0x1000", "inc ebx", "cmp ebx, 0x5e0", "jl L1", "ret ")
    assert edx(t) == ("U", frozenset([1500]))


def test_a_loop_over_a_list_on_the_stack_gives_the_list():
    t = trace("sub rsp, 0x38", "mov dword ptr [rsp + 0x20], 0x5dc", "mov dword ptr [rsp + 0x24], 0x5de",
              "lea rbx, [rsp + 0x20]", "mov edx, dword ptr [rbx]", "call 0x1000", "add rbx, 4", "cmp rbx, rsi", "jne L4", "ret ")
    assert edx(t) == [1500, 1502]


def test_static_arrays_and_parameters_are_tagged():
    t = trace(f"lea rcx, [rip + {hex(RDATA - 0x2004)}]", "mov edx, dword ptr [rcx + rax*4 + 8]", "call 0x1000")
    assert edx(t) == ("L", RDATA + 8, 4, 4)
    assert edx(trace("mov ebx, edx", "call 0x1400", "mov edx, ebx", "jmp 0x1000"), -1) == ("P", 1, 0)
    assert edx(trace("mov edx, dword ptr [rsp + 0x28]", "call 0x1000")) == ("P", 4, 0)


def test_virtual_call_through_a_register():
    t = trace("call 0x1400", "mov edx, 0x5dc", "mov rcx, qword ptr [rax]", "mov r8, qword ptr [rcx]", "mov rcx, rax", "jmp r8")
    site, target, slot, tail = t.calls[1][:4]
    assert (target, slot, tail) == (None, 0, True) and edx(t, 1) == [1500]


def test_unroll_writes_a_copy_loop_out():
    rdata = struct.pack("<8I", *range(1500, 1508)) + bytes(32)
    lines = ["mov rax, rsp", "sub rsp, 0x68", f"lea rcx, [rip + {hex(RDATA - 0x200C)}]", "lea rdx, [rsp + 0x40]", "mov r8d, 2",
             "movups xmm0, xmmword ptr [rcx]", "movups xmmword ptr [rdx], xmm0", "add rcx, 0x10", "add rdx, 0x10", "sub r8, 1", "jne L5",
             "lea rax, [rsp + 0x40]", "mov qword ptr [rsp + 0x20], rax", "lea rax, [rsp + 0x60]", "mov qword ptr [rsp + 0x28], rax",
             "lea r9, [rsp + 0x20]", "xor r8d, r8d", "mov edx, 0x7", "call 0x1080", "ret "]
    image = X.Image(pe(rdata=rdata))
    t = X.Tracer(X.unroll(code(0x2000, *lines)), image).run()
    assert [s for s in t.calls[0][6] if s[0] == 3] == [(3, list(range(1500, 1508)), None)]


# ---------------------------------------------------------------- the whole analysis

def getter():
    return code(GETTER, "push rbx", "mov ebx, edx", f"cmp edx, {hex(TOP)}", "jge L6", "mov edx, ebx", f"call {hex(FIND)}", "ret ")


def registration(at, stat, calc, *inputs):
    lines = ["sub rsp, 0x68"] + [f"mov dword ptr [rsp + {hex(0x40 + 4 * i)}], {hex(x)}" for i, x in enumerate(inputs)]
    lines += ["lea rax, [rsp + 0x40]", "mov qword ptr [rsp + 0x20], rax", f"lea rax, [rsp + {hex(0x40 + 4 * len(inputs))}]",
              "mov qword ptr [rsp + 0x28], rax", "lea r9, [rsp + 0x20]"]
    lines.append("xor r8d, r8d" if not calc else f"lea r8, [rip + {hex(calc - at - 4 * len(lines) - 4)}]")
    return code(at, *lines, f"mov edx, {hex(stat)}", f"call {hex(REGISTRAR)}", "ret ")


@pytest.fixture(scope="module")
def index(tmp_path_factory):
    names = [f"filler_{i}" for i in range(1, TOP)]
    for i, n in {1500: "total_fire", 1501: "fire_+%", 1502: "fire_+%_per_charge", 1503: "current_charges", 1600: "cold_range_low",
                 1601: "cold_range_mid", 1602: "cold_range_high", 1700: "written_only", 1701: "handled_only", 1800: "stray", 1610: "area_low", 1611: "area_mid", 1612: "area_high",
                 1900: "ground_one", 1901: "ground_two", 1902: "ground_three", 1903: "other"}.items():
        names[i - 1] = n
    rows = [{"Id": n} for n in names]
    text = bytearray(b"\xcc" * 0x1800)
    text[FIND - TEXT:FIND - TEXT + 6] = b"\x39\x11\x0f\x9c\xc0\xc3"
    rdata = struct.pack("<4I", 1600, 1601, 1602, 0) + struct.pack("<4Q", BASE + 0x1200, BASE + 0x1280, BASE + 0x1300, BASE + 0x1600)
    rdata += struct.pack("<4I", 1610, 1611, 1612, 0)
    image = X.Image(pe(bytes(text), rdata))
    functions = {
        GETTER: getter(),
        0x10C0: code(0x10C0, "mov esi, edx", "mov edi, r8d", f"call {hex(FIND)}", "mov dword ptr [rbx + 4], edi", "ret "),   # writer
        0x1100: code(0x1100, f"jmp {hex(GETTER)}"),                                                                        # wrapper
        0x1200: registration(0x1200, 1500, 0x1400, 1501, 1502),
        0x1280: registration(0x1280, 1502, 0, 1503),
        0x1300: registration(0x1300, 1500, 0x1480, 1501),                                       # registered again: the last one counts
        0x1400: code(0x1400, "mov edx, 0x5dd", "call 0x1100", "ret "),
        0x1480: code(0x1480, "mov edx, 0x5dd", f"call {hex(GETTER)}", "ret "),
        0x1500: code(0x1500, "mov edx, 0x6a4", "mov r8d, 1", "call 0x10c0", "ret "),
        0x1540: code(0x1540, "mov ebx, edx", "cmp edx, 0x6a5", "jne L5", "mov edx, ebx", f"call {hex(GETTER)}", "ret "),
        0x1580: code(0x1580, f"lea rcx, [rip + {hex(RDATA - 0x1584)}]", "mov edx, dword ptr [rcx + rax*4]", f"call {hex(GETTER)}", "ret "),
        0x1600: code(0x1600, "mov dword ptr [rsp + 8], 0x76c", "mov dword ptr [rsp + 0xc], 0x76d", "mov dword ptr [rsp + 0x10], 0x76e",
                     "mov dword ptr [rsp + 0x14], 0x76f", f"lea rcx, [rip + {hex(DATA - 0x1614)}]", "ret "),                # start-up code
        0x1640: code(0x1640, f"lea rcx, [rip + {hex(DATA - 0x1644)}]", "mov edx, dword ptr [rcx + rax*4]", f"call {hex(GETTER)}", "ret "),
        0x1680: code(0x1680, f"lea rcx, [rip + {hex(RDATA + 0x30 - 0x1684)}]", "call 0x1700", "ret "),        # a list nobody is seen to read
        0x15C0: code(0x15C0, "mov edx, 0x708", "call 0x1700", "ret "),                          # 1800 to a function nobody knows
    }
    events = [X.compact(f, X.Tracer(X.unroll(c), image).run(), TOP) for f, c in functions.items()]
    path = tmp_path_factory.mktemp("index") / "i.sqlite"
    X.write_db(path, X.analyse(image, events, rows, 1), {f: [(f, c[-1][0] + 4)] for f, c in functions.items()}, set(),
               [("build", "0"), ("exe_sha256", "0")])
    return path


def status(db, stat):
    return db.execute("select status from stats where id=?", (stat,)).fetchone()[0]


def test_every_status(index):
    db = X.connect(index)
    assert [status(db, s) for s in ("total_fire", "fire_+%", "current_charges", "written_only", "handled_only", "area_mid", "stray",
                                    "filler_9")] == \
        ["derived", "read in code", "input only", "other code use", "other code use", "data array only", "no reference found",
         "no reference found"]
    # a link has inputs but no calculation: it is not derived
    row = db.execute("select status, derived, linked from stats where id='fire_+%_per_charge'").fetchone()
    assert tuple(row) == ("input only", 0, 1)
    assert db.execute("select constants from stats where id='stray'").fetchone()[0] == 1


def test_ids_from_static_arrays_and_start_up_tables_are_reads(index):
    db = X.connect(index)
    forms = {f: {tuple(r) for r in db.execute("select stat, func from refs where form=?", (f,))}
             for f in ("static array", "table built at start-up")}
    assert forms["static array"] == {(s, 0x1580) for s in (1600, 1601, 1602)}
    assert forms["table built at start-up"] == {(s, 0x1640) for s in (1900, 1901, 1902)}      # 1903 has no related name
    assert status(db, "cold_range_mid") == status(db, "ground_two") == "read in code"
    assert status(db, "other") == "no reference found"
    assert db.execute("select count(*) from unresolved").fetchone()[0] == 0


def test_registrations(index):
    db = X.connect(index)
    regs = db.execute("select thunk, calc, effective, inputs_complete from registrations where stat=1500 order by id").fetchall()
    assert [tuple(r) for r in regs] == [(0x1200, 0x1400, 0, 1), (0x1300, 0x1480, 1, 1)]
    assert [tuple(r) for r in db.execute("select id, calc from derived")] == [("total_fire", 0x1480)]
    assert [r[0] for r in db.execute("select stat from inputs where reg=(select min(id) from registrations where stat=1500) order by pos")] \
        == [1501, 1502]


def test_wrappers_and_writers_are_told_apart(index):
    db = X.connect(index)
    assert dict(db.execute("select func, role from stat_parameters where func in (0x1100, 0x10c0)").fetchall()) \
        == {0x1100: "read", 0x10C0: "write"}
    assert {tuple(r) for r in db.execute("select func, role, form from refs where stat=1501")} \
        == {(0x1400, "read", "constant"), (0x1480, "read", "constant")}


def test_queries_and_recall(index, capsys):
    db = X.connect(index)
    X.show_stat(db, "total_fire")
    X.show_func(db, "0x140001484")
    text = capsys.readouterr().out
    assert "calculated by 0x1480" in text and "calculates total_fire [1500] from" in text and "read fire_+% [1501]" in text
    readers = [{"source": "t", "rva": "0x1484", "stats": ["fire_+%", "total_fire", "stray"]}]
    assert [r[3] for r in X.recall(db, readers)] == ["read, constant", "registered or calculated there", None]
    assert X.main(["--db", str(index), "batches", "--parts", "1"]) is None
    batch = json.loads((index.parent / "batches.json").read_text(encoding="utf-8"))["batches"]
    assert [c["rva"] for b in batch for c in b["calcs"]] == ["0x1480"]


def test_split_is_in_order_and_balanced():
    assert X.split([(i, 1) for i in range(6)], 3) == [[0, 1], [2, 3], [4, 5]]


def test_recorded_readers_are_well_formed():
    data = json.loads((ROOT / "docs" / "evidence" / "EXE-STAT-INDEX" / "known-readers.json").read_text(encoding="utf-8"))
    assert sum(len(r["stats"]) for r in data["readers"]) == 121
    assert all(int(r["rva"], 16) and r["source"].startswith("docs/") for r in data["readers"])


def test_decoded_bytes():
    capstone = pytest.importorskip("capstone")
    blob = bytes.fromhex("4883ec28" "badc050000" "41b8dd050000" "0f44d0" "e8e8efffff" "4883c428" "c3")
    md = capstone.Cs(capstone.CS_ARCH_X86, capstone.CS_MODE_64)
    decoded = list(md.disasm_lite(blob, 0x2000))
    t = X.Tracer(decoded, X.Image(pe())).run()
    assert t.calls[0][0] == 0x2012 and t.calls[0][1] == 0x2017 - 0x1018
    assert t.calls[0][4][2] == 1501


# ---------------------------------------------------------------- a build with another shape

def events_of(*functions):
    image = X.Image(pe(bytes(b"\xcc" * 0x100)))
    return [X.compact(f[0][0], X.Tracer(X.unroll(f), image).run(), TOP) for f in functions]


def test_find_seeds_needs_a_getter_and_a_clear_registrar():
    with pytest.raises(ValueError, match="no function checks edx against 2001"):
        X.find_seeds(events_of(registration(0x1200, 1500, 0x1400, 1501)), TOP, 1)
    one = [getter(), registration(0x1200, 1500, 0x1400, 1501)]
    assert X.find_seeds(events_of(*one), TOP, 1) == {"getters": [GETTER], "registrar": REGISTRAR}
    with pytest.raises(ValueError, match="no registrar: the best candidate is called from 1 functions"):
        X.find_seeds(events_of(*one), TOP)
    other = [(a, n, m, t.replace(hex(REGISTRAR), "0x1900")) for a, n, m, t in registration(0x1300, 1500, 0x1400, 1501)]
    with pytest.raises(ValueError, match="no clear registrar"):
        X.find_seeds(events_of(*one, other), TOP, 1)


def test_a_missing_list_search_stops_the_analysis():
    image = X.Image(pe(bytes(b"\xcc" * 0x1000)))
    with pytest.raises(ValueError, match="no list search step"):
        X.analyse(image, events_of(getter(), registration(0x1200, 1500, 0x1400, 1501)), [{"Id": str(i)} for i in range(1, TOP)], 1)


def test_shape_problems():
    good = {"stats": [(i, "", "", 0, 0, 1, 0, 0, 0, 1) for i in range(200)], "registrations": [(0, 0, 0, 0, 1, 0, 1, 1)] * 200,
            "refs": [(1, 2, 3, "read")] * 100, "unresolved": [()] * 5}
    assert X.shape_problems(good) == []
    bad = {"stats": [(i, "", "", 0, 0, 1, 0, 0, 0, 0) for i in range(200)], "registrations": [(0, 0, 0, 0, 1, 0, 1, 0)] * 200,
           "refs": [], "unresolved": [()] * 5}
    assert [p.split()[0] for p in X.shape_problems(bad)] == ["200", "the", "5"]
    assert "no registrations" in X.shape_problems({**good, "registrations": []})


def test_a_wrapper_of_a_virtual_call_needs_a_stat_id():
    forward = ["mov edx, r8d", "mov rax, qword ptr [rcx]", "jmp qword ptr [rax]"]
    flag = code(0x1100, *forward), code(0x1140, "mov r8d, 1", "call 0x1100", "ret ")
    stat = code(0x1180, *forward), code(0x11C0, "mov r8d, 0x5dc", "call 0x1180", "ret ")
    known = X.stat_parameters(events_of(*flag, *stat), [GETTER])
    assert {k for k in known if isinstance(k[0], int)} == {(GETTER, 1), (0x1180, 2)}


def test_the_build_id_must_agree(tmp_path):
    stats, exe = tmp_path / "dump" / "tables" / "Stats.jsonl", tmp_path / "123" / "bin" / "game.exe"
    for p in (stats, exe):
        p.parent.mkdir(parents=True)
        p.write_bytes(b"x")
    with pytest.raises(ValueError, match="manifest.json is missing"):
        X.build_id(exe, stats, tmp_path)
    manifest = tmp_path / "dump" / "manifest.json"
    manifest.write_text('{"build": "123"}', encoding="utf-8")
    assert X.build_id(exe, stats, tmp_path) == "123"
    manifest.write_text('{"build": "124"}', encoding="utf-8")
    with pytest.raises(ValueError, match="folder of build 123, the stats table is of build 124"):
        X.build_id(exe, stats, tmp_path)


def test_a_saved_scan_is_tied_to_what_it_was_made_from(tmp_path):
    key = {"executable": "a", "stats table": "b"}
    path = tmp_path / "events.pickle"
    assert X.Spool(path, key).differs() == ["no saved scan"]
    assert list(X.Spool(path, key).write([[1, 2], [3]])) == [1, 2, 3]
    assert X.Spool(path, key).differs() == []
    assert X.Spool(path, {**key, "stats table": "c"}).differs() == ["stats table"]


# ---------------------------------------------------------------- the check against the decompile

def test_read_text_of_calls():
    text = ("x = FUN_140001100(*(longlong *)(param_1 + 8),(ulonglong)param_2,0); func_0x000140001200(a[1],0x5dc);"
            " (**(code **)*plVar1)(plVar1,0x5dd); (**(code **)(*plVar1 + 0x78))(plVar1,param_3); (**(code **)*(longlong *)(b + 8))(c,7)")
    forwards, literals = CHECK.read_text(text)
    assert forwards == {(0x1100, 1, 1), (("V", 0x78), 1, 2)}
    assert set(literals) == {(0x1100, 2, 0), (0x1200, 1, 0x5DC), (("V", 0), 1, 0x5DD), (("V", 0), 1, 7)}


def test_the_check_reports_a_missed_wrapper_and_what_goes_through_it(index, tmp_path, monkeypatch, capsys):
    from types import SimpleNamespace
    fake = SimpleNamespace(Cs=lambda *_: SimpleNamespace(disasm_lite=lambda *_: []), CS_ARCH_X86=0, CS_MODE_64=0)
    monkeypatch.setitem(sys.modules, "capstone", fake)
    exe, text = tmp_path / "game.exe", tmp_path / "functions.sqlite"
    blob = bytearray(b"\xcc" * 0x1800)
    blob[0x15C0 - TEXT + 1:0x15C0 - TEXT + 5] = struct.pack("<I", 1800)
    exe.write_bytes(pe(bytes(blob)))

    def run(*functions):
        text.unlink(missing_ok=True)
        db = sqlite3.connect(text)
        db.execute("create table fn(rva integer, c text)")
        db.executemany("insert into fn values(?,?)", functions)
        db.commit()
        db.close()
        status = CHECK.main(["--db", str(index), "--exe", str(exe), "--decompiled", str(text)])
        return status, json.loads(capsys.readouterr().out)
    status, out = run((0x1400, "FUN_140001100(a,0x5dd)"), (0x15C0, "FUN_140001700(a,1800)"))
    assert status == 0 and out["calls"]["direct"] == 1 and out["wrappers"]["missing"] == []
    # the index does not know 0x1700: the text shows that it hands the id on to a known wrapper
    status, out = run((0x1700, "FUN_140001100(param_1,param_2)"), (0x15C0, "FUN_140001700(a,1800)"))
    assert status == 1 and out["wrappers"]["missing"] == [["0x1700", "edx"]]
    assert out["missing"]["direct"] == [["stray [1800]", "0x15c0"]] == [[out["stats_not_in_the_index_at_all"][0], "0x15c0"]]
    # an id that the machine code of the function does not hold came from other code
    status, out = run((0x1400, "FUN_140001100(a,0x6a4)"))
    assert status == 0 and out["missing"]["text of other code"] == [["written_only [1700]", "0x1400"]]


def test_a_list_of_records_is_told_from_a_plain_list():
    names = [None] + [f"n{i}" for i in range(1, TOP)]
    names[1500:1505] = ["benefit_from_gloves", "benefit_from_boots", "benefit_from_helmet", "benefit_from_shield", "benefit_from_sceptre"]
    pairs = [x for i in range(5) for x in (1500 + i, 30 + 7 * i)]
    assert X.record_step(pairs, names) == 2
    assert X.record_step(list(range(1500, 1505)), names) == 1
    assert X.record_step([5, 9, 200, 31, 77, 12], names) == 1


def test_skill_stats_pair_the_lists_by_position(tmp_path):
    rows = [["a", [{"r": 4}, {"r": 6}], [{"r": 1}, {"r": 2}]], ["b", [{"r": 4}], [{"r": 1}]], ["c", None, None]]
    columns = [{"name": "Id", "type": "string", "array": False}, {"name": "Input_Stats", "type": "foreignrow", "array": True},
               {"name": "Output_Stats", "type": "foreignrow", "array": True}]
    (tmp_path / "ActiveSkills.jsonl").write_text("\n".join(json.dumps(x) for x in ({"columns": columns}, *rows)), encoding="utf-8")
    assert X.skill_stats(tmp_path) == [(5, 2, 2), (7, 3, 1)]
    assert X.skill_stats(tmp_path / "none") == []
    assert X.column_offsets(tmp_path / "ActiveSkills.jsonl") == {"Id": (0, False), "Input_Stats": (8, True), "Output_Stats": (24, True)}


def test_uses_offsets_needs_both_off_a_row():
    both = code(0x1000, "cmp qword ptr [rax + 0x6f], 0", "mov rcx, qword ptr [rax + 0x77]")
    assert X.uses_offsets(both, 0x6F, 0x77)
    assert not X.uses_offsets(both[:1], 0x6F, 0x77)
    assert not X.uses_offsets(code(0x1000, "mov rax, qword ptr [rbp + 0x6f]", "mov rcx, qword ptr [rbp + 0x77]"), 0x6F, 0x77)
