import type { Resource } from "../types";
import { Icon } from "./Icon";

export type ResourceOrder = "urgent" | "concern";

/**
 * urgent: emergency first, then helplines. concern: helplines first, emergency after (design §6.2).
 * The directory entry (no phone) always goes last.
 */
export function orderResources(resources: Resource[], order: ResourceOrder): Resource[] {
  const rank = (r: Resource) => {
    if (r.kind === "emergency") return order === "urgent" ? 0 : 1;
    if (r.kind === "helpline") return order === "urgent" ? 1 : 0;
    return 2;
  };
  return resources
    .map((r, i) => ({ r, i }))
    .sort((a, b) => rank(a.r) - rank(b.r) || a.i - b.i)
    .map(({ r }) => r);
}

function displayName(r: Resource) {
  return r.name;
}

/**
 * Large tap-to-call links. `primaryRed` makes the first call action red: that is the only
 * place red appears in the app (the crisis screen).
 */
export function ResourceList({
  resources,
  order,
  primaryRed = false,
  testid,
}: {
  resources: Resource[];
  order: ResourceOrder;
  primaryRed?: boolean;
  testid?: string;
}) {
  const ordered = orderResources(resources, order);
  const firstCallIndex = ordered.findIndex((r) => r.tel);
  return (
    <ul className="flex flex-col gap-3">
      {ordered.map((r, i) => {
        const isPrimary = primaryRed && i === firstCallIndex;
        return (
          <li key={`${r.name}-${i}`} className="rounded-2xl border border-line bg-inset p-3.5">
            <div className="flex flex-wrap items-baseline justify-between gap-x-3">
              <h3 className="font-sans text-base font-semibold">{displayName(r)}</h3>
              {r.kind === "emergency" && !/emergency/i.test(r.name) && <span className="text-xs font-semibold uppercase tracking-wide text-muted">Emergency</span>}
            </div>
            {(r.hours || r.languages) && (
              <p className="mt-0.5 text-sm text-muted">{[r.hours, r.languages].filter(Boolean).join(" · ")}</p>
            )}
            <div className="mt-3 flex flex-col gap-2 sm:flex-row sm:flex-wrap">
              {r.tel && (
                <a
                  href={`tel:${r.tel}`}
                  data-testid={testid}
                  className={[
                    "flex min-h-[3.25rem] items-center justify-center gap-2 rounded-full px-5 text-lg font-bold",
                    isPrimary ? "bg-crisis text-on-crisis" : "bg-accent text-on-accent",
                  ].join(" ")}
                >
                  <Icon name="phone" size={22} />
                  <span>
                    Call {r.phone}
                    <span className="sr-only"> ({displayName(r)})</span>
                  </span>
                </a>
              )}
              {r.alt_phone && (
                <a
                  href={`tel:${r.alt_phone.replace(/[^\d+]/g, "")}`}
                  className="flex min-h-[3.25rem] items-center justify-center gap-2 rounded-full border border-field px-5 font-semibold"
                >
                  <Icon name="phone" size={20} />
                  <span>
                    Or {r.alt_phone}
                    <span className="sr-only"> ({displayName(r)})</span>
                  </span>
                </a>
              )}
              {r.whatsapp && (
                <a
                  href={r.whatsapp}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="flex min-h-[3.25rem] items-center justify-center gap-2 rounded-full border border-field px-5 font-semibold"
                >
                  <Icon name="message" size={20} />
                  <span>
                    WhatsApp
                    <span className="sr-only"> {displayName(r)} (opens in a new tab)</span>
                  </span>
                </a>
              )}
              {r.url && (
                <a
                  href={r.url}
                  data-testid={r.tel ? undefined : testid}
                  target="_blank"
                  rel="noopener noreferrer"
                  className={
                    r.tel
                      ? "flex min-h-[2.75rem] items-center gap-1.5 px-1 text-sm font-semibold underline underline-offset-4"
                      : "flex min-h-[3.25rem] items-center justify-center gap-2 rounded-full border border-field px-5 font-semibold"
                  }
                >
                  <Icon name="link" size={18} />
                  <span>
                    {r.tel ? "Website" : "Open the directory"}
                    <span className="sr-only"> for {displayName(r)} (opens in a new tab)</span>
                  </span>
                </a>
              )}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
