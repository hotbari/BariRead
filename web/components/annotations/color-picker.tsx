"use client";

import { Check } from "lucide-react";
import { useId } from "react";

import type { AnnotationColor } from "@/lib/api/annotations";
import { ANNOTATION_COLORS, COLOR_LABELS, COLOR_SWATCH } from "@/lib/annotation-display";
import { cn } from "@/lib/utils";

/** 색 4종 라디오 그룹. 색 견본과 함께 색 이름 글자와 선택 표시(체크)를 보여 색만으로 구분하지 않는다. 방향키로 고른다. */
export function ColorPicker({
  value,
  onChange,
  disabled,
}: {
  value: AnnotationColor;
  onChange: (color: AnnotationColor) => void;
  disabled?: boolean;
}) {
  const name = useId();
  return (
    <div role="radiogroup" aria-label="색상" className="flex flex-wrap gap-2">
      {ANNOTATION_COLORS.map((color) => (
        <label
          key={color}
          className={cn(
            "relative inline-flex min-h-11 min-w-11 cursor-pointer items-center justify-center gap-1.5 rounded-lg border px-3 text-sm select-none",
            "has-[:focus-visible]:border-ring has-[:focus-visible]:ring-3 has-[:focus-visible]:ring-ring/50",
            value === color ? "border-foreground bg-muted font-medium" : "bg-background",
            disabled && "pointer-events-none opacity-50",
          )}
        >
          <input
            type="radio"
            name={name}
            value={color}
            checked={value === color}
            disabled={disabled}
            onChange={() => onChange(color)}
            className="absolute -inset-px size-[calc(100%+2px)] cursor-pointer opacity-0"
          />
          <span aria-hidden className={cn("size-4 rounded-full border border-foreground/30", COLOR_SWATCH[color])} />
          {COLOR_LABELS[color]}
          {value === color && <Check aria-hidden className="size-4" />}
        </label>
      ))}
    </div>
  );
}
