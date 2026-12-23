"""전체 번역에서 인접한 문단을 한 번의 AI 호출로 묶는 계획.

호출마다 지시문과 응답 형식이 반복해서 들어가므로 짧은 문단을 하나씩 보내면 입력 토큰과 일일 요청
한도를 헛되이 쓴다. 이어진 문단(segment_index가 연속인)을 길이 범위 안에서 묶는다. 묶음을 정할 때는
앞에서부터 채우는 대신 동적 계획법으로 전체를 한 번에 본다(Doc2FRC의 고정 범위 청킹과 같은 생각).
묶음의 글자 수가 목표에 가까울수록, 묶음이 적을수록 낫다.
"""

# 한 번에 묶는 문단 수와 글자 수의 상한. 응답이 길어지고 한 번 실패했을 때 다시 하는 양이 커진다.
MAX_CHUNK_ITEMS = 8
MAX_CHUNK_CHARS = 2000


def plan_chunks(items: list[tuple[int, int]], target_chars: int) -> list[list[int]]:
    """(segment_index, 글자 수) 목록을 묶음(목록의 위치 목록)으로 나눈다.

    target_chars가 0 이하이면 묶지 않는다. segment_index가 이어지지 않는 문단, 혼자
    MAX_CHUNK_CHARS를 넘는 문단은 혼자 둔다. 반환값은 items의 위치이며 묶음과 묶음 안의
    순서는 입력 순서를 따른다.
    """
    if target_chars <= 0:
        return [[position] for position in range(len(items))]
    chunks: list[list[int]] = []
    run: list[int] = []
    for position, (index, _) in enumerate(items):
        if run and index != items[run[-1]][0] + 1:
            chunks.extend(_split_run(items, run, target_chars))
            run = []
        run.append(position)
    if run:
        chunks.extend(_split_run(items, run, target_chars))
    return chunks


def _split_run(items: list[tuple[int, int]], run: list[int], target_chars: int) -> list[list[int]]:
    """이어진 문단 구간을 비용(목표와의 차이의 제곱 + 묶음당 고정 비용)이 최소가 되게 나눈다."""
    count = len(run)
    chunk_cost = target_chars**2  # 묶음 하나를 더 만드는 비용. 목표를 크게 못 채우는 묶음을 줄인다.
    best = [0.0] + [float("inf")] * count
    cut = [0] * (count + 1)
    for end in range(1, count + 1):
        chars = 0
        for start in range(end - 1, max(end - MAX_CHUNK_ITEMS, 0) - 1, -1):
            chars += items[run[start]][1]
            if chars > MAX_CHUNK_CHARS and start != end - 1:
                break
            cost = best[start] + chunk_cost + (target_chars - chars) ** 2
            if cost < best[end]:
                best[end] = cost
                cut[end] = start
    chunks: list[list[int]] = []
    end = count
    while end > 0:
        chunks.append(run[cut[end] : end])
        end = cut[end]
    chunks.reverse()
    return chunks
