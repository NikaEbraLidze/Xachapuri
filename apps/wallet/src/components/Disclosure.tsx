import type { ReactNode } from "react";
import { IconChevronDown } from "./Icons";

export function Disclosure({ title, children, className = "" }: {
  title: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <details className={`disclosure ${className}`}>
      <summary className="flex cursor-pointer items-center justify-between gap-3 rounded-xl py-3 text-sm font-semibold focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-tbc-400">
        <span>{title}</span>
        <IconChevronDown width={16} height={16} className="disclosure-chevron shrink-0 transition-transform" />
      </summary>
      <div className="pt-2 pb-1">{children}</div>
    </details>
  );
}
