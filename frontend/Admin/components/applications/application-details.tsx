import { useEffect, useRef, type ReactNode } from "react";
import { ArrowLeft, FileSearch } from "lucide-react";

export type Application = {
  id: string;
  reference: string;
  submitted_at: string;
  office: string;
  name: string;
  email: string;
  phone: string;
  city: string;
  lang: string;
  types: string[];
  tools: string[];
  extras: string[];
  level: string;
  port: string;
  port2: string;
  exp: string;
  type: string;
  start: string;
  rate: string;
  turn: string;
  setup: string;
  more: string;
};

const submissionDate = new Intl.DateTimeFormat("en-IN", { dateStyle: "medium", timeZone: "Asia/Kolkata" });
const submissionDateTime = new Intl.DateTimeFormat("en-IN", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "Asia/Kolkata",
});

export function formatApplicationDate(value: string, includeTime = false) {
  return (includeTime ? submissionDateTime : submissionDate).format(new Date(value));
}

function portfolioLink(value: string) {
  if (!value) return null;
  try {
    const url = new URL(value);
    if (url.protocol === "https:" || url.protocol === "http:") {
      return (
        <a href={url.href} target="_blank" rel="noopener noreferrer">
          {value}
        </a>
      );
    }
  } catch {
    return value;
  }
  return value;
}

export function ApplicationDetails({ application, onBack }: { application: Application; onBack: () => void }) {
  const title = useRef<HTMLHeadingElement>(null);
  useEffect(() => title.current?.focus(), []);

  const sections: { title: string; fields: [string, ReactNode][] }[] = [
    {
      title: "Contact and location",
      fields: [
        [
          "Email",
          <a key="email" href={`mailto:${encodeURIComponent(application.email).replace("%40", "@")}`}>
            {application.email}
          </a>,
        ],
        [
          "Phone / WhatsApp",
          <a key="phone" href={`tel:${application.phone.replace(/[^\d+]/g, "")}`}>
            {application.phone}
          </a>,
        ],
        ["Town or village", application.city],
        ["Languages", application.lang],
        ["Can work from the Amalapuram office", application.office],
      ],
    },
    {
      title: "Skills and tools",
      fields: [
        ["Experience level", application.level],
        ["Video types", application.types.join(", ")],
        ["Software", application.tools.join(", ")],
        ["Extra skills", application.extras.join(", ")],
      ],
    },
    {
      title: "Portfolio and experience",
      fields: [
        ["Portfolio / showreel", portfolioLink(application.port)],
        ["Other work sample", portfolioLink(application.port2)],
        ["Experience", application.exp],
      ],
    },
    {
      title: "Availability and pay",
      fields: [
        ["Work type", application.type],
        ["Can start", application.start],
        ["Expected monthly salary", application.rate],
        ["Turnaround for a 1-minute reel", application.turn],
        ["Own editing setup", application.setup],
      ],
    },
  ];
  if (application.more) sections.push({ title: "Notes", fields: [["Additional information", application.more]] });

  return (
    <>
      <button type="button" className="management-secondary-action application-back" onClick={onBack}>
        <ArrowLeft aria-hidden="true" /> Back to applications
      </button>
      <article className="management-editor application-detail">
        <header>
          <i aria-hidden="true">
            <FileSearch />
          </i>
          <div>
            <h2 ref={title} tabIndex={-1}>
              {application.name}
            </h2>
            <p>
              {application.reference} ·{" "}
              <time dateTime={application.submitted_at}>
                {formatApplicationDate(application.submitted_at, true)} IST
              </time>
            </p>
          </div>
        </header>
        <div className="employee-profile-sections application-answers">
          {sections.map((section) => (
            <section key={section.title}>
              <div className="employee-profile-section-title">
                <h3>{section.title}</h3>
              </div>
              <dl>
                {section.fields.map(([label, value]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd>{value || "—"}</dd>
                  </div>
                ))}
              </dl>
            </section>
          ))}
        </div>
      </article>
    </>
  );
}
