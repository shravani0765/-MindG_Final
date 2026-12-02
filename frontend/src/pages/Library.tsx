import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, errorText } from "../api";
import { Icon } from "../components/Icon";
import { Page } from "../components/Layout";
import { SoundsTab } from "../components/SoundsTab";
import { Attribution, VideoPlayer } from "../components/VideoPlayer";
import { mmss } from "../lib/format";
import { useDocumentTitle } from "../lib/hooks";
import { VIDEO_TYPES, type ContentItem } from "../types";

const TABS = [
  { id: "motivation", label: "Motivation", tags: ["motivation"] },
  { id: "comedy", label: "Laugh break", tags: ["comedy"] },
  { id: "calm", label: "Calm & sleep", tags: ["calm", "sleep"] },
  { id: "sounds", label: "Sounds", tags: [] },
] as const;
type TabId = (typeof TABS)[number]["id"];

const KIND_FILTERS = [
  { id: "all", label: "All" },
  { id: "video", label: "Videos" },
  { id: "words", label: "Quotes & jokes" },
  { id: "practice", label: "Exercises & stories" },
] as const;
type KindId = (typeof KIND_FILTERS)[number]["id"];

function kindOf(item: ContentItem): Exclude<KindId, "all"> {
  if (VIDEO_TYPES.has(item.type) && item.url) return "video";
  if (item.type === "exercise" || item.type === "story") return "practice";
  return "words";
}

const TYPE_LABEL: Record<string, string> = {
  quote: "Quote",
  joke: "Joke",
  exercise: "Exercise",
  story: "Sleep story",
  comedy_clip: "Comedy clip",
  motivational_clip: "Motivational clip",
  short_film: "Short film",
};

function ContentCard({ item }: { item: ContentItem }) {
  const kind = kindOf(item);
  const typeLabel = TYPE_LABEL[item.type] ?? item.type.replace(/_/g, " ");
  return (
    <li data-testid="content-item" data-type={item.type} className="mg-card flex flex-col p-4 md:p-5">
      <div className="flex items-center justify-between gap-2">
        <span className="eyebrow">{typeLabel}</span>
        {item.duration_sec ? (
          <span className="text-xs font-semibold tabular-nums text-muted">
            <span className="sr-only">Length </span>
            {mmss(item.duration_sec)}
          </span>
        ) : null}
      </div>

      {kind === "video" && (
        <>
          <h3 className="mt-1 text-lg font-semibold">{item.title}</h3>
          {item.body && <p className="mt-1 text-[0.95rem]">{item.body}</p>}
          <div className="mt-3">
            <VideoPlayer item={item} />
          </div>
        </>
      )}

      {kind === "words" && (
        <>
          <blockquote className="mt-2 flex-1 font-serif text-[1.2rem] leading-snug">{item.body}</blockquote>
          {item.type === "quote" && item.attribution && item.attribution !== "MindGuard" ? (
            <p className="mt-2 text-sm text-muted">— {item.attribution}</p>
          ) : null}
          {item.license && item.license !== "Original (MindGuard)" && <Attribution item={item} />}
        </>
      )}

      {kind === "practice" && (
        <>
          <h3 className="mt-1 text-lg font-semibold">{item.title}</h3>
          <div className="mt-1 flex-1">
            <p className="line-clamp-3 text-[0.95rem]">{item.body}</p>
          </div>
          <Link to={`/exercise/${encodeURIComponent(item.id)}`} className="btn-quiet btn-small mt-3 self-start">
            <Icon name="play" size={16} />
            Begin<span className="sr-only">: {item.title}</span>
          </Link>
        </>
      )}
    </li>
  );
}

export function Library() {
  const [params, setParams] = useSearchParams();
  const tab = (TABS.find((t) => t.id === params.get("tab"))?.id ?? "motivation") as TabId;
  const [kind, setKind] = useState<KindId>("all");
  const [items, setItems] = useState<ContentItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const tabRefs = useRef<Record<string, HTMLButtonElement | null>>({});
  useDocumentTitle("Library");

  useEffect(() => {
    api
      .content()
      .then((r) => setItems(r.items))
      .catch((e) => setError(errorText(e)));
  }, []);

  const inTab = useMemo(() => {
    const tags = TABS.find((t) => t.id === tab)!.tags as readonly string[];
    return (items ?? []).filter((i) => i.tags.some((t) => tags.includes(t)));
  }, [items, tab]);

  const kindsPresent = useMemo(() => new Set(inTab.map(kindOf)), [inTab]);
  const shown = kind === "all" ? inTab : inTab.filter((i) => kindOf(i) === kind);
  // Videos first, then the rest in catalogue order.
  const ordered = [...shown].sort((a, b) => Number(kindOf(b) === "video") - Number(kindOf(a) === "video"));

  const selectTab = (id: TabId) => {
    setParams({ tab: id }, { replace: true });
    setKind("all");
  };

  const onTabKey = (e: KeyboardEvent<HTMLButtonElement>, index: number) => {
    const delta = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (!delta) return;
    e.preventDefault();
    const next = TABS[(index + delta + TABS.length) % TABS.length]!;
    selectTab(next.id);
    tabRefs.current[next.id]?.focus();
  };

  return (
    <Page title="Library" intro="Small things for a better minute. Nothing plays until you tap it." wide>
      <div role="tablist" aria-label="Library sections" className="flex gap-1 overflow-x-auto rounded-full border border-line bg-card p-1 sm:inline-flex">
        {TABS.map((t, i) => (
          <button
            key={t.id}
            ref={(el) => {
              tabRefs.current[t.id] = el;
            }}
            type="button"
            role="tab"
            id={`tab-${t.id}`}
            data-testid={`library-tab-${t.id}`}
            aria-selected={tab === t.id}
            aria-controls="library-panel"
            tabIndex={tab === t.id ? 0 : -1}
            onClick={() => selectTab(t.id)}
            onKeyDown={(e) => onTabKey(e, i)}
            className={[
              "min-h-[2.75rem] flex-1 whitespace-nowrap rounded-full px-2 text-[0.9rem] font-semibold sm:flex-none sm:px-4 sm:text-[0.95rem]",
              tab === t.id ? "bg-accent text-on-accent" : "text-ink hover:bg-soft",
            ].join(" ")}
          >
            {t.label}
          </button>
        ))}
      </div>

      <div id="library-panel" role="tabpanel" aria-labelledby={`tab-${tab}`} className="mt-4">
        {tab === "sounds" ? (
          <SoundsTab />
        ) : (
          <>
            {kindsPresent.size > 1 && (
              <div className="mb-4 flex flex-wrap gap-2" role="group" aria-label="Show">
                {KIND_FILTERS.filter((k) => k.id === "all" || kindsPresent.has(k.id)).map((k) => (
                  <button
                    key={k.id}
                    type="button"
                    aria-pressed={kind === k.id}
                    onClick={() => setKind(k.id)}
                    className={[
                      "min-h-[2.25rem] rounded-full border px-3.5 text-sm font-semibold",
                      kind === k.id ? "border-transparent bg-positive text-on-positive" : "border-field text-ink hover:bg-soft",
                    ].join(" ")}
                  >
                    {kind === k.id && <Icon name="check" size={14} className="-ml-0.5 mr-1 inline" />}
                    {k.label}
                  </button>
                ))}
              </div>
            )}

            {error && (
              <p role="alert" className="font-semibold">
                {error}
              </p>
            )}
            {!error && items === null && <p className="text-muted">Loading…</p>}
            {items !== null && ordered.length === 0 && <p className="text-muted">Nothing here yet.</p>}

            <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {ordered.map((item) => (
                <ContentCard key={item.id} item={item} />
              ))}
            </ul>
          </>
        )}
      </div>
    </Page>
  );
}
