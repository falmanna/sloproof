// ruleid: explicit-any
export function parse(raw: any) {
  // ruleid: explicit-any
  const rows = raw as any;
  // ok: explicit-any
  const company = rows.anyone;
  // ok: explicit-any
  const many: string = company;
  // ruleid: ts-ignore
  // @ts-ignore
  const n: number = company;
  // ruleid: ts-ignore
  // @ts-expect-error
  const m: number = company;
  return n;
}

export function Page({ html }: { html: string }) {
  // ruleid: unsafe-html
  return <div dangerouslySetInnerHTML={{ __html: html }} />;
}

export function write(node: HTMLElement, html: string) {
  // ruleid: unsafe-html
  node.innerHTML = html;
  // ok: unsafe-html
  node.textContent = html;
}
