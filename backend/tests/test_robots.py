"""robots.txt 판정이 RFC 9309를 따르는지 검증한다(가장 긴 규칙 우선, `*`·`$`, 그룹 고르기)."""

import time

import pytest

from app.extraction.robots import RobotsRules

AGENT = "BariRead"


def allows(robots: str, path: str, agent: str = AGENT) -> bool:
    return RobotsRules.parse(robots).allows(agent, path)


@pytest.mark.parametrize(
    ("robots", "path", "expected"),
    [
        # 파일 순서가 아니라 더 긴(구체적인) 규칙이 이긴다.
        ("User-agent: *\nAllow: /a\nDisallow: /article", "/article", False),
        ("User-agent: *\nDisallow: /a\nAllow: /article", "/article", True),
        ("User-agent: *\nDisallow: /a\nAllow: /article", "/about", False),
        # 길이가 같으면 allow
        ("User-agent: *\nDisallow: /page\nAllow: /page", "/page", True),
        # `*` 와일드카드와 끝 고정 `$`
        ("User-agent: *\nDisallow: /*ticle$", "/article", False),
        ("User-agent: *\nDisallow: /*ticle$", "/article/more", True),
        ("User-agent: *\nDisallow: /*rt", "/article", False),
        ("User-agent: *\nDisallow: /*.pdf$", "/files/paper.pdf", False),
        ("User-agent: *\nDisallow: /*.pdf$", "/files/paper.pdf?x=1", True),
        ("User-agent: *\nDisallow: /*?", "/search?q=1", False),
        ("User-agent: *\nDisallow: /*?", "/search", True),
        ("User-agent: *\nDisallow: /$", "/", False),
        ("User-agent: *\nDisallow: /$", "/article", True),
        # 접두사 일치, 쿼리 포함
        ("User-agent: *\nDisallow: /private", "/private-notes/1", False),
        ("User-agent: *\nDisallow: /a?b=1", "/a?b=1&c=2", False),
        # 빈 disallow는 규칙이 아니다.
        ("User-agent: *\nDisallow:", "/anything", True),
        # 맞는 규칙이 없으면 허용
        ("User-agent: *\nDisallow: /private", "/article", True),
        ("", "/article", True),
        # 퍼센트 인코딩은 같은 형태로 맞춰 비교한다.
        ("User-agent: *\nDisallow: /%7Ejoe/", "/~joe/index.html", False),
        ("User-agent: *\nDisallow: /~joe/", "/%7Ejoe/index.html", False),
        # 키 대소문자, 주석, 앞뒤 공백
        ("USER-AGENT: *  # 모두\n  DISALLOW: /x # 주석\n", "/x/1", False),
        # `*` 여러 개, 연속 `*`, 끝 고정과 함께
        ("User-agent: *\nDisallow: /a*b*c$", "/axxbyyc", False),
        ("User-agent: *\nDisallow: /a*b*c$", "/axxbyycz", True),
        ("User-agent: *\nDisallow: /a*b*c$", "/axxcyyb", True),
        ("User-agent: *\nDisallow: /**x", "/yx", False),
        ("User-agent: *\nDisallow: /*$", "/anything", False),
        ("User-agent: *\nDisallow: /ab*ab$", "/ab", True),
        ("User-agent: *\nDisallow: /ab*ab$", "/abab", False),
    ],
)
def test_rule_matching(robots: str, path: str, expected: bool) -> None:
    assert allows(robots, path) is expected


def test_specific_group_replaces_star_group() -> None:
    robots = "User-agent: *\nDisallow: /\n\nUser-agent: bariread\nDisallow: /private\n"
    assert allows(robots, "/article") is True
    assert allows(robots, "/private/1") is False
    # 다른 크롤러는 * 그룹을 따른다.
    assert allows(robots, "/article", agent="OtherBot") is False


def test_user_agent_matches_product_token_case_insensitively() -> None:
    assert allows("User-agent: BARIREAD/2.0\nDisallow: /", "/a") is False
    # 토큰이 일부만 겹치는 다른 크롤러 그룹은 적용하지 않는다.
    assert allows("User-agent: BariReadExtra\nDisallow: /", "/a") is True


def test_groups_for_same_agent_are_merged() -> None:
    robots = (
        "User-agent: BariRead\nDisallow: /a\n\n"
        "User-agent: Other\nDisallow: /b\n\n"
        "User-agent: BariRead\nDisallow: /c\n"
    )
    assert [allows(robots, p) for p in ("/a", "/b", "/c")] == [False, True, False]


def test_consecutive_user_agent_lines_share_rules() -> None:
    robots = "User-agent: Other\nUser-agent: BariRead\nDisallow: /x\n"
    assert allows(robots, "/x") is False


def test_rules_before_any_user_agent_are_ignored() -> None:
    assert allows("Disallow: /\nSitemap: https://example.com/s.xml\n", "/a") is True


@pytest.mark.parametrize(("stars", "length"), [(10, 200), (50, 2000), (200, 2000)])
def test_many_wildcards_do_not_backtrack(stars: int, length: int) -> None:
    # 되돌이 정규식이면 지수적으로 느려지는 패턴(`a*a*…b` 대 `aaaa…`). 선형 매칭이라 바로 끝난다.
    robots = "User-agent: *\nDisallow: /" + "a*" * stars + "b\n"
    started = time.monotonic()
    assert allows(robots, "/" + "a" * length) is True
    assert allows(robots, "/" + "a" * length + "b") is False
    assert time.monotonic() - started < 0.5
