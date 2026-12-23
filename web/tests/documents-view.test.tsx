import { act, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { ApiError } from "@/lib/api/client";

const api = vi.hoisted(() => ({
  listDocuments: vi.fn(),
  createPdfDocument: vi.fn(),
  createWebDocument: vi.fn(),
  updateDocument: vi.fn(),
  deleteDocument: vi.fn(),
}));
vi.mock("@/lib/api/documents", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api/documents")>()),
  ...api,
}));

import { DocumentsView } from "@/components/documents/documents-view";
import {
  DuplicateDocumentError,
  FileTooLargeError,
  UnsupportedDocumentError,
  type DocumentRead,
} from "@/lib/api/documents";

const doc = (overrides: Partial<DocumentRead> = {}): DocumentRead => ({
  id: "d1",
  title: "Moby Dick",
  author: "Melville",
  source_url: null,
  document_type: "PDF",
  source_language: "en",
  status: "READY",
  created_at: "2026-12-01T09:00:00Z",
  ...overrides,
});

const pdfFile = () => new File(["%PDF-1.4"], "book.pdf", { type: "application/pdf" });

beforeEach(() => {
  Object.values(api).forEach((fn) => fn.mockReset());
  api.listDocuments.mockResolvedValue([]);
});

describe("문서 목록", () => {
  it("제목·종류·상태 배지·등록일을 보여 준다", async () => {
    api.listDocuments.mockResolvedValue([
      doc(),
      doc({ id: "d2", title: "A Blog Post", document_type: "WEB", status: "FAILED" }),
    ]);

    render(<DocumentsView />);

    const first = (await screen.findByRole("link", { name: "Moby Dick" })).closest("li")!;
    expect(first.getAttribute("href")).toBeNull();
    expect(within(first).getByText("PDF")).toBeTruthy();
    expect(within(first).getByText("읽을 수 있음")).toBeTruthy();
    expect(within(first).getByText(/2026/)).toBeTruthy();
    const second = screen.getByRole("link", { name: "A Blog Post" }).closest("li")!;
    expect(within(second).getByText("웹")).toBeTruthy();
    expect(within(second).getByText("분석 실패")).toBeTruthy();
    expect(screen.getByRole("link", { name: "Moby Dick" }).getAttribute("href")).toBe("/documents/d1");
  });

  it("문서가 없으면 빈 상태를, 알 수 없는 status는 원문 그대로 보여 주며 깨지지 않는다", async () => {
    render(<DocumentsView />);
    expect(await screen.findByText("등록한 문서가 없습니다")).toBeTruthy();
  });

  it("알 수 없는 status도 그대로 표시한다", async () => {
    api.listDocuments.mockResolvedValue([doc({ status: "ARCHIVED" as DocumentRead["status"] })]);
    render(<DocumentsView />);
    expect(await screen.findByText("ARCHIVED")).toBeTruthy();
  });

  it("목록을 불러오지 못하면 안내하고 다시 시도할 수 있다", async () => {
    api.listDocuments.mockRejectedValueOnce(new ApiError(500, "x"));
    api.listDocuments.mockResolvedValueOnce([doc()]);
    const user = userEvent.setup();

    render(<DocumentsView />);
    await screen.findByText("문서 목록을 불러오지 못했습니다.");
    await user.click(screen.getByRole("button", { name: "다시 시도" }));

    expect(await screen.findByRole("link", { name: "Moby Dick" })).toBeTruthy();
  });
});

describe("처리 중 문서 갱신", () => {
  async function renderWith(documents: DocumentRead[]) {
    vi.useFakeTimers({ shouldAdvanceTime: false });
    api.listDocuments.mockResolvedValue(documents);
    render(<DocumentsView />);
    await act(async () => {
      await vi.advanceTimersByTimeAsync(0);
    });
  }

  it("UPLOADED·PROCESSING 문서가 있으면 주기적으로 다시 읽어 상태를 바꾼다", async () => {
    try {
      await renderWith([doc({ status: "PROCESSING" })]);
      expect(screen.getByText("분석 중")).toBeTruthy();
      api.listDocuments.mockResolvedValue([doc({ status: "READY" })]);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(5000);
      });

      expect(api.listDocuments).toHaveBeenCalledTimes(2);
      expect(screen.getByText("읽을 수 있음")).toBeTruthy();
    } finally {
      vi.useRealTimers();
    }
  });

  it("처리 중인 문서가 없으면 다시 읽지 않는다", async () => {
    try {
      await renderWith([doc({ status: "READY" }), doc({ id: "d2", status: "FAILED" })]);

      await act(async () => {
        await vi.advanceTimersByTimeAsync(20000);
      });

      expect(api.listDocuments).toHaveBeenCalledTimes(1);
    } finally {
      vi.useRealTimers();
    }
  });

  it("갱신 요청이 실패해도 마지막 목록을 유지한다", async () => {
    try {
      await renderWith([doc({ status: "UPLOADED" })]);
      api.listDocuments.mockRejectedValue(new ApiError(502, "x"));

      await act(async () => {
        await vi.advanceTimersByTimeAsync(5000);
      });

      expect(screen.getByText("업로드됨")).toBeTruthy();
      expect(screen.queryByRole("alert")).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });
});

describe("문서 등록", () => {
  it("PDF를 올리면 등록하고 목록 맨 위에 추가한다", async () => {
    api.listDocuments.mockResolvedValue([doc()]);
    api.createPdfDocument.mockResolvedValue(doc({ id: "d9", title: "New Book", status: "UPLOADED" }));
    const user = userEvent.setup();
    render(<DocumentsView />);
    await screen.findByRole("link", { name: "Moby Dick" });

    await user.upload(screen.getByLabelText("PDF 파일"), pdfFile());
    await user.type(screen.getByLabelText("제목 (선택)"), "New Book");
    await user.click(screen.getByRole("button", { name: "등록" }));

    await waitFor(() => expect(api.createPdfDocument).toHaveBeenCalledTimes(1));
    const [file, meta] = api.createPdfDocument.mock.calls[0];
    expect((file as File).name).toBe("book.pdf");
    expect(meta).toEqual({ title: "New Book", author: undefined });
    const links = await screen.findAllByRole("link", { name: /New Book|Moby Dick/ });
    expect(links.map((a) => a.textContent)).toEqual(["New Book", "Moby Dick"]);
  });

  it("PDF 파일을 고르지 않고 등록하면 요청 없이 안내한다", async () => {
    const user = userEvent.setup();
    render(<DocumentsView />);

    await user.click(screen.getByRole("button", { name: "등록" }));

    expect((await screen.findByRole("alert")).textContent).toContain("PDF 파일을 선택해 주세요");
    expect(api.createPdfDocument).not.toHaveBeenCalled();
  });

  it("웹 주소 탭에서는 URL을 JSON 등록으로 보낸다", async () => {
    api.createWebDocument.mockResolvedValue(doc({ id: "d3", title: "Article", document_type: "WEB" }));
    const user = userEvent.setup();
    render(<DocumentsView />);

    await user.click(screen.getByRole("button", { name: "웹 주소" }));
    await user.type(screen.getByLabelText("웹 아티클 주소"), "https://example.com/a");
    await user.click(screen.getByRole("button", { name: "등록" }));

    await waitFor(() =>
      expect(api.createWebDocument).toHaveBeenCalledWith("https://example.com/a", {
        title: undefined,
        author: undefined,
      }),
    );
    expect(await screen.findByRole("link", { name: "Article" })).toBeTruthy();
  });

  it("중복이면 안내하고 기존 문서로 가는 링크를 보여 준다", async () => {
    api.createPdfDocument.mockRejectedValue(new DuplicateDocumentError("old-id", {}));
    const user = userEvent.setup();
    render(<DocumentsView />);

    await user.upload(screen.getByLabelText("PDF 파일"), pdfFile());
    await user.click(screen.getByRole("button", { name: "등록" }));

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("이미 등록한 문서입니다.");
    expect(within(alert).getByRole("link", { name: "기존 문서 열기" }).getAttribute("href")).toBe(
      "/documents/old-id",
    );
  });

  it("크기 초과(413)와 PDF 아님(415)을 서로 다른 문구로 안내한다", async () => {
    api.createPdfDocument.mockRejectedValueOnce(new FileTooLargeError({}));
    api.createPdfDocument.mockRejectedValueOnce(new UnsupportedDocumentError({}));
    const user = userEvent.setup();
    render(<DocumentsView />);

    await user.upload(screen.getByLabelText("PDF 파일"), pdfFile());
    await user.click(screen.getByRole("button", { name: "등록" }));
    expect((await screen.findByRole("alert")).textContent).toContain("파일이 너무 큽니다");

    await user.click(screen.getByRole("button", { name: "등록" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("PDF 파일만 등록할 수 있습니다"));
    expect(screen.getByRole("alert").textContent).not.toContain("너무 큽니다");
  });

  it("URL 형식 오류(422)와 알 수 없는 오류도 안내한다", async () => {
    api.createWebDocument.mockRejectedValueOnce(new ApiError(422, "x"));
    api.createWebDocument.mockRejectedValueOnce(new ApiError(500, "x"));
    const user = userEvent.setup();
    render(<DocumentsView />);
    await user.click(screen.getByRole("button", { name: "웹 주소" }));
    await user.type(screen.getByLabelText("웹 아티클 주소"), "https://example.com/a");

    await user.click(screen.getByRole("button", { name: "등록" }));
    expect((await screen.findByRole("alert")).textContent).toContain("http 또는 https");

    await user.click(screen.getByRole("button", { name: "등록" }));
    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("문서를 등록하지 못했습니다"));
  });
});

describe("공백 없는 긴 제목", () => {
  const longTitle = "a_very_long_file_name_without_any_spaces_".repeat(3) + ".pdf";

  it("삭제 확인 문구는 어디서든 줄바꿈되도록 overflow-wrap을 지정한다(좁은 화면 가로 스크롤 방지)", async () => {
    api.listDocuments.mockResolvedValue([doc({ title: longTitle })]);
    const user = userEvent.setup();
    render(<DocumentsView />);
    await screen.findByRole("link", { name: longTitle });

    await user.click(screen.getByRole("button", { name: "삭제" }));

    const confirm = screen.getByText(/문서를 삭제할까요/);
    expect(confirm.textContent).toContain(longTitle);
    expect(confirm.className).toContain("[overflow-wrap:anywhere]");
  });

  it("등록 완료 안내도 overflow-wrap을 지정한다", async () => {
    api.createPdfDocument.mockResolvedValue(doc({ id: "d8", title: longTitle }));
    const user = userEvent.setup();
    render(<DocumentsView />);

    await user.upload(screen.getByLabelText("PDF 파일"), pdfFile());
    await user.click(screen.getByRole("button", { name: "등록" }));

    const notice = await screen.findByRole("status");
    expect(notice.textContent).toContain(longTitle);
    expect(notice.className).toContain("[overflow-wrap:anywhere]");
  });
});

describe("삭제와 제목 수정", () => {
  it("삭제는 확인 단계를 거치며, 취소하면 요청하지 않는다", async () => {
    api.listDocuments.mockResolvedValue([doc()]);
    api.deleteDocument.mockResolvedValue(undefined);
    const user = userEvent.setup();
    render(<DocumentsView />);
    await screen.findByRole("link", { name: "Moby Dick" });

    await user.click(screen.getByRole("button", { name: "삭제" }));
    expect(screen.getByText(/문서를 삭제할까요/)).toBeTruthy();
    expect(api.deleteDocument).not.toHaveBeenCalled();
    await user.click(screen.getByRole("button", { name: "취소" }));
    expect(screen.queryByText(/문서를 삭제할까요/)).toBeNull();
    expect(api.deleteDocument).not.toHaveBeenCalled();

    await user.click(screen.getByRole("button", { name: "삭제" }));
    await user.click(screen.getByRole("button", { name: "삭제" }));

    await waitFor(() => expect(api.deleteDocument).toHaveBeenCalledWith("d1"));
    await waitFor(() => expect(screen.queryByRole("link", { name: "Moby Dick" })).toBeNull());
    expect(screen.getByText("등록한 문서가 없습니다")).toBeTruthy();
  });

  it("삭제가 실패하면 문서를 남기고 오류를 안내한다", async () => {
    api.listDocuments.mockResolvedValue([doc()]);
    api.deleteDocument.mockRejectedValue(new ApiError(500, "x"));
    const user = userEvent.setup();
    render(<DocumentsView />);
    await screen.findByRole("link", { name: "Moby Dick" });

    await user.click(screen.getByRole("button", { name: "삭제" }));
    await user.click(screen.getByRole("button", { name: "삭제" }));

    expect((await screen.findByRole("alert")).textContent).toContain("요청을 처리하지 못했습니다");
    expect(screen.getByRole("link", { name: "Moby Dick" })).toBeTruthy();
  });

  it("제목을 수정해 저장하면 목록에 반영한다", async () => {
    api.listDocuments.mockResolvedValue([doc()]);
    api.updateDocument.mockResolvedValue(doc({ title: "백경" }));
    const user = userEvent.setup();
    render(<DocumentsView />);
    await screen.findByRole("link", { name: "Moby Dick" });

    await user.click(screen.getByRole("button", { name: "제목 수정" }));
    const input = screen.getByRole("textbox", { name: "제목" });
    await user.clear(input);
    await user.type(input, "백경");
    await user.click(screen.getByRole("button", { name: "저장" }));

    await waitFor(() => expect(api.updateDocument).toHaveBeenCalledWith("d1", { title: "백경" }));
    expect(await screen.findByRole("link", { name: "백경" })).toBeTruthy();
  });

  it("제목을 바꾸지 않고 저장하면 요청하지 않는다", async () => {
    api.listDocuments.mockResolvedValue([doc()]);
    const user = userEvent.setup();
    render(<DocumentsView />);
    await screen.findByRole("link", { name: "Moby Dick" });

    await user.click(screen.getByRole("button", { name: "제목 수정" }));
    await user.click(screen.getByRole("button", { name: "저장" }));

    expect(api.updateDocument).not.toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Moby Dick" })).toBeTruthy();
  });
});

describe("분석 실패 안내", () => {
  const robots = doc({
    id: "w1",
    title: "An X Article",
    document_type: "WEB",
    source_url: "https://x.com/a/article/1",
    status: "FAILED",
    failure_code: "ROBOTS_DISALLOWED",
    failure_message: "robots",
  });

  it("사이트가 수집을 막아 실패하면 사유와 PDF 안내를 보이고, 그 자리에서 PDF를 올리면 목록 맨 위에 추가한다", async () => {
    api.listDocuments.mockResolvedValue([robots]);
    api.createPdfDocument.mockResolvedValue(doc({ id: "p1", title: "Saved Article" }));
    const user = userEvent.setup();
    render(<DocumentsView />);

    const row = (await screen.findByRole("link", { name: "An X Article" })).closest("li")!;
    expect(within(row).getByText("이 사이트는 자동으로 글을 가져가는 것을 막고 있습니다.")).toBeTruthy();
    const guide = within(row).getByRole("region", { name: "PDF로 저장해 읽기" });
    expect(within(guide).getByText("저장 방법 보기")).toBeTruthy();

    const file = pdfFile();
    await user.upload(guide.querySelector('input[type="file"]') as HTMLInputElement, file);

    expect(api.createPdfDocument).toHaveBeenCalledWith(file);
    const items = await screen.findAllByRole("listitem");
    expect(within(items[0]).getByRole("link", { name: "Saved Article" })).toBeTruthy();
  });

  it("PDF로도 해결되지 않는 실패에는 사유만 보이고 PDF 안내는 없다", async () => {
    api.listDocuments.mockResolvedValue([{ ...robots, failure_code: "URL_BLOCKED" }]);
    render(<DocumentsView />);

    const row = (await screen.findByRole("link", { name: "An X Article" })).closest("li")!;
    expect(within(row).getByText("내부망 주소처럼 가져올 수 없는 주소입니다.")).toBeTruthy();
    expect(within(row).queryByRole("region", { name: "PDF로 저장해 읽기" })).toBeNull();
  });

  it("사유 코드가 없거나 모르는 코드면 일반 문구를 보인다", async () => {
    api.listDocuments.mockResolvedValue([{ ...robots, failure_code: "SOMETHING_NEW" }]);
    render(<DocumentsView />);

    const row = (await screen.findByRole("link", { name: "An X Article" })).closest("li")!;
    expect(within(row).getByText("문서 분석에 실패했습니다. 삭제한 뒤 다시 등록해 주세요.")).toBeTruthy();
  });

  it("안내에서 올린 PDF가 너무 크면 그 자리에 오류를 보인다", async () => {
    api.listDocuments.mockResolvedValue([robots]);
    api.createPdfDocument.mockRejectedValue(new FileTooLargeError({}));
    const user = userEvent.setup();
    render(<DocumentsView />);

    const row = (await screen.findByRole("link", { name: "An X Article" })).closest("li")!;
    const guide = within(row).getByRole("region", { name: "PDF로 저장해 읽기" });
    await user.upload(guide.querySelector('input[type="file"]') as HTMLInputElement, pdfFile());

    expect((await within(guide).findByRole("alert")).textContent).toContain("파일이 너무 큽니다");
  });
});
