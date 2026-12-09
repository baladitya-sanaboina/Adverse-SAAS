"use client";

import { useId, useRef, useState, type ReactNode } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { STATUS_LABELS } from "./client";
import type { TaskStatus } from "./types";

function columnLeft(board: HTMLDivElement, index: number): number {
  const column = board.children.item(index);
  return column instanceof HTMLElement ? Math.min(column.offsetLeft, board.scrollWidth - board.clientWidth) : 0;
}

function currentColumn(board: HTMLDivElement): number {
  let index = 0;
  let distance = Infinity;
  for (let i = 0; i < board.children.length; i++) {
    const next = Math.abs(board.scrollLeft - columnLeft(board, i));
    if (next < distance) {
      distance = next;
      index = i;
    }
  }
  return index;
}

function goToColumn(board: HTMLDivElement, index: number) {
  const target = Math.max(0, Math.min(index, board.children.length - 1));
  const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
  board.scrollTo({ left: columnLeft(board, target), behavior });
}

export function TaskBoardScroller({
  label,
  columns,
  children,
}: {
  label: string;
  columns: readonly TaskStatus[];
  children: ReactNode;
}) {
  const boardRef = useRef<HTMLDivElement>(null);
  const boardId = useId();
  const [current, setCurrent] = useState(0);
  const active = Math.min(current, columns.length - 1);

  return (
    <div className="production-board-frame">
      {columns.length > 1 && (
        <div className="production-board-navigation" role="group" aria-label="Task board columns">
          <button
            type="button"
            aria-label="Previous status column"
            aria-controls={boardId}
            disabled={active <= 0}
            onClick={() => boardRef.current && goToColumn(boardRef.current, active - 1)}
          >
            <ChevronLeft aria-hidden="true" />
          </button>
          <span aria-live="polite">{STATUS_LABELS[columns[active]]}</span>
          <button
            type="button"
            aria-label="Next status column"
            aria-controls={boardId}
            disabled={active >= columns.length - 1}
            onClick={() => boardRef.current && goToColumn(boardRef.current, active + 1)}
          >
            <ChevronRight aria-hidden="true" />
          </button>
        </div>
      )}
      <div
        ref={boardRef}
        id={boardId}
        className="production-board"
        role="region"
        aria-label={label}
        tabIndex={columns.length > 1 ? 0 : undefined}
        onScroll={(event) => setCurrent(currentColumn(event.currentTarget))}
      >
        {children}
      </div>
    </div>
  );
}
