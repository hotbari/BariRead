let pdfjsPromise: Promise<typeof import("pdfjs-dist")> | undefined;

/** PDF.js를 브라우저에서만 불러오고, worker는 번들러가 파일로 내보내도록 URL로 지정한다. */
export function loadPdfjs(): Promise<typeof import("pdfjs-dist")> {
  pdfjsPromise ??= import("pdfjs-dist").then((pdfjs) => {
    pdfjs.GlobalWorkerOptions.workerSrc = new URL("pdfjs-dist/build/pdf.worker.min.mjs", import.meta.url).toString();
    return pdfjs;
  });
  return pdfjsPromise;
}
