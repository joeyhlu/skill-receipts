from skill_receipts import parse


def test_reads_name_and_description():
    skill = parse.skill_file("---\nname: pdf\ndescription: Reads and fills PDF forms for you.\n---\n# Body\n")
    assert skill == {"name": "pdf", "description": "Reads and fills PDF forms for you.", "body": "# Body\n"}


def test_survives_the_yaml_mistakes_people_make():
    unquoted_colon = "---\nname: x\ndescription: Use when: the user asks for a chart\n  or a graph of any kind\n---\n"
    assert parse.skill_file(unquoted_colon)["description"] == "Use when: the user asks for a chart or a graph of any kind"
    block = "\ufeff---\r\nname: x\r\ndescription: >\r\n  Folded text over\r\n  two lines.\r\n---\r\nbody"
    assert parse.skill_file(block)["description"] == "Folded text over two lines."


def test_refuses_files_without_a_usable_description():
    assert parse.skill_file("# Just a readme") is None
    assert parse.skill_file("---\nname: x\n---\n") is None
    assert parse.skill_file("---\nname: x\ndescription: short\n---\n") is None


def test_plain_text_has_no_markup():
    assert parse.plain("Use **this** `tool` from [the site](https://x.y) <b>now</b>") == "Use this tool from the site now"
    assert parse.plain(None) == ""


def test_a_claim_needs_a_figure_an_effect_and_a_comparison():
    good = "With the skill, the pass rate rose from 40% to 90% compared to the baseline."
    readme = f"""
# Results
{good}

- It is 3x faster.
- Coverage should be at least 80% with the skill and accuracy matters.
```
With the skill accuracy was 99% versus the baseline.
```
"""
    assert parse.claims(readme) == [good]


def test_a_claim_may_run_over_several_lines():
    readme = "In our runs Claude scored 91% accuracy with the skill\nand 62% accuracy without the skill on the same tasks.\n"
    assert parse.claims(readme) == [readme.replace("\n", " ").strip()]


def test_example_prompts():
    text = '{"evals": [{"prompt": "Make me a chart of these sales figures"}, {"prompt": "no"}, {"query": "Sum up this long report please"}]}'
    assert parse.prompts(text) == ["Sum up this long report please", "Make me a chart of these sales figures"]
    assert parse.prompts("not json") == []
    assert parse.prompts('{"evals": "nope"}') == []
