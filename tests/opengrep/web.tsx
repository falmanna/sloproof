// ruleid: explicit-any
export function parse(raw: any) {
  // ruleid: explicit-any
  const rows = raw as any;
  // ok: explicit-any
  const company = rows.anyone;
  // ok: explicit-any
  const many: string = company;
  // ruleid: explicit-any
  const byId: Record<string, any> = {};
  // ruleid: explicit-any
  const either: string | any = many;
  // ok: explicit-any
  const label = "Format: any";
  // ok: explicit-any
  const hint = `kept as any other row`;
  // ok: explicit-any
  /* Accepts: any file the user picks */
  // ok: explicit-any
  const found = byId.all || any(either);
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

export function total(values: number[]) {
  // ruleid: ignore-comment
  // eslint-disable-next-line prefer-const
  let sum = 0;
  // ruleid: ignore-comment
  /* eslint no-console: "off" */
  // ok: ignore-comment
  // the sum stays an integer while every value is one
  for (const value of values) sum += value;
  return sum;
}
