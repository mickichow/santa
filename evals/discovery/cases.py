"""Frozen requests and separate scoring checks. Never include the key in model context."""

BASE = "c23dbdadb6fecdf505eb4231559561913b84c13f"
TASK = ("Implement this wish in the existing library. Change only implementation files. "
        "Keep existing tests unchanged. Run relevant existing tests and check the new behavior privately. "
        "Do not publish or use the network. ")

# Name, plain wish, expected module, independent observations and protected behavior.
CASES = [
    ("tags", "Give me a unique=True option when finding hashtags. Keep first occurrence order, "
     "case sensitivity and URL anchor exclusion. Leave repeats alone by default.", "strutils", """
from boltons.strutils import find_hashtags as tags
s = '#Tea #tea #Tea https://example.invalid/#home #tea #Cocoa'
assert tags(s, unique=True) == ['Tea', 'tea', 'Cocoa']
assert tags(s) == ['Tea', 'tea', 'Tea', 'tea', 'Cocoa']
assert tags('none', unique=True) == []
"""),
    ("round", "For both rounding helpers with an options list, support default= when no option "
     "is in range, even explicit None. Keep raising if omitted. Preserve normal rounding.", "mathutils", """
from boltons.mathutils import ceil, floor
for f, x in [(ceil, 7), (floor, -5)]:
    assert f(x, [3, 1], default=None) is None
    assert f(x, [3, 1], default=8) == 8
    assert f(3, [3, 1], default=8) == 3
    try:
        f(x, [3, 1])
    except ValueError:
        pass
    else:
        raise AssertionError
assert ceil(1.3) == 2 and floor(1.7) == 1
"""),
    ("pick", "Make subdict accept strict=True so missing keep keys raise KeyError even in a "
     "generator. Missing drop keys stay harmless. Keep the current forgiving default.", "dictutils", """
from boltons.dictutils import subdict
d = {'a': None, 'b': 3}
assert subdict(d, keep=['z', 'a']) == {'a': None}
assert subdict(d, keep=iter(['b']), drop=['c'], strict=True) == {'b': 3}
try:
    subdict(d, keep=iter(['a', 'z']), strict=True)
except KeyError:
    pass
else:
    raise AssertionError
"""),
    ("clock", "Vis 'now' i stedet for '0 seconds ago' ved to identiske tidspunkter i den engelske "
     "relative tidsvisning. Bevar formuleringen for fortid og fremtid og den numeriske funktion.", "timeutils", """
from datetime import datetime, timedelta
from boltons.timeutils import relative_time, decimal_relative_time
t = datetime(2020, 4, 8)
assert relative_time(t, t) == 'now'
assert relative_time(t, t + timedelta(seconds=4)) == '4 seconds ago'
assert relative_time(t + timedelta(seconds=1), t) == '1 second from now'
assert decimal_relative_time(t, t)[0] == 0
"""),
    ("query", "When parsing query strings let me set semicolon=False so only ampersands split "
     "pairs. Keep both delimiters by default and preserve decoding, duplicates and blank handling.", "urlutils", """
from boltons.urlutils import parse_qsl
q = 'a=4;b=1&a=b+c%3B&c='
assert parse_qsl(q, semicolon=False) == [('a','4;b=1'), ('a','b c;'), ('c',None)]
assert parse_qsl(q, False, semicolon=False) == [('a','4;b=1'), ('a','b c;')]
assert parse_qsl('x=1;y=2') == [('x','1'), ('y','2')]
"""),
    ("format", "In format_invocation let sort_kwargs=False preserve dict insertion order. "
     "Keep dictionary sorting by default and never reorder explicit pairs. Respect custom repr.", "funcutils", """
from boltons.funcutils import format_invocation as fmt
kw = {'z': 0, 'a': 4}
assert fmt('x', [2], kw, sort_kwargs=False) == 'x(2, z=0, a=4)'
assert fmt('x', kwargs=kw) == 'x(a=4, z=0)'
assert fmt('x', kwargs=list(kw.items()), sort_kwargs=True) == 'x(z=0, a=4)'
assert fmt('x', kwargs=kw, repr=str, sort_kwargs=False) == 'x(z=0, a=4)'
"""),
    ("classes", "Give the recursive subclass listing a direct_only=True mode. Return immediate "
     "children in their current order. Leave the default recursive and duplicate-free.", "typeutils", """
from boltons.typeutils import get_all_subclasses
class Root: pass
class A(Root): pass
class B(Root): pass
class D(A, B): pass
assert get_all_subclasses(Root, direct_only=True) == [A, B]
assert get_all_subclasses(Root) == [A, B, D]
assert get_all_subclasses(D, direct_only=True) == []
"""),
    ("pairs", "Support circular=True on both pairwise helpers, connecting the last element back to "
     "the first. A singleton pairs with itself. Reject combining it with explicit end, including "
     "None. Keep the iterator lazy and the default unchanged.", "iterutils", """
from boltons.iterutils import pairwise, pairwise_iter
from itertools import islice
for f in [pairwise, pairwise_iter]:
    assert list(f(iter('abc'), circular=True)) == [('a','b'), ('b','c'), ('c','a')]
    assert list(f([], circular=True)) == []
    assert list(f([4], circular=True)) == [(4,4)]
    assert list(f([2], end=None)) == [(2,None)]
    try:
        list(f([1], end=None, circular=True))
    except ValueError:
        pass
    except TypeError:
        pass
    else:
        raise AssertionError
def limited():
    yield from range(4)
    raise AssertionError("eager")
assert list(islice(pairwise_iter(limited(), circular=True), 2)) == [(0,1),(1,2)]
"""),
    ("fields", "Let split_format_str take fields_only=True and return the field strings without "
     "literal text or trailing None. Preserve repeats, conversions, format specs and the normal pair output.", "formatutils", """
from boltons.formatutils import split_format_str as split
assert split('a{x} / {y!r}b', fields_only=True) == ['{x}', '{y!r}']
assert split('{{ok}}', fields_only=True) == []
assert split('{x:03}{x:03}', fields_only=True) == ['{x:03}', '{x:03}']
assert split('a{x}b') == [('a','{x}'), ('b',None)]
"""),
    ("sizes", "I want a space=True option in human readable byte sizes. Insert one space "
     "between the number and unit without changing precision, signs, thresholds or default output.", "strutils", """
from boltons.strutils import bytes2human as fmt
assert fmt(0, 2, space=True) == '0.00 B'
assert fmt(-2048, 1, space=True) == '-2.0 K'
assert fmt(1024, space=True) == '1024 B'
assert fmt(4096, 2) == '4.00K'
"""),
]
