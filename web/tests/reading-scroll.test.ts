import { describe, expect, it } from "vitest";

import { locateWebPosition, scrollDeltaFor } from "@/lib/reading-scroll";

/** 높이 100짜리 블록 5개가 첫 블록 top = `first`에서 시작하는 뷰포트 좌표 */
const blocks = (first: number) => (i: number) => ({ top: first + i * 100, height: 100 });

describe("locateWebPosition", () => {
  it("블록이 없으면 null", () => {
    expect(locateWebPosition(0, blocks(0))).toBeNull();
  });

  it("기준선에 걸친 블록과 그 안에서 지나온 비율을 돌려준다", () => {
    // 첫 블록 top = -250이면 index 2의 top은 -50이고, 기준선(24px)까지 74px를 지나왔다.
    expect(locateWebPosition(5, blocks(-250), 24)).toEqual({
      type: "web",
      segment_index: 2,
      offset_ratio: 0.74,
    });
  });

  it("맨 위에서는 첫 블록의 0, 맨 아래를 지나치면 마지막 블록의 1로 보정한다", () => {
    expect(locateWebPosition(5, blocks(24), 24)).toMatchObject({ segment_index: 0, offset_ratio: 0 });
    expect(locateWebPosition(5, blocks(-2000), 24)).toMatchObject({ segment_index: 4, offset_ratio: 1 });
  });

  it("높이가 0인 블록도 비율 0으로 처리한다", () => {
    expect(locateWebPosition(1, () => ({ top: -10, height: 0 }), 24)).toMatchObject({ offset_ratio: 0 });
  });

  it("rect 조회는 블록 수의 로그만큼만 한다", () => {
    let calls = 0;
    locateWebPosition(10000, (i) => {
      calls += 1;
      return { top: i * 10 - 50000, height: 10 };
    });
    expect(calls).toBeLessThan(20);
  });
});

describe("scrollDeltaFor", () => {
  it("블록 안의 비율 지점이 기준선에 오도록 이동량을 구한다", () => {
    const position = { type: "web", segment_index: 3, offset_ratio: 0.5 } as const;
    // 블록이 뷰포트 top 400, 높이 200 → 지점은 500, 기준선 24로 가져오려면 476 내려야 함
    expect(scrollDeltaFor(position, { top: 400, height: 200 }, 24)).toBe(476);
  });
});
