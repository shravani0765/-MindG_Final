import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, errorText } from "../api";
import { Page } from "../components/Layout";
import { ResourceList } from "../components/ResourceList";
import { browserCountry } from "../lib/dates";
import { useDocumentTitle } from "../lib/hooks";
import { useApp } from "../state";
import type { Resource } from "../types";

/** Talk to a counsellor: the crisis screen's resources as an ordinary page. */
export function Counsellor() {
  const { me, meta } = useApp();
  const guess = browserCountry();
  const country = me?.settings.country ?? (guess && meta?.countries && guess in meta.countries ? guess : "IN");
  const [resources, setResources] = useState<Resource[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  useDocumentTitle("Talk to a counsellor");

  useEffect(() => {
    api
      .resources(country)
      .then((r) => setResources(r.resources))
      .catch((e) => setError(errorText(e)));
  }, [country]);

  const countryName = meta?.countries?.[country];

  return (
    <Page
      title="Talk to a counsellor"
      intro={
        <>
          Trained people you can talk to, free and confidential{countryName ? ` (${countryName})` : ""}.
          {me && (
            <>
              {" "}
              <Link to="/settings" className="link">
                Change country
              </Link>
            </>
          )}
        </>
      }
    >
      <div className="mg-card p-4 md:p-6">
        <p>
          Talking to someone can help, whether things feel heavy today or have for a while. You don't need the right words;
          "I'm finding things hard" is a good start.
        </p>
        <p className="mt-2 font-semibold">
          MindGuard can't contact anyone for you or guarantee a response. If you are in danger right now, call emergency
          services.
        </p>
        <div className="mt-5">
          {error && (
            <p role="alert" className="font-semibold">
              {error}
            </p>
          )}
          {!error && !resources && <p className="text-muted">Loading…</p>}
          {resources && <ResourceList resources={resources} order="concern" />}
        </div>
        <div className="mt-6 rounded-2xl bg-soft p-4">
          <h2 className="font-sans text-base font-semibold">Someone you trust counts too</h2>
          <p className="mt-1">
            A friend, a family member, a mentor or a doctor. Telling one person how you've been doing is often the
            hardest and most helpful step.
          </p>
        </div>
      </div>
    </Page>
  );
}
