import { useState } from "react";
import { RotateCcw, Search, SlidersHorizontal } from "lucide-react";
import { LooplessDate } from "@/components/foundation/loopless-date";
import { LooplessSelect } from "@/components/foundation/loopless-select";

export const emptyApplicationFilters = {
  search: "",
  sort: "",
  level: "",
  tool: "",
  video_type: "",
  extra: "",
  start: "",
  turn: "",
  setup: "",
  city: "",
  salary_max: "",
  date_from: "",
  date_to: "",
};

type ApplicationFilterValues = typeof emptyApplicationFilters;
export type ApplicationFilter = keyof ApplicationFilterValues;

const selectFilters = [
  {
    key: "level",
    label: "Experience",
    any: "Any experience",
    values: ["Beginner (under 1 year)", "Intermediate (1–3 years)", "Advanced (3–5 years)", "Expert (5+ years)"],
  },
  {
    key: "tool",
    label: "Software",
    any: "Any software",
    values: [
      "Premiere Pro",
      "After Effects",
      "DaVinci Resolve",
      "Final Cut Pro",
      "CapCut",
      "Filmora",
      "Photoshop",
      "Canva",
    ],
  },
  {
    key: "video_type",
    label: "Video type",
    any: "Any video type",
    values: [
      "Reels / Shorts",
      "YouTube videos",
      "Ads & promos",
      "Corporate videos",
      "Product videos",
      "Podcasts",
      "Wedding / events",
      "Explainers",
    ],
  },
  {
    key: "extra",
    label: "Extra skill",
    any: "Any extra skill",
    values: [
      "Motion graphics",
      "Color grading",
      "Sound design",
      "Subtitles / captions",
      "Thumbnail design",
      "Script / storyboard",
      "Shooting",
      "Voiceover editing",
    ],
  },
  {
    key: "start",
    label: "Can start",
    any: "Any start time",
    values: ["Immediately", "Within 1 week", "Within 2–4 weeks", "More than a month"],
  },
  {
    key: "turn",
    label: "Reel turnaround",
    any: "Any turnaround",
    values: ["Within 24 hours", "1–2 days", "3–5 days", "Over 5 days"],
  },
  { key: "setup", label: "Own editing setup", any: "Any setup", values: ["Yes", "No"] },
] as const;

export function ApplicationFilters({
  filters,
  onChange,
  onReset,
}: {
  filters: ApplicationFilterValues;
  onChange: (key: ApplicationFilter, value: string) => void;
  onReset: () => void;
}) {
  const [expanded, setExpanded] = useState(false);
  const filterCount = Object.entries(filters).filter(
    ([key, value]) => key !== "search" && key !== "sort" && value,
  ).length;

  return (
    <>
      <div className="employee-directory-tools applications-search">
        <label>
          <Search aria-hidden="true" />
          <input
            id="application-search"
            value={filters.search}
            onChange={(event) => onChange("search", event.target.value)}
            maxLength={100}
            placeholder="Search by name, email, phone, town or reference"
            aria-label="Search applications"
          />
        </label>
        <LooplessSelect
          value={filters.sort}
          options={[
            { value: "", label: "Newest first" },
            { value: "oldest", label: "Oldest first" },
          ]}
          onValueChange={(value) => onChange("sort", value)}
          ariaLabel="Sort applications"
        />
        <button
          type="button"
          className="employee-directory-reset"
          aria-expanded={expanded}
          aria-controls="application-filters"
          onClick={() => setExpanded((value) => !value)}
        >
          <SlidersHorizontal aria-hidden="true" /> Filters{filterCount > 0 ? ` (${filterCount})` : ""}
        </button>
        <button
          type="button"
          className="employee-directory-reset"
          disabled={!Object.values(filters).some(Boolean)}
          onClick={onReset}
        >
          <RotateCcw aria-hidden="true" /> Reset
        </button>
      </div>
      <div id="application-filters" className="applications-filter-panel management-form" hidden={!expanded}>
        {selectFilters.map(({ key, label, any, values }) => (
          <div className="management-field" key={key}>
            <span aria-hidden="true">{label}</span>
            <LooplessSelect
              value={filters[key]}
              onValueChange={(value) => onChange(key, value)}
              ariaLabel={label}
              options={[{ value: "", label: any }, ...values.map((value) => ({ value, label: value }))]}
            />
          </div>
        ))}
        <label className="management-field">
          Town or village
          <span className="management-input">
            <input value={filters.city} maxLength={100} onChange={(event) => onChange("city", event.target.value)} />
          </span>
        </label>
        <label className="management-field">
          Max monthly salary (₹)
          <span className="management-input">
            <input
              value={filters.salary_max}
              inputMode="numeric"
              onChange={(event) => onChange("salary_max", event.target.value.replace(/\D/g, "").slice(0, 9))}
              placeholder="e.g. 20000"
            />
          </span>
        </label>
        <div className="management-field">
          <span aria-hidden="true">Submitted from (IST)</span>
          <LooplessDate
            value={filters.date_from}
            max={filters.date_to}
            onValueChange={(value) => onChange("date_from", value)}
            ariaLabel="Submitted from (IST)"
          />
        </div>
        <div className="management-field">
          <span aria-hidden="true">Submitted through (IST)</span>
          <LooplessDate
            value={filters.date_to}
            min={filters.date_from}
            onValueChange={(value) => onChange("date_to", value)}
            ariaLabel="Submitted through (IST)"
          />
        </div>
      </div>
    </>
  );
}
