import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { useEffect } from "react";
import { api, keys } from "../../api/client";
import { Card } from "../../design/Card";
import { EmptyState } from "../../design/EmptyState";
import { Refusal } from "../../design/Refusal";
import { useHrefWith } from "../../session/url";
import "./PhotoCredits.css";

const KIND_LABELS = { bedroom: "Bedroom", common: "Common space", neighborhood: "Neighborhood" } as const;

/** The Photo credits page (web/CLAUDE.md 3.4, R-IMG-01): author, license and source page of every
 * illustrative photo, which is the attribution CC BY and BY-SA ask for. Opened from every window's
 * footer and from each photo's ⓘ (`#credit-<id>` scrolls to its entry). The links are plain links;
 * nothing is fetched from them. */
export function PhotoCredits() {
  const credits = useQuery({ queryKey: keys.photoCredits, queryFn: api.photoCredits });
  const photos = credits.data?.photos;
  const back = useHrefWith({ page: null });

  useEffect(() => {
    if (!photos || !window.location.hash) return;
    document.getElementById(decodeURIComponent(window.location.hash.slice(1)))?.scrollIntoView({ block: "center" });
  }, [photos]);

  return (
    <Card className="credits">
      <a className="credits__back" href={back}>
        <ArrowLeft aria-hidden="true" /> Back to the window
      </a>
      <h1>Photo credits</h1>
      {credits.isError ? (
        <Refusal message="Couldn't load the photo credits." nextStep="Reload the window." />
      ) : !credits.data ? (
        <p>Loading…</p>
      ) : (
        <>
          <p className="credits__note">{credits.data.note}</p>
          {credits.data.photos.length === 0 ? (
            <EmptyState title="No photos ship with this build">Room cards show a drawn placeholder instead.</EmptyState>
          ) : (
            <ul className="credits__list">
              {credits.data.photos.map((p) => (
                <li key={p.id} id={`credit-${p.id}`} className="credits__item">
                  <span className="credits__thumb-wrap">
                    <img
                      className="credits__thumb"
                      src={p.src}
                      alt={p.neighborhood ? `Illustrative photo of ${p.neighborhood}` : "Illustrative photo · not this room"}
                      loading="lazy"
                    />
                    <span className="credits__thumb-label" aria-hidden="true">
                      Illustrative photo
                    </span>
                  </span>
                  <div className="credits__meta">
                    <p className="credits__title">{p.title}</p>
                    <p>
                      {KIND_LABELS[p.kind]}
                      {p.neighborhood ? ` · ${p.neighborhood}` : ""} · by {p.author}
                    </p>
                    <p>
                      <a href={p.license_url} rel="noreferrer noopener" target="_blank">
                        {p.license}
                      </a>{" "}
                      ·{" "}
                      <a href={p.source_url} rel="noreferrer noopener" target="_blank">
                        Source page
                      </a>{" "}
                      · {p.origin}
                    </p>
                    {p.changes && <p className="credits__changes">{p.changes}</p>}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </>
      )}
    </Card>
  );
}
