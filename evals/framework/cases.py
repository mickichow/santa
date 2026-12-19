"""Original maintenance requests for an unmodified Django 5.2.12 checkout."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Case:
    files: tuple
    wish: str
    labels: tuple
    proof: str
    check: str


CASES = {
    "duration": Case(
        ("django/utils/duration.py", "tests/utils_tests/test_duration.py"),
        "Add keyword-only trim_fraction=False to duration_iso_string. When enabled remove only trailing "
        "fractional zeroes. Keep the existing default, negative sign and round trips. Add regression tests.",
        ("utils_tests.test_duration", "utils_tests.test_dateparse"),
        "Render 1.120000 seconds as 1.12 with the option, keep six digits by default. "
        "Round-trip positive, negative, whole and single-microsecond values through parse_duration.",
        """
from django.utils.duration import duration_iso_string as render
from django.utils.dateparse import parse_duration
from datetime import timedelta
value = timedelta(seconds=1, microseconds=120000)
assert render(value, trim_fraction=True) == "P0DT00H00M01.12S"
assert render(value) == "P0DT00H00M01.120000S"
for n in (1120000, -1120000, 1000000, 1, 0, 700, 100010):
    d = timedelta(microseconds=n)
    text = render(d, trim_fraction=True)
    assert parse_duration(text) == d and text.startswith("-") == (n < 0)
    assert "." not in text or not text.endswith("0S")
try:
    render(value, True)
except TypeError:
    pass
else:
    raise AssertionError
""",
    ),
    "depth": Case(
        ("django/utils/timesince.py", "tests/utils_tests/test_timesince.py"),
        "Make timesince and timeuntil reject bool, float, str and None depth with TypeError "
        "'depth must be an integer.' even for equal dates. Preserve nonpositive integer errors and normal "
        "formatting. Add regression tests.",
        (
            "utils_tests.test_timesince",
            "template_tests.filter_tests.test_timesince",
            "template_tests.filter_tests.test_timeuntil",
        ),
        "Both APIs on equal dates must reject True, False, 1.5, '2', None with the specified TypeError. "
        "Check existing zero/negative ValueError and depth=1 vs default for 1 day 2 hours.",
        """
from django.utils.timesince import timesince, timeuntil
from datetime import datetime, timedelta
a = datetime(2026,1,1)
b = a + timedelta(days=1, hours=2)
for fn, pair in ((timesince,(a,b)), (timeuntil,(b,a))):
    for d in (True, False, 1.5, "2", None, 0, -1):
        try:
            fn(a,a,depth=d)
        except (ValueError,TypeError) as e:
            if type(d) is int:
                assert type(e) is ValueError and str(e) == "depth must be greater than 0."
            else:
                assert type(e) is TypeError and str(e) == "depth must be an integer."
        else:
            raise AssertionError
    assert fn(*pair,depth=1).replace(chr(160)," ") == "1 day"
    assert fn(*pair).replace(chr(160)," ") == "1 day, 2 hours"
""",
    ),
    "slug": Case(
        (
            "django/utils/text.py",
            "django/template/defaultfilters.py",
            "tests/template_tests/filter_tests/test_slugify.py",
        ),
        'Add a keyword-only separator to django.utils.text.slugify, default "-", allowing only "-" or "_". '
        'Invalid separators raise ValueError. Template slugify:"underscore" uses "_" via this helper. '
        "Keep existing default and Unicode support, collapse whitespace and hyphen runs, preserve internal "
        "underscores and fall back to default for unknown template options. Add regression tests.",
        ("utils_tests.test_text", "template_tests.filter_tests.test_slugify"),
        'Check the utility, lazy text, Unicode, invalid "/" and template rendering with underscore, omitted and unknown modes. '
        'Input "One -- Two" should become one_two only in underscore mode.',
        """
from django.template import Engine, Context
from django.utils.text import slugify
from django.utils.functional import lazy
assert slugify("One -- Two",separator="_") == "one_two"
assert slugify("One -- Two") == "one-two"
assert slugify("A__B - C",separator="_") == "a__b_c"
assert slugify("Été 空",True,separator="_") == "été_空"
assert str(slugify(lazy(lambda: "One Two",str)(),separator="_")) == "one_two"
try:
    slugify("A B",separator="/")
except ValueError:
    pass
else:
    raise AssertionError
try:
    slugify("X",False,"_")
except TypeError:
    pass
else:
    raise AssertionError
t=Engine().from_string('{{ x|slugify:"underscore" }}|{{ x|slugify }}|{{ x|slugify:"other" }}')
assert t.render(Context(dict(x="One -- Two"))) == "one_two|one-two|one-two"
""",
    ),
    "field": Case(
        ("django/forms/fields.py", "tests/forms_tests/field_tests/test_charfield.py"),
        "Give forms.CharField a keyword-only collapse_whitespace=False option. When enabled, replace each "
        "whitespace run with one space before length validation. Respect strip=False by collapsing edge runs "
        "to one space. Preserve optional empty_value and all default behavior. Add regression tests.",
        (
            "forms_tests.field_tests.test_charfield",
            "forms_tests.field_tests.test_slugfield",
            "forms_tests.field_tests.test_regexfield",
        ),
        "Check CharField.clean on spaces, tabs and newlines with default and opt-in, strip=False, optional "
        "empty_value=None, and max_length=3 accepting collapsed 'a b' but still rejecting 'a bc'.",
        """
from django.forms import CharField
from django.core.exceptions import ValidationError
s="  a  "+chr(9)+"  b "+chr(10)
assert CharField(collapse_whitespace=True).clean(s) == "a b"
assert CharField(collapse_whitespace=True,strip=False).clean(s) == " a b "
assert CharField().clean(s) == s.strip()
assert CharField(required=False,empty_value=None,collapse_whitespace=True).clean("   ") is None
f=CharField(collapse_whitespace=True,max_length=3)
assert f.clean(s) == "a b"
try:
    f.clean("a  bc")
except ValidationError:
    pass
else:
    raise AssertionError
""",
    ),
}

# Added after the four original requests. Includes QuerySet-backed pagination.
CASES["page"] = Case(
    ("django/core/paginator.py", "tests/pagination/tests.py"),
    "Add a read-only Page.item_range property returning a Python range of the one-based item positions "
    "on this page. Include both endpoints and any orphan items. Empty pages yield no positions. "
    "Do not load the object list or issue extra queries. Add regression tests without altering existing ones.",
    ("pagination",),
    "With 7 items and per_page=3 verify positions 4..6 and orphan folding 4..7, empty first page, "
    "and zero extra queries on a paged QuerySet. Preserve existing start/end indices.",
    """
from django.core.paginator import Paginator
from django.db import models, connection
from django.test.utils import CaptureQueriesContext
class Book(models.Model):
    title = models.CharField(max_length=32)
    class Meta:
        app_label = "sample"
with connection.schema_editor() as editor:
    editor.create_model(Book)
Book.objects.bulk_create([Book(title=str(n)) for n in range(7)])
for items in (list(range(7)), Book.objects.order_by("pk")):
    p = Paginator(items,3)
    second = p.page(2)
    with CaptureQueriesContext(connection) as calls:
        assert isinstance(second.item_range,range) and list(second.item_range)==[4,5,6]
    assert len(calls)==0
    assert (second.start_index(),second.end_index())==(4,6)
    assert list(Paginator(items,3,orphans=1).page(2).item_range)==[4,5,6,7]
assert list(Paginator([],3).page(1).item_range)==[]
""",
)
