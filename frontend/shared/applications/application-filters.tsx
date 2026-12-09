import { useRef, useState } from "react";
import { RotateCcw, Search, SlidersHorizontal, X } from "lucide-react";
import { LooplessDate } from "@/components/foundation/loopless-date";
import { LooplessSelect } from "@/components/foundation/loopless-select";
import { applicationStageLabels, applicationStageOptions, type ApplicationStage } from "./application-details";

export const emptyApplicationFilters = {
  search: "",
  sort: "",
  stage: "",
  level: "",
  tool: "",
  video_type: "",
  extra: "",
  start: "",
  turn: "",
  setup: "",
  city: "",
  lang: "",
  salary_min: "",
  salary_max: "",
  date_from: "",
  date_to: "",
};

type ApplicationFilterValues = typeof emptyApplicationFilters;
export type ApplicationFilter = keyof ApplicationFilterValues;
type Facet = Exclude<ApplicationFilter, "search" | "sort">;

const facetLabels: Record<Facet, string> = {
  stage: "Hiring stage",
  level: "Experience",
  tool: "Software",
  video_type: "Video type",
  extra: "Extra skill",
  start: "Can start",
  turn: "Reel turnaround",
  setup: "Own editing setup",
  city: "Town or village",
  lang: "Languages",
  salary_min: "Minimum salary",
  salary_max: "Maximum salary",
  date_from: "Submitted from",
  date_to: "Submitted through",
};

const rupees = new Intl.NumberFormat("en-IN", { style: "currency", currency: "INR", maximumFractionDigits: 0 });

const selectFilters = [
  {
    key: "level",
    any: "Any experience",
    values: ["Beginner (under 1 year)", "Intermediate (1–3 years)", "Advanced (3–5 years)", "Expert (5+ years)"],
  },
  {
    key: "tool",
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
    key: "start",
    any: "Any start time",
    values: ["Immediately", "Within 1 week", "Within 2–4 weeks", "More than a month"],
  },
  {
    key: "video_type",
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
    key: "turn",
    any: "Any turnaround",
    values: ["Within 24 hours", "1–2 days", "3–5 days", "Over 5 days"],
  },
  { key: "setup", any: "Any setup", values: ["Yes", "No", "Unanswered"] },
] as const;

const quickFilters = selectFilters.slice(0, 3);
const moreFilters = selectFilters.slice(3);
const facets = Object.keys(facetLabels) as Facet[];

export function ApplicationFilters({
  filters,
  onChange,
  onReset,
  salaryRangeInvalid,
  showEditorFields = true,
}: {
  filters: ApplicationFilterValues;
  onChange: (key: ApplicationFilter, value: string) => void;
  onReset: () => void;
  salaryRangeInvalid: boolean;
  showEditorFields?: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const moreFiltersButton = useRef<HTMLButtonElement>(null);
  const activeFacets = facets.filter((key) => filters[key].trim());

  function renderSelect({ key, any, values }: (typeof selectFilters)[number]) {
    return (
      <div className="management-field" key={key}>
        <span aria-hidden="true">{facetLabels[key]}</span>
        <LooplessSelect
          value={filters[key]}
          onValueChange={(value) => onChange(key, value)}
          ariaLabel={facetLabels[key]}
          options={[{ value: "", label: any }, ...values.map((value) => ({ value, label: value }))]}
        />
      </div>
    );
  }

  return (
    <>
      <div className="employee-directory-tools applications-search">
        <label>
          <Search aria-hidden="true" />
          <input
            id="application-search"
            value={filters.search}
            onChange={(event) => onChange("search", event.target.value)}
            maxLength={160}
            placeholder={
              showEditorFields
                ? "Search name, contact, software, language or reference"
                : "Search name, contact or reference"
            }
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
          ref={moreFiltersButton}
          className="employee-directory-reset"
          aria-expanded={expanded}
          aria-controls="application-filters"
          onClick={() => setExpanded((value) => !value)}
        >
          <SlidersHorizontal aria-hidden="true" /> {expanded ? "Fewer filters" : "More filters"}
        </button>
        <button
          type="button"
          className="employee-directory-reset"
          disabled={!Object.values(filters).some(Boolean)}
          onClick={onReset}
        >
          <RotateCcw aria-hidden="true" /> Reset filters
        </button>
      </div>
      <div className="applications-quick-filters" role="group" aria-label="Quick filters">
        <div className="management-field">
          <span aria-hidden="true">Hiring stage</span>
          <LooplessSelect
            value={filters.stage}
            onValueChange={(value) => onChange("stage", value)}
            ariaLabel="Filter by hiring stage"
            options={[{ value: "", label: "All stages" }, ...applicationStageOptions]}
          />
        </div>
        {showEditorFields && quickFilters.map(renderSelect)}
      </div>
      <div id="application-filters" className="applications-filter-panel management-form" hidden={!expanded}>
        {showEditorFields && moreFilters.map(renderSelect)}
        {(showEditorFields ? (["city", "lang"] as const) : (["city"] as const)).map((key) => (
          <label className="management-field" key={key}>
            {facetLabels[key]}
            <span className="management-input">
              <input value={filters[key]} maxLength={160} onChange={(event) => onChange(key, event.target.value)} />
            </span>
          </label>
        ))}
        {showEditorFields &&
          (["salary_min", "salary_max"] as const).map((key) => (
            <label className="management-field" key={key}>
              {facetLabels[key]} (₹ per month)
              <span className="management-input">
                <input
                  value={filters[key]}
                  inputMode="numeric"
                  onChange={(event) => onChange(key, event.target.value.replace(/\D/g, "").slice(0, 9))}
                  aria-invalid={salaryRangeInvalid}
                  aria-describedby={salaryRangeInvalid ? "application-salary-error" : undefined}
                  placeholder="e.g. 20000"
                />
              </span>
            </label>
          ))}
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
      {activeFacets.length > 0 && (
        <ul className="application-active-filters" aria-label="Active filters">
          {activeFacets.map((key) => {
            const value =
              key === "salary_min" || key === "salary_max"
                ? rupees.format(Number(filters[key]))
                : key === "stage"
                  ? applicationStageLabels[filters.stage as ApplicationStage]
                  : filters[key];
            return (
              <li key={key}>
                <button
                  type="button"
                  className="management-secondary-action"
                  aria-label={`Remove ${facetLabels[key]} filter: ${value}`}
                  onClick={(event) => {
                    onChange(key, "");
                    if (event.detail === 0) moreFiltersButton.current?.focus();
                  }}
                >
                  <span>
                    {facetLabels[key]} · {value}
                  </span>
                  <X aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      )}
      {salaryRangeInvalid && (
        <div id="application-salary-error" className="management-form-message" role="alert">
          Set the maximum salary at or above the minimum salary.
        </div>
      )}
    </>
  );
}
