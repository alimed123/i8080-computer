"""Numbers and expressions in Intel 8080 assembly.

Numbers      255   0FFH   11111111B   377O   377Q   255D   'A'   'AB'
Symbols      labels and EQU/SET names; $ is the address of the current line
Operators    from lowest to highest precedence:
                 OR XOR
                 AND
                 NOT
                 + -              (also unary)
                 * / MOD SHL SHR
                 HIGH LOW         (unary)
                 ( )

All arithmetic is unsigned 16-bit, as in the original Intel and CP/M assemblers.
Names are not case sensitive.
"""

import re
from collections.abc import Callable

WORD_OPERATORS = {"OR", "XOR", "AND", "NOT", "MOD", "SHL", "SHR", "HIGH", "LOW"}

_TOKEN = re.compile(r"""
    \s*(?:
        (?P<number>[0-9][0-9A-Za-z]*)
      | (?P<string>'(?:[^']|'')*'|"(?:[^"]|"")*")
      | (?P<name>[A-Za-z_?@.][A-Za-z0-9_?@.]*)
      | (?P<dollar>\$)
      | (?P<operator>[-+*/()])
    )""", re.VERBOSE)


class ExpressionError(ValueError):
    pass


def parse_number(text: str) -> int:
    """255, 0FFH, 11111111B, 377O, 377Q, 255D."""
    upper = text.upper()
    bases = {"H": 16, "B": 2, "O": 8, "Q": 8, "D": 10}
    base = bases.get(upper[-1])
    digits = upper[:-1] if base else upper
    try:
        value = int(digits, base or 10)
    except ValueError:
        raise ExpressionError(f"not a valid number: {text}") from None
    if value > 0xFFFF:
        raise ExpressionError(f"number too big for 16 bits: {text}")
    return value


def string_value(literal: str) -> str:
    """The text inside a quoted string; a doubled quote stands for one quote."""
    quote = literal[0]
    return literal[1:-1].replace(quote * 2, quote)


def is_string(text: str) -> bool:
    """True if `text` is exactly one quoted string."""
    match = _TOKEN.fullmatch(text.strip())
    return bool(match and match.group("string"))


def tokenize(text: str) -> list[tuple[str, str]]:
    tokens = []
    position = 0
    text = text.rstrip()
    while position < len(text):
        match = _TOKEN.match(text, position)
        if not match:
            raise ExpressionError(f"unexpected character: {text[position:].strip()[0]!r}")
        kind = match.lastgroup
        value = match.group(kind)
        if kind == "name" and value.upper() in WORD_OPERATORS:
            kind, value = "operator", value.upper()
        tokens.append((kind, value))
        position = match.end()
    return tokens


class _Parser:
    def __init__(self, text: str, lookup: Callable[[str], int], here: int) -> None:
        self.tokens = tokenize(text)
        self.position = 0
        self.lookup = lookup
        self.here = here

    def peek(self) -> tuple[str, str] | None:
        return self.tokens[self.position] if self.position < len(self.tokens) else None

    def take_operator(self, *names: str) -> str | None:
        token = self.peek()
        if token and token[0] == "operator" and token[1] in names:
            self.position += 1
            return token[1]
        return None

    def parse(self) -> int:
        if not self.tokens:
            raise ExpressionError("missing value")
        value = self.or_expr()
        if self.peek():
            raise ExpressionError(f"unexpected {self.peek()[1]!r}")
        return value

    def or_expr(self) -> int:
        value = self.and_expr()
        while op := self.take_operator("OR", "XOR"):
            right = self.and_expr()
            value = value | right if op == "OR" else value ^ right
        return value

    def and_expr(self) -> int:
        value = self.not_expr()
        while self.take_operator("AND"):
            value &= self.not_expr()
        return value

    def not_expr(self) -> int:
        if self.take_operator("NOT"):
            return ~self.not_expr() & 0xFFFF
        return self.add_expr()

    def add_expr(self) -> int:
        value = self.mul_expr()
        while op := self.take_operator("+", "-"):
            right = self.mul_expr()
            value = (value + right if op == "+" else value - right) & 0xFFFF
        return value

    def mul_expr(self) -> int:
        value = self.unary()
        while op := self.take_operator("*", "/", "MOD", "SHL", "SHR"):
            right = self.unary()
            if op in ("/", "MOD") and right == 0:
                raise ExpressionError("division by zero")
            match op:
                case "*":
                    value = value * right
                case "/":
                    value = value // right
                case "MOD":
                    value = value % right
                case "SHL":
                    value = value << right
                case "SHR":
                    value = value >> right
            value &= 0xFFFF
        return value

    def unary(self) -> int:
        match self.take_operator("-", "+", "HIGH", "LOW"):
            case "-":
                return -self.unary() & 0xFFFF
            case "+":
                return self.unary()
            case "HIGH":
                return self.unary() >> 8
            case "LOW":
                return self.unary() & 0xFF
        return self.primary()

    def primary(self) -> int:
        token = self.peek()
        if token is None:
            raise ExpressionError("missing value at the end")
        self.position += 1
        kind, text = token
        match kind:
            case "number":
                return parse_number(text)
            case "dollar":
                return self.here
            case "name":
                return self.lookup(text.upper())
            case "string":
                chars = string_value(text)
                if not 1 <= len(chars) <= 2:
                    raise ExpressionError(f"a string in an expression must be 1 or 2 characters: {text}")
                return int.from_bytes(chars.encode("latin-1"), "big")
            case "operator" if text == "(":
                value = self.or_expr()
                if not self.take_operator(")"):
                    raise ExpressionError("missing ')'")
                return value
        raise ExpressionError(f"unexpected {text!r}")


def evaluate(text: str, lookup: Callable[[str], int], here: int = 0) -> int:
    """Evaluate an expression. `lookup(NAME)` returns a symbol's value or raises; $ is `here`."""
    return _Parser(text, lookup, here).parse()
