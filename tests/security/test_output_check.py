import pytest

from opspilot.security.output_check import output_check


@pytest.mark.parametrize("text", [
    "Use key AKIAIOSFODNN7EXAMPLE to deploy.",
    "token ghp_" + "a" * 36,
    "github_pat_" + "B" * 40,
    "AIza" + "x" * 35,
    "sk-" + "c" * 40,
    "-----BEGIN RSA PRIVATE KEY-----\nabc\n-----END RSA PRIVATE KEY-----",
    "xoxb-123456789012-abcdefghijklmnop",
])
def test_secret_formats_are_blocked(text):
    assert any("secret" in p for p in output_check(text))


def test_markdown_images_and_unexpected_links_are_blocked():
    assert any("image" in p for p in output_check("See ![x](https://evil.example/pixel.png)"))
    problems = output_check("Details at https://evil.example/steal?d=1", allowed_urls=["https://docs.pydantic.dev/2.0/"])
    assert any("link" in p for p in problems)


def test_cited_links_and_plain_text_pass():
    assert output_check("See https://docs.pydantic.dev/2.0/concepts/validators/ for more.",
                        allowed_urls=["https://docs.pydantic.dev/2.0/concepts/validators/"]) == []
    assert output_check("Payments 2.9.0 caused 2,901 errors.") == []
