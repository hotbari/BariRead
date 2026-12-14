import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { SOURCE_REPOSITORY_URL, SourceLink } from "@/components/layout/source-link";

describe("SourceLink", () => {
  it("소스 저장소로 가는 링크를 새 탭으로 연다", () => {
    render(<SourceLink />);

    const link = screen.getByRole("link", { name: "소스 코드 (AGPL-3.0)" });
    expect(link.getAttribute("href")).toBe("https://github.com/hotbari/BariRead");
    expect(link.getAttribute("href")).toBe(SOURCE_REPOSITORY_URL);
    expect(link.getAttribute("target")).toBe("_blank");
    expect(link.getAttribute("rel")).toBe("noopener noreferrer");
  });
});
