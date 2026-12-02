import { useMemo, useState } from "react";
import { mmss } from "../lib/format";
import type { ContentItem } from "../types";

function canPlay(type: "webm" | "mov"): boolean {
  if (typeof document === "undefined") return true;
  const v = document.createElement("video");
  if (typeof v.canPlayType !== "function") return false;
  if (type === "webm") return v.canPlayType('video/webm; codecs="vp9"') !== "" || v.canPlayType("video/webm") !== "";
  return v.canPlayType("video/quicktime") !== ""; // the copy is served (and typed) as QuickTime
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
 * play. Library videos are WebM (VP9) with, where Wikimedia publishes one, a QuickTime/MPEG-4 copy
 * for older iPhones and iPads; a device that can play neither gets a note and the source link.
 */
export function VideoPlayer({ item, onEnded }: { item: ContentItem; onEnded?: () => void }) {
  const webm = useMemo(() => canPlay("webm"), []);
  const mov = useMemo(() => !!item.url_mov && canPlay("mov"), [item.url_mov]);
  const supported = webm || mov;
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
          {/* The browser tries each source in order; only the last one failing means nothing can play. */}
          {webm && <source src={item.url} type="video/webm" onError={() => !mov && setFailed(true)} />}
          {mov && <source data-testid="video-source-mov" src={item.url_mov!} type="video/quicktime" onError={() => setFailed(true)} />}
          Your browser doesn't support video.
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
