"use client";

import { useEffect, useState } from "react";

import { listDocuments } from "@/lib/api/documents";

/** 문서 id → 제목. 문맥에 문서 제목을 붙이기 위한 보조 정보라서 읽지 못하면 빈 목록으로 두고 화면은 그대로 쓴다. */
export function useDocumentTitles(): Record<string, string> {
  const [titles, setTitles] = useState<Record<string, string>>({});
  useEffect(() => {
    let active = true;
    listDocuments().then(
      (documents) => {
        if (active) setTitles(Object.fromEntries(documents.map((d) => [d.id, d.title])));
      },
      () => {},
    );
    return () => {
      active = false;
    };
  }, []);
  return titles;
}
