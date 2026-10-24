"use client";

import type { ReactNode } from "react";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { cn } from "@/lib/utils";

/** Radix Select can't hold "" as a value; this sentinel stands in for "none / all". */
const EMPTY = "__none__";

export interface Option {
  value: string;
  label: ReactNode;
  disabled?: boolean;
}

/** Thin wrapper over shadcn Select with a plain value/onChange API ("" allowed). */
export function SimpleSelect({
  id,
  value,
  onChange,
  options,
  placeholder,
  emptyLabel,
  className,
  disabled,
  size,
  "aria-label": ariaLabel,
}: {
  id?: string;
  value: string;
  onChange: (v: string) => void;
  options: Option[];
  placeholder?: string;
  /** when set, adds a first option meaning "" */
  emptyLabel?: string;
  className?: string;
  disabled?: boolean;
  size?: "sm" | "default";
  "aria-label"?: string;
}) {
  return (
    <Select value={value === "" ? EMPTY : value} onValueChange={(v) => onChange(v === EMPTY ? "" : v)} disabled={disabled}>
      <SelectTrigger id={id} size={size} aria-label={ariaLabel} className={cn("min-w-0", className)}>
        <SelectValue placeholder={placeholder} />
      </SelectTrigger>
      <SelectContent>
        {emptyLabel !== undefined && <SelectItem value={EMPTY}>{emptyLabel}</SelectItem>}
        {options.map((o) => (
          <SelectItem key={o.value} value={o.value} disabled={o.disabled}>
            {o.label}
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
