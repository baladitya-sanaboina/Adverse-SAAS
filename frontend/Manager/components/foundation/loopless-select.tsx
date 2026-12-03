"use client";

import { useEffect, useId, useRef, useState, type CSSProperties } from "react";
import { createPortal } from "react-dom";
import { Check, ChevronDown } from "lucide-react";

export type LooplessSelectOption = { value: string; label: string };
export function LooplessSelect({
  value,
  options,
  onValueChange,
  ariaLabel,
  disabled = false,
}: {
  value: string;
  options: readonly LooplessSelectOption[];
  onValueChange: (value: string) => void;
  ariaLabel: string;
  disabled?: boolean;
}) {
  const [open, setOpen] = useState(false),
    [active, setActive] = useState(0);
  const root = useRef<HTMLDivElement>(null),
    list = useRef<HTMLDivElement>(null),
    listId = useId();
  // The list is drawn on top of the page (owner report 2026-12-03: inside a table or a sheet that
  // scrolls it was cut off). It opens below the field, or above it when there is no room below.
  const [place, setPlace] = useState<CSSProperties>({});
  const selectedIndex = options.findIndex((option) => option.value === value);
  useEffect(() => {
    const close = (event: PointerEvent) => {
      const target = event.target as Node;
      if (!root.current?.contains(target) && !list.current?.contains(target)) setOpen(false);
    };
    document.addEventListener("pointerdown", close);
    return () => document.removeEventListener("pointerdown", close);
  }, []);
  useEffect(() => {
    if (!open) return;
    // Scrolling the page (not the list itself) or resizing closes the list, like a native select.
    const onScroll = (event: Event) => {
      if (!list.current?.contains(event.target as Node)) setOpen(false);
    };
    const onResize = () => setOpen(false);
    window.addEventListener("scroll", onScroll, true);
    window.addEventListener("resize", onResize);
    return () => {
      window.removeEventListener("scroll", onScroll, true);
      window.removeEventListener("resize", onResize);
    };
  }, [open]);
  const measure = () => {
    const box = root.current?.getBoundingClientRect();
    if (!box) return;
    const gap = 7;
    const margin = 8;
    const wanted = Math.min(260, options.length * 38 + 14);
    const below = window.innerHeight - box.bottom - gap - margin;
    const above = box.top - gap - margin;
    const up = below < wanted && above > below;
    const width = Math.min(Math.max(box.width, 190), window.innerWidth - margin * 2);
    const left = Math.min(Math.max(margin, box.left), window.innerWidth - margin - width);
    setPlace({
      left,
      width,
      maxHeight: Math.max(120, Math.min(260, up ? above : below)),
      ...(up ? { bottom: window.innerHeight - box.top + gap } : { top: box.bottom + gap }),
    });
  };
  const show = () => {
    if (!disabled) {
      setActive(selectedIndex < 0 ? 0 : selectedIndex);
      measure();
      setOpen(true);
    }
  };
  const choose = (index: number) => {
    if (options[index]) onValueChange(options[index].value);
    setOpen(false);
  };
  return (
    <div className={`loopless-select ${open ? "open" : ""}`} ref={root}>
      <button
        type="button"
        aria-label={ariaLabel}
        aria-haspopup="listbox"
        aria-expanded={open}
        aria-controls={listId}
        disabled={disabled}
        onClick={() => (open ? setOpen(false) : show())}
        onKeyDown={(event) => {
          if (event.key === "Escape") setOpen(false);
          if (event.key === "ArrowDown" || event.key === "ArrowUp") {
            event.preventDefault();
            if (!open) return show();
            setActive((index) =>
              event.key === "ArrowDown" ? (index + 1) % options.length : (index - 1 + options.length) % options.length,
            );
          }
          if ((event.key === "Enter" || event.key === " ") && open) {
            event.preventDefault();
            choose(active);
          }
        }}
      >
        <span>{options[selectedIndex]?.label ?? "Select an option"}</span>
        <ChevronDown />
      </button>
      {open &&
        typeof document !== "undefined" &&
        createPortal(
          <div
            id={listId}
            role="listbox"
            aria-label={ariaLabel}
            ref={list}
            className="loopless-select-list"
            style={place}
          >
            {options.map((option, index) => (
              <button
                type="button"
                role="option"
                aria-selected={option.value === value}
                className={index === active ? "active" : ""}
                key={option.value}
                onPointerMove={() => setActive(index)}
                onClick={() => choose(index)}
              >
                <span>{option.label}</span>
                {option.value === value && <Check />}
              </button>
            ))}
          </div>,
          document.body,
        )}
      <style jsx>{`
        .loopless-select {
          position: relative;
          min-width: 150px;
          color: var(--foreground);
          font-family: var(--font-poppins), Arial, sans-serif;
        }
        .loopless-select > button {
          width: 100%;
          min-height: 42px;
          display: flex;
          align-items: center;
          justify-content: space-between;
          gap: 12px;
          padding: 0 13px;
          border: 1px solid var(--border);
          border-radius: 10px;
          color: var(--foreground);
          background: var(--surface);
          font:
            600 0.74rem/1.2 var(--font-poppins),
            Arial,
            sans-serif;
          text-align: left;
          cursor: pointer;
        }
        .loopless-select.open > button,
        .loopless-select > button:hover {
          border-color: #0876ed;
          box-shadow: 0 0 0 3px #0876ed16;
        }
        .loopless-select > button:disabled {
          opacity: 0.55;
          cursor: not-allowed;
        }
        .loopless-select > button :global(svg) {
          width: 17px;
          color: #0876ed;
        }
        .loopless-select.open > button :global(svg) {
          transform: rotate(180deg);
        }
        .loopless-select-list {
          position: fixed;
          z-index: 1500;
          color: var(--foreground);
          font-family: var(--font-poppins), Arial, sans-serif;
          overflow: auto;
          padding: 6px;
          border: 1px solid var(--border);
          border-radius: 12px;
          background: var(--surface);
          box-shadow: 0 18px 42px #25172f24;
        }
        .loopless-select-list > button {
          width: 100%;
          min-height: 38px;
          display: flex;
          align-items: center;
          justify-content: space-between;
          padding: 0 10px;
          border: 0;
          border-radius: 8px;
          color: var(--foreground);
          background: transparent;
          font:
            500 0.73rem var(--font-poppins),
            Arial,
            sans-serif;
          text-align: left;
          cursor: pointer;
        }
        .loopless-select-list > button:hover,
        .loopless-select-list > button.active {
          color: #065ec1;
          background: var(--surface-muted);
        }
        .loopless-select-list > button :global(svg) {
          width: 16px;
          color: #0876ed;
        }
        @media (max-width: 700px) {
          .loopless-select {
            width: 100%;
          }
        }
      `}</style>
    </div>
  );
}
