import type { ReactNode } from "react";
import { FileSearch } from "lucide-react";

type ApplicationContact = {
  id: string;
  reference: string;
  submitted_at: string;
  opening_id: string;
  opening_title: string;
  name: string;
  email: string;
  phone: string;
  city: string;
};

type VideoEditorApplication = ApplicationContact & {
  application_form: "video_editor";
  office: string;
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

export type Application =
  | VideoEditorApplication
  | (ApplicationContact & { application_form: "standard"; portfolio_url: string; message: string });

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

export function ApplicationDetails({ application }: { application: Application }) {
  const titleId = `application-title-${application.id}`;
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
      ],
    },
  ];
  if (application.application_form === "video_editor") {
    sections[0].fields.push(
      ["Languages", application.lang],
      ["Can work from the Amalapuram office", application.office],
    );
    sections.push(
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
      { title: "Additional information", fields: [["Anything else we should know?", application.more]] },
    );
  } else {
    sections.push({
      title: "Application",
      fields: [
        ["Opening", application.opening_title],
        ["CV or portfolio", portfolioLink(application.portfolio_url)],
        ["Message", application.message],
      ],
    });
  }

  return (
    <section aria-labelledby={titleId} className="management-editor application-detail">
      <header>
        <i aria-hidden="true">
          <FileSearch />
        </i>
        <div>
          <h2 id={titleId}>{application.name}</h2>
          <p>
            {application.reference} ·{" "}
            <time dateTime={application.submitted_at}>{formatApplicationDate(application.submitted_at, true)} IST</time>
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
    </section>
  );
}
