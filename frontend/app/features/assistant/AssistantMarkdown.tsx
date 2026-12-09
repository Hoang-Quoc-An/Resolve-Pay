import type { ReactNode } from "react";

/** Renderer Markdown tối giản, không parse HTML từ output LLM. */
function inline(text: string): ReactNode[] {
  const parts = text.split(/(\*\*[^*]+\*\*|`[^`]+`)/g);
  return parts.map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) return <strong key={index}>{part.slice(2, -2)}</strong>;
    if (part.startsWith("`") && part.endsWith("`")) return <code key={index}>{part.slice(1, -1)}</code>;
    return part;
  });
}

export function AssistantMarkdown({ children }: { children: string }) {
  const lines = children.replace(/\r\n/g, "\n").split("\n");
  const nodes: ReactNode[] = [];
  let listItems: ReactNode[] = [];
  const flushList = () => {
    if (listItems.length) {
      nodes.push(<ul key={`list-${nodes.length}`}>{listItems}</ul>);
      listItems = [];
    }
  };

  lines.forEach((line, index) => {
    const list = line.match(/^\s*[-*]\s+(.+)$/);
    if (list) {
      listItems.push(<li key={`item-${index}`}>{inline(list[1])}</li>);
      return;
    }
    flushList();
    if (!line.trim()) return;
    const heading = line.match(/^(#{1,3})\s+(.+)$/);
    if (heading) {
      const Tag = (`h${heading[1].length}` as unknown) as "h1" | "h2" | "h3";
      nodes.push(<Tag key={`heading-${index}`}>{inline(heading[2])}</Tag>);
      return;
    }
    nodes.push(<p key={`paragraph-${index}`}>{inline(line)}</p>);
  });
  flushList();
  return <div className="assistant-markdown">{nodes}</div>;
}
