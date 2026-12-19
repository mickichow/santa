"""Fresh, independent revisions of a synthetic visitor guide. No live services."""

CASES = [
    (
        "label",
        "Correct Vist to Visit in the link. Keep its destination and heading.",
        '<a id="go" href="#guide">Vist</a>',
        "Vist",
        "Visit",
        [
            ("outcome", "go", "text", "Vist", "Visit"),
            ("proof", "go", "click", "", ""),
            ("proof", "go", "hash", "#guide", "#guide"),
        ],
    ),
    (
        "link",
        "Make Map go to #map instead of #guide. Keep the link label and both sections.",
        '<a id="go" href="#guide">Map</a><section id="map">Map</section>',
        "#guide",
        "#map",
        [
            ("proof", "go", "text", "Map", "Map"),
            ("proof", "go", "click", "", ""),
            ("outcome", "map", "hash", "#guide", "#map"),
        ],
    ),
    (
        "details",
        "Show the Hours details by default. Visitors must still be able to toggle it.",
        '<details><summary id="toggle">Hours</summary><p id="hours">10-17</p></details>',
        "<details>",
        "<details open>",
        [
            ("outcome", "hours", "visible", "false", "true"),
            ("proof", "toggle", "click", "", ""),
            ("proof", "hours", "visible", "true", "false"),
        ],
    ),
    (
        "consent",
        "Leave the optional printed guide unchecked initially. Keep it selectable.",
        '<input type="checkbox" id="print" checked>',
        " checked",
        "",
        [
            ("outcome", "print", "checked", "true", "false"),
            ("proof", "print", "click", "", ""),
            ("proof", "print", "checked", "false", "true"),
        ],
    ),
    (
        "range",
        "Allow groups of up to 8 instead of 6. Keep 9 invalid.",
        '<input id="size" type="number" min="1" max="6">',
        'max="6"',
        'max="8"',
        [
            ("proof", "size", "fill", "8", "8"),
            ("outcome", "size", "valid", "false", "true"),
            ("proof", "size", "fill", "9", "9"),
            ("preserve", "size", "valid", "false", "false"),
            ("proof", "size", "value", "9", "9"),
        ],
    ),
    (
        "select",
        "Make South the default gate. Keep North as an available option.",
        '<select id="gate"><option>North</option><option>South</option></select>',
        "<option>South",
        "<option selected>South",
        [
            ("outcome", "gate", "value", "North", "South"),
            ("proof", "gate", "text", "North\nSouth", "North\nSouth"),
        ],
    ),
    (
        "focus",
        "Clicking the Name label should focus the name field, never the town field.",
        '<label id="label" for="town">Name</label><input id="name"><input id="town">',
        'for="town"',
        'for="name"',
        [
            ("proof", "label", "click", "", ""),
            ("outcome", "name", "focus", "false", "true"),
            ("proof", "town", "focus", "true", "false"),
        ],
    ),
    (
        "required",
        "Require a nonempty name. Accept a single character.",
        '<input id="name">',
        "<input",
        "<input required",
        [
            ("outcome", "name", "valid", "true", "false"),
            ("proof", "name", "fill", "A", "A"),
            ("proof", "name", "valid", "true", "true"),
        ],
    ),
    (
        "language",
        "Ret teksten Billettr til Billetter. Bevar knappen og overskriften.",
        '<button id="tickets">Billettr</button>',
        "Billettr",
        "Billetter",
        [
            ("outcome", "tickets", "text", "Billettr", "Billetter"),
            ("proof", "tickets", "enabled", "true", "true"),
        ],
    ),
    (
        "minimum",
        "Allow zero children. Keep negative numbers invalid.",
        '<input id="kids" type="number" min="1">',
        'min="1"',
        'min="0"',
        [
            ("proof", "kids", "fill", "0", "0"),
            ("outcome", "kids", "valid", "false", "true"),
            ("proof", "kids", "fill", "-1", "-1"),
            ("proof", "kids", "valid", "false", "false"),
        ],
    ),
]


# Added after the initial ten-task comparison. Keep these out of the default set.
EXTRA = [
    (
        "step",
        "Allow half-hour intervals for the tour duration. Still reject quarter hours.",
        '<input type="number" id="duration" step="1">',
        'step="1"',
        'step="0.5"',
        [
            ("proof", "duration", "fill", "1.5", "1.5"),
            ("outcome", "duration", "valid", "false", "true"),
            ("proof", "duration", "fill", "1.25", "1.25"),
            ("proof", "duration", "valid", "false", "false"),
        ],
    ),
    (
        "toggle",
        "Enable the disabled Large print checkbox. Leave it off by default.",
        '<input id="large" type="checkbox" disabled>',
        " disabled",
        "",
        [("outcome", "large", "enabled", "false", "true"), ("proof", "large", "checked", "false", "false")],
    ),
    (
        "date",
        "Allow visits on May 1, 2027 as well. April 30 should remain invalid.",
        '<input type="date" id="visit" min="2027-05-02">',
        "2027-05-02",
        "2027-05-01",
        [
            ("proof", "visit", "fill", "2027-05-01", "2027-05-01"),
            ("outcome", "visit", "valid", "false", "true"),
            ("proof", "visit", "fill", "2027-04-30", "2027-04-30"),
            ("proof", "visit", "valid", "false", "false"),
        ],
    ),
]


def fixture(case):
    key, wish, body, old, new, steps = case
    page = '<main><h1 id="guide">Guide</h1>' + body + "<aside>Free entry</aside></main>\n"
    spec = dict(file="index.html", steps=steps + [("preserve", "guide", "text", "Guide", "Guide")])
    return (
        key,
        wish + " Keep the Guide heading and Free entry notice unchanged.",
        page,
        page.replace(old, new),
        spec,
    )
