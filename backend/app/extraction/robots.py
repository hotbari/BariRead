"""robots.txt 해석과 판정(RFC 9309).

- 그룹: 연속한 `user-agent` 줄 다음에 오는 `allow`·`disallow` 줄. 키는 대소문자를 가리지 않고
  `#` 뒤는 주석이다. 다른 키(sitemap 등)와 그룹 밖의 규칙은 무시한다.
- 그룹 고르기: `user-agent` 값의 제품 토큰(앞쪽 `[A-Za-z_-]` 글자)이 이 서비스의 토큰과 대소문자
  무시로 같은 그룹을 모두 합쳐 쓴다. 없으면 `*` 그룹들을 합쳐 쓰고, 그것도 없으면 제한이 없다.
- 규칙 고르기: URL의 경로(쿼리 포함)에 맞는 규칙 중 패턴이 가장 긴 것을 따른다. 길이가 같은
  allow와 disallow가 함께 맞으면 allow다. 맞는 규칙이 없으면 허용이다.
- 패턴: `*`는 임의의 문자열, 끝의 `$`는 경로의 끝이다. 퍼센트 인코딩은 양쪽을 같은 형태로 맞춘 뒤
  비교한다(`%7E`와 `~`는 같다). 빈 `disallow:`·`allow:`는 규칙이 아니다.
- 매칭은 정규식을 쓰지 않는다. `*`로 나눈 조각을 왼쪽부터 str.find로 차례로 찾는 선형 매칭이라
  robots.txt를 쓴 사람이 `a*a*a*…` 같은 패턴으로 되돌이(backtracking)를 폭주시킬 수 없다.
"""

import re
from dataclasses import dataclass, field
from urllib.parse import quote, unquote

_PRODUCT_TOKEN = re.compile(r"[A-Za-z_-]+")
# 경로에서 인코딩하지 않고 그대로 두는 글자. `*`·`$`는 패턴 문법이므로 남긴다.
_SAFE = "/?=&;:@!,'()+~*$-._"


@dataclass
class _Rule:
    allow: bool
    pattern: str  # 정규화한 원래 패턴. 길이로 가장 구체적인 규칙을 고른다.
    parts: list[str]  # `*`로 나눈 조각
    anchored: bool  # 끝에 `$`가 있었는가

    @classmethod
    def build(cls, allow: bool, pattern: str) -> "_Rule":
        anchored = pattern.endswith("$")
        body = pattern[:-1] if anchored else pattern
        return cls(allow, pattern, body.split("*"), anchored)

    def matches(self, target: str) -> bool:
        first, *rest = self.parts
        if not target.startswith(first):
            return False
        position = len(first)
        if not rest:
            return not self.anchored or position == len(target)
        *middle, last = rest
        # 가운데 조각은 가장 왼쪽에서 찾는 것이 늘 최선이다(뒤 조각이 쓸 자리를 가장 많이 남긴다).
        for part in middle:
            found = target.find(part, position)
            if found < 0:
                return False
            position = found + len(part)
        if self.anchored:
            return len(target) - len(last) >= position and target.endswith(last)
        return target.find(last, position) >= 0


@dataclass
class _Group:
    agents: list[str] = field(default_factory=list)
    rules: list[_Rule] = field(default_factory=list)


def _normalize(path: str) -> str:
    return quote(unquote(path), safe=_SAFE)


class RobotsRules:
    def __init__(self, groups: list[_Group]) -> None:
        self._groups = groups

    @classmethod
    def parse(cls, text: str) -> "RobotsRules":
        groups: list[_Group] = []
        current: _Group | None = None
        for raw_line in text.splitlines():
            line = raw_line.split("#", 1)[0].strip()
            key, sep, value = line.partition(":")
            if not sep:
                continue
            key, value = key.strip().lower(), value.strip()
            if key == "user-agent":
                # 규칙이 시작된 그룹 뒤의 user-agent 줄은 새 그룹을 연다.
                if current is None or current.rules:
                    current = _Group()
                    groups.append(current)
                current.agents.append(value)
            elif key in ("allow", "disallow") and current is not None and value:
                pattern = _normalize(value)
                current.rules.append(_Rule.build(key == "allow", pattern))
        return cls(groups)

    def _rules_for(self, product_token: str) -> list[_Rule]:
        token = product_token.lower()

        def matches(agent: str) -> bool:
            found = _PRODUCT_TOKEN.match(agent)
            return found is not None and found.group().lower() == token

        for wanted in (matches, lambda agent: agent == "*"):
            selected = [g for g in self._groups if any(wanted(agent) for agent in g.agents)]
            if selected:
                return [rule for group in selected for rule in group.rules]
        return []

    def allows(self, product_token: str, path: str) -> bool:
        """path(경로와 쿼리, 예: `/news/a?id=1`)를 product_token이 가져와도 되는가."""
        target = _normalize(path or "/")
        best: _Rule | None = None
        for rule in self._rules_for(product_token):
            if not rule.matches(target):
                continue
            if (
                best is None
                or len(rule.pattern) > len(best.pattern)
                or (len(rule.pattern) == len(best.pattern) and rule.allow)
            ):
                best = rule
        return best is None or best.allow
