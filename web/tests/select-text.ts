/** `container` 안의 글 노드에서 `needle` 위치를 드래그 선택한 것처럼 만들고 `selectionchange`를 보낸다 */
export function selectText(container: HTMLElement, needle: string) {
  const walker = document.createTreeWalker(container, NodeFilter.SHOW_TEXT);
  for (let node = walker.nextNode() as Text | null; node; node = walker.nextNode() as Text | null) {
    const start = node.data.indexOf(needle);
    if (start === -1) continue;
    const range = document.createRange();
    range.setStart(node, start);
    range.setEnd(node, start + needle.length);
    const selection = window.getSelection()!;
    selection.removeAllRanges();
    selection.addRange(range);
    document.dispatchEvent(new Event("selectionchange"));
    return;
  }
  throw new Error(`"${needle}"을 담은 글 노드가 없다`);
}
