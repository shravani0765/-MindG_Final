import { useMemo, useState } from "react";
import { mmss } from "../lib/format";
import type { ContentItem } from "../types";

function canPlayWebm(): boolean {
  if (typeof document === "undefined") return true;
  const v = document.createElement("video");
  if (typeof v.canPlayType !== "function") return false;
  return v.canPlayType('video/webm; codecs="vp9"') !== "" || v.canPlayType("video/webm") !== "";
}

export function Attribution({ item }: { item: ContentItem }) {
  if (!item.attribution && !item.license && !item.source_url) return null;
  return (
    <p className="mt-2 text-xs text-muted">
      {item.attribution && <span>{item.attribution}</span>}
      {item.attribution && item.license && <span> · </span>}
      {item.license && <span>{item.license}</span>}
      {item.source_url && (
        <>
          {" · "}
          <a href={item.source_url} target="_blank" rel="noopener noreferrer" className="underline underline-offset-2">
            Source<span className="sr-only"> (opens in a new tab)</span>
          </a>
        </>
      )}
    </p>
  );
}

/**
 * Tap-to-play video. preload="none" and no autoplay, so nothing is fetched until the user presses
 * play. Library videos are WebM only; devices that can't play WebM get a note and the source link.
 */
export function VideoPlayer({ item, onEnded }: { item: ContentItem; onEnded?: () => void }) {
  const supported = useMemo(canPlayWebm, []);
  const [failed, setFailed] = useState(false);

  if (!item.url) return null;

  return (
    <figure className="m-0">
      {supported && !failed ? (
        <video
          data-testid="video-player"
          controls
          preload="none"
          playsInline
          className="aspect-video w-full rounded-xl bg-[#101826]"
          onEnded={onEnded}
          onError={() => setFailed(true)}
          aria-label={item.title}
        >
          <source src={item.url} type="video/webm" onError={() => setFailed(true)} />
          This video can't play on this device.
        </video>
      ) : (
        <div className="rounded-xl border border-dashed border-field bg-inset p-4">
          <p className="font-semibold">This video can't play on this device.</p>
          {item.source_url && (
            <p className="mt-1">
              <a href={item.source_url} target="_blank" rel="noopener noreferrer" className="link">
                Watch it at the source<span className="sr-only"> (opens in a new tab)</span>
              </a>
            </p>
          )}
        </div>
      )}
      <figcaption>
        {item.duration_sec ? <span className="sr-only">Length {mmss(item.duration_sec)}. </span> : null}
        <Attribution item={item} />
      </figcaption>
    </figure>
  );
}
