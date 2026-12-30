import type { ReactNode } from "react";

// The statements are plain markdown: headings, paragraphs, 4-space code blocks,
// bullets, inline code. That is all this renderer handles, on purpose - a
// dependency-free page should not pull in a markdown engine for five constructs.

function inline(text: string, keyPrefix: string): ReactNode[] {
  const out: ReactNode[] = [];
  const re = /(`[^`]+`|\*\*[^*]+\*\*)/g;
  let last = 0;
  let match: RegExpExecArray | null;
  let i = 0;
  while ((match = re.exec(text)) !== null) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const token = match[0];
    if (token.startsWith("`")) {
      out.push(<code key={`${keyPrefix}-c${i}`}>{token.slice(1, -1)}</code>);
    } else {
      out.push(<strong key={`${keyPrefix}-b${i}`}>{token.slice(2, -2)}</strong>);
    }
    last = match.index + token.length;
    i += 1;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export default function Markdown({ text }: { text: string }) {
  const lines = (text || "").split("\n");
  const blocks: ReactNode[] = [];
  let paragraph: string[] = [];
  let code: string[] = [];
  let bullets: string[] = [];

  const flushParagraph = () => {
    if (paragraph.length) {
      const key = `p${blocks.length}`;
      blocks.push(<p key={key}>{inline(paragraph.join(" "), key)}</p>);
      paragraph = [];
    }
  };
  const flushCode = () => {
    if (code.length) {
      blocks.push(
        <pre key={`pre${blocks.length}`} className="mono">
          {code.join("\n")}
        </pre>,
      );
      code = [];
    }
  };
  const flushBullets = () => {
    if (bullets.length) {
      const key = `ul${blocks.length}`;
      blocks.push(
        <ul key={key}>
          {bullets.map((b, i) => (
            <li key={`${key}-${i}`}>{inline(b, `${key}-${i}`)}</li>
          ))}
        </ul>,
      );
      bullets = [];
    }
  };
  const flushAll = () => {
    flushParagraph();
    flushCode();
    flushBullets();
  };

  for (const raw of lines) {
    const line = raw.replace(/\s+$/, "");
    if (!line.trim()) {
      flushAll();
      continue;
    }
    const heading = line.match(/^(#{1,4})\s+(.*)$/);
    if (heading) {
      flushAll();
      const level = heading[1].length;
      const key = `h${blocks.length}`;
      const content = inline(heading[2], key);
      blocks.push(
        level === 1 ? (
          <h2 key={key}>{content}</h2>
        ) : level === 2 ? (
          <h3 key={key}>{content}</h3>
        ) : (
          <h4 key={key}>{content}</h4>
        ),
      );
      continue;
    }
    if (/^ {4}|\t/.test(raw)) {
      flushParagraph();
      flushBullets();
      code.push(line.replace(/^( {4}|\t)/, ""));
      continue;
    }
    const bullet = line.match(/^\s*[-*]\s+(.*)$/);
    if (bullet) {
      flushParagraph();
      flushCode();
      bullets.push(bullet[1]);
      continue;
    }
    flushCode();
    flushBullets();
    paragraph.push(line.trim());
  }
  flushAll();
  return <div className="statement">{blocks}</div>;
}
