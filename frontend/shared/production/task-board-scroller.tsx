"use client";

import { useEffect, useId, useRef, useState, type ReactNode } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { STATUS_LABELS } from "./client";
import type { TaskStatus } from "./types";

const SCROLL_TOLERANCE = 1;

function columnStops(board: HTMLDivElement) {
  const end = board.scrollWidth - board.clientWidth;
  return Array.from(board.children, (column) => (column instanceof HTMLElement ? Math.min(column.offsetLeft, end) : 0));
}

function boardPosition(board: HTMLDivElement) {
  const { scrollLeft, scrollWidth, clientWidth } = board;
  let nearestColumn = 0;
  let nearestDistance = Infinity;
  let firstVisible: number | undefined;
  let lastVisible: number | undefined;
  Array.from(board.children).forEach((column, index) => {
    if (!(column instanceof HTMLElement)) return;
    const left = column.offsetLeft;
    const distance = Math.abs(scrollLeft - left);
    if (distance < nearestDistance) {
      nearestDistance = distance;
      nearestColumn = index;
    }
    if (
      left >= scrollLeft - SCROLL_TOLERANCE &&
      left + column.offsetWidth <= scrollLeft + clientWidth + SCROLL_TOLERANCE
    ) {
      firstVisible ??= index;
      lastVisible = index;
    }
  });
  return {
    first: firstVisible ?? nearestColumn,
    last: lastVisible ?? nearestColumn,
    canGoBack: scrollLeft > SCROLL_TOLERANCE,
    canGoForward: scrollLeft < scrollWidth - clientWidth - SCROLL_TOLERANCE,
  };
}

function scrollColumn(board: HTMLDivElement, direction: "previous" | "next") {
  const { scrollLeft } = board;
  const stops = columnStops(board);
  const left =
    direction === "next"
      ? stops.find((stop) => stop > scrollLeft + SCROLL_TOLERANCE)
      : stops.reverse().find((stop) => stop < scrollLeft - SCROLL_TOLERANCE);
  if (left === undefined) return;
  const behavior = window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "instant" : "smooth";
  board.scrollTo({ left, behavior });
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
  const [position, setPosition] = useState({ first: 0, last: 0, canGoBack: false, canGoForward: false });
  const columnCount = columns.length;
  const firstStatus = STATUS_LABELS[columns[Math.min(position.first, columnCount - 1)]];
  const lastStatus = STATUS_LABELS[columns[Math.min(position.last, columnCount - 1)]];
  const hasOverflow = columnCount > 1 && (position.canGoBack || position.canGoForward);

  useEffect(() => {
    const board = boardRef.current;
    if (!board) return;
    const observer = new ResizeObserver(() => setPosition(boardPosition(board)));
    observer.observe(board);
    if (board.firstElementChild) observer.observe(board.firstElementChild);
    return () => observer.disconnect();
  }, [columnCount]);

  return (
    <div className="production-board-frame">
      {hasOverflow && (
        <div className="production-board-navigation" role="group" aria-label="Task board columns">
          <button
            type="button"
            aria-label="Previous status column"
            aria-controls={boardId}
            disabled={!position.canGoBack}
            onClick={() => boardRef.current && scrollColumn(boardRef.current, "previous")}
          >
            <ChevronLeft aria-hidden="true" />
          </button>
          <span aria-live="polite">{firstStatus === lastStatus ? firstStatus : `${firstStatus} – ${lastStatus}`}</span>
          <button
            type="button"
            aria-label="Next status column"
            aria-controls={boardId}
            disabled={!position.canGoForward}
            onClick={() => boardRef.current && scrollColumn(boardRef.current, "next")}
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
        tabIndex={hasOverflow ? 0 : undefined}
        onScroll={(event) => setPosition(boardPosition(event.currentTarget))}
      >
        {children}
      </div>
    </div>
  );
}
