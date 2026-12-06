import { Info } from "lucide-react";
import { useState, type PointerEvent } from "react";
import type { Photo } from "../api/client";
import { hrefWith, useSearch } from "../session/url";
import { RoomArt } from "./RoomArt";
import "./PhotoGallery.css";

/** A press that moves less than this is a tap (it changes the photo); more is a drag, which the
 * swipe card handles (web/CLAUDE.md 3.4). */
export const TAP_SLOP_PX = 8;

interface Props {
  photos: Photo[];
  neighborhood: string;
  /** The photo the carousel opens on (a deck card's `photo_start`, S11 decision). */
  start?: number;
}

/** A photo's entry on the Photo credits page (call it from a component that reads `useSearch`). */
export function creditHref(photo: Photo): string {
  return hrefWith({ page: "credits" }, `#credit-${photo.credit_id}`);
}

/**
 * The photo carousel at the top of every room card (web/CLAUDE.md 3.4, R-IMG-01). Every photo is
 * illustrative: its label ("Illustrative photo · not this room") is always visible on a cream chip
 * and is its alt text, and its ⓘ opens its entry on the Photo credits page. Tapping the left or
 * right half moves between photos; a press that moves 8 px or more is left to the card's drag.
 * The `RoomArt` placeholder sits underneath, so the layout never jumps. A photo that fails to load
 * is skipped; when none loads, or the room has none, `RoomArt` shows alone.
 */
export function PhotoGallery({ photos, neighborhood, start = 0 }: Props) {
  const roomKey = `${photos.map((p) => p.src).join("|")}#${start}`;
  const [shownFor, setShownFor] = useState(roomKey);
  const [index, setIndex] = useState(start);
  const [failed, setFailed] = useState<ReadonlySet<string>>(() => new Set());
  const [loaded, setLoaded] = useState<ReadonlySet<string>>(() => new Set());
  const [down, setDown] = useState<{ x: number; y: number } | null>(null);
  useSearch(); // the credit link keeps this window's current `as` and `tab`

  if (shownFor !== roomKey) {
    // Another room (a re-ranked deck): open on its start photo (React's "adjust state on a prop
    // change" pattern, no effect needed).
    setShownFor(roomKey);
    setIndex(start);
  }

  const usable = photos.filter((p) => !failed.has(p.src));
  const count = usable.length;
  const position = count > 0 ? ((index % count) + count) % count : 0;
  const current = usable[position];

  if (!current) {
    return (
      <div className="gallery">
        <RoomArt neighborhood={neighborhood} />
      </div>
    );
  }

  const onPointerDown = (event: PointerEvent) => setDown({ x: event.clientX, y: event.clientY });
  const forget = () => setDown(null);
  const step = (by: number) => (event: { clientX: number; clientY: number; detail: number }) => {
    // detail 0: Enter or Space, always a tap (a press left over from a drag must not swallow it).
    const moved = down && event.detail !== 0 ? Math.hypot(event.clientX - down.x, event.clientY - down.y) : 0;
    setDown(null);
    if (moved >= TAP_SLOP_PX) return; // a drag, not a tap
    setIndex((i) => i + by);
  };

  return (
    <div className="gallery">
      <RoomArt neighborhood={neighborhood} decorative />
      <img
        key={current.src}
        className={`gallery__img${loaded.has(current.src) ? " gallery__img--loaded" : ""}`}
        src={current.src}
        alt={current.label}
        loading="lazy"
        decoding="async"
        draggable={false}
        onLoad={() => setLoaded((s) => new Set(s).add(current.src))}
        onError={() => setFailed((s) => new Set(s).add(current.src))}
      />
      {count > 1 && (
        <>
          <span className="gallery__shade" aria-hidden="true" />
          <ol className="gallery__dots" aria-hidden="true">
            {usable.map((p, i) => (
              <li key={p.src} className={i === position ? "gallery__dot gallery__dot--on" : "gallery__dot"} />
            ))}
          </ol>
          <button
            type="button"
            className="gallery__half gallery__half--prev"
            aria-label="Previous photo"
            onPointerDown={onPointerDown}
            onPointerCancel={forget}
            onLostPointerCapture={forget}
            onClick={step(-1)}
          />
          <button
            type="button"
            className="gallery__half gallery__half--next"
            aria-label="Next photo"
            onPointerDown={onPointerDown}
            onPointerCancel={forget}
            onLostPointerCapture={forget}
            onClick={step(1)}
          />
          <span className="visually-hidden" aria-live="polite">
            Photo {position + 1} of {count}
          </span>
        </>
      )}
      <span className="gallery__label">{current.label}</span>
      <a
        className="gallery__credit"
        href={creditHref(current)}
        target="_blank"
        rel="noopener noreferrer"
        aria-label="Photo credit (opens in a new tab)"
        title="Photo credit"
      >
        <Info aria-hidden="true" />
      </a>
    </div>
  );
}
