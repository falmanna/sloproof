export function Page({ html }) {
  // ruleid: unsafe-html
  return <div dangerouslySetInnerHTML={{ __html: html }} />;
}

export function Text({ text }) {
  // ok: unsafe-html
  return <div>{text}</div>;
}
