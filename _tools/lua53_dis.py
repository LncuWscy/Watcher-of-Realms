"""Minimal Lua 5.3 binary chunk disassembler for diagnostic function dumps."""
import struct
import sys
import re


OPS = (
    "MOVE", "LOADK", "LOADKX", "LOADBOOL", "LOADNIL", "GETUPVAL",
    "GETTABUP", "GETTABLE", "SETTABUP", "SETUPVAL", "SETTABLE",
    "NEWTABLE", "SELF", "ADD", "SUB", "MUL", "MOD", "POW", "DIV",
    "IDIV", "BAND", "BOR", "BXOR", "SHL", "SHR", "UNM", "BNOT",
    "NOT", "LEN", "CONCAT", "JMP", "EQ", "LT", "LE", "TEST",
    "TESTSET", "CALL", "TAILCALL", "RETURN", "FORLOOP", "FORPREP",
    "TFORCALL", "TFORLOOP", "SETLIST", "CLOSURE", "VARARG", "EXTRAARG",
)
ABX = {"LOADK", "LOADKX", "CLOSURE"}
ASBX = {"JMP", "FORLOOP", "FORPREP", "TFORLOOP"}
AX = {"EXTRAARG"}


class Reader:
    def __init__(self, data):
        self.data = data
        self.pos = 0

    def take(self, size):
        value = self.data[self.pos:self.pos + size]
        if len(value) != size:
            raise ValueError("truncated chunk at 0x%x" % self.pos)
        self.pos += size
        return value

    def byte(self):
        return self.take(1)[0]

    def uint(self, size):
        return int.from_bytes(self.take(size), "little")

    def string(self, size_t):
        size = self.byte()
        if size == 0:
            return None
        if size == 0xff:
            size = self.uint(size_t)
        return self.take(size - 1).decode("utf-8", "replace")


def constant(reader, integer_size, number_size, size_t):
    tag = reader.byte()
    if tag == 0:
        return None
    if tag == 1:
        return bool(reader.byte())
    if tag == 3:
        raw = reader.take(number_size)
        return struct.unpack("<d" if number_size == 8 else "<f", raw)[0]
    if tag == 0x13:
        return int.from_bytes(reader.take(integer_size), "little", signed=True)
    if tag in (4, 0x14):
        return reader.string(size_t)
    raise ValueError("unknown constant tag 0x%x at 0x%x" % (tag, reader.pos - 1))


def rk(value, constants):
    if value & 0x100:
        index = value & 0xff
        return "K%d(%r)" % (index, constants[index])
    return "R%d" % value


def instruction(raw, constants):
    op_number = raw & 0x3f
    op = OPS[op_number] if op_number < len(OPS) else "OP_%d" % op_number
    a = (raw >> 6) & 0xff
    c = (raw >> 14) & 0x1ff
    b = (raw >> 23) & 0x1ff
    bx = (raw >> 14) & 0x3ffff
    sbx = bx - 131071
    ax = raw >> 6
    if op in AX:
        args = "Ax=%d" % ax
    elif op in ASBX:
        args = "A=%d sBx=%+d" % (a, sbx)
    elif op in ABX:
        args = "A=%d Bx=%d" % (a, bx)
        if op == "LOADK" and bx < len(constants):
            args += " (%r)" % (constants[bx],)
    else:
        args = "A=%d B=%s C=%s" % (a, rk(b, constants), rk(c, constants))
    return op, args


def proto(reader, sizes, depth=0):
    cint, size_t, instruction_size, integer_size, number_size = sizes
    source = reader.string(size_t)
    first_line = reader.uint(cint)
    last_line = reader.uint(cint)
    params, vararg, stack = reader.byte(), reader.byte(), reader.byte()
    count = reader.uint(cint)
    code = [reader.uint(instruction_size) for _ in range(count)]
    const_count = reader.uint(cint)
    constants = [constant(reader, integer_size, number_size, size_t)
                 for _ in range(const_count)]
    up_count = reader.uint(cint)
    upvalues = [(reader.byte(), reader.byte()) for _ in range(up_count)]
    child_count = reader.uint(cint)
    children = [proto(reader, sizes, depth + 1) for _ in range(child_count)]
    line_count = reader.uint(cint)
    lines = [reader.uint(cint) for _ in range(line_count)]
    local_count = reader.uint(cint)
    locals_ = [(reader.string(size_t), reader.uint(cint), reader.uint(cint))
               for _ in range(local_count)]
    name_count = reader.uint(cint)
    names = [reader.string(size_t) for _ in range(name_count)]

    indent = "  " * depth
    print("%sPROTO %s:%d-%d params=%d vararg=%d stack=%d" %
          (indent, source, first_line, last_line, params, vararg, stack))
    print("%sCONSTANTS %s" % (indent, ", ".join(
        "K%d=%r" % pair for pair in enumerate(constants))))
    print("%sUPVALUES %s names=%s" % (indent, upvalues, names))
    print("%sLOCALS %s" % (indent, locals_))
    for pc, raw in enumerate(code, 1):
        op, args = instruction(raw, constants)
        line = lines[pc - 1] if pc <= len(lines) else 0
        print("%s%03d [%d] %-10s %s ; 0x%08x" %
              (indent, pc, line, op, args, raw))
    return children


def _read_chunk(path, method=None):
    data = open(path, "rb").read()
    if method is None:
        return data
    text = data.decode("ascii")
    match = re.search(
        r"^METHOD " + re.escape(method) + r"\r?\n([0-9a-fA-F]+)$",
        text,
        re.MULTILINE,
    )
    if match is None:
        raise SystemExit("method not found: %s" % method)
    return bytes.fromhex(match.group(1))


def main(path, method=None):
    reader = Reader(_read_chunk(path, method))
    if reader.take(4) != b"\x1bLua" or reader.byte() != 0x53:
        raise SystemExit("not a Lua 5.3 chunk")
    chunk_format = reader.byte()
    if chunk_format not in (0, 1):
        raise SystemExit("unsupported chunk format %d" % chunk_format)
    reader.take(6)
    cint, size_t = reader.byte(), reader.byte()
    if chunk_format == 1:
        instruction_size = 4
        integer_size, number_size = reader.byte(), reader.byte()
    else:
        instruction_size = reader.byte()
        integer_size, number_size = reader.byte(), reader.byte()
    reader.take(integer_size + number_size)
    reader.byte()  # main function upvalue count
    proto(reader, (cint, size_t, instruction_size, integer_size, number_size))
    if reader.pos != len(reader.data):
        print("TRAILING %d bytes" % (len(reader.data) - reader.pos))


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
