/** The text of a Word (.docx) file, read in the browser. Table rows stay on one line each. */
export async function docxText(file: File): Promise<string> {
  const bytes = new Uint8Array(await file.arrayBuffer());
  const xml = new DOMParser().parseFromString(await unzip(bytes, 'word/document.xml'), 'application/xml');
  const text = (node: Element) =>
    Array.from(node.getElementsByTagName('w:t'), (t) => t.textContent ?? '').join('');
  const lines: string[] = [];
  const walk = (node: Element) => {
    for (const child of Array.from(node.children)) {
      if (child.tagName === 'w:p') lines.push(text(child));
      else if (child.tagName === 'w:tr') lines.push(Array.from(child.getElementsByTagName('w:tc'), text).join(' | '));
      else walk(child);
    }
  };
  walk(xml.documentElement);
  return lines.map((l) => l.trim()).filter(Boolean).join('\n');
}

/** One file out of a zip archive, as text. A .docx is a zip. */
async function unzip(bytes: Uint8Array, name: string): Promise<string> {
  const view = new DataView(bytes.buffer);
  const broken = new Error('This does not look like a Word (.docx) file.');
  // The list of files is at the end of the archive
  let end = bytes.length - 22;
  while (end >= 0 && view.getUint32(end, true) !== 0x06054b50) end--;
  if (end < 0) throw broken;
  let at = view.getUint32(end + 16, true);
  for (let n = view.getUint16(end + 10, true); n > 0; n--) {
    const method = view.getUint16(at + 10, true);
    const size = view.getUint32(at + 20, true);
    const nameLength = view.getUint16(at + 28, true);
    const local = view.getUint32(at + 42, true);
    if (new TextDecoder().decode(bytes.subarray(at + 46, at + 46 + nameLength)) === name) {
      const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
      const data = bytes.slice(start, start + size);
      if (method === 0) return new TextDecoder().decode(data);
      return new Response(new Blob([data]).stream().pipeThrough(new DecompressionStream('deflate-raw'))).text();
    }
    at += 46 + nameLength + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
  }
  throw broken;
}
